"""
Checkpoint Manager — tracks and resumes indexing progress.
"""

import structlog
from src.db.queries import Queries
from src.config import Config

logger = structlog.get_logger(__name__)


class CheckpointManager:
    """Reads/writes the indexer checkpoint from ScyllaDB."""

    def __init__(self, queries: Queries):
        self.queries = queries
        self.chain_id = Config.CHAIN_ID

    def get_last_indexed_block(self) -> int | None:
        """
        Returns the last successfully indexed block number,
        or None if the indexer has never run.
        """
        result = self.queries.get_checkpoint(self.chain_id)
        if result is not None:
            logger.info("checkpoint_loaded", last_indexed_block=result)
        else:
            logger.info("checkpoint_not_found", chain_id=self.chain_id)
        return result

    def get_start_block(self) -> int:
        """
        Returns the block number where the indexer should start.
        If a checkpoint exists, returns last_indexed + 1.
        Otherwise returns 0 (or a configurable genesis block).
        """
        last = self.get_last_indexed_block()
        if last is not None:
            start = last + 1
            logger.info("resuming_from_checkpoint", start_block=start)
            return start

        # No checkpoint — start from the beginning (or a configured start block)
        start = int(__import__("os").getenv("INDEXER_START_BLOCK", "0"))
        logger.info("starting_fresh", start_block=start)
        return start
