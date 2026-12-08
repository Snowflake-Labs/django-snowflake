"""
Telemetry send adapter for snowflake-connector-python 3.x and 4.x.

These connectors expose the public ``snowflake.connector.telemetry`` module.
``TelemetryClient`` queues ``TelemetryData`` entries in a client-side batch
and ``send_batch()`` posts the batch to ``/telemetry/send`` through the
connection's REST handle. The adapter uses its own client rather than the
connection's private ``_telemetry`` client so it doesn't depend on private
attributes and doesn't interleave with the connector's own batch.
"""
from time import time as time_in_seconds
from typing import Any

from .adapter import build_message


class LegacyAdapter:
    def __init__(self):
        self._client = None

    def _get_client(self, connection):
        if self._client is None:
            from snowflake.connector.telemetry import TelemetryClient

            rest = connection.rest
            if rest is None:
                # The connection was closed or isn't established.
                return None
            self._client = TelemetryClient(rest=rest)
        return self._client

    def register(self, event_type: str, value: dict[str, Any], *, connection: Any) -> None:
        from snowflake.connector.telemetry import TelemetryData

        client = self._get_client(connection)
        if client is None:
            return
        client.add_log_to_batch(
            TelemetryData.from_telemetry_data_dict(
                from_dict=build_message(event_type, value),
                timestamp=int(time_in_seconds() * 1000),
                connection=connection,
            )
        )

    def flush(self, *, connection: Any) -> None:
        if self._client is not None:
            self._client.send_batch()

    def is_enabled(self, *, connection: Any) -> bool:
        # Combines the client-side flag with the server's
        # CLIENT_TELEMETRY_ENABLED parameter.
        return bool(getattr(connection, 'telemetry_enabled', True))
