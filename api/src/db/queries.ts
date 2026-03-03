/**
 * ScyllaDB Read Queries — all CQL queries used by the API layer.
 * Read-only: no writes happen from the API.
 */

import cassandra from "cassandra-driver";
import { config } from "../config";

// ── Types ──────────────────────────────────────────────────

export interface WalletSummary {
  address: string;
  native_balance: string;
  total_sent_tx: number;
  total_received_tx: number;
  total_token_transfers: number;
  total_internal_tx: number;
  total_transaction_count: number;
  last_seen_block: number;
}

export interface TransactionRow {
  block_number: number;
  tx_index: number;
  tx_hash: string;
  from_address: string;
  to_address: string;
  value: string;
  gas_price: string;
  gas_used: number;
  status: boolean;
  input_data: string;
  nonce: number;
  timestamp: Date;
}

export interface TransactionByAddress {
  address: string;
  block_number: number;
  tx_index: number;
  tx_hash: string;
  direction: string;
  counterparty: string;
  value: string;
  tx_type: string;
  timestamp: Date;
}

export interface TokenBalance {
  address: string;
  token_contract: string;
  balance: string;
  raw_balance: string;
  decimals: number;
  last_updated_block: number;
}

export interface TokenMetadata {
  token_contract: string;
  name: string;
  symbol: string;
  decimals: number;
}

export interface BlockRow {
  block_number: number;
  block_hash: string;
  parent_hash: string;
  timestamp: Date;
  miner: string;
  gas_used: number;
  gas_limit: number;
  base_fee: string;
  tx_count: number;
  size: number;
}

export interface CheckpointRow {
  chain_id: number;
  last_indexed_block: number;
  updated_at: Date;
}

// ── Query Functions ────────────────────────────────────────

export async function getWalletSummary(
  client: cassandra.Client,
  address: string
): Promise<WalletSummary | null> {
  const query =
    "SELECT address, native_balance, total_sent_tx, total_received_tx, " +
    "total_token_transfers, total_internal_tx, last_seen_block " +
    "FROM wallet_summary WHERE address = ?";
  const result = await client.execute(query, [address], { prepare: true });

  if (result.rowLength === 0) return null;

  const row = result.first();
  const totalTx =
    (row.total_sent_tx?.toInt?.() ?? Number(row.total_sent_tx) ?? 0) +
    (row.total_received_tx?.toInt?.() ?? Number(row.total_received_tx) ?? 0) +
    (row.total_token_transfers?.toInt?.() ?? Number(row.total_token_transfers) ?? 0) +
    (row.total_internal_tx?.toInt?.() ?? Number(row.total_internal_tx) ?? 0);

  return {
    address: row.address,
    native_balance: row.native_balance || "0",
    total_sent_tx: row.total_sent_tx?.toInt?.() ?? Number(row.total_sent_tx) ?? 0,
    total_received_tx: row.total_received_tx?.toInt?.() ?? Number(row.total_received_tx) ?? 0,
    total_token_transfers: row.total_token_transfers?.toInt?.() ?? Number(row.total_token_transfers) ?? 0,
    total_internal_tx: row.total_internal_tx?.toInt?.() ?? Number(row.total_internal_tx) ?? 0,
    total_transaction_count: totalTx,
    last_seen_block: row.last_seen_block?.toInt?.() ?? Number(row.last_seen_block) ?? 0,
  };
}

export async function getTransactionsByAddress(
  client: cassandra.Client,
  address: string,
  limit: number = config.defaultPageSize,
  cursor?: number // block_number cursor for pagination
): Promise<TransactionByAddress[]> {
  let query: string;
  let params: any[];

  if (cursor) {
    query =
      "SELECT address, block_number, tx_index, tx_hash, direction, " +
      "counterparty, value, tx_type, timestamp " +
      "FROM transactions_by_address " +
      "WHERE address = ? AND block_number < ? " +
      "LIMIT ?";
    params = [address, cursor, limit];
  } else {
    query =
      "SELECT address, block_number, tx_index, tx_hash, direction, " +
      "counterparty, value, tx_type, timestamp " +
      "FROM transactions_by_address " +
      "WHERE address = ? " +
      "LIMIT ?";
    params = [address, limit];
  }

  const result = await client.execute(query, params, { prepare: true });

  return result.rows.map((row) => ({
    address: row.address,
    block_number: row.block_number?.toInt?.() ?? Number(row.block_number),
    tx_index: row.tx_index?.toInt?.() ?? Number(row.tx_index),
    tx_hash: row.tx_hash,
    direction: row.direction,
    counterparty: row.counterparty,
    value: row.value,
    tx_type: row.tx_type,
    timestamp: row.timestamp,
  }));
}

export async function getTokenHoldings(
  client: cassandra.Client,
  address: string
): Promise<(TokenBalance & { name?: string; symbol?: string })[]> {
  const query =
    "SELECT address, token_contract, balance, raw_balance, decimals, last_updated_block " +
    "FROM token_balances WHERE address = ?";
  const result = await client.execute(query, [address], { prepare: true });

  const holdings = result.rows.map((row) => ({
    address: row.address,
    token_contract: row.token_contract,
    balance: row.balance || "0",
    raw_balance: row.raw_balance || "0",
    decimals: row.decimals?.toInt?.() ?? Number(row.decimals) ?? 18,
    last_updated_block: row.last_updated_block?.toInt?.() ?? Number(row.last_updated_block) ?? 0,
  }));

  // Enrich with token metadata
  const enriched = await Promise.all(
    holdings.map(async (h) => {
      const meta = await getTokenMetadata(client, h.token_contract);
      return {
        ...h,
        name: meta?.name,
        symbol: meta?.symbol,
      };
    })
  );

  return enriched;
}

export async function getTokenMetadata(
  client: cassandra.Client,
  tokenContract: string
): Promise<TokenMetadata | null> {
  const query =
    "SELECT token_contract, name, symbol, decimals " +
    "FROM token_metadata WHERE token_contract = ?";
  const result = await client.execute(query, [tokenContract], { prepare: true });

  if (result.rowLength === 0) return null;

  const row = result.first();
  return {
    token_contract: row.token_contract,
    name: row.name || "Unknown",
    symbol: row.symbol || "???",
    decimals: row.decimals?.toInt?.() ?? Number(row.decimals) ?? 18,
  };
}

export async function getTransactionByHash(
  client: cassandra.Client,
  txHash: string
): Promise<TransactionRow | null> {
  const query =
    "SELECT tx_hash, block_number, tx_index, from_address, to_address, " +
    "value, gas_price, gas_used, status, input_data, nonce, timestamp " +
    "FROM transactions_by_hash WHERE tx_hash = ?";
  const result = await client.execute(query, [txHash], { prepare: true });

  if (result.rowLength === 0) return null;

  const row = result.first();
  return {
    block_number: row.block_number?.toInt?.() ?? Number(row.block_number),
    tx_index: row.tx_index?.toInt?.() ?? Number(row.tx_index),
    tx_hash: row.tx_hash,
    from_address: row.from_address,
    to_address: row.to_address,
    value: row.value,
    gas_price: row.gas_price,
    gas_used: row.gas_used?.toInt?.() ?? Number(row.gas_used),
    status: row.status,
    input_data: row.input_data,
    nonce: row.nonce?.toInt?.() ?? Number(row.nonce),
    timestamp: row.timestamp,
  };
}

export async function getLatestBlock(
  client: cassandra.Client,
  chainId: number
): Promise<BlockRow | null> {
  // Get latest indexed block from checkpoint
  const cpQuery =
    "SELECT last_indexed_block FROM indexer_checkpoint WHERE chain_id = ?";
  const cpResult = await client.execute(cpQuery, [chainId], { prepare: true });

  if (cpResult.rowLength === 0) return null;

  const lastBlock = cpResult.first().last_indexed_block?.toInt?.() ?? Number(cpResult.first().last_indexed_block);

  // Fetch the block
  const blockQuery =
    "SELECT block_number, block_hash, parent_hash, timestamp, miner, " +
    "gas_used, gas_limit, base_fee, tx_count, size " +
    "FROM blocks WHERE block_number = ?";
  const blockResult = await client.execute(blockQuery, [lastBlock], {
    prepare: true,
  });

  if (blockResult.rowLength === 0) return null;

  const row = blockResult.first();
  return {
    block_number: row.block_number?.toInt?.() ?? Number(row.block_number),
    block_hash: row.block_hash,
    parent_hash: row.parent_hash,
    timestamp: row.timestamp,
    miner: row.miner,
    gas_used: row.gas_used?.toInt?.() ?? Number(row.gas_used),
    gas_limit: row.gas_limit?.toInt?.() ?? Number(row.gas_limit),
    base_fee: row.base_fee || "0",
    tx_count: row.tx_count?.toInt?.() ?? Number(row.tx_count),
    size: row.size?.toInt?.() ?? Number(row.size),
  };
}

export async function getCheckpoint(
  client: cassandra.Client,
  chainId: number
): Promise<CheckpointRow | null> {
  const query =
    "SELECT chain_id, last_indexed_block, updated_at " +
    "FROM indexer_checkpoint WHERE chain_id = ?";
  const result = await client.execute(query, [chainId], { prepare: true });

  if (result.rowLength === 0) return null;

  const row = result.first();
  return {
    chain_id: row.chain_id?.toInt?.() ?? Number(row.chain_id),
    last_indexed_block: row.last_indexed_block?.toInt?.() ?? Number(row.last_indexed_block),
    updated_at: row.updated_at,
  };
}

export async function getTokenTransfersByAddress(
  client: cassandra.Client,
  address: string,
  limit: number = config.defaultPageSize,
  cursor?: number
): Promise<any[]> {
  let query: string;
  let params: any[];

  if (cursor) {
    query =
      "SELECT address, block_number, log_index, tx_hash, token_contract, " +
      "direction, counterparty, value, decimals, timestamp " +
      "FROM token_transfers_by_address " +
      "WHERE address = ? AND block_number < ? " +
      "LIMIT ?";
    params = [address, cursor, limit];
  } else {
    query =
      "SELECT address, block_number, log_index, tx_hash, token_contract, " +
      "direction, counterparty, value, decimals, timestamp " +
      "FROM token_transfers_by_address " +
      "WHERE address = ? " +
      "LIMIT ?";
    params = [address, limit];
  }

  const result = await client.execute(query, params, { prepare: true });

  return result.rows.map((row) => ({
    address: row.address,
    block_number: row.block_number?.toInt?.() ?? Number(row.block_number),
    log_index: row.log_index?.toInt?.() ?? Number(row.log_index),
    tx_hash: row.tx_hash,
    token_contract: row.token_contract,
    direction: row.direction,
    counterparty: row.counterparty,
    value: row.value,
    decimals: row.decimals?.toInt?.() ?? Number(row.decimals),
    timestamp: row.timestamp,
  }));
}
