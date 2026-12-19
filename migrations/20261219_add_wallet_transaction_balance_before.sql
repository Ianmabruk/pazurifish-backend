-- Safe, backward-compatible wallet ledger migration
-- PostgreSQL:
ALTER TABLE wallet_transactions ADD COLUMN IF NOT EXISTS balance_before FLOAT;
