"""Tests for incremental balance tracking."""

import pytest
from unittest.mock import MagicMock

from src.balance_tracker import BalanceTracker


@pytest.fixture
def tracker():
    rpc = MagicMock()
    queries = MagicMock()
    # Default: no existing wallet in DB
    queries.get_wallet_summary.return_value = None
    queries.get_token_balance.return_value = None
    return BalanceTracker(rpc, queries)


class TestBalanceTracker:
    def test_simple_bnb_transfer(self, tracker):
        """Sender loses value+gas, receiver gains value."""
        txs = [{
            "from_address": "0xsender",
            "to_address": "0xreceiver",
            "value": "1000000000000000000",  # 1 BNB in wei
            "gas_used": 21000,
            "gas_price": "5000000000",  # 5 Gwei
        }]
        wallet_updates, token_updates = tracker.compute_updates(
            transactions=txs,
            token_transfers=[],
            internal_txs=[],
            block_number=100,
        )

        sender = next(w for w in wallet_updates if w["address"] == "0xsender")
        receiver = next(w for w in wallet_updates if w["address"] == "0xreceiver")

        gas_cost = 21000 * 5000000000
        expected_sender_balance = -(1000000000000000000 + gas_cost)

        assert int(sender["native_balance"]) == expected_sender_balance
        assert sender["total_sent_tx"] == 1
        assert sender["total_received_tx"] == 0

        assert int(receiver["native_balance"]) == 1000000000000000000
        assert receiver["total_received_tx"] == 1
        assert receiver["total_sent_tx"] == 0

    def test_erc20_transfer_updates_token_balances(self, tracker):
        """Token transfers should update token_balances for both sender and receiver."""
        token_transfers = [{
            "from_address": "0xsender",
            "to_address": "0xreceiver",
            "token_contract": "0xtokencontract",
            "value": "500000000000000000",  # 0.5 tokens
            "decimals": 18,
        }]
        wallet_updates, token_updates = tracker.compute_updates(
            transactions=[],
            token_transfers=token_transfers,
            internal_txs=[],
            block_number=200,
        )

        # Check token balance deltas
        sender_token = next(
            t for t in token_updates
            if t["address"] == "0xsender" and t["token_contract"] == "0xtokencontract"
        )
        receiver_token = next(
            t for t in token_updates
            if t["address"] == "0xreceiver" and t["token_contract"] == "0xtokencontract"
        )

        assert int(sender_token["raw_balance"]) == -500000000000000000
        assert int(receiver_token["raw_balance"]) == 500000000000000000

        # Check wallet counters
        sender = next(w for w in wallet_updates if w["address"] == "0xsender")
        receiver = next(w for w in wallet_updates if w["address"] == "0xreceiver")
        assert sender["total_token_transfers"] == 1
        assert receiver["total_token_transfers"] == 1

    def test_internal_tx_updates_native_balance(self, tracker):
        """Internal transactions should adjust native balances."""
        internal_txs = [{
            "from_address": "0xcontract",
            "to_address": "0xuser",
            "value": "2000000000000000000",  # 2 BNB
        }]
        wallet_updates, _ = tracker.compute_updates(
            transactions=[],
            token_transfers=[],
            internal_txs=internal_txs,
            block_number=300,
        )

        contract = next(w for w in wallet_updates if w["address"] == "0xcontract")
        user = next(w for w in wallet_updates if w["address"] == "0xuser")

        assert int(contract["native_balance"]) == -2000000000000000000
        assert contract["total_internal_tx"] == 1
        assert int(user["native_balance"]) == 2000000000000000000
        assert user["total_internal_tx"] == 1

    def test_existing_wallet_balance_accumulates(self, tracker):
        """When a wallet already has a balance in DB, deltas accumulate."""
        tracker.queries.get_wallet_summary.return_value = {
            "address": "0xsender",
            "native_balance": "10000000000000000000",  # 10 BNB existing
            "total_sent_tx": 5,
            "total_received_tx": 2,
            "total_token_transfers": 1,
            "total_internal_tx": 0,
            "last_seen_block": 99,
        }
        txs = [{
            "from_address": "0xsender",
            "to_address": "0xnewuser",
            "value": "1000000000000000000",
            "gas_used": 21000,
            "gas_price": "5000000000",
        }]
        wallet_updates, _ = tracker.compute_updates(
            transactions=txs, token_transfers=[], internal_txs=[], block_number=100,
        )

        sender = next(w for w in wallet_updates if w["address"] == "0xsender")
        gas_cost = 21000 * 5000000000
        expected = 10000000000000000000 - 1000000000000000000 - gas_cost

        assert int(sender["native_balance"]) == expected
        assert sender["total_sent_tx"] == 6  # 5 + 1

    def test_zero_address_is_ignored(self, tracker):
        """The zero address (burn/mint) should not create wallet entries."""
        zero = "0x" + "0" * 40
        txs = [{
            "from_address": zero,
            "to_address": "0xreceiver",
            "value": "1000",
            "gas_used": 21000,
            "gas_price": "5000000000",
        }]
        wallet_updates, _ = tracker.compute_updates(
            transactions=txs, token_transfers=[], internal_txs=[], block_number=100
        )

        addresses = [w["address"] for w in wallet_updates]
        assert zero not in addresses
        assert "0xreceiver" in addresses
