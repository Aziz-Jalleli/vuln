"""Synthetic raw-data generator for pipeline tests. NOT real data; proves code behaviour only."""
import gzip, json, random
from datetime import datetime, timedelta, timezone
from pathlib import Path

COLLECTED = datetime(2026, 11, 27, tzinfo=timezone.utc)


def _iso(d):
    return d.isoformat().replace("+00:00", "Z")


def make_raw(data_dir: Path, n=700, seed=7):
    rnd = random.Random(seed)
    data_dir.mkdir(parents=True, exist_ok=True)
    hist, act, iss, links = [], [], [], []
    t = {"early": COLLECTED - timedelta(days=1095), "train": COLLECTED - timedelta(days=730),
         "test": COLLECTED - timedelta(days=365)}
    for i in range(n):
        name = "nan" if i == 0 else f"pkg{i}"            # legitimate package called "nan"
        start = COLLECTED - timedelta(days=rnd.randint(1500, 3000))
        alive_until = start + timedelta(days=rnd.randint(200, 3000))
        rate = rnd.choice([5, 20, 60, 200])
        rels, d, k = [], start, 0
        while d < min(alive_until, COLLECTED):
            k += 1
            ver = f"{1 + k // 20}.{k % 20}.0" + ("-beta.1" if rnd.random() < 0.15 else "")
            rels.append([ver, _iso(d)])
            d += timedelta(days=max(1, int(rnd.expovariate(1 / rate))))
        rels.append(["9.9.9", _iso(COLLECTED + timedelta(days=30))])   # future release must be dropped
        hist.append({"name": name, "releases": rels})
        repo = f"org{i // 3}/repo{i // 3}"                  # 3 packages share a repository
        recs = {"package": name, "repository": repo}
        irec = {"package": name, "repository": repo}
        for s, T in t.items():
            active = alive_until > T
            c = rnd.randint(0, 80) if active else rnd.randint(0, 2)
            recs[f"{s}_features"] = {"commits_12m": c, "days_since_last_commit": rnd.random() * 300,
                                      "commits_recent_6m": c // 2, "commits_prior_6m": c - c // 2}
            recs[f"{s}_future_commits"] = rnd.randint(0, 60) if alive_until > T + timedelta(days=200) else rnd.randint(0, 1)
            irec[f"{s}_features"] = {k: rnd.randint(0, 40) for k in
                ["issues_opened_12m", "issues_closed_12m", "prs_merged_12m", "issues_opened_recent_6m",
                 "issues_opened_prior_6m", "issues_closed_recent_6m", "issues_closed_prior_6m",
                 "prs_merged_recent_6m", "prs_merged_prior_6m"]}
            irec[f"{s}_future_issues_closed"] = rnd.randint(0, 20)
        irec["status_snapshot"] = {"observed_at": _iso(COLLECTED), "deprecated": False, "archived": False}
        if i % 11 != 0:                                      # some packages have no GitHub record at all
            act.append(recs); iss.append(irec)
            links.append({"package": name, "repository": repo,
                          **{f"{s}_features": {"release_pr_follow_rate_12m": rnd.random()} for s in t}})
    hist.append({"name": "broken", "error": "404"})
    def w(fn, rows):
        with gzip.open(data_dir / fn, "wt", encoding="utf-8") as f:
            for r in rows: f.write(json.dumps(r) + "\n")
    w("npm_release_history.jsonl.gz", hist); w("github_activity.jsonl.gz", act)
    w("github_issues.jsonl.gz", iss); w("github_release_pr_links.jsonl.gz", links)
    (data_dir / "maintenance_status_snapshots.jsonl").write_text("")
    (data_dir / "collection_meta.json").write_text(json.dumps({"collected_at": "2026-11-27"}))
    return hist


def make_raw_maven(data_dir: Path, n=700, seed=11):
    """Synthetic Maven raw data (same generator, Maven file names/ids). NOT real data."""
    import shutil, tempfile
    tmp = Path(tempfile.mkdtemp())
    make_raw(tmp, n=n, seed=seed)
    data_dir.mkdir(parents=True, exist_ok=True)
    def ident(name):                                   # 3 artifacts per group, like sibling modules of one project
        i = 0 if name == "nan" else int(name[3:])
        return f"org.g{i // 3}:art{i}"
    def read(fn):
        with gzip.open(tmp / fn, "rt", encoding="utf-8") as f:
            return [json.loads(line) for line in f]
    def write(fn, rows):
        with gzip.open(data_dir / fn, "wt", encoding="utf-8") as f:
            for r in rows:
                f.write(json.dumps(r) + "\n")
    hist = read("npm_release_history.jsonl.gz")
    for h in hist:
        if "error" in h:
            continue
        i = 0 if h["name"] == "nan" else int(h["name"][3:])
        h["name"], h["ecosystem"] = ident(h["name"]), "Maven"
        h["repository"] = f"org{i // 3}/repo{i // 3}" if i % 7 else ""        # some artifacts have no known repository
        h["releases"] = [[v.replace("-beta.1", ".RC1"), d] for v, d in h["releases"]]
    write("maven_release_history.jsonl.gz", hist)
    for src, dst in (("github_activity.jsonl.gz", "github_activity_maven.jsonl.gz"),
                     ("github_issues.jsonl.gz", "github_issues_maven.jsonl.gz")):
        rows = read(src)
        for r in rows:
            r["package"] = ident(r["package"])
        write(dst, rows)
    (data_dir / "maintenance_status_snapshots_maven.jsonl").write_text("")
    (data_dir / "collection_meta.json").write_text(json.dumps({"collected_at": "2026-11-27"}))
    (data_dir / "maven_collection_meta.json").write_text(json.dumps({"collected_at": "2026-11-27"}))
    shutil.rmtree(tmp, ignore_errors=True)
