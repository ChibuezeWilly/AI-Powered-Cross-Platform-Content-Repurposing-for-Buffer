import os

os.environ["DATABASE_URL"] = "sqlite://"
os.environ["RESEARCH_INLINE"] = "true"
os.environ["SECRET_KEY"] = "test-secret-key-with-32-bytes-min"
os.environ["HF_TOKEN"] = ""
os.environ["GROQ_API_KEY"] = ""

import pytest
from fastapi.testclient import TestClient

from app.database import Base, engine
from app.main import app
from app.runtime import runtime


@pytest.fixture(autouse=True)
def clean_runtime():
    runtime.reset()
    yield
    runtime.reset()


@pytest.fixture()
def client():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    with TestClient(app) as test_client:
        yield test_client
