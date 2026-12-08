from typing import Literal

import django
from django.core.exceptions import ImproperlyConfigured
from django.utils.version import get_version_tuple

# Names of the environment variables read by the backend.
ENV_RUNNING_DJANGOS_TEST_SUITE: Literal['RUNNING_DJANGOS_TEST_SUITE'] = 'RUNNING_DJANGOS_TEST_SUITE'
ENV_SNOWFLAKE_SERVICE_NAME: Literal['SNOWFLAKE_SERVICE_NAME'] = 'SNOWFLAKE_SERVICE_NAME'
ENV_SNOWFLAKE_HOST: Literal['SNOWFLAKE_HOST'] = 'SNOWFLAKE_HOST'


def check_django_compatability():
    """
    Verify that this version of django-snowflake is compatible with the
    installed version of Django. For example, any django-snowflake 3.2.x is
    compatible with Django 3.2.y.
    """
    from . import __version__
    if django.VERSION[:2] != get_version_tuple(__version__)[:2]:
        raise ImproperlyConfigured(
            'You must use the latest version of django-snowflake {A}.{B}.x '
            'with Django {A}.{B}.y (found django-snowflake {C}).'.format(
                A=django.VERSION[0],
                B=django.VERSION[1],
                C=__version__,
            )
        )
