import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    data_dir = tmp_path / "data"
    archive_dir = tmp_path / "archive"
    data_dir.mkdir()
    monkeypatch.setenv("PA_DATA_DIR", str(data_dir))
    monkeypatch.setenv("PA_ARCHIVE_DIR", str(archive_dir))
    monkeypatch.setenv("PA_DATABASE_URL", f"sqlite:///{data_dir / 'test.db'}")

    from app.config import get_settings

    get_settings.cache_clear()
    import app.db
    import app.main
    from app.db import Base

    test_engine = app.db.build_engine(os.environ["PA_DATABASE_URL"])
    Base.metadata.create_all(test_engine)
    test_session_local = sessionmaker(
        bind=test_engine, autoflush=False, autocommit=False
    )
    monkeypatch.setattr(app.main, "engine", test_engine)
    monkeypatch.setattr(app.main, "SessionLocal", test_session_local)
    with TestClient(app.main.app) as test_client:
        yield test_client
    test_engine.dispose()
    get_settings.cache_clear()
