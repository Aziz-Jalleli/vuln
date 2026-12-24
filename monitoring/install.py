"""Install local monitoring in its own namespace without replacing an existing password."""
import base64
import hashlib
import json
from pathlib import Path
import secrets
import subprocess
import sys

NS = 'vulnexus-monitoring'


def kube(*args, data=None, check=True):
    p = subprocess.run(['kubectl', '--context', 'minikube', *args], input=data,
                       text=True, encoding='utf-8', capture_output=True, timeout=1860)
    if check and p.returncode:
        raise RuntimeError(p.stderr.strip() or p.stdout.strip())
    return p


def main():
    namespace = {'apiVersion': 'v1', 'kind': 'Namespace', 'metadata': {'name': NS}}
    kube('apply', '-f', '-', data=json.dumps(namespace))
    existing = kube('-n', NS, 'get', 'secret', 'grafana-admin', '--ignore-not-found', '-o', 'name')
    if not existing.stdout.strip():
        secret = {'apiVersion': 'v1', 'kind': 'Secret', 'metadata': {'name': 'grafana-admin', 'namespace': NS},
                  'type': 'Opaque', 'data': {'password': base64.b64encode(secrets.token_urlsafe(24).encode()).decode()}}
        kube('create', '-f', '-', data=json.dumps(secret))
    results = kube('-n', NS, 'get', 'configmap', 'jmeter-results', '--ignore-not-found', '-o', 'name')
    if not results.stdout.strip():
        initial = {'apiVersion': 'v1', 'kind': 'ConfigMap', 'metadata': {'name': 'jmeter-results', 'namespace': NS},
                   'data': {'results.prom': '# No JMeter run published yet\n'}}
        kube('create', '-f', '-', data=json.dumps(initial))
    stack = Path(__file__).with_name('stack.yaml')
    alerts = Path(__file__).with_name('alerts.yaml')
    alert_config = {'apiVersion': 'v1', 'kind': 'ConfigMap',
                    'metadata': {'name': 'grafana-alerts', 'namespace': NS},
                    'data': {'alerts.yaml': alerts.read_text(encoding='utf-8')}}
    kube('apply', '-f', '-', data=json.dumps(alert_config))
    kube('apply', '-f', str(stack))
    # ConfigMap changes require a restart for Prometheus and Grafana provisioning.
    revision = hashlib.sha256(stack.read_bytes() + alerts.read_bytes()).hexdigest()[:16]
    for name in ('prometheus', 'grafana', 'jmeter-results'):
        kube('-n', NS, 'set', 'env', 'deployment/' + name, 'VULNEXUS_CONFIG_REV=' + revision)
        print(kube('-n', NS, 'rollout', 'status', 'deployment/' + name, '--timeout=1800s').stdout.strip())
    print('Monitoring ready. Grafana credentials are stored in the grafana-admin secret.')


if __name__ == '__main__':
    try:
        main()
    except (RuntimeError, OSError, subprocess.SubprocessError) as exc:
        print(f'Monitoring installation failed: {exc}', file=sys.stderr)
        sys.exit(1)
