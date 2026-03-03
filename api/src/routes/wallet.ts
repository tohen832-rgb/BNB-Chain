/**
 * Wallet Routes
 *
 * GET /wallet/:address/summary       — Wallet overview (balances, tx counts)
 * GET /wallet/:address/transactions  — Paginated transaction history
 * GET /wallet/:address/token-holdings — All ERC-20 token holdings
 * GET /wallet/:address/tokens         — Alias for token-holdings
 */

import { Router, Request, Response, NextFunction } from "express";
import { getClient } from "../db/connection";
import {
  getWalletSummary,
  getTransactionsByAddress,
  getTokenHoldings,
  getTokenTransfersByAddress,
} from "../db/queries";
import { normalizeAddress, isValidAddress, weiToBnb, clamp } from "../utils/format";
import { createError } from "../middleware/errorHandler";
import { config } from "../config";

export const walletRouter = Router();

// ── Param middleware: normalize address ─────────────────────
walletRouter.param("address", (req: Request, _res: Response, next: NextFunction, address: string) => {
  const normalized = normalizeAddress(address);
  if (!isValidAddress(normalized)) {
    return next(createError(`Invalid address: ${address}`, 400));
  }
  req.params.address = normalized;
  next();
});

// ── GET /wallet/:address/summary ────────────────────────────
walletRouter.get("/:address/summary", async (req: Request, res: Response, next: NextFunction) => {
  try {
    const client = await getClient();
    const address = req.params.address as string;
    const summary = await getWalletSummary(client, address);

    if (!summary) {
      return res.json({
        success: true,
        data: {
          address,
          native_balance: "0",
          native_balance_bnb: "0.000000000000000000",
          total_sent_tx: 0,
          total_received_tx: 0,
          total_token_transfers: 0,
          total_internal_tx: 0,
          total_transaction_count: 0,
          last_seen_block: null,
        },
      });
    }

    res.json({
      success: true,
      data: {
        address: summary.address,
        native_balance: summary.native_balance,
        native_balance_bnb: weiToBnb(summary.native_balance),
        total_sent_tx: summary.total_sent_tx,
        total_received_tx: summary.total_received_tx,
        total_token_transfers: summary.total_token_transfers,
        total_internal_tx: summary.total_internal_tx,
        total_transaction_count: summary.total_transaction_count,
        last_seen_block: summary.last_seen_block,
      },
    });
  } catch (err) {
    next(err);
  }
});

// ── GET /wallet/:address/transactions ───────────────────────
walletRouter.get("/:address/transactions", async (req: Request, res: Response, next: NextFunction) => {
  try {
    const client = await getClient();
    const address = req.params.address as string;

    const limit = clamp(
      parseInt(req.query.limit as string, 10) || config.defaultPageSize,
      1,
      config.maxPageSize
    );
    const cursor = req.query.cursor ? parseInt(req.query.cursor as string, 10) : undefined;

    const transactions = await getTransactionsByAddress(client, address, limit, cursor);

    // Compute next cursor
    const nextCursor =
      transactions.length === limit
        ? transactions[transactions.length - 1].block_number
        : null;

    res.json({
      success: true,
      data: transactions,
      meta: {
        limit,
        cursor: nextCursor,
        count: transactions.length,
      },
    });
  } catch (err) {
    next(err);
  }
});

// ── GET /wallet/:address/token-holdings ─────────────────────
walletRouter.get("/:address/token-holdings", async (req: Request, res: Response, next: NextFunction) => {
  try {
    const client = await getClient();
    const address = req.params.address as string;
    const holdings = await getTokenHoldings(client, address);

    // Filter out zero balances
    const nonZero = holdings.filter((h) => h.raw_balance !== "0" && h.raw_balance !== "");

    res.json({
      success: true,
      data: nonZero,
      meta: {
        total_tokens: nonZero.length,
      },
    });
  } catch (err) {
    next(err);
  }
});

// ── GET /wallet/:address/tokens (alias) ─────────────────────
walletRouter.get("/:address/tokens", async (req: Request, res: Response, next: NextFunction) => {
  try {
    const client = await getClient();
    const address = req.params.address as string;

    const limit = clamp(
      parseInt(req.query.limit as string, 10) || config.defaultPageSize,
      1,
      config.maxPageSize
    );
    const cursor = req.query.cursor ? parseInt(req.query.cursor as string, 10) : undefined;

    const transfers = await getTokenTransfersByAddress(client, address, limit, cursor);

    const nextCursor =
      transfers.length === limit
        ? transfers[transfers.length - 1].block_number
        : null;

    res.json({
      success: true,
      data: transfers,
      meta: {
        limit,
        cursor: nextCursor,
        count: transfers.length,
      },
    });
  } catch (err) {
    next(err);
  }
});
