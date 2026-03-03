"""
Block Processor — fetches blocks from the node, parses transactions,
receipts, logs (ERC-20 transfers), and optional internal traces.
"""

import time
import structlog
from datetime import datetime, timezone

from src.rpc_client import RPCClient
from src.erc20_parser import ERC20Parser
from src.trace_parser import TraceParser
from src.config import Config

logger = structlog.get_logger(__name__)


class BlockProcessor:
    """
    Fetches and processes a single block into structured data
    ready for database insertion.
    """

    def __init__(self, rpc_client: RPCClient, erc20_parser: ERC20Parser):
        self.rpc = rpc_client
        self.erc20_parser = erc20_parser

    def process_block(self, block_number: int) -> dict:
        """
        Fully process a single block:
          1. Fetch block with transactions
          2. Fetch all transaction receipts
          3. Parse normal transactions
          4. Parse ERC-20 Transfer events from logs
          5. Optionally trace internal transactions

        Returns:
        {
            "block": {...},
            "transactions": [...],
            "token_transfers": [...],
            "internal_txs": [...],
            "all_addresses": set(),
        }
        """
        start_time = time.monotonic()

        # ── 1. Fetch block ───────────────────────────────────
        raw_block = self.rpc.get_block_with_txs(block_number)

        block_timestamp = self._parse_timestamp(raw_block.get("timestamp", 0))

        block_data = {
            "block_number": block_number,
            "block_hash": self._to_hex(raw_block.get("hash", "")),
            "parent_hash": self._to_hex(raw_block.get("parentHash", "")),
            "timestamp": block_timestamp,
            "miner": self._to_addr(raw_block.get("miner", "")),
            "gas_used": self._to_int(raw_block.get("gasUsed", 0)),
            "gas_limit": self._to_int(raw_block.get("gasLimit", 0)),
            "base_fee": str(self._to_int(raw_block.get("baseFeePerGas", 0))),
            "tx_count": len(raw_block.get("transactions", [])),
            "size": self._to_int(raw_block.get("size", 0)),
        }

        raw_txs = raw_block.get("transactions", [])

        # ── 2. Process transactions & receipts ───────────────
        transactions = []
        all_logs = []
        all_addresses = set()
        tx_hashes = []

        for idx, raw_tx in enumerate(raw_txs):
            tx_hash = self._to_hex(raw_tx.get("hash", ""))
            from_addr = self._to_addr(raw_tx.get("from", ""))
            to_addr = self._to_addr(raw_tx.get("to", "") or "")

            # Fetch receipt
            try:
                receipt = self.rpc.get_transaction_receipt(tx_hash)
            except Exception as e:
                logger.warning(
                    "receipt_fetch_failed",
                    tx_hash=tx_hash,
                    block=block_number,
                    error=str(e),
                )
                receipt = {}

            gas_used = self._to_int(receipt.get("gasUsed", 0))
            status = receipt.get("status", 1) == 1
            logs = receipt.get("logs", [])
            all_logs.extend(logs)

            gas_price = str(self._to_int(raw_tx.get("gasPrice", 0)))
            value = str(self._to_int(raw_tx.get("value", 0)))
            input_data = self._to_hex(raw_tx.get("input", "0x"))
            # Store only method signature (first 10 chars = 0x + 4 bytes)
            if len(input_data) > 10:
                input_sig = input_data[:10]
            else:
                input_sig = input_data

            nonce = self._to_int(raw_tx.get("nonce", 0))

            tx = {
                "block_number": block_number,
                "tx_index": idx,
                "tx_hash": tx_hash.lower(),
                "from_address": from_addr,
                "to_address": to_addr,
                "value": value,
                "gas_price": gas_price,
                "gas_used": gas_used,
                "status": status,
                "input_data": input_sig,
                "nonce": nonce,
                "timestamp": block_timestamp,
            }

            transactions.append(tx)
            tx_hashes.append(tx_hash)

            if from_addr:
                all_addresses.add(from_addr)
            if to_addr:
                all_addresses.add(to_addr)

        # ── 3. Parse ERC-20 transfers from logs ──────────────
        token_transfers = self.erc20_parser.parse_logs(
            all_logs, block_number, block_timestamp
        )

        for tt in token_transfers:
            if tt["from_address"]:
                all_addresses.add(tt["from_address"])
            if tt["to_address"]:
                all_addresses.add(tt["to_address"])

        # ── 4. Optional: trace internal transactions ─────────
        internal_txs = []
        if Config.TRACING_ENABLED:
            for tx_hash in tx_hashes:
                try:
                    trace = self.rpc.trace_transaction(tx_hash)
                    itxs = TraceParser.parse_trace(
                        trace, tx_hash, block_number, block_timestamp
                    )
                    internal_txs.extend(itxs)

                    for itx in itxs:
                        if itx["from_address"]:
                            all_addresses.add(itx["from_address"])
                        if itx["to_address"]:
                            all_addresses.add(itx["to_address"])

                except Exception as e:
                    logger.warning(
                        "trace_failed",
                        tx_hash=tx_hash,
                        block=block_number,
                        error=str(e),
                    )

        elapsed = time.monotonic() - start_time

        logger.info(
            "block_processed",
            block=block_number,
            txs=len(transactions),
            token_transfers=len(token_transfers),
            internal_txs=len(internal_txs),
            addresses=len(all_addresses),
            elapsed_ms=round(elapsed * 1000, 1),
        )

        return {
            "block": block_data,
            "transactions": transactions,
            "token_transfers": token_transfers,
            "internal_txs": internal_txs,
            "all_addresses": list(all_addresses),
        }

    # ═════════════════════════════════════════════════════════
    # HELPERS
    # ═════════════════════════════════════════════════════════

    @staticmethod
    def _to_hex(value) -> str:
        if isinstance(value, bytes):
            return "0x" + value.hex()
        if hasattr(value, "hex"):
            return value.hex() if value.hex().startswith("0x") else "0x" + value.hex()
        return str(value) if value else ""

    @staticmethod
    def _to_addr(value) -> str:
        if not value:
            return ""
        if isinstance(value, bytes):
            return ("0x" + value.hex()).lower()
        return str(value).lower()

    @staticmethod
    def _to_int(value) -> int:
        if isinstance(value, int):
            return value
        if isinstance(value, str):
            if value.startswith("0x"):
                return int(value, 16)
            return int(value) if value else 0
        return 0

    @staticmethod
    def _parse_timestamp(ts) -> datetime:
        if isinstance(ts, int):
            return datetime.fromtimestamp(ts, tz=timezone.utc)
        if isinstance(ts, str):
            return datetime.fromtimestamp(int(ts, 16) if ts.startswith("0x") else int(ts), tz=timezone.utc)
        return datetime.now(tz=timezone.utc)
