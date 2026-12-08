# Changelog

## Unreleased

Added telemetry. When a database connection is first opened by a process (once
per database alias), django-snowflake sends a `django_new_connection` event
containing the Django and django-snowflake versions, a few connection-related
settings (`CONN_MAX_AGE`, `ATOMIC_REQUESTS`, `AUTOCOMMIT`, `CONN_HEALTH_CHECKS`),
and the names of the connection options in use. Credentials and
authentication options, identifiers (account, user, warehouse, database,
schema, host), and option values other than a short allow-list are never sent.
It works with snowflake-connector-python 3.x, 4.x, and 5.x and follows the
connector's telemetry setting (`CLIENT_TELEMETRY_ENABLED`).

## 6.1 - 2026-08-19

Initial release for Django 6.1.x.
