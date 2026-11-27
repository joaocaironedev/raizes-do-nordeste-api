"""Engine e sessão do SQLAlchemy. Funciona com PostgreSQL e SQLite."""

from collections.abc import Iterator

from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import get_settings


class Base(DeclarativeBase):
    pass


def _criar_engine(url: str):
    if url.startswith("sqlite"):
        engine = create_engine(url, connect_args={"check_same_thread": False})

        @event.listens_for(engine, "connect")
        def _ligar_fk(conexao, _):  # SQLite só respeita FK com este pragma
            conexao.execute("PRAGMA foreign_keys=ON")

        return engine
    # pool_pre_ping evita usar conexões mortas após queda do banco (tolerância a falhas)
    return create_engine(url, pool_size=10, max_overflow=20, pool_pre_ping=True)


engine = _criar_engine(get_settings().database_url)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_db() -> Iterator[Session]:
    db = SessionLocal()
    try:
        yield db
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
