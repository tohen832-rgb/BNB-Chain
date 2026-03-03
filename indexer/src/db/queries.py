"""
ScyllaDB Queries — all prepared CQL statements for the indexer.
Uses LOGGED BATCH per block for atomicity guarantees.
"""

import structlog
from cassandra.query import BatchStatement, ConsistencyLevel, SimpleStatement
from datetime import datetime

logger = structlog.get_logger(__name__)


class Queries:
    """Holds all prepared statements and provides write methods."""

    def __init__(self, session):
        self.session = session
        self._prepare_statements()

    def _prepare_statements(self):
        """Prepare all CQL statements on init for performance."""

        # ── Blocks ───────────────────────────────────────────
        self.insert_block = self.session.prepare("""
            INSERT INTO blocks (
                block_number, block_hash, parent_hash, timestamp,
                miner, gas_used, gas_limit, base_fee, tx_count, size
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """)

        # ── Transactions ─────────────────────────────────────
        self.insert_transaction = self.session.prepare("""
            INSERT INTO transactions (
                block_number, tx_index, tx_hash, from_address, to_address,
                value, gas_price, gas_used, status, input_data, nonce, timestamp
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """)

        self.insert_transaction_by_hash = self.session.prepare("""
            INSERT INTO transactions_by_hash (
                tx_hash, block_number, tx_index, from_address, to_address,
                value, gas_price, gas_used, status, input_data, nonce, timestamp
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """)

        self.insert_transaction_by_address = self.session.prepare("""
            INSERT INTO transactions_by_address (
                address, block_number, tx_index, tx_hash,
                direction, counterparty, value, tx_type, timestamp
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """)

        # ── Token Transfers ──────────────────────────────────
        self.insert_token_transfer = self.session.prepare("""
            INSERT INTO token_transfers (
                block_number, log_index, tx_hash, token_contract,
                from_address, to_address, value, decimals, timestamp
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """)

        self.insert_token_transfer_by_contract = self.session.prepare("""
            INSERT INTO token_transfers_by_contract (
                token_contract, block_number, log_index, tx_hash,
                from_address, to_address, value, timestamp
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """)

        self.insert_token_transfer_by_address = self.session.prepare("""
            INSERT INTO token_transfers_by_address (
                address, block_number, log_index, tx_hash,
                token_contract, direction, counterparty, value, decimals, timestamp
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """)

        # ── Internal Transactions ────────────────────────────
        self.insert_internal_tx = self.session.prepare("""
            INSERT INTO internal_transactions (
                block_number, tx_hash, trace_index, from_address, to_address,
                value, call_type, gas_used, error, timestamp
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """)

        self.insert_internal_tx_by_address = self.session.prepare("""
            INSERT INTO internal_transactions_by_address (
                address, block_number, tx_hash, trace_index,
                direction, counterparty, value, call_type, timestamp
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """)

        # ── Wallet Summary ───────────────────────────────────
        self.select_wallet_summary = self.session.prepare("""
            SELECT address, native_balance, total_sent_tx, total_received_tx,
                   total_token_transfers, total_internal_tx, last_seen_block
            FROM wallet_summary WHERE address = ?
        """)

        self.upsert_wallet_summary = self.session.prepare("""
            INSERT INTO wallet_summary (
                address, native_balance, total_sent_tx, total_received_tx,
                total_token_transfers, total_internal_tx, last_seen_block
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
        """)

        # ── Token Balances ───────────────────────────────────
        self.select_token_balance = self.session.prepare("""
            SELECT address, token_contract, raw_balance, decimals
            FROM token_balances
            WHERE address = ? AND token_contract = ?
        """)

        self.upsert_token_balance = self.session.prepare("""
            INSERT INTO token_balances (
                address, token_contract, balance, raw_balance,
                decimals, last_updated_block
            ) VALUES (?, ?, ?, ?, ?, ?)
        """)

        # ── Token Metadata ───────────────────────────────────
        self.select_token_metadata = self.session.prepare("""
            SELECT token_contract, name, symbol, decimals
            FROM token_metadata WHERE token_contract = ?
        """)

        self.upsert_token_metadata = self.session.prepare("""
            INSERT INTO token_metadata (token_contract, name, symbol, decimals)
            VALUES (?, ?, ?, ?)
        """)

        # ── Checkpoint ───────────────────────────────────────
        self.select_checkpoint = self.session.prepare("""
            SELECT last_indexed_block FROM indexer_checkpoint WHERE chain_id = ?
        """)

        self.upsert_checkpoint = self.session.prepare("""
            INSERT INTO indexer_checkpoint (chain_id, last_indexed_block, updated_at)
            VALUES (?, ?, ?)
        """)

    # ═════════════════════════════════════════════════════════
    # BATCH WRITE — atomic per block
    # ═════════════════════════════════════════════════════════

    def write_block_batch(
        self,
        block_data: dict,
        transactions: list[dict],
        token_transfers: list[dict],
        internal_txs: list[dict],
        wallet_updates: list[dict],
        token_balance_updates: list[dict],
        checkpoint_block: int,
        chain_id: int,
    ):
        """
        Write all data for a single block in a logged batch.
        This ensures atomicity — either everything is written or nothing.
        """
        batch = BatchStatement(consistency_level=ConsistencyLevel.LOCAL_QUORUM)

        # ── Block ────────────────────────────────────────────
        batch.add(self.insert_block, [
            block_data["block_number"],
            block_data["block_hash"],
            block_data["parent_hash"],
            block_data["timestamp"],
            block_data["miner"],
            block_data["gas_used"],
            block_data["gas_limit"],
            block_data["base_fee"],
            block_data["tx_count"],
            block_data["size"],
        ])

        # ── Transactions ─────────────────────────────────────
        for tx in transactions:
            ts = tx["timestamp"]

            # Main transactions table
            batch.add(self.insert_transaction, [
                tx["block_number"], tx["tx_index"], tx["tx_hash"],
                tx["from_address"], tx["to_address"], tx["value"],
                tx["gas_price"], tx["gas_used"], tx["status"],
                tx["input_data"], tx["nonce"], ts,
            ])

            # By-hash lookup
            batch.add(self.insert_transaction_by_hash, [
                tx["tx_hash"], tx["block_number"], tx["tx_index"],
                tx["from_address"], tx["to_address"], tx["value"],
                tx["gas_price"], tx["gas_used"], tx["status"],
                tx["input_data"], tx["nonce"], ts,
            ])

            # By-address (sender)
            if tx["from_address"]:
                batch.add(self.insert_transaction_by_address, [
                    tx["from_address"], tx["block_number"], tx["tx_index"],
                    tx["tx_hash"], "sent", tx["to_address"] or "",
                    tx["value"], "normal", ts,
                ])

            # By-address (receiver)
            if tx["to_address"]:
                batch.add(self.insert_transaction_by_address, [
                    tx["to_address"], tx["block_number"], tx["tx_index"],
                    tx["tx_hash"], "received", tx["from_address"] or "",
                    tx["value"], "normal", ts,
                ])

        # ── Token Transfers ──────────────────────────────────
        for tt in token_transfers:
            ts = tt["timestamp"]

            batch.add(self.insert_token_transfer, [
                tt["block_number"], tt["log_index"], tt["tx_hash"],
                tt["token_contract"], tt["from_address"], tt["to_address"],
                tt["value"], tt["decimals"], ts,
            ])

            batch.add(self.insert_token_transfer_by_contract, [
                tt["token_contract"], tt["block_number"], tt["log_index"],
                tt["tx_hash"], tt["from_address"], tt["to_address"],
                tt["value"], ts,
            ])

            # By-address (sender)
            if tt["from_address"]:
                batch.add(self.insert_token_transfer_by_address, [
                    tt["from_address"], tt["block_number"], tt["log_index"],
                    tt["tx_hash"], tt["token_contract"], "sent",
                    tt["to_address"] or "", tt["value"], tt["decimals"], ts,
                ])

            # By-address (receiver)
            if tt["to_address"]:
                batch.add(self.insert_token_transfer_by_address, [
                    tt["to_address"], tt["block_number"], tt["log_index"],
                    tt["tx_hash"], tt["token_contract"], "received",
                    tt["from_address"] or "", tt["value"], tt["decimals"], ts,
                ])

        # ── Internal Transactions ────────────────────────────
        for itx in internal_txs:
            ts = itx["timestamp"]

            batch.add(self.insert_internal_tx, [
                itx["block_number"], itx["tx_hash"], itx["trace_index"],
                itx["from_address"], itx["to_address"], itx["value"],
                itx["call_type"], itx["gas_used"], itx["error"], ts,
            ])

            if itx["from_address"]:
                batch.add(self.insert_internal_tx_by_address, [
                    itx["from_address"], itx["block_number"], itx["tx_hash"],
                    itx["trace_index"], "sent", itx["to_address"] or "",
                    itx["value"], itx["call_type"], ts,
                ])

            if itx["to_address"]:
                batch.add(self.insert_internal_tx_by_address, [
                    itx["to_address"], itx["block_number"], itx["tx_hash"],
                    itx["trace_index"], "received", itx["from_address"] or "",
                    itx["value"], itx["call_type"], ts,
                ])

        # ── Wallet Summary Updates ───────────────────────────
        for wu in wallet_updates:
            batch.add(self.upsert_wallet_summary, [
                wu["address"],
                wu["native_balance"],
                wu["total_sent_tx"],
                wu["total_received_tx"],
                wu["total_token_transfers"],
                wu["total_internal_tx"],
                wu["last_seen_block"],
            ])

        # ── Token Balance Updates ────────────────────────────
        for tbu in token_balance_updates:
            batch.add(self.upsert_token_balance, [
                tbu["address"],
                tbu["token_contract"],
                tbu["balance"],
                tbu["raw_balance"],
                tbu["decimals"],
                tbu["last_updated_block"],
            ])

        # ── Checkpoint ───────────────────────────────────────
        batch.add(self.upsert_checkpoint, [
            chain_id,
            checkpoint_block,
            datetime.utcnow(),
        ])

        # Execute the entire batch atomically
        self.session.execute(batch)
        logger.debug("batch_written", block=checkpoint_block, stmts=len(batch))

    # ═════════════════════════════════════════════════════════
    # READ HELPERS
    # ═════════════════════════════════════════════════════════

    def get_checkpoint(self, chain_id: int) -> int | None:
        """Get last indexed block number, or None if never indexed."""
        row = self.session.execute(self.select_checkpoint, [chain_id]).one()
        return row.last_indexed_block if row else None

    def get_wallet_summary(self, address: str) -> dict | None:
        """Get the wallet summary for an address."""
        row = self.session.execute(self.select_wallet_summary, [address]).one()
        if not row:
            return None
        return {
            "address": row.address,
            "native_balance": row.native_balance,
            "total_sent_tx": row.total_sent_tx,
            "total_received_tx": row.total_received_tx,
            "total_token_transfers": row.total_token_transfers,
            "total_internal_tx": row.total_internal_tx,
            "last_seen_block": row.last_seen_block,
        }

    def get_token_balance(self, address: str, token_contract: str) -> dict | None:
        """Get a specific token balance."""
        row = self.session.execute(
            self.select_token_balance, [address, token_contract]
        ).one()
        if not row:
            return None
        return {
            "address": row.address,
            "token_contract": row.token_contract,
            "raw_balance": row.raw_balance,
            "decimals": row.decimals,
        }

    def get_token_metadata(self, token_contract: str) -> dict | None:
        """Get cached token metadata."""
        row = self.session.execute(
            self.select_token_metadata, [token_contract]
        ).one()
        if not row:
            return None
        return {
            "token_contract": row.token_contract,
            "name": row.name,
            "symbol": row.symbol,
            "decimals": row.decimals,
        }

    def save_token_metadata(
        self, token_contract: str, name: str, symbol: str, decimals: int
    ):
        """Cache token metadata."""
        self.session.execute(
            self.upsert_token_metadata, [token_contract, name, symbol, decimals]
        )
