"""
RPC Client — Web3 wrapper with retry / exponential backoff.
Single source of truth for all blockchain interactions.
"""

import structlog
from web3 import Web3
from web3.middleware import ExtraDataToPOAMiddleware
from tenacity import (
    retry,
    stop_after_attempt,
    wait_exponential,
    retry_if_exception_type,
    before_sleep_log,
)
import logging

from src.config import Config

logger = structlog.get_logger(__name__)

# Retry decorator for all RPC calls
rpc_retry = retry(
    stop=stop_after_attempt(5),
    wait=wait_exponential(multiplier=1, min=1, max=30),
    retry=retry_if_exception_type((Exception,)),
    before_sleep=before_sleep_log(logging.getLogger(__name__), logging.WARNING),
    reraise=True,
)


class RPCClient:
    """Wraps Web3.py with retry logic and BSC-specific middleware."""

    def __init__(self, rpc_url: str | None = None):
        self.rpc_url = rpc_url or Config.BSC_RPC_URL
        self.w3 = Web3(Web3.HTTPProvider(
            self.rpc_url,
            request_kwargs={"timeout": 30},
        ))
        # BSC is a PoA chain — inject middleware to handle extraData > 32 bytes
        self.w3.middleware_onion.inject(ExtraDataToPOAMiddleware, layer=0)
        logger.info("rpc_client_initialized", rpc_url=self.rpc_url)

    # ── Health ───────────────────────────────────────────────

    def is_connected(self) -> bool:
        try:
            return self.w3.is_connected()
        except Exception:
            return False

    # ── Block Methods ────────────────────────────────────────

    @rpc_retry
    def get_block_number(self) -> int:
        """Get the latest block number (network head)."""
        return self.w3.eth.block_number

    @rpc_retry
    def get_block_with_txs(self, block_number: int) -> dict:
        """Fetch a full block with embedded transaction objects."""
        block = self.w3.eth.get_block(block_number, full_transactions=True)
        return dict(block)

    @rpc_retry
    def get_transaction_receipt(self, tx_hash: str) -> dict:
        """Fetch the receipt for a transaction (logs, status, gas used)."""
        receipt = self.w3.eth.get_transaction_receipt(tx_hash)
        return dict(receipt)

    # ── Balance ──────────────────────────────────────────────

    @rpc_retry
    def get_balance(self, address: str, block_number: int | str = "latest") -> int:
        """Get native BNB balance at a given block."""
        checksum = Web3.to_checksum_address(address)
        return self.w3.eth.get_balance(checksum, block_identifier=block_number)

    # ── Token Metadata ───────────────────────────────────────

    @rpc_retry
    def get_token_decimals(self, contract_address: str) -> int:
        """Call decimals() on an ERC-20 contract. Defaults to 18."""
        try:
            checksum = Web3.to_checksum_address(contract_address)
            # decimals() selector = 0x313ce567
            result = self.w3.eth.call({
                "to": checksum,
                "data": "0x313ce567",
            })
            return int(result.hex(), 16)
        except Exception:
            logger.warning("token_decimals_fallback", contract=contract_address)
            return 18

    @rpc_retry
    def get_token_symbol(self, contract_address: str) -> str:
        """Call symbol() on an ERC-20 contract."""
        try:
            checksum = Web3.to_checksum_address(contract_address)
            # symbol() selector = 0x95d89b41
            result = self.w3.eth.call({
                "to": checksum,
                "data": "0x95d89b41",
            })
            # ABI decode string
            if len(result) >= 64:
                offset = int(result[:32].hex(), 16)
                length = int(result[offset:offset + 32].hex(), 16)
                return result[offset + 32:offset + 32 + length].decode("utf-8", errors="replace").strip("\x00")
            return result.decode("utf-8", errors="replace").strip("\x00")
        except Exception:
            return "UNKNOWN"

    @rpc_retry
    def get_token_name(self, contract_address: str) -> str:
        """Call name() on an ERC-20 contract."""
        try:
            checksum = Web3.to_checksum_address(contract_address)
            # name() selector = 0x06fdde03
            result = self.w3.eth.call({
                "to": checksum,
                "data": "0x06fdde03",
            })
            if len(result) >= 64:
                offset = int(result[:32].hex(), 16)
                length = int(result[offset:offset + 32].hex(), 16)
                return result[offset + 32:offset + 32 + length].decode("utf-8", errors="replace").strip("\x00")
            return result.decode("utf-8", errors="replace").strip("\x00")
        except Exception:
            return "Unknown Token"

    # ── Tracing (optional) ───────────────────────────────────

    @rpc_retry
    def trace_transaction(self, tx_hash: str) -> dict:
        """
        Call debug_traceTransaction with callTracer.
        Only works when the BSC node has debug API enabled (archive mode).
        """
        result = self.w3.provider.make_request(
            "debug_traceTransaction",
            [tx_hash, {"tracer": "callTracer", "timeout": "120s"}],
        )
        return result.get("result", {})
