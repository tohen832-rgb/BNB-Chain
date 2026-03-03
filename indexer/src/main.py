"""
BNB Chain Indexer — Main Entry Point

Polling loop:
  1. Read checkpoint (last indexed block)
  2. Get network head from BSC node
  3. Compute safe head = network_head - CONFIRMATION_BLOCKS
  4. Process blocks from checkpoint+1 to safe_head (in batches)
  5. Write each block atomically to ScyllaDB (with balance updates)
  6. Update checkpoint
  7. Sleep and repeat
"""

import time
import signal
import sys
import structlog

from src.config import Config
from src.rpc_client import RPCClient
from src.block_processor import BlockProcessor
from src.erc20_parser import ERC20Parser
from src.balance_tracker import BalanceTracker
from src.checkpoint import CheckpointManager
from src.db.connection import ScyllaConnection
from src.db.queries import Queries

# ── Structured Logging Setup ────────────────────────────────
structlog.configure(
    processors=[
        structlog.contextvars.merge_contextvars,
        structlog.processors.add_log_level,
        structlog.processors.StackInfoRenderer(),
        structlog.dev.set_exc_info,
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.processors.JSONRenderer(),
    ],
    wrapper_class=structlog.make_filtering_bound_logger(
        structlog.get_level_from_name(Config.LOG_LEVEL)
    ),
    context_class=dict,
    logger_factory=structlog.PrintLoggerFactory(),
    cache_logger_on_first_use=True,
)

logger = structlog.get_logger("indexer")

# ── Graceful Shutdown ────────────────────────────────────────
shutdown_requested = False


def signal_handler(signum, frame):
    global shutdown_requested
    logger.info("shutdown_signal_received", signal=signum)
    shutdown_requested = True


signal.signal(signal.SIGINT, signal_handler)
signal.signal(signal.SIGTERM, signal_handler)


def main():
    """Main indexer loop."""
    logger.info(
        "indexer_starting",
        chain_id=Config.CHAIN_ID,
        chain_name=Config.CHAIN_NAME,
        rpc_url=Config.BSC_RPC_URL,
        confirmation_blocks=Config.CONFIRMATION_BLOCKS,
        batch_size=Config.BATCH_SIZE,
        tracing_enabled=Config.TRACING_ENABLED,
    )

    # ── Initialize connections ───────────────────────────────
    rpc = RPCClient()

    # Wait for node to be reachable
    logger.info("waiting_for_node")
    while not shutdown_requested:
        if rpc.is_connected():
            logger.info("node_connected")
            break
        logger.warning("node_not_ready", url=Config.BSC_RPC_URL)
        time.sleep(5)

    if shutdown_requested:
        return

    # Connect to ScyllaDB
    scylla = ScyllaConnection()
    session = scylla.connect()
    queries = Queries(session)

    # Initialize components
    erc20_parser = ERC20Parser(rpc, queries)
    block_processor = BlockProcessor(rpc, erc20_parser)
    balance_tracker = BalanceTracker(rpc, queries)
    checkpoint_mgr = CheckpointManager(queries)

    # ── Get starting point ───────────────────────────────────
    start_block = checkpoint_mgr.get_start_block()
    current_block = start_block

    logger.info("indexer_ready", start_block=current_block)

    # ── Main Polling Loop ────────────────────────────────────
    while not shutdown_requested:
        try:
            # Get network head
            network_head = rpc.get_block_number()
            safe_head = network_head - Config.CONFIRMATION_BLOCKS

            if current_block > safe_head:
                # We're caught up — wait for new finalized blocks
                lag = network_head - (current_block - 1)
                logger.debug(
                    "indexer_waiting",
                    current=current_block - 1,
                    network_head=network_head,
                    safe_head=safe_head,
                    lag=lag,
                )
                time.sleep(Config.poll_interval_seconds())
                continue

            # Determine batch end
            batch_end = min(safe_head, current_block + Config.BATCH_SIZE - 1)

            logger.info(
                "processing_batch",
                from_block=current_block,
                to_block=batch_end,
                network_head=network_head,
                safe_head=safe_head,
                lag=network_head - current_block,
            )

            # Process each block sequentially (order matters for balances)
            for block_num in range(current_block, batch_end + 1):
                if shutdown_requested:
                    break

                # 1. Parse block data
                result = block_processor.process_block(block_num)

                # 2. Compute balance updates
                wallet_updates, token_balance_updates = balance_tracker.compute_updates(
                    transactions=result["transactions"],
                    token_transfers=result["token_transfers"],
                    internal_txs=result["internal_txs"],
                    block_number=block_num,
                )

                # 3. Atomic write to ScyllaDB
                queries.write_block_batch(
                    block_data=result["block"],
                    transactions=result["transactions"],
                    token_transfers=result["token_transfers"],
                    internal_txs=result["internal_txs"],
                    wallet_updates=wallet_updates,
                    token_balance_updates=token_balance_updates,
                    checkpoint_block=block_num,
                    chain_id=Config.CHAIN_ID,
                )

                # 4. Periodic balance validation
                balance_tracker.maybe_validate(
                    block_num, result["all_addresses"]
                )

                logger.info(
                    "block_indexed",
                    block=block_num,
                    txs=len(result["transactions"]),
                    token_transfers=len(result["token_transfers"]),
                    internal_txs=len(result["internal_txs"]),
                    wallet_updates=len(wallet_updates),
                    token_balance_updates=len(token_balance_updates),
                )

            current_block = batch_end + 1

        except KeyboardInterrupt:
            break
        except Exception as e:
            logger.error(
                "indexer_error",
                block=current_block,
                error=str(e),
                exc_info=True,
            )
            # Back off on error
            time.sleep(5)

    # ── Cleanup ──────────────────────────────────────────────
    logger.info("indexer_shutting_down", last_block=current_block - 1)
    scylla.close()
    logger.info("indexer_stopped")


if __name__ == "__main__":
    main()
