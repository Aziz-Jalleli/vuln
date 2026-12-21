# Audit of the `medium` label

This audit uses the 9,348-row temporal test set and the trained v5 model. It examines
the current rule; it does not use the test results to change that rule.

## What `medium` means in the current rule

- No release, but at least one commit or closed issue in the next 12 months; or
- Exactly one release, without 12 commits or 3 issue closures.

`low` requires published maintenance: two or more releases, or one release plus
sustained GitHub activity. Therefore, even a busy repository with no package release
remains `medium`. That distinction matters to package consumers: repository work may
not reach them until a version is published.

## Test-set composition and predictions

There are 2,266 `medium` examples:

| Outcome pattern | Count | Share of `medium` |
|---|---:|---:|
| No package release, but repository activity | 1,966 | 86.8% |
| One release, below the sustained-activity threshold | 300 | 13.2% |

Among the 1,966 with no release, 1,208 had at least 12 commits or 3 closed issues.
They are still labeled `medium` because those signals were not accompanied by a release.

The model predicted `medium` correctly for 1,376 examples (60.7%). It predicted
`high` for 619 (27.3%) and `low` for 271 (12.0%). A major source of confusion is
that pre-cutoff package activity does not reliably predict whether future repository
work will result in a published release.

## Interpretation

The class is mixed because it represents a meaningful mismatch between repository
activity and published releases. Simply moving busy, unreleased packages into `low`
would change the target from “sustained published maintenance” to “repository activity”
and could make the score look better without measuring the same thing. Any such change
should follow a product decision about whether unpublished repository work counts as
maintenance for Vulnexus users, then be checked on a future holdout period.
