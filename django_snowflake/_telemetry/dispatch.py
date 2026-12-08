"""
Select the telemetry send adapter for the installed snowflake-connector-python.

* 3.x and 4.x: ``LegacyAdapter`` (public ``snowflake.connector.telemetry``).
* 5.x and later: ``UniversalDriverAdapter`` (private client on the connection).

A fresh adapter is returned on every call so no state is shared between
connections.
"""
from typing import Any, Literal

from .adapter import TelemetryAdapter

# First connector major version built on the Universal Driver.
UNIVERSAL_DRIVER_MIN_MAJOR: Literal[5] = 5


def get_connector_major_version() -> int | None:
    """Return the installed connector's major version, or None if unknown."""
    import snowflake.connector

    try:
        return int(str(snowflake.connector.__version__).split('.')[0])
    except (AttributeError, ValueError):
        return None


def get_adapter(connection: Any) -> TelemetryAdapter:
    """Return a fresh telemetry adapter for the given connection."""
    major = get_connector_major_version()
    if major is not None and major < UNIVERSAL_DRIVER_MIN_MAJOR:
        from .legacy import LegacyAdapter

        return LegacyAdapter()
    # Unknown or newer versions are assumed to follow the latest design. The
    # adapter no-ops if the connection doesn't offer the expected client.
    from .universal import UniversalDriverAdapter

    return UniversalDriverAdapter()
