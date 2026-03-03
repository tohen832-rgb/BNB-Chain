/**
 * Health Routes
 *
 * GET /health       — API health check
 * GET /health/node  — BSC node + indexer sync status
 */

import { Router, Request, Response, NextFunction } from "express";
import http from "http";
import { getClient } from "../db/connection";
import { getCheckpoint } from "../db/queries";
import { config } from "../config";

export const healthRouter = Router();

/**
 * Call BSC node's eth_blockNumber via raw HTTP (no web3 dep in API).
 */
function getNodeBlockNumber(): Promise<number> {
  return new Promise((resolve, reject) => {
    const url = new URL(config.bscRpcUrl);
    const postData = JSON.stringify({
      jsonrpc: "2.0",
      method: "eth_blockNumber",
      params: [],
      id: 1,
    });

    const options = {
      hostname: url.hostname,
      port: url.port || 8545,
      path: url.pathname,
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "Content-Length": Buffer.byteLength(postData),
      },
      timeout: 5000,
    };

    const req = http.request(options, (res) => {
      let data = "";
      res.on("data", (chunk) => (data += chunk));
      res.on("end", () => {
        try {
          const json = JSON.parse(data);
          const blockNum = parseInt(json.result, 16);
          resolve(blockNum);
        } catch (e) {
          reject(new Error("Failed to parse node response"));
        }
      });
    });

    req.on("error", reject);
    req.on("timeout", () => {
      req.destroy();
      reject(new Error("Node request timed out"));
    });
    req.write(postData);
    req.end();
  });
}

// ── GET /health ─────────────────────────────────────────────
healthRouter.get("/", async (_req: Request, res: Response) => {
  try {
    const client = await getClient();
    // Simple DB ping
    await client.execute("SELECT now() FROM system.local");
    res.json({ success: true, status: "healthy", service: "bnb-chain-api" });
  } catch {
    res.status(503).json({ success: false, status: "unhealthy", service: "bnb-chain-api" });
  }
});

// ── GET /health/node ────────────────────────────────────────
healthRouter.get("/node", async (_req: Request, res: Response, next: NextFunction) => {
  try {
    const client = await getClient();

    // Get indexer checkpoint
    const checkpoint = await getCheckpoint(client, config.chainId);
    const nodeHeight = checkpoint?.last_indexed_block ?? 0;

    // Get network head from BSC node
    let networkHead: number;
    try {
      networkHead = await getNodeBlockNumber();
    } catch {
      return res.json({
        success: true,
        data: {
          chain: config.chainName,
          node_height: nodeHeight,
          network_head: null,
          lag: null,
          status: "node_unreachable",
        },
      });
    }

    const lag = networkHead - nodeHeight;
    const maxAcceptableLag = config.confirmationBlocks + 50; // confirmation buffer + tolerance
    let status: string;

    if (lag <= config.confirmationBlocks + 5) {
      status = "healthy";
    } else if (lag <= maxAcceptableLag) {
      status = "syncing";
    } else {
      status = "degraded";
    }

    res.json({
      success: true,
      data: {
        chain: config.chainName,
        node_height: nodeHeight,
        network_head: networkHead,
        lag,
        status,
      },
    });
  } catch (err) {
    next(err);
  }
});
