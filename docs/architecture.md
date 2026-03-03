# BNB Chain Private Blockchain Data Infrastructure

## Architecture Overview

A fully self-contained blockchain data pipeline — no third-party RPC providers, no API keys, no scraping. The BSC full node is the **single source of truth**.

```
┌──────────────────────────────────────────────────────────────────────────────┐
│                         DOCKER COMPOSE NETWORK                               │
│                                                                              │
│  ┌─────────────┐     ┌─────────────────┐     ┌──────────────────────────┐   │
│  │  BSC Full    │     │  Python Indexer  │     │      ScyllaDB            │   │
│  │  Node        │────▶│                 │────▶│                          │   │
│  │  (geth)      │ RPC │  • Block Poller │Batch│  • blocks                │   │
│  │              │     │  • Receipt Fetch │Write│  • transactions          │   │
│  │  Port: 8545  │     │  • ERC20 Parser │     │  • token_transfers       │   │
│  │  Port: 8546  │     │  • Trace Parser │     │  • internal_transactions │   │
│  │  Port: 30311 │     │  • Balance Track│     │  • wallet_summary        │   │
│  │              │     │  • Checkpoint   │     │  • token_balances        │   │
│  └─────────────┘     └─────────────────┘     │  • token_metadata        │   │
│                                               │  • indexer_checkpoint    │   │
│                                               │                          │   │
│                                               │  Port: 9042              │   │
│                                               └──────────┬───────────────┘   │
│                                                          │                   │
│                                               ┌──────────▼───────────────┐   │
│                                               │   Express.js API         │   │
│                                               │   (Read-Only)            │   │
│                                               │                          │   │
│                                               │   Port: 3000             │   │
│                                               └──────────────────────────┘   │
│                                                          │                   │
└──────────────────────────────────────────────────────────┼───────────────────┘
                                                           │
                                                     ┌─────▼─────┐
                                                     │  Clients   │
                                                     └───────────┘
```

---

## Data Flow

```
BSC P2P Network
     │
     ▼
┌─────────────────────┐
│  BSC Full Node       │  Syncs blocks from BSC mainnet via P2P
│  (Docker container)  │  Exposes JSON-RPC on port 8545
└─────────┬───────────┘
          │ eth_blockNumber
          │ eth_getBlockByNumber (full_transactions=true)
          │ eth_getTransactionReceipt
          │ debug_traceTransaction (optional)
          │ eth_call (decimals, name, symbol)
          ▼
┌─────────────────────┐
│  Indexer Service     │  Python — polls every 1s
│                      │
│  1. Read checkpoint  │  "What was the last block I indexed?"
│  2. Get network head │  eth_blockNumber
│  3. Compute safe     │  safe_head = head - 15 (confirmation buffer)
│  4. For each block:  │
│     a. Fetch block   │  eth_getBlockByNumber
│     b. Fetch receipts│  eth_getTransactionReceipt (per tx)
│     c. Parse ERC20   │  Decode Transfer events from logs
│     d. Trace (opt)   │  debug_traceTransaction → internal txs
│     e. Compute deltas│  Balance/counter increments
│     f. Batch write   │  ScyllaDB LOGGED BATCH (atomic)
│  5. Update checkpoint│
│  6. Sleep, repeat    │
└─────────┬───────────┘
          │ CQL (LOGGED BATCH)
          ▼
┌─────────────────────┐
│  ScyllaDB            │  Denormalized write-optimized schema
│                      │  12 tables covering all access patterns
└─────────┬───────────┘
          │ CQL (SELECT)
          ▼
┌─────────────────────┐
│  Express.js API      │  Read-only queries against ScyllaDB
│                      │  No direct node calls (except /health/node)
│  /wallet/:addr/...   │
│  /tx/:hash           │
│  /latest-block       │
│  /health/node        │
└─────────────────────┘
```

---

## Confirmation Buffer — Preventing Reorg Errors

```
Network Head:  Block 1000
                 │
                 ▼
  ┌──────────────────────────────────┐
  │  Blocks 986-1000: UNCONFIRMED   │  ← Not yet indexed
  │  (may be reorganized)            │
  └──────────────────────────────────┘
                 │
                 ▼  safe_head = 1000 - 15 = 985
  ┌──────────────────────────────────┐
  │  Blocks 0-985: FINALIZED        │  ← Safe to index
  │  (15+ confirmations)            │
  └──────────────────────────────────┘
```

The indexer **never** processes blocks within the confirmation window. This prevents:
- Writing data from blocks that get reorganized
- Balance inconsistencies from orphan blocks
- Need for complex reorg-handling logic

BSC block time is ~3s, so 15 confirmations = ~45 seconds of latency.

---

## Database Schema — Denormalization Strategy

ScyllaDB is write-optimized. We **denormalize heavily** — each query pattern gets its own table:

| Access Pattern | Table | Partition Key | Clustering |
|---|---|---|---|
| Get block by number | `blocks` | `block_number` | — |
| Get txs in a block | `transactions` | `block_number` | `tx_index ASC` |
| Get tx by hash | `transactions_by_hash` | `tx_hash` | — |
| Get txs for address | `transactions_by_address` | `address` | `block_number DESC` |
| Get token transfers in block | `token_transfers` | `block_number` | `log_index ASC` |
| Get transfers by token | `token_transfers_by_contract` | `token_contract` | `block_number DESC` |
| Get token transfers for address | `token_transfers_by_address` | `address` | `block_number DESC` |
| Get internal txs in block | `internal_transactions` | `block_number` | `tx_hash, trace_index` |
| Get internal txs for address | `internal_transactions_by_address` | `address` | `block_number DESC` |
| Get wallet summary | `wallet_summary` | `address` | — |
| Get token balances | `token_balances` | `address` | `token_contract ASC` |
| Token metadata cache | `token_metadata` | `token_contract` | — |
| Indexer resume point | `indexer_checkpoint` | `chain_id` | — |

**Write amplification**: Each transaction generates ~4-6 writes (main table + by-hash + by-address sender + by-address receiver). This is acceptable given ScyllaDB's write throughput.

---

## Example Queries

### 1. Get wallet summary for an address

```bash
curl http://localhost:3000/wallet/0x8894e0a0c962cb723c1ef8a1b26f4b6ef64a75a2/summary
```

Response:
```json
{
  "success": true,
  "data": {
    "address": "0x8894e0a0c962cb723c1ef8a1b26f4b6ef64a75a2",
    "native_balance": "15230000000000000000",
    "native_balance_bnb": "15.230000000000000000",
    "total_sent_tx": 142,
    "total_received_tx": 87,
    "total_token_transfers": 231,
    "total_internal_tx": 12,
    "total_transaction_count": 472,
    "last_seen_block": 45000985
  }
}
```

### 2. Get paginated transactions

```bash
curl "http://localhost:3000/wallet/0x8894e0a0c962cb723c1ef8a1b26f4b6ef64a75a2/transactions?limit=10"
```

Response:
```json
{
  "success": true,
  "data": [
    {
      "block_number": 45000985,
      "tx_index": 42,
      "tx_hash": "0xabc...",
      "direction": "sent",
      "counterparty": "0xdef...",
      "value": "1000000000000000000",
      "tx_type": "normal",
      "timestamp": "2026-03-03T10:30:00.000Z"
    }
  ],
  "meta": {
    "limit": 10,
    "cursor": 45000900,
    "count": 10
  }
}
```

Next page: `?limit=10&cursor=45000900`

### 3. Get token holdings

```bash
curl http://localhost:3000/wallet/0x8894e0a0c962cb723c1ef8a1b26f4b6ef64a75a2/token-holdings
```

Response:
```json
{
  "success": true,
  "data": [
    {
      "token_contract": "0x55d398326f99059ff775485246999027b3197955",
      "balance": "1500.50",
      "raw_balance": "1500500000000000000000",
      "decimals": 18,
      "name": "Tether USD",
      "symbol": "USDT"
    },
    {
      "token_contract": "0xe9e7cea3dedca5984780bafc599bd69add087d56",
      "balance": "230.00",
      "raw_balance": "230000000000000000000",
      "decimals": 18,
      "name": "BUSD Token",
      "symbol": "BUSD"
    }
  ],
  "meta": {
    "total_tokens": 2
  }
}
```

### 4. Get transaction by hash

```bash
curl http://localhost:3000/tx/0xabc123def456...
```

### 5. Get latest indexed block

```bash
curl http://localhost:3000/latest-block
```

### 6. Node health check

```bash
curl http://localhost:3000/health/node
```

Response:
```json
{
  "success": true,
  "data": {
    "chain": "BNB Smart Chain",
    "node_height": 45000985,
    "network_head": 45001000,
    "lag": 15,
    "status": "healthy"
  }
}
```

---

## Performance Considerations

### BSC Block Throughput

| Metric | Value |
|---|---|
| Block time | ~3 seconds |
| Avg txs per block | 50–200 |
| Peak txs per block | 500+ |
| Blocks per minute | ~20 |

### Indexer Performance Budget

| Operation | Time per Block | Notes |
|---|---|---|
| Fetch block (RPC) | ~50ms | Single call |
| Fetch receipts (RPC) | 200–1500ms | 50-200 parallel calls |
| Parse ERC20 events | ~5ms | In-memory |
| Trace transactions | 500ms–60s | **Only if enabled** |
| Compute balance deltas | ~10ms | Read-modify-write |
| ScyllaDB batch write | ~20ms | Logged batch |
| **Total (no tracing)** | **~300ms–2s** | Keeps up with 3s blocks |
| **Total (with tracing)** | **~5s–60s** | May fall behind |

### ScyllaDB Performance

| Metric | Expected |
|---|---|
| Write throughput | 50K–500K writes/sec (per node) |
| Read latency (P99) | <5ms for partition key lookups |
| Denormalized writes per block | ~200–1000 (depends on tx count) |
| Storage growth (no tracing) | ~1–2 GB/day |
| Storage growth (with tracing) | ~5–15 GB/day |

### Optimization Strategies

1. **Receipt fetching**: Use connection pooling and concurrent requests (batch of up to 100 concurrent receipt fetches per block).

2. **Token metadata cache**: In-memory LRU cache avoids repeated `eth_call` for `decimals()`/`name()`/`symbol()`. Cache hit rate should be >95% after warmup.

3. **ScyllaDB batch sizing**: One LOGGED BATCH per block. ScyllaDB logged batches are designed for atomicity, not performance — but our batches are small enough (<1000 mutations) to be efficient.

4. **Compaction strategy**: `SizeTieredCompactionStrategy` for write-heavy tables (all of them). Consider `TimeWindowCompactionStrategy` if you add TTL to old data.

5. **Pagination**: All list endpoints use cursor-based pagination (using `block_number` as the cursor). This is efficient in ScyllaDB because it maps directly to the clustering key range scan.

6. **API caching**: The `/latest-block` endpoint can be cached for 1-2 seconds in-memory (block time is 3s, so this is safe). Other endpoints are per-address and harder to cache.

7. **Horizontal scaling**: ScyllaDB scales linearly by adding more nodes. The API is stateless and can be replicated behind a load balancer.

### Storage Requirements

| Component | Storage | Type |
|---|---|---|
| BSC Full Node (snap sync) | 2–3 TB | SSD required |
| BSC Full Node (archive) | 10+ TB | SSD required |
| ScyllaDB (1 year, no tracing) | ~400–700 GB | SSD recommended |
| ScyllaDB (1 year, with tracing) | ~2–5 TB | SSD required |

---

## Deployment

### Start all services

```bash
docker compose up -d
```

### Monitor logs

```bash
# All services
docker compose logs -f

# Specific service
docker compose logs -f indexer
docker compose logs -f api
docker compose logs -f bsc-node
```

### Check indexer progress

```bash
docker compose logs indexer | grep "block_indexed"
```

### Connect to ScyllaDB

```bash
docker compose exec scylladb cqlsh

# Inside cqlsh:
USE bnb_chain;
SELECT * FROM indexer_checkpoint;
SELECT * FROM blocks LIMIT 5;
SELECT COUNT(*) FROM wallet_summary;
```

### Stop services

```bash
docker compose down

# Stop and remove volumes (WARNING: deletes all data)
docker compose down -v
```

---

## Accuracy Guarantees

1. **Confirmation buffer** (15 blocks) prevents reorg errors — only finalized blocks are indexed.

2. **Atomic writes** — each block's data (txs, transfers, balances, checkpoint) is written in a single ScyllaDB LOGGED BATCH. Either all data for a block is written or none.

3. **Incremental balances** — native and token balances are updated per-block during ingestion, never recomputed by scanning history. This ensures O(1) balance lookups.

4. **Periodic validation** — every 1000 blocks, the indexer samples 5 random addresses and compares the computed native balance against `eth_getBalance` from the node. Mismatches are logged as errors.

5. **Checkpoint/resume** — on crash or restart, the indexer resumes from the last successfully written block. No data loss or duplication.

6. **Sequential processing** — blocks are processed in strict order (N, N+1, N+2...) to maintain correct running balances. No parallel block processing.
