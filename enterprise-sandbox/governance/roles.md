# Roles and responsibilities

Status: draft, awaiting owner approval. Aligned with ISO/IEC 42001, self-assessed.

| Role | Held by | Responsibilities |
| --- | --- | --- |
| AI system owner | The repository owner | Approves this policy and the impact assessment; accepts residual risk; approves production promotions; answers for every published number |
| Reviewer | The repository owner (scripted fixture account in tests and recorded demos) | Checks each decision-relevant field against its evidence; confirms or edits with a reason; signs the reviewed version |
| Approver | The repository owner (scripted fixture account in tests) | Gives the second signature when a reviewer lowers a triage outcome; signs production promotions |
| Build agent | AI coding agents under the owner's direction | Writes code, tests and drafts; never signs, approves or promotes; records judgment calls in `DECISIONS.md` |
| Rule engine | Deterministic code in `packages/mdrkit` | Sole source of the triage category and deadline |
| Models | Pinned local open-weight models | Propose extractions, codes and phrasing; every proposal is checked by code and reviewed by a human |

Separation, as enforced: the database refuses signatures from AI or system actors; lowering a triage outcome needs a second signature from a different account; ontology changes the agent proposes stop at awaiting review, and breaking changes need two signatures. Not enforced: a person who edits a case version can also give that version its only approval, because in this single-owner build the owner is both reviewer and approver (risk R-15, untested).
