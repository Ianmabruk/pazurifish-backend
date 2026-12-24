# PostgreSQL-backed rate limiting

The backend stores shared fixed-window rate counters and short-lived abuse
strikes in `rate_limit_buckets`. The custom limiter uses atomic PostgreSQL
`INSERT ... ON CONFLICT ... DO UPDATE ... RETURNING` statements. It does not
use Flask-Limiter storage adapters, Redis, or a separate service.

## Deployment

1. Keep Render's existing `DATABASE_URL` configured. No rate-limit URL or
   paid service is required.
2. Deploying the application runs `db.create_all()` and safely creates the
   new limiter table and expiry index. Alternatively, apply
   `migrations/20261224_create_rate_limit_buckets.sql` to PostgreSQL before
   deploying. It is additive and leaves existing business tables untouched.
3. Keep `RATELIMIT_DEFAULT` at its default (`200 per day;50 per hour`) or
   configure a semicolon-separated list such as `200 per day;50 per hour`.
   `RATELIMIT_CLEANUP_INTERVAL_SECONDS` defaults to 900 seconds.
4. Existing `RATELIMIT_STORAGE_URI` and `REDIS_URL` settings are ignored by
   the custom limiter and may be removed from Render. `DATABASE_URL` must
   only be the SQLAlchemy application database connection.

If the database cannot accept limiter operations, API requests fail closed with
HTTP 503 and a short `Retry-After`; liveness/readiness and CORS preflight
requests and Kopo Kopo provider webhook endpoints do not consume general
limiter counters; webhooks retain their existing signature verification and
idempotency protections. The application logs only the
endpoint and exception class, never the request identity or database URL.

## Implemented protections

The general per-IP default applies to API routes. Additional endpoint and
identity buckets protect admin authentication, customer and wallet signup,
customer and wallet login, PIN/email verification, checkout, order creation,
wallet recharge requests, and Kopo Kopo payment initiation. Signup/login,
verification, reset, and payment protections combine IP limits with
account/phone/email/order limits where those identities are available. Repeated
violations on escalating rules add short temporary cooldowns, increasing to a
24-hour cap. User-Agent is not used as an identity.

## Storage and operations

Bucket identities are HMAC-SHA256 hashes using `SECRET_KEY`; raw phone numbers,
email addresses, authorization tokens, and IP addresses are not written to the
limiter table. Expired buckets are deleted in small indexed batches, at most
once per configured cleanup interval per worker, with a PostgreSQL advisory
lock to avoid simultaneous cleanup jobs. The table stores only counters,
window timestamps, escalating strike state, and expiry.

One atomic write is performed per applicable bucket per API request. This
shares counters across workers and Render instances, but uses the primary
database for traffic protection; monitor PostgreSQL connection/CPU usage and
latency as request volume grows.

Run `python -m pytest tests/test_rate_limiting.py`. To additionally exercise
PostgreSQL startup and multiple worker processes, set
`RATE_LIMIT_TEST_DATABASE_URL` to an isolated disposable PostgreSQL database
and run the same test file. The optional integration cases create the limiter
table and test counters in that database.
