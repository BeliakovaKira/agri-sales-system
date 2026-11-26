import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from shared.database import Base
from shared.database import get_db
# Импорт моделей до create_all регистрирует таблицы в metadata.
from product_service import models as product_models
from order_service import models as order_models
from product_service.main import app as product_app
from order_service.main import app as order_app


@pytest.fixture()
def db_session_factory():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)
    try:
        yield TestingSessionLocal
    finally:
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


@pytest.fixture()
def clients(db_session_factory):
    def override_get_db():
        db = db_session_factory()
        try:
            yield db
        finally:
            db.close()

    product_app.dependency_overrides[get_db] = override_get_db
    order_app.dependency_overrides[get_db] = override_get_db
    with TestClient(product_app) as product_client, TestClient(order_app) as order_client:
        yield product_client, order_client
    product_app.dependency_overrides.clear()
    order_app.dependency_overrides.clear()
