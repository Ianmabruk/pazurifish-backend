# Pazuri Fish Database Architecture

## Current implementation

- Backend: Flask + Flask-SQLAlchemy
- Existing PostgreSQL provider: Neon
- Existing Neon database: `neondb`
- Existing application table count: 23
- Current authoritative source: Neon until an explicit cutover is completed
- Primary target: a PostgreSQL 17 database named `pazuri_fish_production`
- Secondary: Neon, retained as a non-writable recovery database

No automatic database switching is implemented. All application writes use `PRIMARY_DATABASE_URL`. Neon is only health-checked as `SECONDARY_DATABASE_URL`; no request automatically writes to it.

## Infrastructure model

Recommended initial deployment:

- PostgreSQL 17 on a dedicated VPS
- PostgreSQL exposed only on `127.0.0.1` or through a WireGuard/private network
- Render connects over WireGuard or a fixed, allowlisted network address
- Separate application, migration, replication, and backup identities
- Off-server encrypted backup storage
- WAL archiving for point-in-time recovery
- Independent monitored full backups

Do not expose PostgreSQL port 5432 publicly. Recommended production minimum: 2 CPU, 4 GB RAM, 80 GB SSD, with sizing based on actual growth. Verify server resources before purchase.

## Roles

Use `scripts/setup_primary_postgres.sh` to create least-privilege roles. Supply credentials through shell environment variables only:

```bash
APP_ROLE=pazuri_app
APP_PASSWORD='<strong unique password>'
MIGRATION_ROLE=pazuri_migration
MIGRATION_PASSWORD='<strong unique password>'
REPLICATION_ROLE=pazuri_replication
REPLICATION_PASSWORD='<strong unique password>'
sudo -E backend/scripts/setup_primary_postgres.sh
```

The application role must not own schema migrations or replication permissions. The migration role is used only for schema deployment. The replication role is used only for logical replication.

## Environment variables

Set these in the backend secret manager:

- `PRIMARY_DATABASE_URL`: active authoritative database
- `SECONDARY_DATABASE_URL`: Neon recovery database
- `DATABASE_FAILOVER_MODE=disabled` during normal operation
- `DATABASE_POOL_SIZE`
- `DATABASE_MAX_OVERFLOW`
- `DATABASE_CONNECT_TIMEOUT`
- `DATABASE_SSL_MODE`
- `DATABASE_ROLE`

Do not set `SECONDARY_DATABASE_URL` to make Neon writable. Keep application writes centralized on the primary engine.

## Safe migration process

1. Provision the VPS and PostgreSQL.
2. Restrict network access and configure TLS.
3. Create application, migration, and replication roles.
4. Create a full custom-format backup:

   ```bash
   cd backend
   PRIMARY_DATABASE_URL='<read-only-or-production-neon-url>' \
     BACKUP_DIR=./backups \
     ./scripts/backup_database.sh
   ```

5. Preserve and verify the backup checksum.
6. Initialize the Flask/Alembic migration environment and create the baseline migration.
7. Restore the Neon backup into staging first.
8. Run application tests against staging.
9. Configure logical replication from the primary to Neon where Neon support permits it.
10. Verify real row changes, replication lag, and schema compatibility.
11. Complete a coordinated cutover:
   - freeze Neon writes
   - take a final backup
   - synchronize/copy final changes
   - verify row counts and critical records
   - change the backend secret to the primary
   - restart the backend
   - monitor orders, payments, loyalty, and admin operations

Do not use the migration script to silently replace production data.

## Replication

The initial primary/secondary layout does not assume PostgreSQL logical replication is enabled. Neon logical replication support, network reachability, publication/subscription compatibility, and schema compatibility must be verified first.

Replication configuration is a follow-up requiring VPS access and Neon control-plane access. It must not be claimed working until a test insert/update/delete is observed on the secondary.

Replication does not replace independent backups because replicated deletes propagate to the secondary.

## Backups

Use `scripts/backup_database.sh` for full custom-format backups and `scripts/restore_test.sh` for restore verification.

Before production, configure:

- daily full backups
- WAL or point-in-time recovery
- encrypted off-server backup storage
- 30-day minimum recommended retention
- scheduled restore testing
- notifications for backup failures

Never test a restore against production.

## Failover

Failover is an explicit operator procedure, not automatic request routing.

1. Verify the primary is unavailable, not merely unreachable from one network.
2. Stop application traffic or move it to maintenance mode.
3. Confirm Neon is the only remaining writable destination.
4. Verify Neon schema, record counts, sequence values, lag, and critical records.
5. Update `PRIMARY_DATABASE_URL` to Neon and set `DATABASE_FAILOVER_MODE=manual-neon`.
6. Restart the backend and test health, products, orders, payments, loyalty, and admin login.
7. Monitor for write failures and duplicate records.

No split-brain condition is allowed. After primary recovery, reconcile and resynchronize before restoring it as authoritative; do not simply flip environment variables.

## Health and verification

```bash
cd backend
python3 scripts/inspect_database.py
```

Protected admin health endpoint:

```text
GET /api/admin/database/health
Authorization: Bearer <admin-token>
```

The endpoint reports primary and secondary connectivity and does not expose credentials.

## Remaining work requiring external access

- Purchase/provision the VPS.
- Configure DNS, firewall, WireGuard or private networking, and TLS.
- Obtain Neon logical replication settings and destination credentials.
- Configure WAL archiving and off-server encrypted backups.
- Schedule jobs and monitoring.
- Execute and record restore tests.
- Execute staging and production cutovers.
