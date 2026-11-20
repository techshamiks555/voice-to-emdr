-- Part 11-style records: versions, append-only hash-chained audit trail, e-signatures,
-- write-once artifacts. Modeled on 21 CFR 11.10(e), 11.50 and 11.70; not validated and
-- not a compliance claim. Append-only rules are enforced here, in the database, with
-- triggers and grants, not only in application code.

CREATE TABLE actor (
  actor_id          text PRIMARY KEY,
  actor_type        text NOT NULL CHECK (actor_type IN ('human', 'ai', 'system')),
  display_name      text NOT NULL,
  model_snapshot_id text,
  scripted          boolean NOT NULL DEFAULT false,
  created_at        timestamptz NOT NULL DEFAULT now(),
  CHECK (actor_type <> 'ai' OR model_snapshot_id IS NOT NULL)
);

CREATE TABLE artifact (
  sha256     char(64) PRIMARY KEY CHECK (sha256 ~ '^[0-9a-f]{64}$'),
  kind       text NOT NULL CHECK (kind IN ('audio', 'transcript', 'emdr_xml', 'ack',
                                           'release_bundle', 'ontology_release', 'other')),
  uri        text NOT NULL,
  bytes      bigint NOT NULL CHECK (bytes >= 0),
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE record (
  record_id  uuid PRIMARY KEY,
  kind       text NOT NULL CHECK (kind IN ('case', 'release', 'change_request')),
  aware_at   timestamptz,
  synthetic  boolean NOT NULL,
  created_by text NOT NULL REFERENCES actor (actor_id),
  created_at timestamptz NOT NULL DEFAULT now(),
  CHECK (kind <> 'case' OR aware_at IS NOT NULL)
);

CREATE TABLE record_artifact (
  record_id uuid NOT NULL REFERENCES record (record_id),
  sha256    char(64) NOT NULL REFERENCES artifact (sha256),
  role      text NOT NULL,
  PRIMARY KEY (record_id, sha256, role)
);

CREATE TABLE record_version (
  record_id          uuid NOT NULL REFERENCES record (record_id),
  version            int  NOT NULL CHECK (version >= 1),
  content_text       text NOT NULL,
  content            jsonb NOT NULL,
  content_sha256     char(64) NOT NULL,
  created_by         text NOT NULL REFERENCES actor (actor_id),
  reason             text,
  required_approvals int NOT NULL DEFAULT 1 CHECK (required_approvals >= 1),
  created_at         timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (record_id, version)
);

CREATE TABLE audit_event (
  record_id         uuid NOT NULL REFERENCES record (record_id),
  seq               bigint NOT NULL,
  at                timestamptz NOT NULL,
  actor_id          text NOT NULL REFERENCES actor (actor_id),
  actor_type        text NOT NULL,
  action            text NOT NULL CHECK (action IN (
                      'create', 'version', 'extract', 'ground', 'code', 'triage', 'edit',
                      'confirm', 'sign', 'export', 'escalate', 'promote', 'rollback',
                      'propose', 'apply', 'reject', 'note')),
  field_path        text,
  old_value         jsonb,
  new_value         jsonb,
  reason            text,
  model_snapshot_id text,
  prompt_sha256     char(64),
  prev_hash         char(64) NOT NULL,
  hash              char(64) NOT NULL,
  PRIMARY KEY (record_id, seq)
);

CREATE TABLE e_signature (
  signature_id   uuid PRIMARY KEY,
  record_id      uuid NOT NULL,
  version        int  NOT NULL,
  content_sha256 char(64) NOT NULL,
  signer_id      text NOT NULL REFERENCES actor (actor_id),
  printed_name   text NOT NULL,
  signed_at      timestamptz NOT NULL DEFAULT now(),
  meaning        text NOT NULL CHECK (meaning IN ('review', 'approval', 'responsibility')),
  auth_method    text NOT NULL,
  FOREIGN KEY (record_id, version) REFERENCES record_version (record_id, version),
  UNIQUE (record_id, version, signer_id, meaning)
);

CREATE TABLE export_event (
  export_id      uuid PRIMARY KEY,
  record_id      uuid NOT NULL,
  version        int  NOT NULL,
  artifact_sha256 char(64) NOT NULL REFERENCES artifact (sha256),
  exported_by    text NOT NULL REFERENCES actor (actor_id),
  destination    text NOT NULL,
  exported_at    timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (record_id, version) REFERENCES record_version (record_id, version)
);

-- Every append-only table rejects UPDATE, DELETE and TRUNCATE, for every role.
CREATE FUNCTION reject_change() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  RAISE EXCEPTION 'append-only table: % blocked on %', TG_OP, TG_TABLE_NAME
    USING ERRCODE = 'insufficient_privilege';
END $$;

DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['actor', 'artifact', 'record', 'record_artifact', 'record_version',
                           'audit_event', 'e_signature', 'export_event'] LOOP
    EXECUTE format('CREATE TRIGGER %I_no_update_delete BEFORE UPDATE OR DELETE ON %I
                    FOR EACH ROW EXECUTE FUNCTION reject_change()', t, t);
    EXECUTE format('CREATE TRIGGER %I_no_truncate BEFORE TRUNCATE ON %I
                    FOR EACH STATEMENT EXECUTE FUNCTION reject_change()', t, t);
  END LOOP;
END $$;

-- Versions: consecutive numbers, content hash computed by the database over the exact
-- stored text, a reason for every human edit, and two approvals for a lowered outcome.
CREATE FUNCTION check_version() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
  last_version int;
  kind_of_actor text;
BEGIN
  PERFORM pg_advisory_xact_lock(hashtextextended(NEW.record_id::text, 0));
  SELECT coalesce(max(version), 0) INTO last_version FROM record_version
    WHERE record_id = NEW.record_id;
  IF NEW.version <> last_version + 1 THEN
    RAISE EXCEPTION 'version % must follow % for record %', NEW.version, last_version,
      NEW.record_id;
  END IF;
  IF NEW.content_sha256 <> encode(sha256(convert_to(NEW.content_text, 'UTF8')), 'hex') THEN
    RAISE EXCEPTION 'content_sha256 does not match content_text';
  END IF;
  IF NEW.content <> NEW.content_text::jsonb THEN
    RAISE EXCEPTION 'content does not match content_text';
  END IF;
  SELECT actor_type INTO kind_of_actor FROM actor WHERE actor_id = NEW.created_by;
  IF kind_of_actor = 'human' AND NEW.version > 1 AND coalesce(trim(NEW.reason), '') = '' THEN
    RAISE EXCEPTION 'a human edit needs a reason';
  END IF;
  IF coalesce((NEW.content ->> 'lowered_outcome')::boolean, false)
     AND NEW.required_approvals < 2 THEN
    RAISE EXCEPTION 'a lowered outcome needs at least two approvals';
  END IF;
  NEW.created_at := now();
  RETURN NEW;
END $$;
CREATE TRIGGER record_version_check BEFORE INSERT ON record_version
  FOR EACH ROW EXECUTE FUNCTION check_version();

-- Audit events: the database assigns the sequence number, the server time in UTC, the
-- actor type and the hash chain, so a client cannot backdate or reorder entries.
CREATE FUNCTION audit_canonical(e audit_event) RETURNS text LANGUAGE sql IMMUTABLE AS $$
  SELECT concat_ws('|', e.record_id::text, e.seq::text,
                   to_char(e.at AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS.US"Z"'),
                   e.actor_id, e.actor_type, e.action, coalesce(e.field_path, ''),
                   coalesce(e.old_value::text, ''), coalesce(e.new_value::text, ''),
                   coalesce(e.reason, ''), coalesce(e.model_snapshot_id, ''),
                   coalesce(e.prompt_sha256, ''))
$$;

CREATE FUNCTION chain_audit() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
  last_hash char(64);
  last_seq bigint;
  a actor%ROWTYPE;
BEGIN
  PERFORM pg_advisory_xact_lock(hashtextextended(NEW.record_id::text, 0));
  SELECT * INTO a FROM actor WHERE actor_id = NEW.actor_id;
  NEW.actor_type := a.actor_type;
  IF a.actor_type = 'ai' THEN
    IF NEW.prompt_sha256 IS NULL THEN
      RAISE EXCEPTION 'AI audit entries need a prompt hash';
    END IF;
    NEW.model_snapshot_id := coalesce(NEW.model_snapshot_id, a.model_snapshot_id);
  END IF;
  SELECT seq, hash INTO last_seq, last_hash FROM audit_event
    WHERE record_id = NEW.record_id ORDER BY seq DESC LIMIT 1;
  NEW.seq := coalesce(last_seq, 0) + 1;
  NEW.prev_hash := coalesce(last_hash, repeat('0', 64));
  NEW.at := date_trunc('microseconds', clock_timestamp());
  NEW.hash := encode(sha256(convert_to(NEW.prev_hash || '|' || audit_canonical(NEW), 'UTF8')),
                     'hex');
  RETURN NEW;
END $$;
CREATE TRIGGER audit_event_chain BEFORE INSERT ON audit_event
  FOR EACH ROW EXECUTE FUNCTION chain_audit();

-- Signatures: human signers only, printed name as registered, bound to the exact hash of
-- the version signed, time from the server; each signature is also written to the audit
-- trail by the database.
CREATE FUNCTION check_signature() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
  a actor%ROWTYPE;
  v_hash char(64);
BEGIN
  SELECT * INTO a FROM actor WHERE actor_id = NEW.signer_id;
  IF a.actor_type <> 'human' THEN
    RAISE EXCEPTION 'only human actors can sign (signer % is %)', NEW.signer_id, a.actor_type;
  END IF;
  IF NEW.printed_name <> a.display_name THEN
    RAISE EXCEPTION 'printed name does not match the signer';
  END IF;
  SELECT content_sha256 INTO v_hash FROM record_version
    WHERE record_id = NEW.record_id AND version = NEW.version;
  IF v_hash IS NULL OR v_hash <> NEW.content_sha256 THEN
    RAISE EXCEPTION 'signature hash does not match the signed version';
  END IF;
  NEW.signed_at := now();
  RETURN NEW;
END $$;
CREATE TRIGGER e_signature_check BEFORE INSERT ON e_signature
  FOR EACH ROW EXECUTE FUNCTION check_signature();

CREATE FUNCTION audit_signature() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  INSERT INTO audit_event (record_id, actor_id, actor_type, action, field_path, new_value,
                           at, seq, prev_hash, hash)
  VALUES (NEW.record_id, NEW.signer_id, 'human', 'sign', 'version',
          jsonb_build_object('version', NEW.version, 'content_sha256', NEW.content_sha256,
                             'meaning', NEW.meaning, 'printed_name', NEW.printed_name,
                             'signature_id', NEW.signature_id),
          now(), 0, repeat('0', 64), repeat('0', 64));
  RETURN NEW;
END $$;
CREATE TRIGGER e_signature_audit AFTER INSERT ON e_signature
  FOR EACH ROW EXECUTE FUNCTION audit_signature();

-- Export fails closed: only the latest version, with enough distinct human approvals bound
-- to its exact hash.
CREATE FUNCTION check_export() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
  latest int;
  v record_version%ROWTYPE;
  approvals int;
BEGIN
  PERFORM pg_advisory_xact_lock(hashtextextended(NEW.record_id::text, 0));
  SELECT max(version) INTO latest FROM record_version WHERE record_id = NEW.record_id;
  IF NEW.version <> latest THEN
    RAISE EXCEPTION 'export refused: version % is not the latest (%)', NEW.version, latest;
  END IF;
  SELECT * INTO v FROM record_version WHERE record_id = NEW.record_id AND version = NEW.version;
  SELECT count(DISTINCT signer_id) INTO approvals FROM e_signature
    WHERE record_id = NEW.record_id AND version = NEW.version AND meaning = 'approval'
      AND content_sha256 = v.content_sha256;
  IF approvals < v.required_approvals THEN
    RAISE EXCEPTION 'export refused: % of % required approvals on version %', approvals,
      v.required_approvals, NEW.version;
  END IF;
  NEW.exported_at := now();
  RETURN NEW;
END $$;
CREATE TRIGGER export_event_check BEFORE INSERT ON export_event
  FOR EACH ROW EXECUTE FUNCTION check_export();

-- The application role may only read and append.
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'recordkit_app') THEN
    CREATE ROLE recordkit_app NOLOGIN;
  END IF;
END $$;
REVOKE ALL ON actor, artifact, record, record_artifact, record_version, audit_event,
  e_signature, export_event FROM PUBLIC;
GRANT SELECT, INSERT ON actor, artifact, record, record_artifact, record_version, audit_event,
  e_signature, export_event TO recordkit_app;
