"""
Unit tests for django-snowflake's telemetry.

They don't need a Snowflake account and run against whichever
snowflake-connector-python (3.x, 4.x or 5.x) is installed: tests that exercise
the real connector telemetry client are skipped on the other series.
"""
import json
import logging
import os
import unittest
from types import SimpleNamespace
from unittest import mock

import django
from django.conf import settings

if not settings.configured:
    settings.configure()
    django.setup()

import snowflake.connector  # noqa: E402

from django_snowflake import __version__  # noqa: E402
from django_snowflake._telemetry import _reported_aliases  # noqa: E402
from django_snowflake._telemetry import (  # noqa: E402
    TelemetryEvents, dispatch, payloads, record_new_connection,
)
from django_snowflake._telemetry.legacy import LegacyAdapter  # noqa: E402
from django_snowflake._telemetry.universal import (  # noqa: E402
    UniversalDriverAdapter,
)
from django_snowflake.utils import (  # noqa: E402
    ENV_RUNNING_DJANGOS_TEST_SUITE, ENV_SNOWFLAKE_SERVICE_NAME,
)

CONNECTOR_MAJOR = dispatch.get_connector_major_version()
IS_UNIVERSAL_DRIVER = CONNECTOR_MAJOR >= dispatch.UNIVERSAL_DRIVER_MIN_MAJOR

SETTINGS_DICT = {
    'NAME': 'db',
    'USER': 'alice',
    'PASSWORD': 'hunter2',
    'ACCOUNT': 'my_account',
    'WAREHOUSE': 'wh',
    'SCHEMA': 'public',
    'CONN_MAX_AGE': 60,
    'OPTIONS': {
        'client_session_keep_alive': True,
        'login_timeout': 30,
        'role': 'SECRET_ROLE',
        'private_key_file': '/path/to/key.p8',
        'authenticator': 'externalbrowser',
    },
}


class RecordingAdapter:
    def __init__(self, enabled=True):
        self.enabled = enabled
        self.registered = []
        self.flushed = 0

    def register(self, event_type, value, *, connection):
        self.registered.append((event_type, value))

    def flush(self, *, connection):
        self.flushed += 1

    def is_enabled(self, *, connection):
        return self.enabled


class TelemetryTestCase(unittest.TestCase):
    def setUp(self):
        _reported_aliases.clear()
        env = mock.patch.dict(os.environ)
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop(ENV_RUNNING_DJANGOS_TEST_SUITE, None)
        os.environ.pop(ENV_SNOWFLAKE_SERVICE_NAME, None)


class DispatchTests(TelemetryTestCase):
    def get_adapter_for_version(self, version):
        with mock.patch.object(snowflake.connector, '__version__', version):
            return dispatch.get_adapter(mock.MagicMock())

    def test_3x_and_4x_use_legacy_adapter(self):
        for version in ('3.6.0', '3.18.1', '4.0.0', '4.8.1'):
            with self.subTest(version=version):
                self.assertIsInstance(self.get_adapter_for_version(version), LegacyAdapter)

    def test_5x_and_later_use_universal_adapter(self):
        for version in ('5.0.0', '5.2.0rc1', '6.0.0'):
            with self.subTest(version=version):
                self.assertIsInstance(self.get_adapter_for_version(version), UniversalDriverAdapter)

    def test_unknown_version_uses_universal_adapter(self):
        self.assertIsInstance(self.get_adapter_for_version('dev'), UniversalDriverAdapter)

    def test_fresh_adapter_per_call(self):
        self.assertIsNot(dispatch.get_adapter(mock.MagicMock()), dispatch.get_adapter(mock.MagicMock()))


class PayloadTests(TelemetryTestCase):
    def test_shape(self):
        payload = payloads.build_new_connection_payload(SETTINGS_DICT)
        self.assertEqual(payload['versions'], {'django': django.get_version(), 'django_snowflake': __version__})
        self.assertEqual(payload['database_settings'], {
            'atomic_requests': False,
            'autocommit': True,
            'conn_health_checks': False,
            'conn_max_age': 60,
            'running_in_spcs': False,
        })
        self.assertEqual(payload['connection_parameters'], {
            'provided_keys': ['client_session_keep_alive', 'login_timeout', 'role'],
            'values': {'client_session_keep_alive': True, 'login_timeout': 30},
        })

    def test_no_pii_or_credentials(self):
        serialized = json.dumps(payloads.build_new_connection_payload(SETTINGS_DICT))
        for secret in (
            'alice', 'hunter2', 'my_account', 'wh', 'public', 'SECRET_ROLE', 'key.p8',
            'externalbrowser', 'private_key_file', 'authenticator', 'password',
        ):
            with self.subTest(secret=secret):
                # 'wh' and 'public' are too short to be unique; check them as
                # whole JSON strings instead.
                needle = '"%s"' % secret if secret in ('wh', 'public') else secret
                self.assertNotIn(needle, serialized)

    def test_every_credential_option_is_dropped(self):
        options = dict.fromkeys(payloads.TELEMETRY_CREDENTIAL_OPTIONS, 'x')
        payload = payloads.build_new_connection_payload({'OPTIONS': options})
        self.assertEqual(payload['connection_parameters'], {'provided_keys': [], 'values': {}})

    def test_non_primitive_safe_values_are_stringified(self):
        payload = payloads.build_new_connection_payload({'OPTIONS': {'paramstyle': object}})
        self.assertEqual(payload['connection_parameters']['values']['paramstyle'], str(object))

    def test_defaults_when_settings_missing(self):
        payload = payloads.build_new_connection_payload({})
        self.assertIsNone(payload['database_settings']['conn_max_age'])
        self.assertEqual(payload['connection_parameters']['provided_keys'], [])

    def test_persistent_connections_are_recorded_as_none(self):
        payload = payloads.build_new_connection_payload({'CONN_MAX_AGE': None})
        self.assertIsNone(payload['database_settings']['conn_max_age'])

    def test_running_in_spcs(self):
        os.environ[ENV_SNOWFLAKE_SERVICE_NAME] = 'svc'
        payload = payloads.build_new_connection_payload({})
        self.assertTrue(payload['database_settings']['running_in_spcs'])

    def test_json_serializable(self):
        json.dumps(payloads.build_new_connection_payload(SETTINGS_DICT))


class RecordNewConnectionTests(TelemetryTestCase):
    def record(self, adapter, alias='default', connection=None):
        with mock.patch('django_snowflake._telemetry.get_adapter', return_value=adapter):
            record_new_connection(alias, SETTINGS_DICT, connection or mock.MagicMock())

    def test_registers_event_then_flushes(self):
        adapter = RecordingAdapter()
        self.record(adapter)
        self.assertEqual(
            adapter.registered,
            [(TelemetryEvents.NEW_CONNECTION.value, payloads.build_new_connection_payload(SETTINGS_DICT))],
        )
        self.assertEqual(adapter.flushed, 1)

    def test_nothing_sent_when_disabled(self):
        adapter = RecordingAdapter(enabled=False)
        self.record(adapter)
        self.assertEqual(adapter.registered, [])
        self.assertEqual(adapter.flushed, 0)

    def test_sent_once_per_alias(self):
        adapter = RecordingAdapter()
        self.record(adapter)
        self.record(adapter)
        self.record(adapter, alias='other')
        self.assertEqual(adapter.flushed, 2)

    def test_skipped_in_django_test_suite(self):
        os.environ[ENV_RUNNING_DJANGOS_TEST_SUITE] = 'true'
        adapter = RecordingAdapter()
        self.record(adapter)
        self.assertEqual(adapter.registered, [])

    def test_failure_is_swallowed_and_logged(self):
        adapter = RecordingAdapter()
        adapter.register = mock.Mock(side_effect=RuntimeError('boom'))
        with self.assertLogs('django_snowflake.telemetry', level=logging.DEBUG) as logs:
            self.record(adapter)
        self.assertIn('Failed to send telemetry data', logs.output[0])
        self.assertIn('boom', logs.output[0])

    def test_adapter_selection_failure_is_swallowed(self):
        with mock.patch('django_snowflake._telemetry.get_adapter', side_effect=ImportError):
            record_new_connection('default', SETTINGS_DICT, mock.MagicMock())


APPLICATION = 'Django_SnowflakeConnector_test'


class FakeRest:
    def __init__(self):
        self.requests = []

    def request(self, url, body=None, **kwargs):
        self.requests.append((url, body))
        return {'success': True}


@unittest.skipIf(IS_UNIVERSAL_DRIVER, 'Requires connector 3.x or 4.x.')
class LegacyAdapterTests(TelemetryTestCase):
    """Run against the real 3.x/4.x TelemetryClient with a fake REST handle."""

    def test_sends_one_batch_with_expected_message(self):
        rest = FakeRest()
        connection = SimpleNamespace(rest=rest, application=APPLICATION, telemetry_enabled=True)
        adapter = LegacyAdapter()
        adapter.register('django_new_connection', {'a': 1}, connection=connection)
        # Queued but not sent until flushed.
        self.assertEqual(rest.requests, [])
        adapter.flush(connection=connection)

        self.assertEqual(len(rest.requests), 1)
        url, body = rest.requests[0]
        self.assertEqual(url, '/telemetry/send')
        [log] = body['logs']
        self.assertEqual(log['message']['type'], 'django_new_connection')
        self.assertEqual(log['message']['value'], {'a': 1})
        # Connector-populated driver identification is still present.
        self.assertEqual(log['message']['source'], APPLICATION)
        json.dumps(body)

    def test_flush_without_register_sends_nothing(self):
        rest = FakeRest()
        LegacyAdapter().flush(connection=SimpleNamespace(rest=rest))
        self.assertEqual(rest.requests, [])

    def test_closed_connection_is_a_noop(self):
        adapter = LegacyAdapter()
        connection = SimpleNamespace(rest=None)
        adapter.register('evt', {}, connection=connection)
        adapter.flush(connection=connection)

    def test_is_enabled_reads_connection_property(self):
        adapter = LegacyAdapter()
        self.assertFalse(adapter.is_enabled(connection=SimpleNamespace(telemetry_enabled=False)))
        self.assertTrue(adapter.is_enabled(connection=SimpleNamespace(telemetry_enabled=True)))

    def test_end_to_end(self):
        rest = FakeRest()
        connection = SimpleNamespace(rest=rest, application=APPLICATION, telemetry_enabled=True)
        record_new_connection('default', SETTINGS_DICT, connection)
        [(url, body)] = rest.requests
        self.assertEqual(url, '/telemetry/send')
        [log] = body['logs']
        self.assertEqual(log['message']['type'], TelemetryEvents.NEW_CONNECTION.value)
        self.assertEqual(log['message']['value'], payloads.build_new_connection_payload(SETTINGS_DICT))

    def test_disabled_connection_sends_nothing(self):
        rest = FakeRest()
        connection = SimpleNamespace(rest=rest, application=APPLICATION, telemetry_enabled=False)
        record_new_connection('default', SETTINGS_DICT, connection)
        self.assertEqual(rest.requests, [])


class FakeUniversalClient:
    def __init__(self):
        self.sent = []

    def try_add_log_to_batch(self, telemetry_data):
        self.sent.append(telemetry_data)


class UniversalDriverAdapterTests(TelemetryTestCase):
    def test_sends_message_via_client(self):
        client = FakeUniversalClient()
        connection = SimpleNamespace(_telemetry=client)
        adapter = UniversalDriverAdapter()
        adapter.register('django_new_connection', {'a': 1}, connection=connection)
        [entry] = client.sent
        self.assertEqual(entry.message, {'type': 'django_new_connection', 'value': {'a': 1}})
        self.assertIsInstance(entry.timestamp, int)
        # The native core owns delivery.
        self.assertIsNone(adapter.flush(connection=connection))

    def test_prefers_add_log_to_batch_fallback_when_try_variant_missing(self):
        sent = []
        client = SimpleNamespace(add_log_to_batch=sent.append)
        UniversalDriverAdapter().register('evt', {}, connection=SimpleNamespace(_telemetry=client))
        self.assertEqual(len(sent), 1)

    def test_prefers_telemetry_accessor_over_telemetry_client(self):
        preferred, fallback = FakeUniversalClient(), FakeUniversalClient()
        connection = SimpleNamespace(_telemetry=preferred, _telemetry_client=fallback)
        UniversalDriverAdapter().register('evt', {}, connection=connection)
        self.assertEqual((len(preferred.sent), len(fallback.sent)), (1, 0))

    def test_falls_back_to_telemetry_client_attribute(self):
        client = FakeUniversalClient()
        UniversalDriverAdapter().register('evt', {}, connection=SimpleNamespace(_telemetry_client=client))
        self.assertEqual(len(client.sent), 1)

    def test_noop_when_client_lacks_payload_api(self):
        client = SimpleNamespace(send_api_usage=mock.Mock())
        UniversalDriverAdapter().register('evt', {}, connection=SimpleNamespace(_telemetry=client))
        client.send_api_usage.assert_not_called()

    def test_noop_without_client(self):
        UniversalDriverAdapter().register('evt', {}, connection=SimpleNamespace())

    def test_enabled_by_default(self):
        adapter = UniversalDriverAdapter()
        self.assertTrue(adapter.is_enabled(connection=SimpleNamespace()))
        self.assertFalse(adapter.is_enabled(connection=SimpleNamespace(telemetry_enabled=False)))

    @unittest.skipUnless(IS_UNIVERSAL_DRIVER, 'Requires connector 5.x.')
    def test_real_client_forwards_json_to_core(self):
        """Run against the real 5.x TelemetryClient with the core patched."""
        from snowflake.connector._common.telemetry import TelemetryClient

        client = TelemetryClient(conn_handle=mock.sentinel.handle)
        connection = SimpleNamespace(_telemetry=client)
        with mock.patch('snowflake.connector._common.telemetry.core_driver') as core_driver:
            record_new_connection('default', SETTINGS_DICT, connection)
        core_driver.telemetry_send_log.assert_called_once()
        kwargs = core_driver.telemetry_send_log.call_args.kwargs
        self.assertIs(kwargs['conn_handle'], mock.sentinel.handle)
        self.assertEqual(
            json.loads(kwargs['message_json']),
            {
                'type': TelemetryEvents.NEW_CONNECTION.value,
                'value': payloads.build_new_connection_payload(SETTINGS_DICT),
            },
        )
        self.assertIsInstance(kwargs['timestamp_ms'], int)

    @unittest.skipUnless(IS_UNIVERSAL_DRIVER, 'Requires connector 5.x.')
    def test_real_client_failure_is_swallowed(self):
        from snowflake.connector._common.telemetry import TelemetryClient

        client = TelemetryClient(conn_handle=mock.sentinel.handle)
        connection = SimpleNamespace(_telemetry=client)
        with mock.patch('snowflake.connector._common.telemetry.core_driver') as core_driver:
            core_driver.telemetry_send_log.side_effect = RuntimeError('rpc down')
            record_new_connection('default', SETTINGS_DICT, connection)

    @unittest.skipUnless(IS_UNIVERSAL_DRIVER, 'Requires connector 5.x.')
    def test_no_deprecation_warnings(self):
        import warnings

        from snowflake.connector._common.telemetry import TelemetryClient

        client = TelemetryClient(conn_handle=mock.sentinel.handle)
        with mock.patch('snowflake.connector._common.telemetry.core_driver'):
            with warnings.catch_warnings():
                warnings.simplefilter('error')
                UniversalDriverAdapter().register(
                    'evt', {}, connection=SimpleNamespace(_telemetry=client),
                )


class DatabaseWrapperTests(TelemetryTestCase):
    def get_wrapper(self):
        from django_snowflake.base import DatabaseWrapper
        settings_dict = dict(SETTINGS_DICT, ATOMIC_REQUESTS=False, AUTOCOMMIT=True, TIME_ZONE=None)
        return DatabaseWrapper(settings_dict, alias='x')

    def test_get_new_connection_records_telemetry_and_returns_connection(self):
        wrapper = self.get_wrapper()
        connection = mock.MagicMock()
        with mock.patch('django_snowflake.base.Database.connect', return_value=connection) as connect, \
                mock.patch('django_snowflake.base.record_new_connection') as record:
            result = wrapper.get_new_connection({'user': 'u'})
        connect.assert_called_once_with(user='u')
        self.assertIs(result, connection)
        record.assert_called_once_with('x', wrapper.settings_dict, connection)

    def test_telemetry_failure_does_not_break_connect(self):
        wrapper = self.get_wrapper()
        connection = mock.MagicMock()
        with mock.patch('django_snowflake.base.Database.connect', return_value=connection), \
                mock.patch('django_snowflake._telemetry.get_adapter', side_effect=RuntimeError):
            self.assertIs(wrapper.get_new_connection({'user': 'u'}), connection)


if __name__ == '__main__':
    unittest.main()
