/**
 * BNB Chain Data Infrastructure — Express.js API Entry Point
 *
 * Read-only REST API that serves blockchain data from ScyllaDB.
 * No direct node calls (except health check).
 */

import express from "express";
import cors from "cors";
import helmet from "helmet";
import morgan from "morgan";
import { config } from "./config";
import { getClient, closeClient } from "./db/connection";
import { walletRouter } from "./routes/wallet";
import { transactionRouter } from "./routes/transaction";
import { blockRouter } from "./routes/block";
import { healthRouter } from "./routes/health";
import { errorHandler } from "./middleware/errorHandler";
import { rateLimiter } from "./middleware/rateLimiter";

const app = express();

// ── Global Middleware ───────────────────────────────────────
app.use(helmet());
app.use(cors());
app.use(morgan("combined"));
app.use(express.json());
app.use(rateLimiter);

// ── Routes ──────────────────────────────────────────────────
app.use("/health", healthRouter);
app.use("/wallet", walletRouter);
app.use("/tx", transactionRouter);
app.use("/latest-block", blockRouter);

// ── Root ────────────────────────────────────────────────────
app.get("/", (_req, res) => {
  res.json({
    success: true,
    service: "BNB Chain Data Infrastructure API",
    version: "1.0.0",
    endpoints: {
      health: "GET /health",
      nodeHealth: "GET /health/node",
      walletSummary: "GET /wallet/:address/summary",
      walletTransactions: "GET /wallet/:address/transactions?limit=&cursor=",
      walletTokenHoldings: "GET /wallet/:address/token-holdings",
      walletTokens: "GET /wallet/:address/tokens?limit=&cursor=",
      transaction: "GET /tx/:hash",
      latestBlock: "GET /latest-block",
    },
  });
});

// ── Error Handler (must be last) ────────────────────────────
app.use(errorHandler);

// ── Start Server ────────────────────────────────────────────
async function start() {
  try {
    // Connect to ScyllaDB
    console.log("[API] Connecting to ScyllaDB...");
    await getClient();
    console.log("[API] ScyllaDB connected.");

    app.listen(config.port, () => {
      console.log(`[API] BNB Chain API listening on port ${config.port}`);
      console.log(`[API] Endpoints:`);
      console.log(`  GET /health`);
      console.log(`  GET /health/node`);
      console.log(`  GET /wallet/:address/summary`);
      console.log(`  GET /wallet/:address/transactions`);
      console.log(`  GET /wallet/:address/token-holdings`);
      console.log(`  GET /wallet/:address/tokens`);
      console.log(`  GET /tx/:hash`);
      console.log(`  GET /latest-block`);
    });
  } catch (err) {
    console.error("[API] Failed to start:", err);
    process.exit(1);
  }
}

// ── Graceful Shutdown ───────────────────────────────────────
async function shutdown(signal: string) {
  console.log(`[API] Received ${signal}. Shutting down...`);
  await closeClient();
  process.exit(0);
}

process.on("SIGTERM", () => shutdown("SIGTERM"));
process.on("SIGINT", () => shutdown("SIGINT"));

start();

export default app;
