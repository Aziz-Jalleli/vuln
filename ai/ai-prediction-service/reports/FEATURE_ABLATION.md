# Controlled GitHub feature ablation

All variants use the same covered rows, labels, temporal cutoffs, class weights and test set.
Only their input columns differ. Labels for packages without GitHub outcome data are not in this comparison.

| Variant | Macro-F1 | Accuracy | CV macro-F1 | F1 low | F1 medium | F1 high |
|---|---:|---:|---:|---:|---:|---:|
| Release only | 0.648 | 0.684 | 0.745 | 0.821 | 0.422 | 0.699 |
| Release + commits | 0.728 | 0.751 | 0.785 | 0.832 | 0.568 | 0.786 |
| Release + commits + issues | 0.736 | 0.757 | 0.799 | 0.834 | 0.580 | 0.795 |
| Release + commits + issues + merged PRs | 0.734 | 0.757 | 0.801 | 0.835 | 0.579 | 0.789 |
| Release + commits + issues + merged PRs + release follow-through | 0.739 | 0.761 | 0.801 | 0.838 | 0.588 | 0.792 |

Paired bootstrap interval, commits minus release-only macro-F1: [+0.072, +0.090].
Paired bootstrap interval, issues added to commits: [+0.003, +0.013].
Paired bootstrap interval, merged PRs added to release + commits + issues: [-0.007, +0.003].
Paired bootstrap interval, release follow-through added after merged PRs: [-0.000, +0.011].
Train rows: 8997. Test rows: 9341. Test cutoff: 2025-11-27.

This is an ablation of features under the current label policy. It does not validate the
label policy itself, nor establish performance for Maven or unseen ecosystems.
