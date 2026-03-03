/**
 * Configuration — loads from environment variables with defaults.
 */

import dotenv from "dotenv";
dotenv.config();

export const config = {
  // Chain
  chainId: parseInt(process.env.CHAIN_ID || "56", 10),
  chainName: process.env.CHAIN_NAME || "BNB Smart Chain",
  confirmationBlocks: parseInt(process.env.CONFIRMATION_BLOCKS || "15", 10),

  // BSC Node (for health checks only)
  bscRpcUrl: process.env.BSC_RPC_URL || "http://bsc-node:8545",

  // ScyllaDB
  scyllaHosts: (process.env.SCYLLA_HOSTS || "scylladb").split(","),
  scyllaPort: parseInt(process.env.SCYLLA_PORT || "9042", 10),
  scyllaKeyspace: process.env.SCYLLA_KEYSPACE || "bnb_chain",

  // API
  port: parseInt(process.env.API_PORT || "3000", 10),
  rateLimitWindowMs: parseInt(process.env.API_RATE_LIMIT_WINDOW_MS || "60000", 10),
  rateLimitMax: parseInt(process.env.API_RATE_LIMIT_MAX || "100", 10),
  defaultPageSize: parseInt(process.env.DEFAULT_PAGE_SIZE || "50", 10),
  maxPageSize: parseInt(process.env.MAX_PAGE_SIZE || "200", 10),

  // Logging
  logLevel: process.env.LOG_LEVEL || "INFO",
} as const;
