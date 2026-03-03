"""
Configuration — loads all settings from environment variables.
"""

import os
from dotenv import load_dotenv

load_dotenv()


class Config:
    # ── Chain ────────────────────────────────────────────────
    CHAIN_ID: int = int(os.getenv("CHAIN_ID", "56"))
    CHAIN_NAME: str = os.getenv("CHAIN_NAME", "BNB Smart Chain")

    # ── BSC Node RPC ─────────────────────────────────────────
    BSC_RPC_URL: str = os.getenv("BSC_RPC_URL", "http://bsc-node:8545")

    # ── ScyllaDB ─────────────────────────────────────────────
    SCYLLA_HOSTS: list[str] = os.getenv("SCYLLA_HOSTS", "scylladb").split(",")
    SCYLLA_PORT: int = int(os.getenv("SCYLLA_PORT", "9042"))
    SCYLLA_KEYSPACE: str = os.getenv("SCYLLA_KEYSPACE", "bnb_chain")

    # ── Indexer ──────────────────────────────────────────────
    CONFIRMATION_BLOCKS: int = int(os.getenv("CONFIRMATION_BLOCKS", "15"))
    POLL_INTERVAL_MS: int = int(os.getenv("INDEXER_POLL_INTERVAL_MS", "1000"))
    BATCH_SIZE: int = int(os.getenv("INDEXER_BATCH_SIZE", "5"))

    # ── Tracing ──────────────────────────────────────────────
    TRACING_ENABLED: bool = os.getenv("TRACING_ENABLED", "false").lower() == "true"

    # ── Balance Validation ───────────────────────────────────
    BALANCE_VALIDATION_INTERVAL: int = int(
        os.getenv("BALANCE_VALIDATION_INTERVAL", "1000")
    )
    BALANCE_VALIDATION_SAMPLE_SIZE: int = int(
        os.getenv("BALANCE_VALIDATION_SAMPLE_SIZE", "5")
    )

    # ── Logging ──────────────────────────────────────────────
    LOG_LEVEL: str = os.getenv("LOG_LEVEL", "INFO")

    @classmethod
    def poll_interval_seconds(cls) -> float:
        return cls.POLL_INTERVAL_MS / 1000.0
