from flask_sqlalchemy import SQLAlchemy

from app.rate_limiting import PostgresRateLimiter


db = SQLAlchemy()
limiter = PostgresRateLimiter()
