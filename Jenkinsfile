pipeline {
    agent { label 'windows-minikube' }

    options {
        skipDefaultCheckout(true)
        disableConcurrentBuilds()
    }

    parameters {
        booleanParam(name: 'ENABLE_MONITORING', defaultValue: true, description: 'Install Prometheus and Grafana on main')
        booleanParam(name: 'RUN_PERFORMANCE', defaultValue: true, description: 'Run local JMeter smoke load after deployment')
        booleanParam(name: 'RUN_OLLAMA_EVAL', defaultValue: false, description: 'Run synthetic Ollama safety and grounding checks')
        choice(name: 'OLLAMA_TEST_MODE', choices: ['functional', 'performance', 'stability'], description: 'Class-style CSV evaluation mode')
        string(name: 'OLLAMA_REPEATS', defaultValue: '30', description: 'Runs per case in stability mode')
    }

    stages {
        stage('Checkout') {
            steps {
                checkout scm
                script {
                    env.IMAGE_TAG = powershell(returnStdout: true, script: '(git rev-parse HEAD).Trim()').trim()
                }
            }
        }
        stage('Build') {
            steps {
                powershell './jenkins/ci.ps1 -Phase Build'
            }
        }
        stage('Test') {
            steps {
                powershell './jenkins/ci.ps1 -Phase Test'
            }
            post {
                always {
                    junit testResults: '**/target/surefire-reports/*.xml,jenkins/pytest-results.xml,jenkins/frontend-junit.xml', allowEmptyResults: true
                }
            }
        }
        stage('Docker Build') {
            steps {
                powershell './jenkins/ci.ps1 -Phase Docker'
            }
        }
        stage('Deploy to Minikube') {
            when { anyOf { branch 'develop'; branch 'main' } }
            steps {
                withCredentials([file(credentialsId: 'vulnexus-env', variable: 'VULNEXUS_ENV_FILE')]) {
                    powershell '''
                        $target = if ($env:BRANCH_NAME -eq 'main') { 'stable' } else { 'dev' }
                        ./jenkins/ci.ps1 -Phase Deploy -Environment $target
                    '''
                }
            }
        }
        stage('Verify') {
            when { anyOf { branch 'develop'; branch 'main' } }
            steps {
                powershell '''
                    $target = if ($env:BRANCH_NAME -eq 'main') { 'stable' } else { 'dev' }
                    ./jenkins/ci.ps1 -Phase Verify -Environment $target
                '''
            }
        }
        stage('Monitoring') {
            when { allOf { branch 'main'; expression { params.ENABLE_MONITORING != false } } }
            steps {
                powershell '& ./.venv-ci/Scripts/python.exe monitoring/install.py; if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }'
            }
        }
        stage('Performance') {
            when { allOf { anyOf { branch 'develop'; branch 'main' }; expression { params.RUN_PERFORMANCE != false } } }
            steps {
                powershell '''
                    $ns = if ($env:BRANCH_NAME -eq 'main') { 'vulnexus' } else { 'vulnexus-dev' }
                    & ./.venv-ci/Scripts/python.exe performance/run.py --namespace $ns --output "performance/results/$env:BUILD_NUMBER"
                    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
                '''
            }
            post {
                always {
                    junit testResults: "performance/results/${env.BUILD_NUMBER}/junit.xml", allowEmptyResults: true
                    archiveArtifacts artifacts: "performance/results/${env.BUILD_NUMBER}/*", allowEmptyArchive: true
                }
            }
        }
        stage('Ollama evaluation') {
            when { expression { params.RUN_OLLAMA_EVAL == true } }
            steps {
                powershell '''
                    $model = if ($env:OLLAMA_CHAT_MODEL) { $env:OLLAMA_CHAT_MODEL } else { 'llama3.1:8b' }
                    & ./.venv-ci/Scripts/python.exe evaluation/ollama_eval.py --model $model --mode $env:OLLAMA_TEST_MODE --repeats $env:OLLAMA_REPEATS --output "evaluation/results/$env:BUILD_NUMBER"
                    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
                '''
            }
            post {
                always {
                    junit testResults: "evaluation/results/${env.BUILD_NUMBER}/junit.xml", allowEmptyResults: true
                    archiveArtifacts artifacts: "evaluation/results/${env.BUILD_NUMBER}/*", allowEmptyArchive: true
                }
            }
        }
    }
}
