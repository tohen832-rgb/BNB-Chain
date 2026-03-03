"""
Balance Tracker — maintains incremental wallet balances and counters.

RULES:
  1. Native balance: running balance from tx value + gas fees (Option 2).
  2. Token balances: increment receiver, decrement sender per Transfer event.
  3. Transaction counts: include sent, received, token transfers, internals.
  4. All updates are atomic (written in a single batch per block).
  5. Periodic validation against node RPC for a random sample.
"""

import random
import structlog
from decimal import Decimal

from src.rpc_client import RPCClient
from src.db.queries import Queries
from src.config import Config

logger = structlog.get_logger(__name__)


class BalanceTracker:
    """Computes incremental balance deltas for a block's worth of data."""

    def __init__(self, rpc_client: RPCClient, queries: Queries):
        self.rpc = rpc_client
        self.queries = queries
        self._blocks_since_validation = 0

    def compute_updates(
        self,
        transactions: list[dict],
        token_transfers: list[dict],
        internal_txs: list[dict],
        block_number: int,
    ) -> tuple[list[dict], list[dict]]:
        """
        Given a block's parsed data, compute wallet_summary and token_balance updates.

        Returns:
            (wallet_updates, token_balance_updates)
        """
        # ── Collect all affected addresses ───────────────────
        wallet_deltas: dict[str, dict] = {}
        token_deltas: dict[tuple[str, str], dict] = {}  # (address, contract) → delta

        # Helper to ensure a wallet entry exists
        def _ensure_wallet(addr: str):
            if not addr or addr == "0x" + "0" * 40:
                return
            if addr not in wallet_deltas:
                # Load current state from DB
                existing = self.queries.get_wallet_summary(addr)
                if existing:
                    wallet_deltas[addr] = {
                        "address": addr,
                        "native_balance": int(existing["native_balance"] or "0"),
                        "total_sent_tx": existing["total_sent_tx"] or 0,
                        "total_received_tx": existing["total_received_tx"] or 0,
                        "total_token_transfers": existing["total_token_transfers"] or 0,
                        "total_internal_tx": existing["total_internal_tx"] or 0,
                        "last_seen_block": block_number,
                    }
                else:
                    wallet_deltas[addr] = {
                        "address": addr,
                        "native_balance": 0,
                        "total_sent_tx": 0,
                        "total_received_tx": 0,
                        "total_token_transfers": 0,
                        "total_internal_tx": 0,
                        "last_seen_block": block_number,
                    }

        # Helper to ensure a token balance entry exists
        def _ensure_token(addr: str, contract: str, decimals: int):
            key = (addr, contract)
            if key not in token_deltas:
                existing = self.queries.get_token_balance(addr, contract)
                if existing:
                    token_deltas[key] = {
                        "address": addr,
                        "token_contract": contract,
                        "raw_balance": int(existing["raw_balance"] or "0"),
                        "decimals": existing["decimals"] or decimals,
                    }
                else:
                    token_deltas[key] = {
                        "address": addr,
                        "token_contract": contract,
                        "raw_balance": 0,
                        "decimals": decimals,
                    }

        # ── Process normal transactions ──────────────────────
        for tx in transactions:
            from_addr = tx.get("from_address", "").lower()
            to_addr = tx.get("to_address", "").lower()
            value = int(tx.get("value", "0"))
            gas_used = tx.get("gas_used", 0) or 0
            gas_price = int(tx.get("gas_price", "0"))
            gas_cost = gas_used * gas_price

            # Sender: subtract value + gas
            if from_addr:
                _ensure_wallet(from_addr)
                wallet_deltas[from_addr]["native_balance"] -= (value + gas_cost)
                wallet_deltas[from_addr]["total_sent_tx"] += 1
                wallet_deltas[from_addr]["last_seen_block"] = block_number

            # Receiver: add value
            if to_addr:
                _ensure_wallet(to_addr)
                wallet_deltas[to_addr]["native_balance"] += value
                wallet_deltas[to_addr]["total_received_tx"] += 1
                wallet_deltas[to_addr]["last_seen_block"] = block_number

        # ── Process token transfers ──────────────────────────
        for tt in token_transfers:
            from_addr = tt.get("from_address", "").lower()
            to_addr = tt.get("to_address", "").lower()
            contract = tt.get("token_contract", "").lower()
            value = int(tt.get("value", "0"))
            decimals = tt.get("decimals", 18)

            # Sender: decrement token balance
            if from_addr and from_addr != "0x" + "0" * 40:
                _ensure_wallet(from_addr)
                _ensure_token(from_addr, contract, decimals)
                wallet_deltas[from_addr]["total_token_transfers"] += 1
                wallet_deltas[from_addr]["last_seen_block"] = block_number
                token_deltas[(from_addr, contract)]["raw_balance"] -= value

            # Receiver: increment token balance
            if to_addr and to_addr != "0x" + "0" * 40:
                _ensure_wallet(to_addr)
                _ensure_token(to_addr, contract, decimals)
                wallet_deltas[to_addr]["total_token_transfers"] += 1
                wallet_deltas[to_addr]["last_seen_block"] = block_number
                token_deltas[(to_addr, contract)]["raw_balance"] += value

        # ── Process internal transactions ────────────────────
        for itx in internal_txs:
            from_addr = itx.get("from_address", "").lower()
            to_addr = itx.get("to_address", "").lower()
            value = int(itx.get("value", "0"))

            if from_addr and from_addr != "0x" + "0" * 40:
                _ensure_wallet(from_addr)
                wallet_deltas[from_addr]["native_balance"] -= value
                wallet_deltas[from_addr]["total_internal_tx"] += 1
                wallet_deltas[from_addr]["last_seen_block"] = block_number

            if to_addr and to_addr != "0x" + "0" * 40:
                _ensure_wallet(to_addr)
                wallet_deltas[to_addr]["native_balance"] += value
                wallet_deltas[to_addr]["total_internal_tx"] += 1
                wallet_deltas[to_addr]["last_seen_block"] = block_number

        # ── Format wallet updates ────────────────────────────
        wallet_updates = []
        for addr, data in wallet_deltas.items():
            wallet_updates.append({
                "address": addr,
                "native_balance": str(data["native_balance"]),
                "total_sent_tx": data["total_sent_tx"],
                "total_received_tx": data["total_received_tx"],
                "total_token_transfers": data["total_token_transfers"],
                "total_internal_tx": data["total_internal_tx"],
                "last_seen_block": data["last_seen_block"],
            })

        # ── Format token balance updates ─────────────────────
        token_balance_updates = []
        for (addr, contract), data in token_deltas.items():
            raw = data["raw_balance"]
            decimals = data["decimals"]
            # Compute human-readable balance
            if decimals > 0:
                human_balance = str(Decimal(raw) / Decimal(10 ** decimals))
            else:
                human_balance = str(raw)

            token_balance_updates.append({
                "address": addr,
                "token_contract": contract,
                "balance": human_balance,
                "raw_balance": str(raw),
                "decimals": decimals,
                "last_updated_block": block_number,
            })

        return wallet_updates, token_balance_updates

    # ─────────────────────────────────────────────────────────
    # VALIDATION — periodic check against node RPC
    # ─────────────────────────────────────────────────────────

    def maybe_validate(self, block_number: int, all_addresses: list[str]):
        """
        Periodically validate random wallet balances against the node.
        Only runs every BALANCE_VALIDATION_INTERVAL blocks.
        """
        self._blocks_since_validation += 1
        if self._blocks_since_validation < Config.BALANCE_VALIDATION_INTERVAL:
            return

        self._blocks_since_validation = 0
        sample_size = min(Config.BALANCE_VALIDATION_SAMPLE_SIZE, len(all_addresses))
        if sample_size == 0:
            return

        sample = random.sample(all_addresses, sample_size)
        mismatches = 0

        for addr in sample:
            try:
                node_balance = self.rpc.get_balance(addr, block_number)
                summary = self.queries.get_wallet_summary(addr)
                db_balance = int(summary["native_balance"]) if summary else 0

                if node_balance != db_balance:
                    mismatches += 1
                    logger.error(
                        "balance_mismatch",
                        address=addr,
                        block=block_number,
                        node_balance=str(node_balance),
                        db_balance=str(db_balance),
                        diff=str(node_balance - db_balance),
                    )
                else:
                    logger.debug(
                        "balance_validated",
                        address=addr,
                        balance=str(node_balance),
                    )
            except Exception as e:
                logger.warning(
                    "balance_validation_error",
                    address=addr,
                    error=str(e),
                )

        logger.info(
            "balance_validation_complete",
            block=block_number,
            sample_size=sample_size,
            mismatches=mismatches,
        )
