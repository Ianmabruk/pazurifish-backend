import os
from urllib.parse import urlparse, urlunparse, parse_qs, urlencode

from dotenv import load_dotenv

load_dotenv()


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
    SECRET_KEY = os.getenv('SECRET_KEY', 'development-secret-key')
    JWT_SECRET_KEY = os.getenv('JWT_SECRET_KEY', 'development-jwt-secret')
    CDN_BASE_URL = os.getenv('CDN_BASE_URL', '')
    JSON_SORT_KEYS = False
