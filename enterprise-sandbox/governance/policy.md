# AI policy

Status: draft, awaiting owner approval. Aligned with ISO/IEC 42001, self-assessed.

## Purpose

This policy sets the rules for building and running Voice-to-eMDR, a demonstration that turns a synthetic complaint call about a medical device into a draft adverse-event record. It is a portfolio prototype: it is not a medical device, it is not a regulatory submission tool, and nothing it produces is sent to the FDA or any other regulator.

## Commitments

1. The LLM proposes, deterministic code decides, a human signs. The reportability category and deadline come only from the rule engine in `packages/mdrkit`. A model cannot override it.
2. Recall first. When facts are missing or conflict, or when the model and the rules disagree, the case goes to a human. Uncertainty never becomes "not reportable" without a human decision.
3. Nothing leaves the system, even to the local eMDR mock, without a human e-signature bound to the exact record version. The AI never signs or approves.
4. Every published number has a ledger row with its raw result, run date, pinned model snapshot and interval.
5. Data is public domain, openly licensed or synthetic. GMDN content is removed from FDA records, narratives are scrubbed of personal data before a model sees them, and synthetic material is labelled synthetic.
6. Every call opens with a fixed statement that this is a demonstration, that nothing is sent to the FDA, and that anyone in an emergency should contact local emergency services. The agent never gives medical advice.
7. Changes to models, prompts, indexes, ontology releases and harness settings pass the release gate before promotion, and production promotion needs a human approver's signature.

## Review

The owner reviews this policy before the repository is made public and whenever a review trigger in [impact-assessment.md](impact-assessment.md) fires.
