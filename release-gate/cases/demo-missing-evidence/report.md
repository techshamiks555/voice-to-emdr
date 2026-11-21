# Release gate: BLOCKED

Baseline `main (792ba66728da)`, candidate `demo/missing-evidence (efc5642d6b43)`.

| Module | Suite | Rule | Status | Detail |
| --- | --- | --- | --- | --- |
| ontology-studio | change-gates | zero_misses | pass | no misses in 21 items |
| ontology-studio | impact-analysis | zero_misses | pass | no misses in 26 items |
| ontology-studio | reproducibility | zero_misses | pass | no misses in 3 items |
| ontology-studio | search | paired_bootstrap | pass | candidate minus baseline +0.0000 [+0.0000, +0.0000] over 624 items (higher is better): no significant drop |
| ontology-studio | search | eprocess | pass | e-process max capital 1.000 (threshold 20) |
| ontology-studio | search | slo_max | pass | latency_p95_ms 50.3901 <= 500.0 |
| enterprise-sandbox | verifier-separation | zero_misses | pass | no misses in 27 items |
| enterprise-sandbox | serving | slo_max | pass | latency_p95_ms 44.5264 <= 500.0 |
| governance | aims-check | aims | block | aims check: 2 error(s), 5 warning(s), 70 evidence references |
