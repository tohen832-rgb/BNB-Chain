-- ═══════════════════════════════════════════════════════════
-- BNB Chain Data Infrastructure — ScyllaDB Schema
-- Migration: 001_initial_schema.cql
-- ═══════════════════════════════════════════════════════════

-- ── Keyspace ────────────────────────────────────────────────
CREATE KEYSPACE IF NOT EXISTS bnb_chain
WITH replication = {
  'class': 'SimpleStrategy',
  'replication_factor': 1
} AND durable_writes = true;

USE bnb_chain;

-- ═══════════════════════════════════════════════════════════
-- BLOCKS
-- Partition: block_number (each block is its own partition)
-- ═══════════════════════════════════════════════════════════
CREATE TABLE IF NOT EXISTS blocks (
  block_number   BIGINT,
  block_hash     TEXT,
  parent_hash    TEXT,
  timestamp      TIMESTAMP,
  miner          TEXT,
  gas_used       BIGINT,
  gas_limit      BIGINT,
  base_fee       TEXT,
  tx_count       INT,
  size           INT,
  PRIMARY KEY (block_number)
) WITH compaction = {
  'class': 'SizeTieredCompactionStrategy'
} AND gc_grace_seconds = 864000;

-- ═══════════════════════════════════════════════════════════
-- TRANSACTIONS
-- Partition: block_number   Clustering: tx_index
-- Efficient for: iterating all txs in a block
-- ═══════════════════════════════════════════════════════════
CREATE TABLE IF NOT EXISTS transactions (
  block_number   BIGINT,
  tx_index       INT,
  tx_hash        TEXT,
  from_address   TEXT,
  to_address     TEXT,
  value          TEXT,
  gas_price      TEXT,
  gas_used       BIGINT,
  status         BOOLEAN,
  input_data     TEXT,
  nonce          BIGINT,
  timestamp      TIMESTAMP,
  PRIMARY KEY (block_number, tx_index)
) WITH CLUSTERING ORDER BY (tx_index ASC)
AND compaction = {
  'class': 'SizeTieredCompactionStrategy'
};

-- ═══════════════════════════════════════════════════════════
-- TRANSACTIONS BY HASH
-- Lookup table to find a tx by its hash → (block, index)
-- ═══════════════════════════════════════════════════════════
CREATE TABLE IF NOT EXISTS transactions_by_hash (
  tx_hash        TEXT,
  block_number   BIGINT,
  tx_index       INT,
  from_address   TEXT,
  to_address     TEXT,
  value          TEXT,
  gas_price      TEXT,
  gas_used       BIGINT,
  status         BOOLEAN,
  input_data     TEXT,
  nonce          BIGINT,
  timestamp      TIMESTAMP,
  PRIMARY KEY (tx_hash)
);

-- ═══════════════════════════════════════════════════════════
-- TRANSACTIONS BY ADDRESS
-- Denormalized table for querying all tx activity for a wallet.
-- One row per (address, direction) per tx.
-- ═══════════════════════════════════════════════════════════
CREATE TABLE IF NOT EXISTS transactions_by_address (
  address        TEXT,
  block_number   BIGINT,
  tx_index       INT,
  tx_hash        TEXT,
  direction      TEXT,        -- 'sent' | 'received'
  counterparty   TEXT,
  value          TEXT,
  tx_type        TEXT,        -- 'normal' | 'token_transfer' | 'internal'
  timestamp      TIMESTAMP,
  PRIMARY KEY (address, block_number, tx_index, direction)
) WITH CLUSTERING ORDER BY (block_number DESC, tx_index DESC, direction ASC)
AND compaction = {
  'class': 'SizeTieredCompactionStrategy'
};

-- ═══════════════════════════════════════════════════════════
-- TOKEN TRANSFERS  (ERC-20 Transfer events)
-- Partition: block_number   Clustering: log_index
-- ═══════════════════════════════════════════════════════════
CREATE TABLE IF NOT EXISTS token_transfers (
  block_number    BIGINT,
  log_index       INT,
  tx_hash         TEXT,
  token_contract  TEXT,
  from_address    TEXT,
  to_address      TEXT,
  value           TEXT,
  decimals        INT,
  timestamp       TIMESTAMP,
  PRIMARY KEY (block_number, log_index)
) WITH CLUSTERING ORDER BY (log_index ASC)
AND compaction = {
  'class': 'SizeTieredCompactionStrategy'
};

-- ═══════════════════════════════════════════════════════════
-- TOKEN TRANSFERS BY CONTRACT
-- Query all transfers for a specific ERC-20 token
-- ═══════════════════════════════════════════════════════════
CREATE TABLE IF NOT EXISTS token_transfers_by_contract (
  token_contract  TEXT,
  block_number    BIGINT,
  log_index       INT,
  tx_hash         TEXT,
  from_address    TEXT,
  to_address      TEXT,
  value           TEXT,
  timestamp       TIMESTAMP,
  PRIMARY KEY (token_contract, block_number, log_index)
) WITH CLUSTERING ORDER BY (block_number DESC, log_index ASC)
AND compaction = {
  'class': 'SizeTieredCompactionStrategy'
};

-- ═══════════════════════════════════════════════════════════
-- TOKEN TRANSFERS BY ADDRESS
-- All ERC-20 transfers involving a particular wallet
-- ═══════════════════════════════════════════════════════════
CREATE TABLE IF NOT EXISTS token_transfers_by_address (
  address         TEXT,
  block_number    BIGINT,
  log_index       INT,
  tx_hash         TEXT,
  token_contract  TEXT,
  direction       TEXT,        -- 'sent' | 'received'
  counterparty    TEXT,
  value           TEXT,
  decimals        INT,
  timestamp       TIMESTAMP,
  PRIMARY KEY (address, block_number, log_index)
) WITH CLUSTERING ORDER BY (block_number DESC, log_index ASC)
AND compaction = {
  'class': 'SizeTieredCompactionStrategy'
};

-- ═══════════════════════════════════════════════════════════
-- INTERNAL TRANSACTIONS  (from debug_traceTransaction)
-- Only populated when TRACING_ENABLED = true
-- ═══════════════════════════════════════════════════════════
CREATE TABLE IF NOT EXISTS internal_transactions (
  block_number   BIGINT,
  tx_hash        TEXT,
  trace_index    INT,
  from_address   TEXT,
  to_address     TEXT,
  value          TEXT,
  call_type      TEXT,        -- 'call' | 'delegatecall' | 'staticcall' | 'create' | 'create2'
  gas_used       BIGINT,
  error          TEXT,
  timestamp      TIMESTAMP,
  PRIMARY KEY (block_number, tx_hash, trace_index)
) WITH CLUSTERING ORDER BY (tx_hash ASC, trace_index ASC)
AND compaction = {
  'class': 'SizeTieredCompactionStrategy'
};

-- ═══════════════════════════════════════════════════════════
-- INTERNAL TRANSACTIONS BY ADDRESS
-- ═══════════════════════════════════════════════════════════
CREATE TABLE IF NOT EXISTS internal_transactions_by_address (
  address        TEXT,
  block_number   BIGINT,
  tx_hash        TEXT,
  trace_index    INT,
  direction      TEXT,
  counterparty   TEXT,
  value          TEXT,
  call_type      TEXT,
  timestamp      TIMESTAMP,
  PRIMARY KEY (address, block_number, tx_hash, trace_index)
) WITH CLUSTERING ORDER BY (block_number DESC, tx_hash ASC, trace_index ASC)
AND compaction = {
  'class': 'SizeTieredCompactionStrategy'
};

-- ═══════════════════════════════════════════════════════════
-- WALLET SUMMARY
-- Incrementally maintained during ingestion.
-- All counts / balances are updated atomically per block batch.
-- ═══════════════════════════════════════════════════════════
CREATE TABLE IF NOT EXISTS wallet_summary (
  address              TEXT,
  native_balance       TEXT,       -- BNB balance in wei (string to avoid overflow)
  total_sent_tx        BIGINT,
  total_received_tx    BIGINT,
  total_token_transfers BIGINT,
  total_internal_tx    BIGINT,
  last_seen_block      BIGINT,
  PRIMARY KEY (address)
);

-- ═══════════════════════════════════════════════════════════
-- TOKEN BALANCES
-- Per-address, per-token current balance.
-- Updated incrementally during ingestion.
-- ═══════════════════════════════════════════════════════════
CREATE TABLE IF NOT EXISTS token_balances (
  address            TEXT,
  token_contract     TEXT,
  balance            TEXT,       -- Human-readable (decimals applied)
  raw_balance        TEXT,       -- Raw smallest unit (string)
  decimals           INT,
  last_updated_block BIGINT,
  PRIMARY KEY (address, token_contract)
) WITH CLUSTERING ORDER BY (token_contract ASC);

-- ═══════════════════════════════════════════════════════════
-- INDEXER CHECKPOINT
-- Tracks last successfully indexed block for resumption.
-- ═══════════════════════════════════════════════════════════
CREATE TABLE IF NOT EXISTS indexer_checkpoint (
  chain_id            INT,
  last_indexed_block  BIGINT,
  updated_at          TIMESTAMP,
  PRIMARY KEY (chain_id)
);

-- ═══════════════════════════════════════════════════════════
-- TOKEN METADATA CACHE
-- Caches token name / symbol / decimals to avoid repeated
-- eth_call lookups.
-- ═══════════════════════════════════════════════════════════
CREATE TABLE IF NOT EXISTS token_metadata (
  token_contract  TEXT,
  name            TEXT,
  symbol          TEXT,
  decimals        INT,
  PRIMARY KEY (token_contract)
);
