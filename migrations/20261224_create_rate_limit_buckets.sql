-- Safe, additive PostgreSQL migration for shared request-rate counters.
-- Existing customer, order, wallet, and payment tables are not modified.
CREATE TABLE IF NOT EXISTS rate_limit_buckets (
    bucket_key VARCHAR(64) PRIMARY KEY,
    window_start TIMESTAMPTZ NOT NULL,
    hit_count INTEGER NOT NULL DEFAULT 0
        CONSTRAINT ck_rate_limit_buckets_hit_count_nonnegative CHECK (hit_count >= 0),
    strikes INTEGER NOT NULL DEFAULT 0
        CONSTRAINT ck_rate_limit_buckets_strikes_nonnegative CHECK (strikes >= 0),
    last_violation_window TIMESTAMPTZ,
    blocked_until TIMESTAMPTZ,
    expires_at TIMESTAMPTZ NOT NULL
);

CREATE INDEX IF NOT EXISTS ix_rate_limit_buckets_expires_at
    ON rate_limit_buckets (expires_at);
