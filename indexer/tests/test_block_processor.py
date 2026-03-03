"""Tests for block processor."""

import pytest
from unittest.mock import MagicMock, patch
from datetime import datetime, timezone

from src.block_processor import BlockProcessor


@pytest.fixture
def processor():
    rpc = MagicMock()
    erc20_parser = MagicMock()
    erc20_parser.parse_logs.return_value = []
    return BlockProcessor(rpc, erc20_parser)


class TestBlockProcessor:
    def test_process_empty_block(self, processor):
        """An empty block should produce zero transactions."""
        processor.rpc.get_block_with_txs.return_value = {
            "hash": "0x" + "a" * 64,
            "parentHash": "0x" + "b" * 64,
            "timestamp": 1700000000,
            "miner": "0x" + "1" * 40,
            "gasUsed": 0,
            "gasLimit": 30000000,
            "baseFeePerGas": 0,
            "transactions": [],
            "size": 1000,
        }

        result = processor.process_block(100)

        assert result["block"]["block_number"] == 100
        assert result["block"]["tx_count"] == 0
        assert len(result["transactions"]) == 0
        assert len(result["token_transfers"]) == 0
        assert len(result["internal_txs"]) == 0

    def test_process_block_with_transaction(self, processor):
        """A block with one transaction should produce one parsed tx."""
        processor.rpc.get_block_with_txs.return_value = {
            "hash": "0x" + "a" * 64,
            "parentHash": "0x" + "b" * 64,
            "timestamp": 1700000000,
            "miner": "0x" + "1" * 40,
            "gasUsed": 21000,
            "gasLimit": 30000000,
            "baseFeePerGas": 0,
            "transactions": [{
                "hash": "0x" + "c" * 64,
                "from": "0x" + "2" * 40,
                "to": "0x" + "3" * 40,
                "value": 1000000000000000000,
                "gasPrice": 5000000000,
                "input": "0x",
                "nonce": 42,
            }],
            "size": 1500,
        }
        processor.rpc.get_transaction_receipt.return_value = {
            "gasUsed": 21000,
            "status": 1,
            "logs": [],
        }

        result = processor.process_block(100)

        assert result["block"]["tx_count"] == 1
        assert len(result["transactions"]) == 1

        tx = result["transactions"][0]
        assert tx["tx_index"] == 0
        assert tx["from_address"] == ("0x" + "2" * 40).lower()
        assert tx["to_address"] == ("0x" + "3" * 40).lower()
        assert tx["value"] == "1000000000000000000"
        assert tx["gas_used"] == 21000
        assert tx["status"] is True

    def test_all_addresses_collected(self, processor):
        """All unique addresses from txs should be in all_addresses."""
        processor.rpc.get_block_with_txs.return_value = {
            "hash": "0x" + "a" * 64,
            "parentHash": "0x" + "b" * 64,
            "timestamp": 1700000000,
            "miner": "0x" + "1" * 40,
            "gasUsed": 42000,
            "gasLimit": 30000000,
            "baseFeePerGas": 0,
            "transactions": [
                {"hash": "0xaa" + "0" * 62, "from": "0x" + "2" * 40, "to": "0x" + "3" * 40,
                 "value": 100, "gasPrice": 1, "input": "0x", "nonce": 0},
                {"hash": "0xbb" + "0" * 62, "from": "0x" + "2" * 40, "to": "0x" + "4" * 40,
                 "value": 200, "gasPrice": 1, "input": "0x", "nonce": 1},
            ],
            "size": 2000,
        }
        processor.rpc.get_transaction_receipt.return_value = {
            "gasUsed": 21000, "status": 1, "logs": [],
        }

        result = processor.process_block(100)

        addrs = set(result["all_addresses"])
        assert ("0x" + "2" * 40).lower() in addrs
        assert ("0x" + "3" * 40).lower() in addrs
        assert ("0x" + "4" * 40).lower() in addrs
