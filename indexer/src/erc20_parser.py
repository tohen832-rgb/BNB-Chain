"""
ERC-20 Transfer Event Parser
Detects and decodes Transfer(address,address,uint256) log events.
"""

import structlog
from web3 import Web3
from functools import lru_cache

from src.rpc_client import RPCClient

logger = structlog.get_logger(__name__)

# ERC-20 Transfer event signature: Transfer(address indexed from, address indexed to, uint256 value)
TRANSFER_TOPIC = "0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef"

# Zero address (mint / burn)
ZERO_ADDRESS = "0x0000000000000000000000000000000000000000"


class ERC20Parser:
    """Parses ERC-20 Transfer events from transaction logs."""

    def __init__(self, rpc_client: RPCClient, queries):
        self.rpc = rpc_client
        self.queries = queries
        self._decimals_cache: dict[str, int] = {}
        self._metadata_cache: dict[str, dict] = {}

    def get_token_decimals(self, contract_address: str) -> int:
        """Get decimals for a token, with multi-level caching."""
        addr = contract_address.lower()

        # L1: In-memory cache
        if addr in self._decimals_cache:
            return self._decimals_cache[addr]

        # L2: Database cache
        meta = self.queries.get_token_metadata(addr)
        if meta:
            self._decimals_cache[addr] = meta["decimals"]
            return meta["decimals"]

        # L3: RPC call
        decimals = self.rpc.get_token_decimals(contract_address)
        name = self.rpc.get_token_name(contract_address)
        symbol = self.rpc.get_token_symbol(contract_address)

        # Save to DB and memory cache
        self.queries.save_token_metadata(addr, name, symbol, decimals)
        self._decimals_cache[addr] = decimals
        self._metadata_cache[addr] = {
            "name": name,
            "symbol": symbol,
            "decimals": decimals,
        }

        logger.debug(
            "token_metadata_cached",
            contract=addr,
            name=name,
            symbol=symbol,
            decimals=decimals,
        )
        return decimals

    def parse_logs(
        self,
        logs: list[dict],
        block_number: int,
        block_timestamp,
    ) -> list[dict]:
        """
        Parse all Transfer events from a list of transaction logs.

        Returns a list of dicts ready for DB insertion:
        {
            block_number, log_index, tx_hash, token_contract,
            from_address, to_address, value, decimals, timestamp
        }
        """
        transfers = []

        for log_entry in logs:
            topics = log_entry.get("topics", [])

            # Must have at least 3 topics: event sig, from, to
            if len(topics) < 3:
                continue

            # Check if this is a Transfer event
            topic0 = topics[0]
            if isinstance(topic0, bytes):
                topic0 = "0x" + topic0.hex()
            else:
                topic0 = str(topic0)

            if topic0.lower() != TRANSFER_TOPIC.lower():
                continue

            try:
                # Decode from / to addresses from indexed topics
                from_topic = topics[1]
                to_topic = topics[2]

                if isinstance(from_topic, bytes):
                    from_addr = "0x" + from_topic.hex()[-40:]
                else:
                    from_addr = "0x" + str(from_topic)[-40:]

                if isinstance(to_topic, bytes):
                    to_addr = "0x" + to_topic.hex()[-40:]
                else:
                    to_addr = "0x" + str(to_topic)[-40:]

                from_addr = from_addr.lower()
                to_addr = to_addr.lower()

                # Decode value from data field
                data = log_entry.get("data", "0x")
                if isinstance(data, bytes):
                    data = "0x" + data.hex()

                if data and data != "0x":
                    value = int(data, 16)
                else:
                    value = 0

                # Get token contract address
                contract = log_entry.get("address", "")
                if isinstance(contract, bytes):
                    contract = "0x" + contract.hex()
                contract = contract.lower()

                # Get log index
                log_index = log_entry.get("logIndex", 0)
                if isinstance(log_index, str):
                    log_index = int(log_index, 16)

                # Get tx hash
                tx_hash = log_entry.get("transactionHash", "")
                if isinstance(tx_hash, bytes):
                    tx_hash = "0x" + tx_hash.hex()

                # Get decimals
                decimals = self.get_token_decimals(contract)

                transfers.append({
                    "block_number": block_number,
                    "log_index": log_index,
                    "tx_hash": tx_hash.lower(),
                    "token_contract": contract,
                    "from_address": from_addr,
                    "to_address": to_addr,
                    "value": str(value),
                    "decimals": decimals,
                    "timestamp": block_timestamp,
                })

            except Exception as e:
                logger.warning(
                    "erc20_parse_error",
                    block=block_number,
                    error=str(e),
                    log_index=log_entry.get("logIndex"),
                )
                continue

        return transfers
