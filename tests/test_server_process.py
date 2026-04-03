import asyncio

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from server.db import init_db
from server.routes.process import create_process_router
from server.tasks import SSEBroker


@pytest.fixture
def setup(tmp_path):
    db_path = tmp_path / "test.db"
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    asyncio.run(init_db(db_path))

    app = FastAPI()
    app.state.db_path = db_path
    app.state.data_dir = data_dir
    app.state.config = None
    app.state.broker = SSEBroker()
    app.state.upload_dir = data_dir / "uploads"
    app.include_router(create_process_router(), prefix="/api")
    client = TestClient(app)
    return client, db_path, data_dir


class TestGetProcesses:
    def test_empty_list(self, setup):
        client, *_ = setup
        response = client.get("/api/processes")
        assert response.status_code == 200
        data = response.json()
        assert data["items"] == []
        assert data["total"] == 0


class TestGetStatus:
    def test_not_found(self, setup):
        client, *_ = setup
        response = client.get("/api/process/999/status")
        assert response.status_code == 404
