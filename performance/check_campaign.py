"""Check per-transaction P95 and error rate in a classroom campaign JTL."""
import argparse
import csv
import math
from collections import defaultdict
import json
import sys


def summarize(path):
    groups = defaultdict(list)
    with open(path, encoding='utf-8-sig', newline='') as f:
        for row in csv.DictReader(f):
            if row['label'].startswith('T'):
                groups[row['label']].append((int(row['elapsed']), row['success'].lower() == 'true'))
    if not groups:
        raise ValueError('No transaction samples found in JTL')
    result = {}
    for name, samples in sorted(groups.items()):
        times = sorted(t for t, _ in samples)
        result[name] = {'samples': len(times), 'p95_ms': times[math.ceil(0.95 * len(times)) - 1],
                        'error_rate': sum(not ok for _, ok in samples) / len(samples)}
    return result


def main():
    p = argparse.ArgumentParser()
    p.add_argument('jtl')
    p.add_argument('--max-p95-ms', type=float, default=1000)
    p.add_argument('--max-error-rate', type=float, default=0.01)
    args = p.parse_args()
    try:
        result = summarize(args.jtl)
    except (OSError, ValueError, KeyError) as exc:
        print(f'Invalid result file: {exc}', file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2))
    return int(any(r['p95_ms'] > args.max_p95_ms or r['error_rate'] > args.max_error_rate for r in result.values()))


if __name__ == '__main__':
    sys.exit(main())
