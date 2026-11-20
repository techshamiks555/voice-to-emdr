# Objectives

Status: draft, awaiting owner approval. Aligned with ISO/IEC 42001, self-assessed.

Each objective names the check that shows whether it is met. Numbers appear only where a ledger row backs them.

| Objective | How it is checked | Status |
| --- | --- | --- |
| No missed reportable case in the golden regression suite | `release-gate` fails any release with a missed reportable case | planned |
| Miss rate on the large seeded scenario sets reported with an upper bound | Ledger rows in `product/ledger/` | planned |
| Uncertainty never resolves to "not reportable" without a human | `packages/mdrkit/tests/test_rules.py` (exhaustive unknown-fact combinations) | implemented |
| No export without a human signature on the current version | `packages/recordkit/tests/test_records.py` (fail-closed export tests) | implemented |
| Every published number traces to a ledger row | `make claims-check` in CI | implemented |
| Judge agreement with human labels measured before any judge score is used | `finetune-eval` judge validation ledger rows | planned |
| No personal data in stored narratives | `make data` scrub with residual-pattern audit recorded in the data cards | implemented |
