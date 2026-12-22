# Vulnexus Jenkins CI/CD

The root `Jenkinsfile` builds and tests the application, builds local Docker images and deploys the two release branches to the existing Minikube profile. The Windows agent runs `jenkins/ci.ps1`. No registry or cloud cluster is needed.

```text
GitHub push --> Jenkins multibranch job
                    |
                    v
              Checkout -> Build -> Test -> Docker images (Git SHA)
                                               |
                           develop / main      v
                                         Minikube image load
                                               |
                                               v
                                  Kubernetes deployments
                                  + PostgreSQL/pgvector PVC
                                  + auth PostgreSQL PVC
                                  + Redis
                                               |
                                               v
                                  Readiness + HTTP checks
```

## What runs

1. Checkout uses Jenkins SCM to fetch the revision selected for the branch. The full Git commit ID becomes the image tag.
2. Build runs Maven for Eureka, the gateway and the five backend services, installs Python dependencies and builds the React app with npm.
3. Test runs Maven tests and pytest. Frontend tests run when a `test` script is present. A failed command stops the pipeline.
4. Docker Build uses the existing Dockerfiles for all nine application images.
5. `develop` deploys to `vulnexus-dev`; `main` deploys to `vulnexus`. Other branches build and test without deploying. The deployment loads images into Minikube and applies the manifests with the commit tag.
6. Verify checks rollout status, ready pods, service endpoints and HTTP responses. A failed check fails the job.

## Jenkins setup

Use the existing Jenkins controller. In **Manage Jenkins → Plugins**, check that Pipeline, Git, GitHub Branch Source, GitHub, Credentials Binding, and JUnit are installed. The Pipeline plugins provide the Windows PowerShell step. The existing Windows Jenkins service is available at `http://localhost:8083` on this machine.

Create or reuse a Windows agent on the machine that can access Docker Desktop and the Minikube profile. Give it the label `windows-minikube`. Run the agent as a Windows account with access to Docker Desktop, the Minikube profile and the same Kubernetes configuration. Check the following commands **as that account**:

```powershell
git --version
docker version
minikube -p minikube status
kubectl --context minikube get nodes
py -3.12 --version
node --version
npm.cmd --version
```

Install Git, Docker Desktop, Minikube, kubectl, Python 3.12 with the Windows Python launcher, and Node.js 22 with npm if missing. Put their commands on the agent's PATH and restart the agent after PATH changes. Java 21 and Maven 3.9.9 are supplied by the existing `maven:3.9.9-eclipse-temurin-21` build image, so host Java and Maven are not required. Docker needs access to download base images and Maven dependencies. A named Docker volume, `vulnexus-ci-maven-cache`, caches Maven downloads.

In **Manage Jenkins → Credentials**, add a GitHub credential if the repository is private or branch indexing requires API access. Use a suitably scoped GitHub token for repository access. Select it in the GitHub branch source configuration. For HTTPS Git checkout, use a username/token credential as supported by the Git plugin.

Add a **Secret file** credential with ID `vulnexus-env`. Its contents use plain `KEY=value` lines without quotes or variable substitution:

```dotenv
POSTGRES_USER=your_database_user
POSTGRES_PASSWORD=your_database_password
POSTGRES_DB=your_database_name
DB_PASSWORD=your_auth_database_password
REDIS_PASSWORD=your_redis_password
JWT_SECRET=your_random_secret_at_least_32_bytes_long
```

Use real unique values in the credential. Configure the credential for every deployment job. Its contents are used only when the namespace's `vulnexus-config` Secret does not exist. The pipeline never updates an existing Secret. Do not commit the file or print its contents. Rotate credentials deliberately, accounting for the existing PostgreSQL data and application configuration.

For an initial administrator, include `ADMIN_EMAIL` and `ADMIN_PASSWORD` in the secret file. The password must be at least 12 characters. For email verification, also include `MAIL_USERNAME` and `MAIL_PASSWORD` and configure SMTP as required. Existing Secrets need a deliberate update and an auth-service restart to pick up new values. Keep these values out of Git.

## GitHub and webhooks

1. Create a **Multibranch Pipeline** job. Under Branch Sources add GitHub and select the repository `Vulnexus-cybersecurity/Vulnexus`. Select credentials as needed.
2. Enable branch discovery and optionally filter branches to `^(main|develop)$`. Leave pull request discovery disabled for this simple deployment job. Set the script path to `Jenkinsfile`.
3. In GitHub repository **Settings → Webhooks → Add webhook**, set the payload URL to `https://YOUR-JENKINS-URL/github-webhook/`, content type `application/json`, and select push events. Use a webhook secret when supported by your Jenkins GitHub integration and configure it on both ends.
4. Ensure GitHub can reach the Jenkins endpoint. A localhost-only Jenkins URL cannot receive GitHub webhooks. If no approved reachable endpoint exists, use periodic branch indexing in Jenkins or run builds manually.
5. Save the job and run **Scan Multibranch Pipeline Now**. Check GitHub webhook deliveries and the Jenkins build log after a push.

The pipeline never creates or changes Git branches. Create `develop` through your normal Git workflow if it does not exist. Jenkins must trust the branches it executes because the agent has Docker and cluster access.

## Execute and verify

Start the existing profile if stopped using `minikube -p minikube start`. Run a branch build from the multibranch job, or push a commit to `develop` or `main`. The job deploys only after successful builds and tests.

The full stack needs adequate memory. On this machine the existing Minikube container's 2 GiB limit caused API timeouts during startup. A 5 GiB runtime limit allowed the rollout to complete. Check available Docker Desktop memory before adjusting the limit. The pipeline loads images into Minikube and uses `imagePullPolicy: Never` for these local images.

For a local dry run of the same commands, use PowerShell from the repository root. Docker images use the current commit ID by default. A dirty working tree should use the `-local` suffix to distinguish it from a committed build.

```powershell
$env:IMAGE_TAG = "$(git rev-parse HEAD)-local"
./jenkins/ci.ps1 -Phase Build
./jenkins/ci.ps1 -Phase Test
./jenkins/ci.ps1 -Phase Docker
# Run only after all preceding commands succeed.
./jenkins/ci.ps1 -Phase Deploy -Environment dev
./jenkins/ci.ps1 -Phase Verify -Environment dev
```

For a local initial deployment, the script reads the ignored root `.env` when the Jenkins credential is absent. The commands above are separate shell commands, so check each exit status before continuing. Jenkins handles failures automatically.

```powershell
kubectl --context minikube -n vulnexus-dev get pods,services,pvc
kubectl --context minikube -n vulnexus-dev port-forward service/frontend 5173:80
# Open http://localhost:5173
```

Use namespace `vulnexus` for stable. Port-forwarding runs in the foreground; stop it with Ctrl+C. The frontend proxies API requests to the gateway inside the cluster.

### Local ingress on Windows

Stable deployments apply `k8s/ingress.yaml`, which routes `vulnexus.local` to the frontend. Enable the controller once with `minikube -p minikube addons enable ingress`. For an existing deployment, apply the route with `kubectl --context minikube -n vulnexus apply -f k8s/ingress.yaml`.

With the Docker driver on Windows, keep `minikube -p minikube tunnel` running in a separate terminal. In an administrator text editor, add `127.0.0.1 vulnexus.local` to `C:\Windows\System32\drivers\etc\hosts`. Then open http://vulnexus.local. The tunnel must remain running for access. If it fails, check `kubectl -n ingress-nginx get pods` and `kubectl -n vulnexus get ingress`.

## Data and local dependencies

Performance testing, Prometheus, Grafana and optional Ollama checks are described in [Performance, monitoring and Ollama evaluation](../docs/performance-and-monitoring.md).

The pipeline creates persistent claims for the vector database, auth database and AI data in each namespace. PostgreSQL initialization uses `db/init/001_init.sql` only for a new volume. It does not import Docker Compose volumes or overwrite existing database contents. Existing Docker containers and volumes are left in place. The pipeline never deletes PVCs, databases or containers. Do not delete the namespace or its claims if data must be retained.

The AI assistant expects Ollama at `http://host.minikube.internal:11434`. Start and configure Ollama locally if using assistant features. The base application can start without it. Optional `GITHUB_TOKEN` and `TRAINING_API_KEY` entries can be added to the credential file before the first deployment. The default frontend build does not set a Google client ID.

## Troubleshooting

| Symptom | Check |
| --- | --- |
| Agent offline or job queued | Check the `windows-minikube` label and the agent account's PATH. |
| Docker access denied | Run `docker version` as the agent account and check Docker Desktop access. |
| Minikube unavailable | Run `minikube -p minikube status` and `kubectl --context minikube get nodes`. |
| Maven or pip download fails | Check network access and the pinned dependencies in the project files. |
| Tests fail | Read the Jenkins console and JUnit reports. Fix the failing test before deploying. |
| Pod is pending | Run `kubectl -n vulnexus-dev describe pod POD_NAME` and check PVCs and node resources. |
| Pod crashes | Run `kubectl -n vulnexus-dev logs deployment/SERVICE_NAME` and inspect events. |
| Image pull fails | Check `minikube -p minikube image ls` and the deployed image tag. |
| Webhook fails | Check GitHub delivery responses and Jenkins reachability. Use periodic indexing for a local-only controller. |
| Namespace ownership error | Inspect the existing namespace and reconcile it manually. The pipeline refuses to adopt an unmanaged namespace. |

For stable deployments replace `vulnexus-dev` with `vulnexus` in diagnostic commands. A failed rollout may leave a partially updated application. Inspect the deployment and logs before retrying. Database claims remain in place.

## Frozen evaluation

`training/evaluate_frozen.py` defaults to npm. For a Maven model, pass `--ecosystem maven` along with the matching dataset and model directories. The evaluator refuses mismatched frozen models, metadata or datasets.
