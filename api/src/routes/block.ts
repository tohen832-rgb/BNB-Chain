/**
 * Block Routes
 *
 * GET /latest-block — Returns the latest indexed block
 */

import { Router, Request, Response, NextFunction } from "express";
import { getClient } from "../db/connection";
import { getLatestBlock } from "../db/queries";
import { config } from "../config";

export const blockRouter = Router();

// ── GET /latest-block ───────────────────────────────────────
blockRouter.get("/", async (_req: Request, res: Response, next: NextFunction) => {
  try {
    const client = await getClient();
    const block = await getLatestBlock(client, config.chainId);

    if (!block) {
      return res.json({
        success: true,
        data: null,
        message: "No blocks indexed yet.",
      });
    }

    res.json({
      success: true,
      data: {
        block_number: block.block_number,
        block_hash: block.block_hash,
        parent_hash: block.parent_hash,
        timestamp: block.timestamp,
        miner: block.miner,
        gas_used: block.gas_used,
        gas_limit: block.gas_limit,
        base_fee: block.base_fee,
        tx_count: block.tx_count,
        size: block.size,
      },
    });
  } catch (err) {
    next(err);
  }
});
