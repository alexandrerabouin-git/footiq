import threading
from functools import lru_cache

from sqlalchemy import URL, create_engine
from sqlalchemy.orm import sessionmaker

from app.config import get_settings
from app.models import Base


@lru_cache
def get_database_url() -> URL:
    settings = get_settings()
    return URL.create(
        "postgresql+psycopg",
        username=settings.postgres_user,
        password=settings.postgres_password,
        host=settings.postgres_host,
        port=settings.postgres_port,
        database=settings.postgres_db,
    )


@lru_cache
def get_engine(database_url: URL):
    return create_engine(database_url, pool_pre_ping=True)


@lru_cache
def get_session_factory(database_url: URL):
    return sessionmaker(bind=get_engine(database_url))


_schema_lock = threading.Lock()
_ready: set[URL] = set()


def initialize_schema(database_url: URL) -> None:
    """Create missing tables, once per process."""
    with _schema_lock:
        if database_url not in _ready:
            Base.metadata.create_all(get_engine(database_url))
            _ready.add(database_url)
