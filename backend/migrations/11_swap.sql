ALTER TABLE dispatches ADD COLUMN replaces_code VARCHAR(20) REFERENCES dispatches(code);
CREATE UNIQUE INDEX IF NOT EXISTS dispatches_replaces_unique
    ON dispatches(replaces_code) WHERE replaces_code IS NOT NULL;

CREATE TABLE IF NOT EXISTS usage_log (
    id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    dispatch_code VARCHAR(20) NOT NULL REFERENCES dispatches(code),
    circuit_code VARCHAR(20) NOT NULL REFERENCES air_circuits(code),
    measured_lpm INTEGER NOT NULL CHECK (measured_lpm BETWEEN 1 AND 700),
    recorded_by VARCHAR(120) NOT NULL,
    recorded_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE UNIQUE INDEX IF NOT EXISTS usage_log_dispatch_unique ON usage_log(dispatch_code);
CREATE INDEX IF NOT EXISTS usage_log_by_circuit ON usage_log(circuit_code);
