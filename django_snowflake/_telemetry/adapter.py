from enum import Enum
from typing import Any, Literal, Protocol, runtime_checkable

# Keys of the telemetry message sent to Snowflake. They match the wire format
# used by other Snowflake derived software (e.g. snowflake-sqlalchemy) so that
# events are comparable.
MESSAGE_KEY_TYPE: Literal['type'] = 'type'
MESSAGE_KEY_VALUE: Literal['value'] = 'value'


class TelemetryEvents(Enum):
    """Events emitted by the django-snowflake telemetry layer."""

    NEW_CONNECTION = 'django_new_connection'


def build_message(event_type: str, value: dict[str, Any]) -> dict[str, Any]:
    """Build the connector-agnostic telemetry message for an event."""
    return {MESSAGE_KEY_TYPE: event_type, MESSAGE_KEY_VALUE: value}


@runtime_checkable
class TelemetryAdapter(Protocol):
    """
    Connector-version-agnostic telemetry sending contract.

    ``register`` queues an event and ``flush`` sends the queued events. This
    split keeps gathering the payload (``payloads``) independent of the
    version-specific way it is sent (``legacy`` and ``universal``).
    """

    def register(self, event_type: str, value: dict[str, Any], *, connection: Any) -> None:
        """Queue a telemetry event for the given connection."""
        ...

    def flush(self, *, connection: Any) -> None:
        """Send all queued telemetry events for the given connection."""
        ...

    def is_enabled(self, *, connection: Any) -> bool:
        """Return whether telemetry should be sent for this connection."""
        ...
