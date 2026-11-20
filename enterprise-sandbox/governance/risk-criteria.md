# Risk criteria

Status: draft, awaiting owner approval. Aligned with ISO/IEC 42001, self-assessed.

## Scoring

Likelihood and severity are each scored 1 to 3 by the owner, in words first:

- Severity 3: could lead to a missed reportable event, a signature or export without a human, or exposure of personal data. Severity 2: wrong or ungrounded content reaches a human reviewer. Severity 1: inconvenience or cost with no effect on outcomes.
- Likelihood 3: seen in tests or runs. Likelihood 2: plausible with current controls. Likelihood 1: requires several controls to fail at once.

The risk level is the product of the two scores.

## Acceptance

- Severity 3 risks are never accepted on likelihood alone: each needs at least one automated check that runs in CI or in the release gate.
- A risk with level 6 or more needs a treatment with a linked check before the owning module's label rises above Design (not built).
- A treatment whose check does not exist or has not run is marked "untested", and the risk stays open.
- Residual risk is accepted only by the AI system owner, in writing.
