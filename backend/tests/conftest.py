import os
from pathlib import Path
import subprocess
import sys

import pytest
from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Engine, make_url

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import get_settings
import app.db.session as db_session_module

PROTECTED_DATABASES = frozenset(
    {
        "vantage_retail",
        "vantage_retail_recovery_test",
        "vantage_retail_phase2_recovery_test",
    }
)

LEGACY_ISOLATED_DB = f"aislepilot_pytest_legacy_{os.getpid()}"
_isolated_admin_url = None
_isolated_engine = None


@event.listens_for(Engine, "do_connect")
def _guard_protected_databases(dialect, conn_rec, cargs, cparams):
    """Hard safety block preventing any pytest database connection to live/recovery DBs."""
    dbname = cparams.get("dbname") or cparams.get("database")
    if dbname in PROTECTED_DATABASES:
        raise RuntimeError(
            f"PYTEST SAFETY GUARD: Refusing connection to protected database '{dbname}'. "
            "Tests must target an isolated disposable database."
        )


def _setup_isolated_legacy_db() -> None:
    global _isolated_admin_url, _isolated_engine
    if _isolated_engine is not None:
        return

    base_url = make_url(get_settings().database_url)
    if base_url.get_backend_name() != "postgresql":
        return

    admin_url = base_url.set(database="postgres")
    test_url = base_url.set(database=LEGACY_ISOLATED_DB)
    assert test_url.database not in PROTECTED_DATABASES

    admin_engine = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    try:
        with admin_engine.connect() as conn:
            conn.execute(text(f'DROP DATABASE IF EXISTS "{LEGACY_ISOLATED_DB}"'))
            conn.execute(text(f'CREATE DATABASE "{LEGACY_ISOLATED_DB}"'))
    except Exception:
        admin_engine.dispose()
        # Keep the protected-DB guard active even when running SQLite-only unit tests offline.
        db_session_module.engine.dispose()
        return
    admin_engine.dispose()

    backend_dir = Path(__file__).resolve().parents[1]
    alembic_bin = str(Path(sys.executable).parent / "alembic")
    mig_env = {
        **os.environ,
        "DATABASE_URL": test_url.render_as_string(hide_password=False),
    }
    subprocess.run(
        [alembic_bin, "upgrade", "head"],
        cwd=str(backend_dir),
        env=mig_env,
        check=True,
    )

    isolated_engine = create_engine(
        test_url,
        pool_size=8,
        max_overflow=8,
        pool_pre_ping=True,
        future=True,
    )
    db_session_module.engine.dispose()
    db_session_module.engine = isolated_engine
    db_session_module.SessionLocal.configure(bind=isolated_engine)
    _isolated_admin_url = admin_url
    _isolated_engine = isolated_engine


def pytest_configure(config):
    # Immediately detach the module-level SessionLocal from vantage_retail before test imports run.
    db_session_module.engine.dispose()
    _setup_isolated_legacy_db()


def pytest_sessionfinish(session, exitstatus):
    global _isolated_admin_url, _isolated_engine
    if _isolated_engine is not None:
        _isolated_engine.dispose()
        _isolated_engine = None
    if _isolated_admin_url is not None:
        admin_engine = create_engine(_isolated_admin_url, isolation_level="AUTOCOMMIT")
        try:
            with admin_engine.connect() as conn:
                conn.execute(
                    text(
                        "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                        "WHERE datname = :db AND pid <> pg_backend_pid()"
                    ),
                    {"db": LEGACY_ISOLATED_DB},
                )
                conn.execute(text(f'DROP DATABASE IF EXISTS "{LEGACY_ISOLATED_DB}"'))
        finally:
            admin_engine.dispose()
            _isolated_admin_url = None
