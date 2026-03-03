"""Tests for ERC-20 Transfer event parsing."""

import pytest
from unittest.mock import MagicMock
from datetime import datetime, timezone

from src.erc20_parser import ERC20Parser, TRANSFER_TOPIC


@pytest.fixture
def parser():
    rpc = MagicMock()
    rpc.get_token_decimals.return_value = 18
    rpc.get_token_name.return_value = "Test Token"
    rpc.get_token_symbol.return_value = "TST"
    queries = MagicMock()
    queries.get_token_metadata.return_value = None
    return ERC20Parser(rpc, queries)


def _make_transfer_log(from_addr: str, to_addr: str, value: int, contract: str, log_index: int = 0, tx_hash: str = "0xabc123"):
    """Create a mock ERC-20 Transfer log entry."""
    from_padded = "0x" + from_addr.replace("0x", "").zfill(64)
    to_padded = "0x" + to_addr.replace("0x", "").zfill(64)
    value_hex = "0x" + hex(value)[2:].zfill(64)
    return {
        "address": contract,
        "topics": [TRANSFER_TOPIC, from_padded, to_padded],
        "data": value_hex,
        "logIndex": log_index,
        "transactionHash": tx_hash,
    }


class TestERC20Parser:
    def test_parse_valid_transfer(self, parser):
        logs = [_make_transfer_log(
            from_addr="0x1111111111111111111111111111111111111111",
            to_addr="0x2222222222222222222222222222222222222222",
            value=1000000000000000000,  # 1 token
            contract="0xaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
        )]
        ts = datetime(2024, 1, 1, tzinfo=timezone.utc)
        result = parser.parse_logs(logs, block_number=100, block_timestamp=ts)

        assert len(result) == 1
        transfer = result[0]
        assert transfer["block_number"] == 100
        assert transfer["from_address"] == "0x1111111111111111111111111111111111111111"
        assert transfer["to_address"] == "0x2222222222222222222222222222222222222222"
        assert transfer["value"] == "1000000000000000000"
        assert transfer["token_contract"] == "0xaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
        assert transfer["decimals"] == 18

    def test_ignore_non_transfer_events(self, parser):
        logs = [{
            "address": "0xaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
            "topics": ["0x0000000000000000000000000000000000000000000000000000000000000001"],
            "data": "0x",
            "logIndex": 0,
            "transactionHash": "0xabc",
        }]
        ts = datetime(2024, 1, 1, tzinfo=timezone.utc)
        result = parser.parse_logs(logs, block_number=100, block_timestamp=ts)
        assert len(result) == 0

    def test_skip_logs_with_too_few_topics(self, parser):
        logs = [{
            "address": "0xaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
            "topics": [TRANSFER_TOPIC],
            "data": "0x",
            "logIndex": 0,
            "transactionHash": "0xabc",
        }]
        ts = datetime(2024, 1, 1, tzinfo=timezone.utc)
        result = parser.parse_logs(logs, block_number=100, block_timestamp=ts)
        assert len(result) == 0

    def test_multiple_transfers_in_one_block(self, parser):
        logs = [
            _make_transfer_log("0x" + "1" * 40, "0x" + "2" * 40, 100, "0x" + "a" * 40, log_index=0),
            _make_transfer_log("0x" + "3" * 40, "0x" + "4" * 40, 200, "0x" + "b" * 40, log_index=1),
        ]
        ts = datetime(2024, 1, 1, tzinfo=timezone.utc)
        result = parser.parse_logs(logs, block_number=100, block_timestamp=ts)
        assert len(result) == 2
        assert result[0]["value"] == "100"
        assert result[1]["value"] == "200"
