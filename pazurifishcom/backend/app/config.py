import os
from pathlib import Path
from urllib.parse import urlparse, urlunparse, parse_qs, urlencode

from dotenv import dotenv_values, load_dotenv


_SUMSPAY_ENV_KEYS = (
    'SUMSPAY_ENVIRONMENT',
    'SUMSPAY_BASE_URL',
    'SUMSPAY_API_KEY',
    'SUMSPAY_CONSUMER_KEY',
    'SUMSPAY_CONSUMER_SECRET',
    'SUMSPAY_WALLET_NUMBER',
    'SUMSPAY_WEBHOOK_SECRET',
)
_RENDER_ENV_MARKERS = (
    'RENDER',
    'RENDER_SERVICE_ID',
    'RENDER_INSTANCE_ID',
    'RENDER_GIT_COMMIT',
)
_BACKEND_DOTENV_PATH = Path(__file__).resolve().parents[1] / '.env'


def _is_render_runtime(environ=None):
    values = os.environ if environ is None else environ
    return (
        Path('/opt/render/project').is_dir()
        or any(values.get(name) for name in _RENDER_ENV_MARKERS)
    )


def _is_production_runtime(environ=None):
    values = os.environ if environ is None else environ
    return (
        _is_render_runtime(values)
        or values.get('FLASK_ENV', '').strip().lower() == 'production'
    )


def _secret_from_environment(name, development_default, environ=None):
    values = os.environ if environ is None else environ
    secret = values.get(name)
    if secret:
        return secret
    if _is_production_runtime(values):
        raise RuntimeError(f'{name} must be configured in production.')
    return development_default


_IS_RENDER_RUNTIME = _is_render_runtime()
_LOCAL_DOTENV_VALUES = {}
if not _IS_RENDER_RUNTIME:
    if _BACKEND_DOTENV_PATH.is_file():
        _LOCAL_DOTENV_VALUES = dotenv_values(_BACKEND_DOTENV_PATH)
    load_dotenv(dotenv_path=_BACKEND_DOTENV_PATH, override=False)
    for _name in _SUMSPAY_ENV_KEYS:
        _value = _LOCAL_DOTENV_VALUES.get(_name)
        if _value is not None:
            os.environ[_name] = _value


def _sumspay_value_source(name):
    if _IS_RENDER_RUNTIME:
        return 'render_environment' if name in os.environ else 'missing'
    if (
        name in _LOCAL_DOTENV_VALUES
        and _LOCAL_DOTENV_VALUES[name] is not None
        and os.environ.get(name) == _LOCAL_DOTENV_VALUES[name]
    ):
        return 'backend_dotenv'
    return 'process_environment' if name in os.environ else 'missing'


def sumspay_startup_diagnostics():
    api_key = os.environ.get('SUMSPAY_API_KEY', '')
    mode = os.environ.get('SUMSPAY_ENVIRONMENT', '').strip().lower()
    base_url_host = urlparse(os.environ.get('SUMSPAY_BASE_URL', '')).hostname
    expected_prefix = {
        'production': 'sp_live_sk_',
        'test': 'sp_test_sk_',
        'sandbox': 'sp_test_sk_',
    }.get(mode)
    api_key_details = {
        'source': _sumspay_value_source('SUMSPAY_API_KEY'),
        'present': bool(api_key),
        'length': len(api_key),
        'outer_whitespace': api_key != api_key.strip(),
        'wrapped_in_quotes': (
            len(api_key) >= 2
            and api_key[0] == api_key[-1]
            and api_key[0] in {'"', "'"}
        ),
        'is_combined_secret_key': api_key.startswith(
            ('sp_live_sk_', 'sp_test_sk_')
        ),
        'looks_like_access_token': api_key.startswith(
            ('sp_live_at_', 'sp_test_at_')
        ),
        'mode_matches_key': (
            expected_prefix is not None and api_key.startswith(expected_prefix)
        ),
    }
    return {
        'runtime': 'render' if _IS_RENDER_RUNTIME else 'local',
        'mode': mode or 'missing',
        'mode_source': _sumspay_value_source('SUMSPAY_ENVIRONMENT'),
        'base_url_host': base_url_host or 'missing',
        'base_url_source': _sumspay_value_source('SUMSPAY_BASE_URL'),
        'api_key': api_key_details,
    }


def _normalize_database_url(database_url):
    if database_url.startswith('postgres://'):
        database_url = database_url.replace('postgres://', 'postgresql+psycopg://', 1)
    elif database_url.startswith('postgresql://'):
        database_url = database_url.replace('postgresql://', 'postgresql+psycopg://', 1)

    if database_url.startswith('postgresql+psycopg://'):
        parsed = urlparse(database_url)
        query_params = parse_qs(parsed.query, keep_blank_values=True)
        query_params.pop('channel_binding', None)
        ssl_modes = query_params.get('sslmode', [])
        if not ssl_modes or not ssl_modes[0].strip():
            query_params['sslmode'] = ['require']
        elif ssl_modes[0].strip().lower() in {'disable', 'allow', 'prefer'}:
            raise ValueError('PostgreSQL connections must require SSL; insecure sslmode is not allowed.')
        database_url = urlunparse(parsed._replace(query=urlencode(query_params, doseq=True)))

    return database_url


def _postgres_engine_options(database_url):
    if not database_url.startswith('postgresql+psycopg://'):
        return {}
    return {
        'pool_pre_ping': True,
        'pool_recycle': 300,
        'pool_size': 2,
        'max_overflow': 3,
        'pool_timeout': 30,
        'connect_args': {
            'connect_timeout': 10,
            'keepalives': 1,
            'keepalives_idle': 60,
            'keepalives_interval': 15,
            'keepalives_count': 3,
        },
    }


class Config:
    SQLALCHEMY_DATABASE_URI = _normalize_database_url(
        os.getenv('DATABASE_URL', 'sqlite:///pazurifish.db')
    )
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = _postgres_engine_options(SQLALCHEMY_DATABASE_URI)
    SECRET_KEY = _secret_from_environment('SECRET_KEY', 'development-secret-key')
    JWT_SECRET_KEY = _secret_from_environment(
        'JWT_SECRET_KEY', 'development-jwt-secret'
    )
    CDN_BASE_URL = os.getenv('CDN_BASE_URL', '')
    JSON_SORT_KEYS = False
