/**
 * Transaction Routes
 *
 * GET /tx/:hash — Look up a transaction by its hash
 */

import { Router, Request, Response, NextFunction } from "express";
import { getClient } from "../db/connection";
import { getTransactionByHash } from "../db/queries";
import { isValidTxHash } from "../utils/format";
import { createError } from "../middleware/errorHandler";

export const transactionRouter = Router();

// ── GET /tx/:hash ───────────────────────────────────────────
transactionRouter.get("/:hash", async (req: Request, res: Response, next: NextFunction) => {
  try {
    const hash = req.params.hash.toLowerCase();

    if (!isValidTxHash(hash)) {
      throw createError(`Invalid transaction hash: ${hash}`, 400);
    }

    const client = await getClient();
    const tx = await getTransactionByHash(client, hash);

    if (!tx) {
      throw createError(`Transaction not found: ${hash}`, 404);
    }

    res.json({
      success: true,
      data: tx,
    });
  } catch (err) {
    next(err);
  }
});
