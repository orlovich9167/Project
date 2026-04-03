# tests/test_report_route.py
import json
from unittest.mock import AsyncMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from server.routes.report import create_report_router


@pytest.fixture
def app(tmp_path):
    app = FastAPI()
    app.state.db_path = tmp_path / "test.db"
    app.include_router(create_report_router(), prefix="/api")
    return app


@pytest.fixture
def client(app):
    return TestClient(app)


def test_report_data_returns_json(client, tmp_path):
    """GET /api/report/{task_id}/data возвращает содержимое report_data.json."""
    report_dir = tmp_path / "output"
    report_dir.mkdir()
    xlsx_path = report_dir / "comparison_1.xlsx"
    xlsx_path.write_text("fake xlsx")

    report_data = {
        "position_name": "Тест",
        "attributes": [{"name": "A", "type": "text", "required_value": "X"}],
        "suppliers": [],
    }
    json_path = report_dir / "report_data.json"
    json_path.write_text(json.dumps(report_data, ensure_ascii=False), encoding="utf-8")

    task = {"task_id": 1, "status": "completed", "report_path": str(xlsx_path)}

    with patch("server.routes.report.get_task", new_callable=AsyncMock, return_value=task):
        response = client.get("/api/report/1/data")

    assert response.status_code == 200
    data = response.json()
    assert data["position_name"] == "Тест"
    assert len(data["attributes"]) == 1


def test_report_data_400_when_not_completed(client):
    """GET /api/report/{task_id}/data возвращает 400 если задача не завершена."""
    task = {"task_id": 1, "status": "running", "report_path": None}

    with patch("server.routes.report.get_task", new_callable=AsyncMock, return_value=task):
        response = client.get("/api/report/1/data")

    assert response.status_code == 400


def test_report_data_404_when_json_missing(client, tmp_path):
    """GET /api/report/{task_id}/data возвращает 404 если JSON-файл отсутствует."""
    report_dir = tmp_path / "output"
    report_dir.mkdir()
    xlsx_path = report_dir / "comparison_1.xlsx"
    xlsx_path.write_text("fake xlsx")

    task = {"task_id": 1, "status": "completed", "report_path": str(xlsx_path)}

    with patch("server.routes.report.get_task", new_callable=AsyncMock, return_value=task):
        response = client.get("/api/report/1/data")

    assert response.status_code == 404