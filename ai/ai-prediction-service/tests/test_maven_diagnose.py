import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "training"))
from diagnose_maven_history import compare, parse_metadata

XML = b"""<metadata><groupId>g</groupId><artifactId>a</artifactId><versioning><latest>1.3</latest>
<versions><version>1.0</version><version>1.1</version><version>1.2</version><version>1.3</version></versions>
<lastUpdated>20260301120000</lastUpdated></versioning></metadata>"""


def test_parse_and_compare():
    meta = parse_metadata(XML)
    assert meta == {"versions": ["1.0", "1.1", "1.2", "1.3"], "last_updated": "20260301120000"}
    c = compare(["1.0", "1.1"], "2025-05-01T00:00:00Z", meta)
    assert c["missing_in_file"] == 2 and c["missing_sample"] == ["1.2", "1.3"] and c["central_versions"] == 4
    assert compare(["1.0", "1.1", "1.2", "1.3"], "2026-03-01T00:00:00Z", meta)["missing_in_file"] == 0


def test_refresh_merge_and_listing():
    from datetime import datetime, timezone
    from collect_maven_refresh import merge, parse_listing
    html = ('<a href="1.0/" title="1.0/">1.0/</a>                      2024-03-01 10:11         -\n'
            '<a href="1.1/" title="1.1/">1.1/</a>                      2025-08-02 09:00         -\n'
            '<a href="2.0/" title="2.0/">2.0/</a>                      2026-12-01 09:00         -\n'
            '<a href="maven-metadata.xml">maven-metadata.xml</a>       2026-12-01 09:00     1234\n')
    listing = parse_listing(html)
    assert sorted(listing) == ["1.0", "1.1", "2.0"] and listing["1.1"].month == 8
    as_of = datetime(2026, 11, 27, 23, 59, 59, tzinfo=timezone.utc)
    rel, st = merge([["1.0", "2024-03-01T10:00:00Z"]], ["1.0", "1.1", "2.0", "3.0"], listing, as_of)
    assert [r[0] for r in rel] == ["1.0", "1.1"]            # 2.0 is after as-of, 3.0 has no date
    assert st["from_old"] == 1 and st["from_listing"] == 1 and st["undated"] == 1 and st["after_as_of"] == 1
    assert st["diffs_days"] and st["diffs_days"][0] < 0.1
    assert rel[0][1] == "2024-03-01T10:00:00Z"                # the known date wins over the listing date
