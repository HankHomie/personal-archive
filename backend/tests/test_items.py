import hashlib
import json
import re
from pathlib import Path


def test_upload_preserves_original_and_creates_sidecars(client, tmp_path: Path):
    content = b"original bytes\x00stay unchanged"
    response = client.post(
        "/api/v1/items/upload",
        files={"file": ("../unsafe note.txt", content, "text/plain")},
        data={"title": "测试原件"},
    )

    assert response.status_code == 201
    item = response.json()
    assert item["source_type"] == "file"
    assert item["original_filename"] == "unsafe note.txt"
    assert item["sha256"] == hashlib.sha256(content).hexdigest()
    assert item["size_bytes"] == len(content)

    assert re.match(r"^20\d{2}-\d{2}-\d{2}_\d{4}_", item["item_path"])
    assert item["item_path"].endswith(f"_{item['item_key'][:8]}")
    item_dir = tmp_path / "archive" / item["item_path"]
    assert (item_dir / "01_original" / "unsafe note.txt").read_bytes() == content
    metadata = json.loads((item_dir / "03_metadata" / "metadata.json").read_text("utf-8"))
    assert metadata["sha256"] == item["sha256"]
    standard_metadata = json.loads(
        (item_dir / "03_metadata" / "metadata.json").read_text("utf-8")
    )
    assert standard_metadata["derived_paths"]["document_file"] == "99_document/document.md"
    assert standard_metadata["document_file"] == "99_document/document.md"
    document = (item_dir / "99_document" / "document.md").read_text("utf-8")
    assert "# 测试原件" in document
    assert "## Metadata" in document
    assert "## Attachments" in document
    assert "## Tags" in document


def test_upload_default_title_and_directory_drop_extension(client):
    response = client.post(
        "/api/v1/items/upload",
        files={"file": ("quarterly.report.PDF", b"%PDF-test", "application/pdf")},
    )

    assert response.status_code == 201
    item = response.json()
    assert item["title"] == "quarterly.report"
    assert "_quarterly.report_" in item["item_path"]
    assert ".PDF_" not in item["item_path"]


def test_upload_same_file_reuses_existing_item_and_requeues_processing(client):
    import app.main
    from app.models import ArchiveItem

    content = b"same-bytes"
    first = client.post(
        "/api/v1/items/upload",
        files={"file": ("repeat.pdf", content, "application/pdf")},
    )
    assert first.status_code == 201
    original = first.json()

    with app.main.SessionLocal() as db:
        item = db.get(ArchiveItem, original["id"])
        item.processing_job.status = "succeeded"
        item.processing_job.stage = "completed"
        db.commit()

    second = client.post(
        "/api/v1/items/upload",
        files={"file": ("repeat.pdf", content, "application/pdf")},
    )
    assert second.status_code == 201
    reused = second.json()

    assert reused["id"] == original["id"]
    assert reused["item_path"] == original["item_path"]
    listing = client.get("/api/v1/items").json()
    assert listing["total"] == 1
    detail = client.get(f"/api/v1/items/{original['id']}").json()
    assert detail["processing"]["status"] == "queued"


def test_url_is_recorded_without_fetching(client, tmp_path: Path):
    url = "https://example.com/article?q=archive"
    response = client.post(
        "/api/v1/items/url",
        json={"url": url, "title": "待读网址"},
    )

    assert response.status_code == 201
    item = response.json()
    assert item["status"] == "recorded_not_fetched"
    assert "不联网抓取" in item["notice"]
    item_dir = tmp_path / "archive" / item["item_path"]
    assert (item_dir / "01_original" / "url.txt").read_text("utf-8") == url + "\n"
    assert "不联网抓取" in (
        item_dir / "99_document" / "document.md"
    ).read_text("utf-8")
    document = client.get(f"/api/v1/items/{item['id']}/document")
    assert document.status_code == 200
    assert document.text.startswith("# 待读网址")
    assert "## Original Content" in document.text


def test_list_and_detail(client):
    created = client.post(
        "/api/v1/items/url", json={"url": "https://example.org"}
    ).json()

    listing = client.get("/api/v1/items")
    assert listing.status_code == 200
    assert listing.json()["total"] == 1
    assert listing.json()["items"][0]["id"] == created["id"]

    detail = client.get(f"/api/v1/items/{created['id']}")
    assert detail.status_code == 200
    assert detail.json()["sha256"] == created["sha256"]
    assert client.get("/api/v1/items/9999").status_code == 404


def test_upload_size_limit_removes_partial_item(client, tmp_path: Path, monkeypatch):
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "max_upload_bytes", 3)
    response = client.post(
        "/api/v1/items/upload",
        files={"file": ("large.bin", b"1234", "application/octet-stream")},
    )

    assert response.status_code == 413
    archive = tmp_path / "archive"
    assert list(archive.iterdir()) == []


def test_url_requires_http_or_https(client):
    response = client.post("/api/v1/items/url", json={"url": "file:///etc/passwd"})
    assert response.status_code == 422


def test_multiple_items_can_reuse_relative_original_names(client):
    first_url = client.post(
        "/api/v1/items/url",
        json={"url": "https://example.com/one"},
    )
    second_url = client.post(
        "/api/v1/items/url",
        json={"url": "https://example.com/two"},
    )
    first_file = client.post(
        "/api/v1/items/upload",
        files={"file": ("same.txt", b"first", "text/plain")},
    )
    second_file = client.post(
        "/api/v1/items/upload",
        files={"file": ("same.txt", b"second", "text/plain")},
    )

    assert [
        first_url.status_code,
        second_url.status_code,
        first_file.status_code,
        second_file.status_code,
    ] == [201, 201, 201, 201]
    listing = client.get("/api/v1/items").json()
    assert listing["total"] == 4
    assert len({item["item_key"] for item in listing["items"]}) == 4
