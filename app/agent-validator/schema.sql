CREATE TABLE IF NOT EXISTS validation_audit_logs (
    audit_id            VARCHAR(128) PRIMARY KEY,
    request_id          VARCHAR(128) NOT NULL,
    chain_key           VARCHAR(128) NOT NULL DEFAULT 'global',
    seq_no              BIGINT NOT NULL,
    recorded_at         TIMESTAMPTZ NOT NULL,
    validator_version   VARCHAR(64) NOT NULL,
    decision            VARCHAR(64) NOT NULL,
    confidence_score    NUMERIC(6, 4) NOT NULL,
    hash_algorithm      VARCHAR(16) NOT NULL,
    record_hash         VARCHAR(128) NOT NULL UNIQUE,
    previous_audit_hash VARCHAR(128) NULL,
    payload_json        JSONB NOT NULL,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT uq_audit_chain_seq UNIQUE (chain_key, seq_no)
);

-- Prevent duplicate chaining from the same predecessor within a chain_key
CREATE UNIQUE INDEX IF NOT EXISTS uq_audit_chain_prev_hash
    ON validation_audit_logs (chain_key, previous_audit_hash)
    WHERE previous_audit_hash IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_audit_request_id
    ON validation_audit_logs (request_id);

CREATE INDEX IF NOT EXISTS idx_audit_chain_seq
    ON validation_audit_logs (chain_key, seq_no DESC);

-- Append-only enforcement: forbid UPDATE and DELETE on audit records
CREATE OR REPLACE FUNCTION prevent_audit_log_mutation()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    RAISE EXCEPTION 'validation_audit_logs is append-only; % is prohibited on audit_id=%',
        TG_OP, COALESCE(OLD.audit_id, NEW.audit_id)
        USING ERRCODE = '55000';
END;
$$;

DROP TRIGGER IF EXISTS trg_prevent_audit_update_delete ON validation_audit_logs;

CREATE TRIGGER trg_prevent_audit_update_delete
BEFORE UPDATE OR DELETE ON validation_audit_logs
FOR EACH ROW
EXECUTE FUNCTION prevent_audit_log_mutation();
