param(
    [Parameter(Mandatory = $true)]
    [ValidateSet('Build', 'Test', 'Docker', 'Deploy', 'Verify')]
    [string]$Phase,
    [ValidateSet('dev', 'stable')]
    [string]$Environment = 'dev',
    [string]$Tag = $env:IMAGE_TAG
)

$ErrorActionPreference = 'Stop'
$Root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
Set-Location $Root

# Names match the Compose services and Kubernetes deployments.
$Services = @(
    @{ Name = 'eureka-server'; Path = 'eureka-server' },
    @{ Name = 'api-gateway'; Path = 'backend/gateway' },
    @{ Name = 'auth-service'; Path = 'backend/services/auth-service' },
    @{ Name = 'analyse-depot'; Path = 'backend/services/analyse-depot' },
    @{ Name = 'graphe-dependances'; Path = 'backend/services/graphe-dependances' },
    @{ Name = 'veille-vulnerabilites'; Path = 'backend/services/veille-vulnerabilites' },
    @{ Name = 'ai-assistant'; Path = 'backend/services/ai-assistant' },
    @{ Name = 'risk-prediction'; Path = 'ai/ai-prediction-service' },
    @{ Name = 'frontend'; Path = 'frontend/frontend' }
)
$Namespace = if ($Environment -eq 'stable') { 'vulnexus' } else { 'vulnexus-dev' }

function Invoke-Checked {
    param([string]$Command, [string[]]$Arguments)
    & $Command @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "$Command failed with exit code $LASTEXITCODE"
    }
}

function Invoke-Kube {
    param([string[]]$Arguments)
    Invoke-Checked 'kubectl' (@('--context', 'minikube', '--namespace', $Namespace) + $Arguments)
}

function Invoke-Maven {
    param([string]$Project, [string[]]$Goals)
    # The same Java 21 / Maven image is used in the application Dockerfiles.
    $TestOptions = @()
    if ($script:TestNetwork) {
        $TestOptions = @('--network', $script:TestNetwork,
            '-e', 'AUTH_DB_URL=jdbc:postgresql://test-db:5432/vulnexus_auth',
            '-e', 'AUTH_DB_USER=vulnexus_auth', '-e', 'AUTH_DB_PASSWORD=ci-test-password',
            '-e', 'REDIS_HOST=test-redis', '-e', 'JWT_SECRET=ci-test-only-secret-32-bytes-long',
            '-e', 'EUREKA_CLIENT_ENABLED=false')
    }
    Invoke-Checked 'docker' (@('run', '--rm') + $TestOptions + @('-v', "${Root}:/workspace",
        '-v', 'vulnexus-ci-maven-cache:/root/.m2', '-w', "/workspace/$Project",
        'maven:3.9.9-eclipse-temurin-21', 'mvn', '-B', '-ntp') + $Goals)
}

function Get-PythonPath {
    return (Join-Path $Root '.venv-ci/Scripts/python.exe')
}

function Assert-ImageTag {
    if (-not $Tag) {
        $script:Tag = (Invoke-Checked 'git' @('rev-parse', 'HEAD') | Select-Object -Last 1).Trim()
    }
    if ($Tag -notmatch '^[0-9a-f]{40}(-local)?$') {
        throw 'Image tag must be a full Git commit ID, optionally followed by -local.'
    }
}

switch ($Phase) {
    'Build' {
        foreach ($Service in $Services | Where-Object { $_.Path -ne 'ai/ai-prediction-service' -and $_.Path -ne 'frontend/frontend' }) {
            Invoke-Maven $Service.Path @('package', '-DskipTests')
        }
        $Python = Get-PythonPath
        if (-not (Test-Path -LiteralPath $Python)) {
            Invoke-Checked 'py' @('-3.12', '-m', 'venv', '.venv-ci')
        }
        Invoke-Checked $Python @('-m', 'pip', 'install', '-r', 'ai/ai-prediction-service/requirements-dev.txt')
        Invoke-Checked $Python @('-m', 'compileall', '-q', 'ai/ai-prediction-service/app')
        Push-Location 'frontend/frontend'
        try {
            Invoke-Checked 'npm.cmd' @('ci', '--prefer-offline', '--fetch-retries=4', '--fetch-retry-mintimeout=10000')
            Invoke-Checked 'npm.cmd' @('run', 'build')
        } finally { Pop-Location }
    }
    'Test' {
        # Isolated dependencies for Spring context tests. Only containers created
        # here are stopped, and they are removed automatically by Docker.
        $NetworkName = 'vulnexus-ci-' + [guid]::NewGuid().ToString('N')
        $CreatedContainers = @()
        $NetworkCreated = $false
        try {
            Invoke-Checked 'docker' @('network', 'create', $NetworkName)
            $NetworkCreated = $true
            $script:TestNetwork = $NetworkName
            $DbId = Invoke-Checked 'docker' @('run', '-d', '--rm', '--network', $NetworkName,
                '--network-alias', 'test-db', '-e', 'POSTGRES_USER=vulnexus_auth',
                '-e', 'POSTGRES_PASSWORD=ci-test-password', '-e', 'POSTGRES_DB=vulnexus_auth', 'postgres:16')
            $CreatedContainers += $DbId.Trim()
            $RedisId = Invoke-Checked 'docker' @('run', '-d', '--rm', '--network', $NetworkName,
                '--network-alias', 'test-redis', 'redis:7')
            $CreatedContainers += $RedisId.Trim()
            $Ready = $false
            for ($Attempt = 0; $Attempt -lt 60; $Attempt++) {
                & docker exec $DbId pg_isready -U vulnexus_auth -d vulnexus_auth *> $null
                if ($LASTEXITCODE -eq 0) { $Ready = $true; break }
                Start-Sleep -Seconds 2
            }
            if (-not $Ready) { throw 'The isolated test PostgreSQL did not become ready.' }
            foreach ($Service in $Services | Where-Object { $_.Path -ne 'ai/ai-prediction-service' -and $_.Path -ne 'frontend/frontend' }) {
                Invoke-Maven $Service.Path @('test')
            }
        } finally {
            $script:TestNetwork = $null
            foreach ($Id in $CreatedContainers) {
                if ($Id -match '^[0-9a-f]{64}$') {
                    & docker stop $Id
                }
            }
            if ($NetworkCreated) { & docker network rm $NetworkName }
        }
        $Python = Get-PythonPath
        Push-Location 'ai/ai-prediction-service'
        try {
            Invoke-Checked $Python @('-m', 'pytest', '-q', 'tests', '--junitxml=../../jenkins/pytest-results.xml')
        } finally { Pop-Location }
        Invoke-Checked $Python @('-m', 'unittest', 'performance.test_checks')
        $Package = Get-Content -Raw 'frontend/frontend/package.json' | ConvertFrom-Json
        if ($Package.scripts.PSObject.Properties.Name -contains 'test:ci') {
            Push-Location 'frontend/frontend'
            try { Invoke-Checked 'npm.cmd' @('run', 'test:ci') }
            finally { Pop-Location }
        } elseif ($Package.scripts.PSObject.Properties.Name -contains 'test') {
            Push-Location 'frontend/frontend'
            try { Invoke-Checked 'npm.cmd' @('test') }
            finally { Pop-Location }
        } else {
            Write-Host 'No frontend test script is configured.'
        }
    }
    'Docker' {
        Assert-ImageTag
        foreach ($Service in $Services) {
            Invoke-Checked 'docker' @('build', '-t', "vulnexus/$($Service.Name):$Tag", $Service.Path)
        }
    }
    'Deploy' {
        Assert-ImageTag
        Invoke-Checked 'minikube' @('-p', 'minikube', 'status')
        Invoke-Kube @('get', 'nodes')
        $Existing = Invoke-Checked 'kubectl' @('--context', 'minikube', 'get', 'namespace', $Namespace, '--ignore-not-found', '-o', 'json')
        if ($Existing) {
            $Ns = $Existing | ConvertFrom-Json
            if ($Ns.metadata.labels.'app.kubernetes.io/managed-by' -ne 'vulnexus-ci') {
                throw "Namespace $Namespace already exists and is not managed by this pipeline. Reconcile its resources before deploying."
            }
        } else {
            Invoke-Checked 'kubectl' @('--context', 'minikube', 'create', 'namespace', $Namespace)
            Invoke-Checked 'kubectl' @('--context', 'minikube', 'label', 'namespace', $Namespace, 'app.kubernetes.io/managed-by=vulnexus-ci')
        }
        $Secret = Invoke-Kube @('get', 'secret', 'vulnexus-config', '--ignore-not-found', '-o', 'name')
        $EnvFile = if ($env:VULNEXUS_ENV_FILE) { $env:VULNEXUS_ENV_FILE } else { Join-Path $Root '.env' }
        $Values = @{}
        if (Test-Path -LiteralPath $EnvFile) {
            $Required = @('POSTGRES_USER', 'POSTGRES_PASSWORD', 'POSTGRES_DB', 'DB_PASSWORD', 'REDIS_PASSWORD', 'JWT_SECRET')
            $Allowed = $Required + @('GITHUB_TOKEN', 'TRAINING_API_KEY', 'ADMIN_EMAIL', 'ADMIN_PASSWORD',
                'MAIL_USERNAME', 'MAIL_PASSWORD', 'MAIL_FROM', 'VERIFY_URL_TEMPLATE', 'LOG_VERIFICATION_LINKS')
            foreach ($Line in Get-Content -LiteralPath $EnvFile) {
                if ($Line -match '^\s*([A-Z_]+)\s*=\s*(.*?)\s*$' -and $Allowed -contains $Matches[1]) {
                    $Value = $Matches[2]
                    if ($Value.Length -ge 2 -and
                        (($Value.StartsWith("'") -and $Value.EndsWith("'")) -or
                         ($Value.StartsWith('"') -and $Value.EndsWith('"')))) {
                        $Value = $Value.Substring(1, $Value.Length - 2)
                    }
                    $Values[$Matches[1]] = $Value
                }
            }
        }
        if (-not $Secret) {
            if (-not (Test-Path -LiteralPath $EnvFile)) { throw 'Provide the vulnexus-env Jenkins file credential or a local .env file.' }
            foreach ($Key in $Required) {
                if (-not $Values.ContainsKey($Key) -or [string]::IsNullOrWhiteSpace($Values[$Key])) {
                    throw "Missing required setting $Key in the environment file."
                }
            }
            if ([Text.Encoding]::UTF8.GetByteCount($Values['JWT_SECRET']) -lt 32) {
                throw 'JWT_SECRET must contain at least 32 bytes.'
            }
            $TempEnv = [IO.Path]::GetTempFileName()
            try {
                $Lines = $Allowed | Where-Object { $Values.ContainsKey($_) -and -not [string]::IsNullOrWhiteSpace($Values[$_]) } | ForEach-Object { "$_=$($Values[$_])" }
                [IO.File]::WriteAllLines($TempEnv, [string[]]$Lines, (New-Object Text.UTF8Encoding($false)))
                Invoke-Kube @('create', 'secret', 'generic', 'vulnexus-config', "--from-env-file=$TempEnv")
            } finally { Remove-Item -LiteralPath $TempEnv -ErrorAction SilentlyContinue }
        }
        # Refresh only this optional key on an existing Secret; preserve DB/auth credentials.
        if ($Values.ContainsKey('GITHUB_TOKEN') -and -not [string]::IsNullOrWhiteSpace($Values['GITHUB_TOKEN'])) {
            $TokenPatch = Join-Path ([IO.Path]::GetTempPath()) ("vulnexus-token-" + [guid]::NewGuid().ToString() + '.json')
            try {
                $PatchJson = @{ stringData = @{ GITHUB_TOKEN = $Values['GITHUB_TOKEN'] } } | ConvertTo-Json -Compress
                [IO.File]::WriteAllText($TokenPatch, $PatchJson, (New-Object Text.UTF8Encoding($false)))
                Invoke-Kube @('patch', 'secret', 'vulnexus-config', '--type=merge', "--patch-file=$TokenPatch")
            } finally { Remove-Item -LiteralPath $TokenPatch -ErrorAction SilentlyContinue }
        }
        $Init = Invoke-Kube @('get', 'configmap', 'db-init', '--ignore-not-found', '-o', 'name')
        if (-not $Init) {
            Invoke-Kube @('create', 'configmap', 'db-init', '--from-file=db/init/001_init.sql')
        }
        # Load infrastructure images before starting pods. This also works when
        # the cluster cannot reach a public image registry.
        foreach ($Image in @('pgvector/pgvector:pg16', 'postgres:16', 'redis:7')) {
            & docker image inspect $Image *> $null
            if ($LASTEXITCODE -ne 0) { Invoke-Checked 'docker' @('pull', $Image) }
            $LocalImage = $Image
            if ($Image -eq 'postgres:16') {
                $LocalImage = 'vulnexus/postgres:16-local'
                Invoke-Checked 'docker' @('tag', $Image, $LocalImage)
            }
            Invoke-Checked 'minikube' @('-p', 'minikube', 'image', 'load', $LocalImage)
        }
        Invoke-Kube @('apply', '-f', 'k8s/infrastructure.yaml')
        foreach ($Name in @('db', 'auth-db', 'redis')) {
            Invoke-Kube @('rollout', 'status', "deployment/$Name", '--timeout=600s')
        }
        foreach ($Service in $Services) {
            Invoke-Checked 'minikube' @('-p', 'minikube', 'image', 'load', "vulnexus/$($Service.Name):$Tag")
        }
        $Rendered = Join-Path ([IO.Path]::GetTempPath()) ("vulnexus-" + [guid]::NewGuid().ToString() + '.yaml')
        try {
            $Manifest = (Get-Content -Raw 'k8s/apps.yaml').Replace('__IMAGE_TAG__', $Tag)
            [IO.File]::WriteAllText($Rendered, $Manifest, (New-Object Text.UTF8Encoding($false)))
            Invoke-Kube @('apply', '-f', $Rendered)
        } finally { Remove-Item -LiteralPath $Rendered -ErrorAction SilentlyContinue }
        if ($Values.ContainsKey('GITHUB_TOKEN') -and -not [string]::IsNullOrWhiteSpace($Values['GITHUB_TOKEN'])) {
            Invoke-Kube @('rollout', 'restart', 'deployment/risk-prediction')
        }
        if ($Environment -eq 'stable') {
            Invoke-Kube @('apply', '-f', 'k8s/ingress.yaml')
        }
        foreach ($Service in $Services) {
            Invoke-Kube @('rollout', 'status', "deployment/$($Service.Name)", '--timeout=600s')
        }
    }
    'Verify' {
        foreach ($Name in (@('db', 'auth-db', 'redis') + @($Services | ForEach-Object { $_.Name }))) {
            Invoke-Kube @('rollout', 'status', "deployment/$Name", '--timeout=120s')
            $Endpoints = Invoke-Kube @('get', 'endpoints', $Name, '-o', 'json') | ConvertFrom-Json
            $Ready = @($Endpoints.subsets | ForEach-Object { $_.addresses } | Where-Object { $_.ip })
            if ($Ready.Count -eq 0) { throw "Service $Name has no ready endpoints." }
        }
        $ExpectedApps = @('db', 'auth-db', 'redis') + @($Services | ForEach-Object { $_.Name })
        $Pods = Invoke-Kube @('get', 'pods', '-o', 'json') | ConvertFrom-Json
        foreach ($Pod in $Pods.items) {
            # One-shot Jobs (for example the JMeter pod) complete rather than stay Ready.
            if ($Pod.metadata.labels.app -notin $ExpectedApps) { continue }
            $Ready = @($Pod.status.conditions | Where-Object { $_.type -eq 'Ready' -and $_.status -eq 'True' })
            if ($Ready.Count -eq 0) { throw "Pod $($Pod.metadata.name) is not ready." }
        }
        foreach ($Url in @('http://frontend/', 'http://api-gateway:8080/actuator/health',
            'http://analyse-depot:8080/health', 'http://risk-prediction:8000/health', 'http://eureka-server:8761/')) {
            Invoke-Kube @('exec', 'deployment/frontend', '--', 'wget', '-q', '-T', '15', '-O', '/dev/null', $Url)
        }
        Invoke-Kube @('get', 'pods', '-o', 'wide')
        Invoke-Kube @('get', 'services')
    }
}
