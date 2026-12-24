import os
from pathlib import Path
from urllib.parse import urlparse, urlunparse, parse_qs, urlencode

from dotenv import dotenv_values, load_dotenv
from werkzeug.middleware.proxy_fix import ProxyFix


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


def configure_trusted_proxy(app):
    if _is_render_runtime():
        app.wsgi_app = ProxyFix(
            app.wsgi_app,
            x_for=1,
            x_proto=1,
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