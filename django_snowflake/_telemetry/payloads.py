"""
Build telemetry payloads (the "gather" step).

Nothing here touches the connector's telemetry API, so building a payload is
independent of how it is sent.
"""
import os
from typing import Any

import django

from .. import __version__
from ..utils import ENV_SNOWFLAKE_SERVICE_NAME

# Connection options whose values are safe to record (not PII, low
# cardinality). Any other option is recorded by key name only.
TELEMETRY_SAFE_VALUE_OPTIONS = frozenset({
    'arrow_number_to_decimal',
    'autocommit',
    'client_prefetch_threads',
    'client_session_keep_alive',
    'client_store_temporary_credential',
    'disable_request_pooling',
    'interpolate_empty_sequences',
    'login_timeout',
    'network_timeout',
    'numpy',
    'ocsp_fail_open',
    'paramstyle',
    'protocol',
    'validate_default_parameters',
})

# Credential and authentication-method options. They are left out entirely
# (neither the value nor the key name is recorded) because even which option
# is present reveals the authentication method a customer uses, and that is
# already known server-side from the login request. Names follow
# snowflake.connector.connect() parameters.
TELEMETRY_CREDENTIAL_OPTIONS = frozenset({
    # Secrets.
    'master_token',
    'oauth_client_secret',
    'passcode',
    'password',
    'password_callback',
    'private_key',
    'private_key_file',
    'private_key_file_pwd',
    'private_key_passphrase',
    'proxy_password',
    'session_token',
    'token',
    'token_file_path',
    # Authentication-method selectors and configuration.
    'auth_class',
    'authenticator',
    'client_request_mfa_token',
    'consent_cache_id_token',
    'oauth_authorization_url',
    'oauth_client_id',
    'oauth_credentials_in_body',
    'oauth_disable_pkce',
    'oauth_enable_refresh_tokens',
    'oauth_enable_single_use_refresh_tokens',
    'oauth_redirect_uri',
    'oauth_scope',
    'oauth_socket_uri',
    'oauth_token_request_url',
    'passcode_in_password',
    'workload_identity_entra_resource',
    'workload_identity_impersonation_path',
    'workload_identity_provider',
})


def _safe_value(value: Any) -> Any:
    """Coerce an allow-listed option value to a JSON-friendly primitive."""
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    return str(value)


def build_new_connection_payload(settings_dict: dict[str, Any]) -> dict[str, Any]:
    """
    Build the payload of the NEW_CONNECTION event from a DATABASES entry.

    The payload contains no credentials, identifiers (account, user, warehouse,
    database, schema, host), or option values other than the allow-listed ones.
    """
    options = settings_dict.get('OPTIONS') or {}
    return {
        'versions': {
            'django': django.get_version(),
            'django_snowflake': __version__,
        },
        'database_settings': {
            'atomic_requests': bool(settings_dict.get('ATOMIC_REQUESTS')),
            'autocommit': bool(settings_dict.get('AUTOCOMMIT', True)),
            'conn_health_checks': bool(settings_dict.get('CONN_HEALTH_CHECKS')),
            # None means persistent connections and 0 means a connection per
            # request, so the value is kept as is.
            'conn_max_age': settings_dict.get('CONN_MAX_AGE'),
            'running_in_spcs': bool(os.environ.get(ENV_SNOWFLAKE_SERVICE_NAME)),
        },
        'connection_parameters': {
            'provided_keys': sorted(
                key for key in options if key not in TELEMETRY_CREDENTIAL_OPTIONS
            ),
            'values': {
                key: _safe_value(options[key])
                for key in sorted(TELEMETRY_SAFE_VALUE_OPTIONS)
                if key in options
            },
        },
    }
