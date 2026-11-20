# recordkit

Core package of the Voice-to-eMDR umbrella repository: Part 11-style records on PostgreSQL. Every change is a new version, the audit trail is append-only and hash-chained, signatures bind to the exact version they sign, and artifacts are stored write-once under their SHA-256.

"Part 11-style" means the design is modeled on 21 CFR 11.10(e) (computer-generated, time-stamped audit trails that do not obscure earlier entries), 11.50 (signature manifestations: printed name, date and time, meaning) and 11.70 (signatures linked to their records). The records layer is not validated and this repository makes no claim of compliance with 21 CFR Part 11.

## What the database enforces

- Append-only: `UPDATE`, `DELETE` and `TRUNCATE` are rejected by triggers on every records table, for every role, and the application role `recordkit_app` is granted only `SELECT` and `INSERT`.
- Versions: consecutive numbers; the database recomputes the SHA-256 of the stored canonical JSON text; a human edit needs a reason; content marked `lowered_outcome` needs at least two approvals.
- Audit trail: the database assigns the sequence number, the server time (UTC), the actor type and the hash chain (`hash = sha256(prev_hash | canonical row)`); AI entries must carry a prompt hash and the model snapshot ID.
- Signatures: only human actors can sign; the printed name must match the registered actor; the signature must carry the signed version's hash; every signature is written to the audit trail by a trigger.
- Export fails closed: an export is accepted only for the latest version and only with enough distinct human approvals bound to its exact hash. An unsigned version, a version signed for review only, or a version edited after signing cannot be exported.

## Commands

```bash
uv run recordkit migrate --dsn "$RECORDKIT_DSN"
uv run recordkit audit-verify --dsn "$RECORDKIT_DSN"   # recompute chains, check signatures
uv run recordkit audit-verify --demo                   # throwaway database with a scripted sample flow
```

`audit-verify` recomputes each chain in Python from the raw columns, independently of the database functions that wrote it, and checks each signature against its version. Tests run against a real PostgreSQL 16 server started from an image pinned by digest (or `RECORDKIT_TEST_DSN`), including tampering that `audit-verify` must detect.

## Storage

Artifacts (audio, transcripts, eMDR XML, acknowledgements, release bundles) go to a local content-addressed store; files are read-only and verified against their hash on read. The production mapping would be S3 Object Lock in compliance mode. That mapping is a design note only: not deployed.

Dependencies: psycopg 3 (LGPL-3.0-only, used as a library), PostgreSQL server image (PostgreSQL License). Licence: AGPL-3.0-or-later.
