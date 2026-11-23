import json
from pathlib import Path


def test_pdf_upload_is_queued_and_exposes_processing(client, tmp_path: Path):
    response = client.post(
        "/api/v1/items/upload",
        files={"file": ("invoice.pdf", b"%PDF-test", "application/pdf")},
    )

    assert response.status_code == 201
    item = response.json()
    assert item["status"] == "stored"
    assert item["processing"] == {
        "status": "queued",
        "stage": "queued",
        "progress_current": 0,
        "progress_total": None,
        "method": None,
        "page_count": None,
        "text_chars": None,
        "error_message": None,
    }
    assert item["tags"] == []
    assert item["text_preview"] is None
    sidecar = (
        tmp_path
        / "archive"
        / item["item_path"]
        / "03_metadata"
        / "processing.json"
    )
    assert json.loads(sidecar.read_text("utf-8"))["status"] == "queued"
    assert not (sidecar.parent / "03_metadata").exists()


def test_non_processable_upload_has_no_job(client):
    response = client.post(
        "/api/v1/items/upload",
        files={"file": ("notes.txt", b"plain", "text/plain")},
    )
    assert response.status_code == 201
    assert response.json()["processing"] is None
    item_id = response.json()["id"]
    assert client.post(f"/api/v1/items/{item_id}/processing/retry").status_code == 409
    assert client.get(f"/api/v1/items/{item_id}/text").status_code == 404
