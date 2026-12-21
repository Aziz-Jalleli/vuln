"""Four-minute live demo for the v2 release-stop inference API.

Run from ai/ai-prediction-service after starting the service:
    .\\.venv\\Scripts\\python.exe demo_live_v2.py
"""
from __future__ import annotations

import argparse
import math
import statistics
import sys
import time

import httpx

from app.router_v2 import ReleaseStopResponse


AS_OF = "2026-11-27T00:00:00Z"
VALID_REQUEST = {
    "ecosystem": "npm",
    "package": "demo-live",
    "as_of": AS_OF,
    "releases": [
        {"version": "1.0.0", "published_at": "2026-01-10T00:00:00Z"},
        {"version": "1.1.0", "published_at": "2026-05-10T00:00:00Z"},
        {"version": "1.2.0", "published_at": "2026-09-10T00:00:00Z"},
    ],
}
EDGE_REQUEST = {
    "ecosystem": "npm",
    "package": "future-only-demo",
    "as_of": AS_OF,
    "releases": [{"version": "1.0.0", "published_at": "2027-01-10T00:00:00Z"}],
}


def strict_prediction(response: httpx.Response) -> ReleaseStopResponse:
    response.raise_for_status()
    # Strict validation checks the live JSON against the same typed response
    # contract used by FastAPI, without coercing incorrect JSON types.
    return ReleaseStopResponse.model_validate(response.json(), strict=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://localhost:8000", help="AI service base URL")
    parser.add_argument("--latency-runs", type=int, default=20, help="Warm requests used for latency summary")
    args = parser.parse_args()
    if not 1 <= args.latency_runs <= 100:
        parser.error("--latency-runs must be between 1 and 100")

    base = args.base_url.rstrip("/")
    with httpx.Client(timeout=15.0) as client:
        try:
            info_response = client.get(f"{base}/v2/model-info", params={"ecosystem": "npm"})
            info_response.raise_for_status()
            info = info_response.json()
        except httpx.HTTPError as exc:
            print(f"Cannot reach the v2 AI service at {base}: {exc}", file=sys.stderr)
            print("Start the scan stack or the local FastAPI service, then retry.", file=sys.stderr)
            return 2

        print("1) TEST DATA")
        print(f"   Package: {VALID_REQUEST['package']} (npm), as-of {AS_OF}")
        print("   Releases: 1.0.0, 1.1.0, 1.2.0; latest: 2026-09-10")
        print("2) LIVE V2 INFERENCE")
        print(f"   Model: {info['model_version']}")
        print(f"   Target: {info['target']}")

        try:
            evaluation_response = client.get(f"{base}/v2/model-evaluation", params={"ecosystem": "npm"})
            evaluation_response.raise_for_status()
            evaluation = evaluation_response.json()
            run = evaluation["metrics"]["runs"]["release_stop_release_only"]
            validation_f1 = run["validation"]["models"]["model"]["macro_f1"]
            holdout_f1 = run["diagnostic_holdout"]["models"]["model"]["macro_f1"]
            print(f"   XGBoost macro-F1: validation {validation_f1:.3f}; diagnostic holdout {holdout_f1:.3f}")
            print(f"   Evaluation status: {evaluation['evaluation_status']}")
        except (httpx.HTTPError, KeyError, TypeError, ValueError) as exc:
            print(f"   Evaluation metrics unavailable: {exc}")

        started = time.perf_counter()
        try:
            prediction = strict_prediction(client.post(f"{base}/v2/release-stop", json=VALID_REQUEST))
        except (httpx.HTTPError, ValueError) as exc:
            print(f"Live inference or Pydantic response validation failed: {exc}", file=sys.stderr)
            return 3
        first_ms = (time.perf_counter() - started) * 1000
        print("   Pydantic response validation: PASS")
        print(f"   P(no stable release in next 365 days): {prediction.probability_no_stable_release_12m:.1%}")
        print(f"   predicted_stop={prediction.predicted_stop}; active_at_as_of={prediction.active_at_as_of}")
        print(f"   Model returned: {prediction.model_version}")

        durations = []
        for _ in range(args.latency_runs):
            started = time.perf_counter()
            try:
                strict_prediction(client.post(f"{base}/v2/release-stop", json=VALID_REQUEST))
            except (httpx.HTTPError, ValueError) as exc:
                print(f"Latency run failed: {exc}", file=sys.stderr)
                return 3
            durations.append((time.perf_counter() - started) * 1000)
        ordered = sorted(durations)
        p95 = ordered[max(0, math.ceil(0.95 * len(ordered)) - 1)]
        print(f"   Latency: first inference {first_ms:.1f} ms; repeated median {statistics.median(durations):.1f} ms; "
              f"warm p95 {p95:.1f} ms (n={len(durations)}, local HTTP round trip)")

        print("3) EDGE CASE: NO RELEASE BEFORE as_of")
        edge_response = client.post(f"{base}/v2/release-stop", json=EDGE_REQUEST)
        if edge_response.status_code != 422:
            print(f"Expected HTTP 422, got {edge_response.status_code}: {edge_response.text[:500]}", file=sys.stderr)
            return 4
        print("   Expected HTTP 422 returned; the request is valid JSON but has no historical release at as_of.")
        try:
            print(f"   Detail: {edge_response.json().get('detail', edge_response.text)}")
        except ValueError:
            print(f"   Detail: {edge_response.text[:500]}")

    print("4) DEMO COMPLETE")
    print("   This is release-continuation risk, not vulnerability or package safety; holdout is diagnostic, not pristine.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
