"""Run a short JMeter Job in the local Minikube namespace and check its JTL."""
import argparse
import base64
import csv
import io
import json
from pathlib import Path
import subprocess
import sys
import time
import uuid
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parent


def kube(*args, data=None, check=True):
    result = subprocess.run(['kubectl', '--context', 'minikube', *args], input=data,
                            text=True, encoding='utf-8', capture_output=True, timeout=60)
    if check and result.returncode:
        raise RuntimeError(result.stderr.strip() or result.stdout.strip())
    return result


def summarize(jtl, max_mean_ms):
    rows = list(csv.DictReader(io.StringIO(jtl)))
    if not rows or not {'elapsed', 'success'} <= rows[0].keys():
        raise ValueError('JMeter returned an empty or invalid CSV result')
    failures = sum(row['success'].lower() != 'true' for row in rows)
    mean = sum(int(row['elapsed']) for row in rows) / len(rows)
    return {'samples': len(rows), 'failures': failures, 'mean_ms': round(mean, 2),
            'max_mean_ms': max_mean_ms, 'passed': failures == 0 and mean <= max_mean_ms}


def publish(summary):
    ns = 'vulnexus-monitoring'
    if not kube('get', 'namespace', ns, '--ignore-not-found', '-o', 'name').stdout.strip():
        return
    if not kube('-n', ns, 'get', 'configmap', 'jmeter-results', '--ignore-not-found', '-o', 'name').stdout.strip():
        return
    metrics = (f"vulnexus_jmeter_samples {summary['samples']}\n"
               f"vulnexus_jmeter_failures {summary['failures']}\n"
               f"vulnexus_jmeter_mean_ms {summary['mean_ms']}\n"
               f"vulnexus_jmeter_last_run_timestamp_seconds {int(time.time())}\n")
    obj = {'apiVersion': 'v1', 'kind': 'ConfigMap', 'metadata': {'name': 'jmeter-results', 'namespace': ns},
           'data': {'results.prom': metrics}}
    kube('apply', '-f', '-', data=json.dumps(obj))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--namespace', choices=['vulnexus', 'vulnexus-dev'], default='vulnexus')
    parser.add_argument('--max-mean-ms', type=float, default=1000)
    parser.add_argument('--output', type=Path, default=ROOT / 'results')
    args = parser.parse_args()
    name = 'vulnexus-perf-' + uuid.uuid4().hex[:12]
    ns = args.namespace
    labels = {'app': 'vulnexus-perf', 'run': name}
    config = {'apiVersion': 'v1', 'kind': 'ConfigMap', 'metadata': {'name': name, 'namespace': ns},
              'data': {f: (ROOT / f).read_text(encoding='utf-8') for f in ('plan.jmx', 'run.sh')}}
    job = {'apiVersion': 'batch/v1', 'kind': 'Job', 'metadata': {'name': name, 'namespace': ns},
           'spec': {'backoffLimit': 0, 'activeDeadlineSeconds': 1800,
                    'template': {'metadata': {'labels': labels}, 'spec': {
                        'restartPolicy': 'Never', 'automountServiceAccountToken': False,
                        'containers': [{'name': 'jmeter', 'image': 'justb4/jmeter:5.5',
                                        'command': ['/bin/sh', '/plan/run.sh'],
                                        'env': [{'name': 'HEAP', 'value': '-Xms64m -Xmx256m'}],
                                        'resources': {'requests': {'cpu': '100m', 'memory': '256Mi'},
                                                      'limits': {'cpu': '1', 'memory': '512Mi'}},
                                        'volumeMounts': [{'name': 'plan', 'mountPath': '/plan', 'readOnly': True}]}],
                        'volumes': [{'name': 'plan', 'configMap': {'name': name}}]}}}}
    args.output.mkdir(parents=True, exist_ok=True)
    try:
        for obj in (config, job):
            kube('create', '-f', '-', data=json.dumps(obj))
        deadline = time.monotonic() + 1830
        while time.monotonic() < deadline:
            status = json.loads(kube('-n', ns, 'get', 'job', name, '-o', 'json').stdout).get('status', {})
            if status.get('succeeded'):
                break
            if any(c.get('type') == 'Failed' and c.get('status') == 'True' for c in status.get('conditions', [])):
                raise RuntimeError(kube('-n', ns, 'logs', 'job/' + name, check=False).stdout[-3000:])
            time.sleep(3)
        else:
            raise TimeoutError('JMeter job did not finish within 1830 seconds')
        log = kube('-n', ns, 'logs', 'job/' + name).stdout
        encoded = log.split('VULNEXUS_JTL_BASE64_BEGIN', 1)[1].split('VULNEXUS_JTL_BASE64_END', 1)[0]
        jtl = base64.b64decode(encoded).decode('utf-8')
        (args.output / 'results.jtl').write_text(jtl, encoding='utf-8')
        summary = summarize(jtl, args.max_mean_ms)
        if summary['samples'] != 100:
            raise ValueError(f"Expected 100 JMeter samples, received {summary['samples']}")
        (args.output / 'summary.json').write_text(json.dumps(summary, indent=2), encoding='utf-8')
        print(json.dumps(summary))
        if ns == 'vulnexus':
            publish(summary)
        suite = ET.Element('testsuite', name='JMeter', tests='1', failures=str(int(not summary['passed'])))
        case = ET.SubElement(suite, 'testcase', name='Local load thresholds')
        if not summary['passed']:
            ET.SubElement(case, 'failure', message='Load thresholds exceeded')
        ET.ElementTree(suite).write(args.output / 'junit.xml', encoding='utf-8', xml_declaration=True)
        return 0 if summary['passed'] else 1
    finally:
        # Only resources uniquely created for this run are removed.
        kube('-n', ns, 'delete', 'job', name, '--ignore-not-found', '--wait=false', check=False)
        kube('-n', ns, 'delete', 'configmap', name, '--ignore-not-found', check=False)


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (RuntimeError, ValueError, TimeoutError, OSError, subprocess.SubprocessError, IndexError) as exc:
        print(f'Performance test failed: {exc}', file=sys.stderr)
        sys.exit(1)
