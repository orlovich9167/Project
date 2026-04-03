import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from server.routes.upload import create_upload_router


@pytest.fixture
def client(tmp_path):
    app = FastAPI()
    app.state.upload_dir = tmp_path / "uploads"
    app.include_router(create_upload_router(), prefix="/api")
    return TestClient(app)


class TestUploadRequirements:
    def test_upload_json(self, client):
        content = b'{"positionName": "test", "attributeRequirements": []}'
        resp = client.post(
            "/api/upload/requirements",
            files={"file": ("req.json", content, "application/json")},
        )
        assert resp.status_code == 200
        assert resp.json()["type"] == "json"

    def test_upload_pdf(self, client):
        resp = client.post(
            "/api/upload/requirements",
            files={"file": ("tu.pdf", b"%PDF", "application/pdf")},
        )
        assert resp.status_code == 200
        assert resp.json()["type"] == "pdf"

    def test_invalid_extension(self, client):
        resp = client.post(
            "/api/upload/requirements", files={"file": ("data.csv", b"a,b", "text/csv")}
        )
        assert resp.status_code == 400


class TestUploadPassports:
    def test_multiple_pdfs(self, client):
        files = [
            ("files", ("s1.pdf", b"%PDF s1", "application/pdf")),
            ("files", ("s2.pdf", b"%PDF s2", "application/pdf")),
        ]
        resp = client.post("/api/upload/passports", files=files)
        assert resp.status_code == 200
        assert len(resp.json()["file_ids"]) == 2
