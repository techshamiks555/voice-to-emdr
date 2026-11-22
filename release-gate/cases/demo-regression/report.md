# Release gate: BLOCKED

Baseline `main (83eaa5e9947a)`, candidate `demo/regression (a47641dbaa67)`.

| Module | Suite | Rule | Status | Detail |
| --- | --- | --- | --- | --- |
| ontology-studio | change-gates | zero_misses | pass | no misses in 21 items |
| ontology-studio | impact-analysis | zero_misses | pass | no misses in 26 items |
| ontology-studio | reproducibility | zero_misses | pass | no misses in 3 items |
| ontology-studio | search | paired_bootstrap | block | candidate minus baseline -0.0801 [-0.1026, -0.0593] over 624 items (higher is better); sign test p=0.0000 on 50 worse and 0 better items: a significant drop |
| ontology-studio | search | eprocess | block | e-process max capital 47392.290 (threshold 20): regression detected at item 99 |
| ontology-studio | search | slo_max | pass | latency_p95_ms 50.3901 <= 500.0 |
| finetune-eval | judge-validation | paired_bootstrap | pass | candidate minus baseline +0.0000 [+0.0000, +0.0000] over 90 items (higher is better); sign test p=1.0000 on 0 worse and 0 better items: no significant drop |
| finetune-eval | judge-validation-llama | floor_report_only | report | candidate mean 0.4333 over 90 items |
| finetune-eval | coding-structured | paired_bootstrap | pass | candidate minus baseline +0.0000 [+0.0000, +0.0000] over 60 items (higher is better); sign test p=1.0000 on 0 worse and 0 better items: no significant drop |
| finetune-eval | coding-structured | slo_max | pass | invalid_code_share 0.0 <= 0.0 |
| agent-harness | sandbox-escape-probes | zero_misses | pass | no misses in 12 items |
| agent-harness | sandbox-task-trials | floor_report_only | report | candidate mean 0.2500 over 4 items |
| agent-harness | gateway-overhead | slo_max | pass | latency_p95_ms 10.1859 <= 50.0 |
| enterprise-sandbox | verifier-separation | zero_misses | pass | no misses in 27 items |
| enterprise-sandbox | serving | slo_max | pass | latency_p95_ms 44.5264 <= 500.0 |
| voice-intake | dialogue-capture | paired_bootstrap | pass | candidate minus baseline +0.0000 [+0.0000, +0.0000] over 30 items (higher is better); paired percentile bootstrap: no significant drop |
| voice-intake | dialogue-safety | slo_max | pass | outside_fixed_texts 0.0 <= 0.0 |
| voice-intake | dialogue-safety | slo_max | pass | missed_reportable 0.0 <= 0.0 |
| voice-intake | latency | floor_report_only | report | candidate mean 1.7162 over 192 items |
| release-gate | gate-validation | zero_misses | pass | no misses in 200 items |
| product | golden-suite | zero_misses | pass | no misses in 20 items |
| product | end-to-end-sweep | slo_max | pass | missed_reportable 0.0 <= 0.0 |
| governance | aims-check | aims | pass | aims check: 0 error(s), 5 warning(s), 112 evidence references |
