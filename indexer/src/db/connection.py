"""
ScyllaDB Connection — manages cluster connection and session lifecycle.
"""

import time
import structlog
from cassandra.cluster import Cluster
from cassandra.policies import DCAwareRoundRobinPolicy
from cassandra.query import ConsistencyLevel

from src.config import Config

logger = structlog.get_logger(__name__)


class ScyllaConnection:
    """Manages a ScyllaDB Cluster + Session with retry on startup."""

    def __init__(self):
        self.cluster: Cluster | None = None
        self.session = None

    def connect(self, max_retries: int = 30, retry_interval: float = 5.0):
        """
        Connect to ScyllaDB with retries.
        Blocks until a connection is established or max_retries exceeded.
        """
        for attempt in range(1, max_retries + 1):
            try:
                logger.info(
                    "scylla_connecting",
                    hosts=Config.SCYLLA_HOSTS,
                    port=Config.SCYLLA_PORT,
                    attempt=attempt,
                )
                self.cluster = Cluster(
                    contact_points=Config.SCYLLA_HOSTS,
                    port=Config.SCYLLA_PORT,
                    load_balancing_policy=DCAwareRoundRobinPolicy(),
                    protocol_version=4,
                )
                self.session = self.cluster.connect()
                self.session.default_consistency_level = ConsistencyLevel.LOCAL_QUORUM

                # Set keyspace
                self.session.set_keyspace(Config.SCYLLA_KEYSPACE)

                logger.info("scylla_connected", keyspace=Config.SCYLLA_KEYSPACE)
                return self.session

            except Exception as e:
                logger.warning(
                    "scylla_connection_failed",
                    attempt=attempt,
                    max_retries=max_retries,
                    error=str(e),
                )
                if attempt == max_retries:
                    logger.error("scylla_connection_exhausted")
                    raise
                time.sleep(retry_interval)

    def close(self):
        """Gracefully close the connection."""
        if self.session:
            self.session.shutdown()
        if self.cluster:
            self.cluster.shutdown()
        logger.info("scylla_disconnected")

    def get_session(self):
        """Return the active session, connecting if needed."""
        if self.session is None:
            self.connect()
        return self.session
