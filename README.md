# BNB Chain Private Blockchain Data Infrastructure

A production-ready, self-contained blockchain data pipeline for **BNB Smart Chain (BSC)**. Runs a local full node, indexes all blocks/transactions/events into ScyllaDB, maintains incremental wallet balances, and serves data via a read-only REST API.

**No third-party RPC providers. No API keys. No scraping. The node is the single source of truth.**

## Architecture

```
BSC Full Node ──RPC──▶ Python Indexer ──CQL──▶ ScyllaDB ──CQL──▶ Express.js API ──▶ Clients
```

See [docs/architecture.md](docs/architecture.md) for the full architecture diagram, data flow, and performance considerations.

## Quick Start

```bash
# Start all services
docker compose up -d

# Monitor indexer progress
docker compose logs -f indexer

# Query the API
curl http://localhost:3000/health/node
curl http://localhost:3000/latest-block
curl http://localhost:3000/wallet/0xYOUR_ADDRESS/summary
```

## Services

| Service | Port | Description |
|---------|------|-------------|
| BSC Node | 8545 (RPC), 8546 (WS), 30311 (P2P) | Full BSC node (geth fork) |
| ScyllaDB | 9042 | High-performance wide-column DB |
| Indexer | — | Python block indexer with incremental balances |
| API | 3000 | Express.js read-only REST API |

## API Endpoints

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/health` | API health check |
| GET | `/health/node` | Node sync status (chain, height, lag) |
| GET | `/wallet/:address/summary` | Wallet overview (balance, tx counts) |
| GET | `/wallet/:address/transactions` | Paginated transaction history |
| GET | `/wallet/:address/token-holdings` | All ERC-20 token balances |
| GET | `/wallet/:address/tokens` | Token transfer history |
| GET | `/tx/:hash` | Transaction lookup by hash |
| GET | `/latest-block` | Latest indexed block |

## Project Structure

```
├── docker-compose.yml          # Orchestrates all services
├── .env                        # Environment configuration
├── node/                       # BSC full node
│   ├── Dockerfile
│   ├── config.toml             # Geth configuration
│   └── entrypoint.sh           # Start script (snap/archive mode)
├── indexer/                    # Python block indexer
│   ├── Dockerfile
│   ├── requirements.txt
│   └── src/
│       ├── main.py             # Polling loop entry point
│       ├── config.py           # Environment configuration
│       ├── rpc_client.py       # Web3 RPC with retry/backoff
│       ├── block_processor.py  # Block/tx/receipt parsing
│       ├── erc20_parser.py     # ERC-20 Transfer event decoder
│       ├── trace_parser.py     # Internal tx tracer (optional)
│       ├── balance_tracker.py  # Incremental balance maintenance
│       ├── checkpoint.py       # Resume mechanism
│       └── db/
│           ├── connection.py   # ScyllaDB connection pool
│           └── queries.py      # Prepared CQL statements
├── api/                        # Express.js REST API
│   ├── Dockerfile
│   ├── package.json
│   ├── tsconfig.json
│   └── src/
│       ├── index.ts            # Express app entry point
│       ├── config.ts           # Environment configuration
│       ├── db/
│       │   ├── connection.ts   # ScyllaDB client
│       │   └── queries.ts      # Read queries
│       ├── routes/
│       │   ├── wallet.ts       # /wallet/:address/* endpoints
│       │   ├── transaction.ts  # /tx/:hash
│       │   ├── block.ts        # /latest-block
│       │   └── health.ts       # /health, /health/node
│       ├── middleware/
│       │   ├── errorHandler.ts
│       │   └── rateLimiter.ts
│       └── utils/
│           └── format.ts       # Address/wei utilities
├── db/
│   └── migrations/
│       └── 001_initial_schema.cql  # Full ScyllaDB schema
└── docs/
    └── architecture.md         # Architecture diagram & docs
```

## Configuration

All settings are in `.env`:

| Variable | Default | Description |
|----------|---------|-------------|
| `CHAIN_ID` | `56` | BSC chain ID |
| `BSC_RPC_URL` | `http://bsc-node:8545` | Node RPC endpoint |
| `CONFIRMATION_BLOCKS` | `15` | Finality buffer |
| `TRACING_ENABLED` | `false` | Enable internal tx tracing (requires archive mode) |
| `INDEXER_BATCH_SIZE` | `5` | Blocks per indexing iteration |
| `API_PORT` | `3000` | API server port |
| `API_RATE_LIMIT_MAX` | `100` | Max requests per minute |

## License

MIT
