"""
Trace Parser — extracts internal transactions from debug_traceTransaction.
Only used when TRACING_ENABLED is True.
"""

import structlog

logger = structlog.get_logger(__name__)


class TraceParser:
    """Parses callTracer output to extract internal value transfers."""

    @staticmethod
    def parse_trace(
        trace: dict,
        tx_hash: str,
        block_number: int,
        block_timestamp,
    ) -> list[dict]:
        """
        Recursively walk the call tree from debug_traceTransaction callTracer.

        Returns a list of internal transaction dicts:
        {
            block_number, tx_hash, trace_index, from_address, to_address,
            value, call_type, gas_used, error, timestamp
        }
        """
        internal_txs = []
        trace_index = [0]  # Mutable counter for recursive walk

        def _walk(node: dict, depth: int = 0):
            call_type = node.get("type", "").lower()
            from_addr = (node.get("from") or "").lower()
            to_addr = (node.get("to") or "").lower()
            value_hex = node.get("value", "0x0")
            gas_used_hex = node.get("gasUsed", "0x0")
            error = node.get("error", "")

            # Parse hex values
            try:
                value = int(value_hex, 16) if isinstance(value_hex, str) else int(value_hex)
            except (ValueError, TypeError):
                value = 0

            try:
                gas_used = int(gas_used_hex, 16) if isinstance(gas_used_hex, str) else int(gas_used_hex)
            except (ValueError, TypeError):
                gas_used = 0

            # Only record internal txs at depth > 0 (depth 0 is the outer tx)
            # or if value > 0 at any depth
            if depth > 0 and (value > 0 or call_type in ("create", "create2")):
                internal_txs.append({
                    "block_number": block_number,
                    "tx_hash": tx_hash.lower(),
                    "trace_index": trace_index[0],
                    "from_address": from_addr,
                    "to_address": to_addr,
                    "value": str(value),
                    "call_type": call_type,
                    "gas_used": gas_used,
                    "error": error,
                    "timestamp": block_timestamp,
                })
                trace_index[0] += 1

            # Recurse into sub-calls
            for child in node.get("calls", []):
                _walk(child, depth + 1)

        try:
            _walk(trace)
        except Exception as e:
            logger.warning(
                "trace_parse_error",
                tx_hash=tx_hash,
                block=block_number,
                error=str(e),
            )

        return internal_txs
