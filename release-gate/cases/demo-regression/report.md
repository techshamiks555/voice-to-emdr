# Release gate: BLOCKED

Baseline `main (792ba66728da)`, candidate `demo/regression (e4d6266c553f)`.

| Module | Suite | Rule | Status | Detail |
| --- | --- | --- | --- | --- |
| ontology-studio | change-gates | zero_misses | pass | no misses in 21 items |
| ontology-studio | impact-analysis | zero_misses | pass | no misses in 26 items |
| ontology-studio | reproducibility | zero_misses | pass | no misses in 3 items |
| ontology-studio | search | paired_bootstrap | block | candidate minus baseline -0.0801 [-0.1026, -0.0593] over 624 items (higher is better): a significant drop |
| ontology-studio | search | eprocess | block | e-process max capital 47392.290 (threshold 20): regression detected at item 99 |
| ontology-studio | search | slo_max | pass | latency_p95_ms 50.3901 <= 500.0 |
| enterprise-sandbox | verifier-separation | zero_misses | pass | no misses in 27 items |
| enterprise-sandbox | serving | slo_max | pass | latency_p95_ms 44.5264 <= 500.0 |
| governance | aims-check | aims | pass | aims check: 0 error(s), 5 warning(s), 70 evidence references |
