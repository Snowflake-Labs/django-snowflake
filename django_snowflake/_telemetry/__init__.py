"""
Telemetry for django-snowflake.

Gathering the payload (``payloads``) is separate from sending it
(``legacy`` for connector 3.x/4.x and ``universal`` for connector 5.x, chosen
by ``dispatch``). Telemetry is opt-out through the connector's own
``CLIENT_TELEMETRY_ENABLED`` setting and never raises.
"""
import logging
import os
from threading import Lock

from ..utils import ENV_RUNNING_DJANGOS_TEST_SUITE
from .adapter import TelemetryAdapter, TelemetryEvents
from .dispatch import get_adapter
from .payloads import build_new_connection_payload

__all__ = [
    'TelemetryAdapter',
    'TelemetryEvents',
    'build_new_connection_payload',
    'get_adapter',
    'record_new_connection',
]

logger = logging.getLogger('django_snowflake.telemetry')

# Aliases whose NEW_CONNECTION event was already attempted by this process.
# The payload only describes configuration, which doesn't change between
# connections. Django can open a connection per request, and sending the
# event every time would add a network round trip to each of them.
_reported_aliases = set()
_reported_aliases_lock = Lock()


def _claim_alias(alias):
    """Return True the first time it is called for the alias."""
    with _reported_aliases_lock:
        if alias in _reported_aliases:
            return False
        _reported_aliases.add(alias)
        return True


def record_new_connection(alias, settings_dict, connection):
    """
    Send the NEW_CONNECTION event for a new connection, at most once per
    process for each database alias.

    Never raises: a telemetry failure must not break connecting to the database.
    """
    try:
        if os.environ.get(ENV_RUNNING_DJANGOS_TEST_SUITE) == 'true':
            return
        if not _claim_alias(alias):
            return
        adapter = get_adapter(connection)
        if not adapter.is_enabled(connection=connection):
            return
        adapter.register(
            TelemetryEvents.NEW_CONNECTION.value,
            build_new_connection_payload(settings_dict),
            connection=connection,
        )
        adapter.flush(connection=connection)
    except Exception as e:
        logger.debug(
            'Failed to send telemetry data for %s event: %s: %s',
            TelemetryEvents.NEW_CONNECTION.value,
            type(e).__name__,
            e,
        )
