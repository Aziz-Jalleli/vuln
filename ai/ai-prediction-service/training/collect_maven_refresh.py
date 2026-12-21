#!/usr/bin/env python3
"""Rebuild data/maven_release_history.jsonl.gz from Maven Central's authoritative files.

Why: the old collector used the search.maven.org index, which stopped returning versions published after about mid-2025
(spring-boot 4.2.0, vertx 5.2.x, ... were missing). Here the version list comes from maven-metadata.xml and the publish
date of each version from the directory listing of the artifact on repo.maven.apache.org. Dates already known from the
old file are kept; the listing date is used only for versions the old file lacks. The two sources are compared on the
versions they share and the agreement is printed and stored.

Safety: ~1 request/second/worker, stops on HTTP 403/429, resumable, old file archived before it is replaced, and the
new file replaces it only when EVERY coordinate was refreshed. Versions published after --as-of are dropped, and
data/maven_collection_meta.json records the as-of date used by build_dataset_v2.py.

    python training/collect_maven_refresh.py --probe org.slf4j:slf4j-api     # look at the format first
    python training/collect_maven_refresh.py --limit 20 --no-swap             # small trial
    python training/collect_maven_refresh.py                                  # full run (hours; resumable)
"""
import argparse
import gzip
import json
import re
import shutil
import statistics
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
from diagnose_maven_history import CENTRAL, parse_metadata  # noqa: E402

DATA = ROOT / "data"
OLD = DATA / "maven_release_history.jsonl.gz"
NEW = DATA / "maven_release_history.refresh.jsonl.gz"
META = DATA / "maven_collection_meta.json"
INTERVAL = 1.0
AGREE_DAYS = 2.0

_ROW = re.compile(r'<a href="([^"/?]+)/"[^>]*>[^<]*</a>\s*(\d{4}-\d{2}-\d{2})[ T](\d{2}:\d{2})')


def parse_listing(html: str) -> dict:
    """{version: datetime(UTC)} from an Apache/nginx style directory listing (one version directory per row)."""
    out = {}
    for m in _ROW.finditer(html):
        out[m.group(1)] = datetime.fromisoformat(f"{m.group(2)}T{m.group(3)}:00+00:00")
    return out


def iso(d: datetime) -> str:
    return d.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def merge(old_releases: list, meta_versions: list, listing: dict, as_of: datetime) -> tuple[list, dict]:
    """Authoritative version list; old date wins, listing date fills the gaps; versions after as_of dropped."""
    old = {v: datetime.fromisoformat(d.replace("Z", "+00:00")) for v, d in old_releases}
    releases, stats = [], {"from_old": 0, "from_listing": 0, "undated": 0, "after_as_of": 0, "diffs_days": []}
    for v in dict.fromkeys(meta_versions):
        known, when = v in old, old.get(v) or listing.get(v)
        if when is None:
            stats["undated"] += 1
            continue
        if when > as_of:
            stats["after_as_of"] += 1
            continue
        stats["from_old" if known else "from_listing"] += 1
        if known and v in listing:
            stats["diffs_days"].append(abs((listing[v] - when).total_seconds()) / 86400)
        releases.append([v, iso(when)])
    releases.sort(key=lambda r: r[1])
    return releases, stats


class Stop(RuntimeError):
    pass


def get(client, url):
    for attempt in range(3):
        time.sleep(INTERVAL)
        try:
            r = client.get(url, timeout=45)
        except Exception:
            if attempt == 2:
                raise
            time.sleep(2 ** attempt); continue
        if r.status_code in (403, 429):
            raise Stop(f"HTTP {r.status_code} from Maven Central: stopping. Do not retry automatically.")
        if r.status_code in (502, 503, 504) and attempt < 2:
            time.sleep(2 ** attempt); continue
        return r
    return None


def refresh_one(record: dict, as_of: datetime):
    import httpx
    group, artifact = record["name"].split(":", 1)
    base = f"{CENTRAL}/{group.replace('.', '/')}/{artifact}/"
    with httpx.Client(headers={"User-Agent": "Vulnexus-maintenance-model/0.2"}, follow_redirects=True) as client:
        meta_r = get(client, base + "maven-metadata.xml")
        if meta_r is None or meta_r.status_code != 200:
            return None, {"error": f"maven-metadata.xml HTTP {getattr(meta_r, 'status_code', None)}"}
        meta = parse_metadata(meta_r.content)
        list_r = get(client, base)
        listing = parse_listing(list_r.text) if list_r is not None and list_r.status_code == 200 else {}
    releases, stats = merge(record["releases"], meta["versions"], listing, as_of)
    if not releases:
        return None, {"error": "no dated release"}
    stats["listing_rows"] = len(listing)
    return {**record, "releases": releases, "refreshed": True}, stats


def read_records(path: Path) -> dict:
    out = {}
    if path.exists():
        with gzip.open(path, "rt", encoding="utf-8") as f:
            for line in f:
                r = json.loads(line)
                if r.get("releases"):
                    out[r["name"]] = r
    return out


def save(path: Path, records: dict):
    tmp = path.with_suffix(path.suffix + ".tmp")
    with gzip.open(tmp, "wt", encoding="utf-8") as f:
        for name in sorted(records):
            f.write(json.dumps(records[name], separators=(",", ":")) + "\n")
    tmp.replace(path)


def probe(coord: str):
    import httpx
    group, artifact = coord.split(":", 1)
    base = f"{CENTRAL}/{group.replace('.', '/')}/{artifact}/"
    with httpx.Client(headers={"User-Agent": "Vulnexus-maintenance-model/0.2"}, follow_redirects=True) as client:
        r = get(client, base)
        print("listing HTTP", r.status_code, "| first lines:")
        print("\n".join(r.text.splitlines()[:12]))
        parsed = parse_listing(r.text)
        print(f"\nparsed {len(parsed)} version directories; newest 5:")
        for v, d in sorted(parsed.items(), key=lambda x: x[1])[-5:]:
            print(" ", v, d.isoformat())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--probe", metavar="GROUP:ARTIFACT")
    ap.add_argument("--as-of", default="2026-11-27", help="drop versions published after this date (default: the npm collection date)")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--no-swap", action="store_true", help="write only the .refresh file")
    ap.add_argument("--accept-failures", action="store_true",
                    help="replace the old file even if some artifacts failed (e.g. relocated coordinates, HTTP 404); they are dropped and listed in the meta file")
    a = ap.parse_args()
    if a.probe:
        return probe(a.probe)
    as_of = datetime.fromisoformat(a.as_of).replace(tzinfo=timezone.utc) + __import__("datetime").timedelta(days=1) \
        - __import__("datetime").timedelta(seconds=1)
    old = read_records(OLD)
    done = read_records(NEW)
    todo = [n for n in sorted(old) if n not in done]
    if a.limit:
        todo = todo[:a.limit]
    print(json.dumps({"old_records": len(old), "already_refreshed": len(done), "to_refresh": len(todo)}), flush=True)
    failed, diffs, newly = {}, [], 0
    with ThreadPoolExecutor(max_workers=max(1, a.workers)) as pool:
        futs = {pool.submit(refresh_one, old[n], as_of): n for n in todo}
        for i, fut in enumerate(as_completed(futs), 1):
            n = futs[fut]
            try:
                rec, st = fut.result()
            except Stop as exc:
                for f in futs:
                    f.cancel()
                save(NEW, done)
                raise SystemExit(f"Stopped at {n}: {exc}")
            except Exception as exc:
                rec, st = None, {"error": f"{type(exc).__name__}: {exc}"}
            if rec:
                done[n] = rec; diffs += st["diffs_days"]; newly += st["from_listing"]
                if i <= 5 and st["listing_rows"] == 0:
                    save(NEW, done)
                    raise SystemExit(f"Directory listing of {n} could not be parsed: run --probe {n} and send me the output.")
            else:
                failed[n] = st.get("error")
            if i % 20 == 0 or i == len(todo):
                save(NEW, done); print(f"{i}/{len(todo)} refreshed (failed so far: {len(failed)})", flush=True)
    save(NEW, done)
    agree = (sum(d <= AGREE_DAYS for d in diffs) / len(diffs)) if diffs else None
    summary = {"refreshed": len(done), "failed": len(failed), "versions_added_from_listing": newly,
               "date_agreement_within_2_days": None if agree is None else round(agree, 4),
               "median_abs_date_diff_days": round(statistics.median(diffs), 3) if diffs else None}
    print(json.dumps(summary, indent=2))
    for n, e in list(failed.items())[:10]:
        print("failed:", n, e)
    unfinished = len(done) + len(failed) < len(old)
    if a.no_swap or unfinished or (failed and not a.accept_failures):
        print("Not replacing the old file (--no-swap, unfinished, or failures: use --accept-failures to drop them). Re-run to resume.")
        return
    if agree is not None and agree < 0.9:
        print("Date agreement below 90%: NOT replacing the old file. Listing dates are not reliable enough; send me this output.")
        return
    archive = DATA / "archive"; archive.mkdir(exist_ok=True)
    shutil.copy2(OLD, archive / f"maven_release_history.solr-index.{datetime.now(timezone.utc):%Y-%m-%d}.jsonl.gz")
    NEW.replace(OLD)
    META.write_text(json.dumps({"collected_at": a.as_of, "retrieved_on": datetime.now(timezone.utc).date().isoformat(),
                                "source": "maven-metadata.xml + repository directory listing (+ search index dates when known)",
                                "date_agreement_within_2_days": summary["date_agreement_within_2_days"],
                                "artifacts": len(done), "dropped_failed_artifacts": sorted(failed)}, indent=2) + "\n", encoding="utf-8")
    print(f"Replaced {OLD.name}; old file archived; wrote {META.name}.")


if __name__ == "__main__":
    main()
