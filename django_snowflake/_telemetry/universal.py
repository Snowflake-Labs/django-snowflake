"""
Telemetry send adapter for snowflake-connector-python 5.x (Universal Driver).

Connector 5.x keeps its telemetry client private. The public
``snowflake.connector.telemetry`` module is a backward-compatibility stub whose
``TelemetryClient`` raises ``NotImplementedError``, and ``connection.rest`` is a
shim that no longer carries telemetry. The real client is reached off a live
connection through the ``_telemetry`` accessor (backed by the
``_telemetry_client`` attribute).

For derived software, that client has an arbitrary-payload channel,
``try_add_log_to_batch`` / ``add_log_to_batch``, which forwards a JSON message
to the native core. The core owns batching and delivery, so there is nothing to
flush on the Python side. This is separate from the connector's own
instrumentation (``send_api_usage`` / ``send_wrapper_error``), which has a fixed
vocabulary.

The client only reads ``.message`` and ``.timestamp`` from the entry it is
given. ``snowflake.connector._common.telemetry.TelemetryData`` is deliberately
not imported because accessing it emits a ``DeprecationWarning``; a small
stand-in is used instead so the send path doesn't depend on that symbol.

If the resolved client lacks the arbitrary-payload API, ``register`` is a no-op.
"""
from time import time as time_in_seconds
from typing import Any, NamedTuple

from .adapter import build_message

# Attributes of a 5.x connection that may hold the telemetry client, in order
# of preference.
_CLIENT_ATTRIBUTES = ('_telemetry', '_telemetry_client')


class _TelemetryPayload(NamedTuple):
    message: dict[str, Any]
    timestamp: int


def _resolve_client(connection: Any) -> Any | None:
    """
    Return the connection's telemetry client, or None if it cannot send
    arbitrary payloads.
    """
    for attr in _CLIENT_ATTRIBUTES:
        client = getattr(connection, attr, None)
        if client is not None and (
            hasattr(client, 'try_add_log_to_batch') or hasattr(client, 'add_log_to_batch')
        ):
            return client
    return None


class UniversalDriverAdapter:
    def register(self, event_type: str, value: dict[str, Any], *, connection: Any) -> None:
        client = _resolve_client(connection)
        if client is None:
            return
        send = getattr(client, 'try_add_log_to_batch', None) or client.add_log_to_batch
        send(_TelemetryPayload(
            message=build_message(event_type, value),
            timestamp=int(time_in_seconds() * 1000),
        ))

    def flush(self, *, connection: Any) -> None:
        # The native core owns batching and delivery.
        return None

    def is_enabled(self, *, connection: Any) -> bool:
        # 5.x connections have no ``telemetry_enabled`` property, so this
        # defaults to enabled. A connector that does expose it is honored.
        return bool(getattr(connection, 'telemetry_enabled', True))
