# Governance evidence

AI management system evidence for Voice-to-eMDR, aligned with ISO/IEC 42001, self-assessed. Nothing here is certified: certification applies to an organisation's management system and needs an accredited certification body. No text from ISO/IEC 42001 or any other paid standard is copied here; the control map uses clause and control-objective identifiers with my own short labels and is marked "identifiers only, not checked against the standard text".

| File | What it is | Status |
| --- | --- | --- |
| [policy.md](policy.md) | AI policy for this project | draft, awaiting owner approval |
| [scope.md](scope.md) | What the management system covers and excludes | draft, awaiting owner approval |
| [roles.md](roles.md) | Who does what, including the AI and the human reviewer | draft, awaiting owner approval |
| [objectives.md](objectives.md) | Measurable objectives and how each is checked | draft, awaiting owner approval |
| [risk-criteria.md](risk-criteria.md) | How risks are scored and when they are acceptable | draft, awaiting owner approval |
| [impact-assessment.md](impact-assessment.md) | AI system impact assessment | draft, awaiting owner approval |
| [risk-register.yaml](risk-register.yaml) | Risks, owners, treatments, linked controls and checks | v0 |
| [control-map.yaml](control-map.yaml) | Clauses 4-10 and Annex A objectives A.2-A.10 mapped to evidence | v0, identifiers only |
| [incident-log.yaml](incident-log.yaml) | Gate failures, verifier failures, judge-drift alerts and their corrective actions | live |
| `soa.md`, `evidence-index.md` | Draft Statement of Applicability and evidence index, written by `make aims-check` | generated |

`make aims-check` fails when an applicable control-map entry points to evidence that does not exist, when evidence is older than the code or data it covers, when a link in an evidence file does not resolve, when a risk treatment links to an unknown control, or when a policy document has lost its draft marker without a recorded approval.
