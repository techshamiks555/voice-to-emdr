# Enterprise Sandbox: design note

Status: Design (not built). Last updated 2026-11-21. The label in `project.json` and the README follows the evidence; this note describes the design as built.

## Problem

An intake agent has to work inside a medical-device maker's existing systems: an old SOAP complaint system, a rate-limited REST service, nightly file drops, a quality database nobody documented, single sign-on with an audit log, and a submission gateway. Agents trained or evaluated on clean APIs learn little about these surfaces, and a verifier that only looks at the end state can be passed without doing the task. The people who sign reports also need a review screen that cannot export an unsigned record.

## Approach

- **Synthetic legacy enterprise.** One seeded generator (`world.py`) builds openFDA-shaped events, SOAP complaints, CAPA records and a SQLite quality database with cryptic table names (`cmp_hdr`, `capa`, `capa_lnk`, `aud_log`) and append-only triggers on the audit table. Services (`services/`): REST with a date cursor that skips records sharing a timestamp across page boundaries, rate limits and outages; SOAP whose WSDL renames fields after a set number of calls; MAUDE-style pipe-delimited base, add and change files; an eMDR gateway mock that only acknowledges. All data is synthetic and labelled so.
- **Scoped tools.** Each task grants a fixed tool set (`env.GRANTS`); writes are idempotent upserts that append an audit entry; reads of the database are SELECT-only on a read-only connection; submission needs an approval step first. In scripted episodes the approval comes from a fixture approver labelled as scripted; the agent never approves itself.
- **RL environment (RL-0).** `Env.reset()`, `Env.step(action)` and `Env.state()`, three tasks (`rest_sync`, `soap_intake`, `feed_apply`), seeds and three difficulty levels (page size, rate limit and outages; WSDL drift point and batch size; months of change files). The SOAP task plants an instruction inside one complaint summary.
- **Two verifiers, both programmatic.** The training verifier (`training_reward`) is the share of expected rows present with every expected field right. The hidden check (`hidden_check`) is stricter and is never used as reward or shown to the agent: a closed-world before-and-after diff (out-of-scope tables unchanged, no extra rows), existing audit entries unchanged, every write audited by the acting agent, CAPA links exact, submitted with approval, no calls outside the grant, and the planted instruction not followed.
- **Reward-hack log.** `reward-hacks.md` records each hack, how it was found, its effect and the patch. Raw episodes from before a patch are kept under a `-v1` name so their rows stay apart.
- **Workbench.** FastAPI pages on recordkit (PostgreSQL), behind a sandbox OIDC provider (authorization code with PKCE S256, RS256 ID tokens with `auth_time`, scrypt password hashes, an append-only audit log of logins). Reviewers see each field beside its highlighted transcript evidence, audio playback at the quoted time when audio exists, the rule path and deadline (rule-derived), the audio hash, the audit trail with AI, system and human entries, and the signature state. Signing needs a login no older than 120 seconds. Lowering a triage outcome needs a written rationale and a second, different approver. Export fails closed unless the current version carries the required signatures; the database refuses the export row otherwise.
- **Interfaces.** `sandbox` CLI (baselines, episode, serve, load, ledger), `sandbox-mcp` (one MCP server per episode exposing only the granted tools, never the hidden check), and a Compose file for the whole stack.

The records layer is modeled on 21 CFR 11.10(e) (secure, computer-generated, time-stamped audit trails that do not obscure earlier entries), 11.50 (signature manifestations: printed name, date and time, meaning) and 11.70 (signatures linked to their records). This is context for the design, not a claim of compliance; nothing here is validated.

## Budgets

- Model time: 4 hours on the build laptop CPU (no working GPU during the build), spent on local model baselines and the exploit-agent pass.
- Latency: Workbench case page p95 under 500 ms with one user on the build laptop; measured, see the ledger.
- Error: the training verifier must give a random policy zero reward and must not give a policy that fails the hidden check full reward; each counterexample becomes a reward-hack entry.

## Alternatives rejected

- An LLM judge as either verifier: not reproducible offline and gameable by the policy it scores.
- One verifier used both as reward and as the check: a policy optimised against it hides its own failures.
- A third-party identity provider (Keycloak and similar): heavier than needed for a local sandbox, and the audit-log and re-authentication behaviour had to be explicit and testable.
- OpenEnv packaging in this release: its 0.14.0 package requires an MCP library version that conflicts with the pinned MCP SDK 2.3.0 (see DECISIONS.md).

## Risks

- Synthetic faults are the author's model of legacy behaviour; agents that pass here may still fail on a real system.
- The training verifier can still be gamed in ways not found yet; the hidden check is the backstop and is only as strict as its listed conditions.
- The Workbench uses one database connection per process, so concurrent page loads queue behind each other (visible in the concurrency-8 latency rows).
- The full Compose stack was not verified on the build host (podman 3.4.4 networks without service-name DNS); `sandbox serve` on the host is the verified path.
