# Validation baseline (pinned artifact)

Per-item scores frozen from ontology-studio's committed raw results at the revision named in
each file's `source`: hybrid recall@5 per question (search) and the seeded change-gate
outcomes. `gate validate` plants regressions and clean changes on these scores, so it runs
from this folder alone, including in a split copy of release-gate.
