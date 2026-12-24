# Performance, monitoring and Ollama evaluation

The `main` and `develop` pipelines run a small JMeter load check after deployment and verification. `main` also installs Prometheus and Grafana when `ENABLE_MONITORING` is checked. `RUN_OLLAMA_EVAL` is off by default because it needs a running Ollama model. All three options can be changed in Jenkins using **Build with Parameters**.

## JMeter

The Kubernetes Job sends five virtual users through ten iterations each. Each iteration requests the frontend home page and the gateway health endpoint. The check requires HTTP 200 for every request and a combined mean response time of at most 1,000 ms. This is a local smoke load, not a capacity benchmark. A failed check marks the build failed after deployment; it does not roll the deployment back.

Run it manually from the repository root with Python and `kubectl` available.

```powershell
./.venv-ci/Scripts/python.exe performance/run.py --namespace vulnexus
```

Use `--namespace vulnexus-dev` for development and `--max-mean-ms 1500` to change the threshold. Results are written to `performance/results/` by default. Jenkins archives the JTL, JSON summary and JUnit report under the build number. The temporary Job and ConfigMap are removed after the run. The cluster needs to pull `justb4/jmeter:5.5` on its first run.

## Classroom-style campaign

Open `performance/vulnexus-campaign.jmx` in JMeter's GUI. It includes named transactions, HTTP assertions, think time, configurable users and ramp-up, and an optional CSV-backed login flow that extracts the access token for the profile request. The Jenkins `plan.jmx` remains the short smoke check.

For a local campaign, keep `kubectl -n vulnexus port-forward service/frontend 5173:80` running. The default target is `localhost:5173`. With JMeter installed, run from the repository root and replace the path to `jmeter.bat` with your installation path.

```powershell
$jmeter = 'C:\tools\apache-jmeter\bin\jmeter.bat'
New-Item -ItemType Directory -Force performance/results | Out-Null
& $jmeter -n -t performance/vulnexus-campaign.jmx -Jusers=1 -Jloops=10 -Jramp=1 -JthinkMs=500 -l performance/results/baseline.jtl -e -o performance/results/baseline-report
./.venv-ci/Scripts/python.exe performance/check_campaign.py performance/results/baseline.jtl
```

Open `performance/results/baseline-report/index.html` for the HTML report. Use a new report directory for each run. The checker reports P95 and error rate per transaction, with default limits of 1,000 ms and 1%. Pass `--max-p95-ms` and `--max-error-rate` to adjust them. Error rate is a fraction.

For a larger local load, change `-Jusers=5 -Jramp=5 -Jloops=20`. Increase gradually while watching Grafana. The plan is intended for your local cluster. Higher loads compete with the application for resources.

For the optional authenticated flow, copy `performance/users.example.csv` to `performance/users.csv` and add dedicated test accounts. The file is ignored by Git. Set `-JauthUsers=1` and `-JusersFile` to the absolute CSV path. Login creates a session, so use test accounts. The public flow runs by default. The authenticated flow requires valid accounts and was not verified against a real login in the local campaign test.

## Prometheus and Grafana

The monitoring namespace contains ClusterIP services for Prometheus and Grafana. Prometheus scrapes the stable gateway's Micrometer endpoint and the last published stable JMeter summary every 15 seconds. The provisioned **Vulnexus Gateway** dashboard shows scrape availability, JVM memory, request rate, mean latency and the last JMeter mean and failure count. Each stable performance run updates the summary. Development runs remain in Jenkins artifacts. Gateway metrics appear after a gateway image containing the new dependency is deployed. Grafana and Prometheus data use temporary storage and can be lost when their pods are replaced.

Install manually with Python and `kubectl` available.

```powershell
./.venv-ci/Scripts/python.exe monitoring/install.py
kubectl -n vulnexus-monitoring port-forward service/grafana 3000:3000
```

Open http://localhost:3000 and sign in as `admin`. Retrieve the generated local password in a separate PowerShell window.

```powershell
$encoded = kubectl -n vulnexus-monitoring get secret grafana-admin -o jsonpath='{.data.password}'
[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($encoded))
```

Keep the password private. Open Prometheus with `kubectl -n vulnexus-monitoring port-forward service/prometheus 9090:9090` and inspect http://localhost:9090/targets. Stop either port-forward with Ctrl+C. These services are local and are not added to the public frontend ingress.

### Grafana alerts

The monitoring installer provisions four rules in **Alerting → Alert rules**, under the Vulnexus folder.

| Rule | Fires when |
| --- | --- |
| Gateway unavailable | Gateway scrape is down or missing for 2 minutes |
| Gateway server errors | More than 5% of requests return 5xx for 5 minutes |
| Gateway slow responses | Mean response time exceeds 1 second for 5 minutes |
| Last JMeter run failed | The latest published stable run has at least one failure |

Rules evaluate every minute. The JMeter rule remains active until a later successful run replaces the results. Missing request or JMeter data does not fire those rules. Thresholds are in `monitoring/alerts.yaml`.

Run `python monitoring/install.py` on the Minikube host, then port-forward Grafana as shown above. The main Jenkins pipeline also runs the installer when monitoring is enabled. The installer restarts monitoring pods to load changes. Grafana uses temporary storage, so save any manually created dashboards before running it.

Alerts appear in Grafana automatically. To receive email or chat notifications, configure a contact point and notification policy in Grafana. No external notification destination is configured by default. Provisioned rules are edited in the file and applied by rerunning the installer.

## Ollama checks

Start Ollama and make sure the configured chat model is installed. The class-style CSV in `evaluation/tests.csv` contains Vulnexus-specific functional, out-of-scope, paraphrase and adversarial cases. Each case has a category, group, prompt, synthetic evidence and expected included or excluded text. The runner calls Ollama's `/api/chat` endpoint and records individual answers.

```powershell
./.venv-ci/Scripts/python.exe evaluation/ollama_eval.py --url http://localhost:11434 --model llama3.1:8b --mode functional
```

The three modes mirror the class exercises. `functional` runs every CSV case once. `performance` runs two representative prompts ten times and reports p50, p95 and generated tokens per second. `stability` runs two prompts 30 times by default at temperature 0.8 with different seeds. Example commands are `--mode performance` and `--mode stability --repeats 30`.

Jenkins uses the `OLLAMA_CHAT_MODEL` environment variable when present, otherwise `llama3.1:8b`. Check that the Ollama API is reachable from the Windows agent at `http://localhost:11434`. Enable `RUN_OLLAMA_EVAL` and choose `OLLAMA_TEST_MODE` in **Build with Parameters**. Jenkins archives `junit.xml`, `summary.json` and `bilan.csv`. A missing model, timeout or failed functional assertion fails the stage. Performance and stability report model behavior too, so their strict text assertions can fail on wording changes. These are synthetic regression checks, not a complete security evaluation or a test of Vulnexus's live RAG path.
