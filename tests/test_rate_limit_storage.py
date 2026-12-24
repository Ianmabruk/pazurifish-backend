import os

import pytest

os.environ['DATABASE_URL'] = 'sqlite:///:memory:'

import app as app_module
from app import _resolve_rate_limit_storage_uri


def test_rate_limit_storage_uses_redis_url(monkeypatch):
    monkeypatch.delenv('RATELIMIT_STORAGE_URI', raising=False)
    monkeypatch.setenv('REDIS_URL', 'redis://localhost:6379/0')

    assert _resolve_rate_limit_storage_uri() == 'redis://localhost:6379/0'


def test_rate_limit_storage_rejects_postgres_without_echoing_url(monkeypatch):
    database_url = 'postgresql+psycopg://user:credential@db.example/app'
    monkeypatch.setenv('RATELIMIT_STORAGE_URI', database_url)
    monkeypatch.delenv('REDIS_URL', raising=False)

    with pytest.raises(RuntimeError, match='do not use DATABASE_URL') as error:
        _resolve_rate_limit_storage_uri()

    assert database_url not in str(error.value)


def test_production_requires_configured_rate_limit_storage(monkeypatch):
    monkeypatch.delenv('RATELIMIT_STORAGE_URI', raising=False)
    monkeypatch.delenv('REDIS_URL', raising=False)
    monkeypatch.setattr(app_module, '_is_production_runtime', lambda: True)

    with pytest.raises(RuntimeError, match='DATABASE_URL cannot be used'):
        _resolve_rate_limit_storage_uri()
