import json
import base64
from pathlib import Path

from sqlalchemy import delete, func, select


def test_worker_writes_text_tags_and_api_exposes_results(
    client, tmp_path: Path, monkeypatch
):
    import app.main
    import app.processing
    from app.models import ProcessingJob

    created = client.post(
        "/api/v1/items/upload",
        files={"file": ("contract.pdf", b"%PDF-test", "application/pdf")},
    ).json()
    monkeypatch.setattr(
        app.processing,
        "extract_text",
        lambda path, media_type, progress: (
            "甲方与乙方签订合同，付款金额为 100 元。",
            [{"page": 1, "method": "native", "characters": 24}],
        ),
    )

    assert app.processing.process_one(
        app.main.SessionLocal, app.main.get_settings()
    )
    detail = client.get(f"/api/v1/items/{created['id']}").json()
    assert detail["processing"]["status"] == "succeeded"
    assert detail["processing"]["method"] == "native"
    assert detail["processing"]["page_count"] == 1
    assert detail["status"] == "stored"
    assert detail["text_preview"].startswith("甲方与乙方")
    assert set(detail["tags"]) == {"PDF", "原生文本", "合同", "财务"}
    assert client.get(f"/api/v1/items/{created['id']}/text").text.startswith("甲方")

    item_dir = tmp_path / "archive" / created["item_path"]
    assert (item_dir / "03_metadata" / "legacy" / "text.txt").is_file()
    processing = json.loads(
        (item_dir / "03_metadata" / "processing.json").read_text("utf-8")
    )
    assert processing["pages"][0]["method"] == "native"
    assert "text" not in processing["pages"][0]
    document = (item_dir / "99_document" / "document.md").read_text("utf-8")
    assert "### 第 1 页" in document
    assert "甲方与乙方签订合同" in document
    assert "## OCR" not in document
    assert not (item_dir / "02_ocr" / "ocr.txt").exists()
    metadata = json.loads(
        (item_dir / "03_metadata" / "metadata.json").read_text("utf-8")
    )
    assert metadata["status"] == "succeeded"
    assert metadata["derived_paths"]["derived_text_file"] == "03_metadata/legacy/text.txt"
    assert metadata["derived_paths"]["ocr_file"] is None
    assert detail["qa_status"] == "passed"
    qa = json.loads((item_dir / "03_metadata" / "qa-report.json").read_text("utf-8"))
    assert qa["checks"]["hash"]["status"] == "pass"
    assert client.get(f"/api/v1/items/{created['id']}/document").text == document

    with app.main.SessionLocal() as db:
        job = db.scalar(select(ProcessingJob))
        job.status = "running"
        db.commit()
    assert app.processing.recover_interrupted_jobs(app.main.SessionLocal) == 1
    with app.main.SessionLocal() as db:
        assert db.scalar(select(ProcessingJob)).status == "queued"


def test_retry_failed_job(client):
    import app.main
    from app.models import ProcessingJob

    item = client.post(
        "/api/v1/items/upload",
        files={"file": ("scan.png", b"not-an-image", "image/png")},
    ).json()
    with app.main.SessionLocal() as db:
        job = db.scalar(select(ProcessingJob))
        job.status = "failed"
        job.error_message = "bad image"
        db.commit()

    response = client.post(f"/api/v1/items/{item['id']}/processing/retry")
    assert response.status_code == 202
    assert response.json()["status"] == "queued"
    assert response.json()["error_message"] is None
    assert client.get(f"/api/v1/items/{item['id']}").json()["status"] == "stored"


def test_backfill_processing_jobs_removes_orphans(client):
    import app.main
    import app.processing
    from app.models import ArchiveItem, ProcessingJob

    item = client.post(
        "/api/v1/items/upload",
        files={"file": ("orphan.pdf", b"%PDF-test", "application/pdf")},
    ).json()

    with app.main.SessionLocal() as db:
        db.execute(delete(ArchiveItem).where(ArchiveItem.id == item["id"]))
        db.commit()

    assert app.processing.backfill_processing_jobs(
        app.main.SessionLocal, app.main.get_settings()
    ) == 0

    with app.main.SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(ProcessingJob)) == 0


def test_non_pdf_image_gets_basic_qa(client, monkeypatch):
    import app.main
    import app.processing

    png = base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk"
        "YAAAAAYAAjCB0C8AAAAASUVORK5CYII="
    )
    item = client.post(
        "/api/v1/items/upload",
        files={"file": ("scan.png", png, "image/png")},
    ).json()
    monkeypatch.setattr(
        app.processing,
        "extract_text",
        lambda path, media_type, progress: (
            "扫描文字",
            [
                {
                    "page": 1,
                    "kind": "image",
                    "method": "ocr",
                    "characters": 4,
                    "text": "扫描文字",
                    "assets": [
                        {"path": "../01_original/scan.png", "role": "original"}
                    ],
                }
            ],
        ),
    )

    assert app.processing.process_one(app.main.SessionLocal, app.main.get_settings())
    item_dir = app.main.get_settings().archive_dir / item["item_path"]
    report = json.loads(
        (item_dir / "03_metadata" / "qa-report.json").read_text("utf-8")
    )
    assert report["checks"]["image"] == {
        "status": "pass",
        "width": 1,
        "height": 1,
    }
    document = (item_dir / "99_document" / "document.md").read_text("utf-8")
    assert "![第 1 页图片 1](../01_original/scan.png)" in document
    assert report["checks"]["resource_references"]["status"] == "pass"
    assert report["checks"]["referenced_images"]["status"] == "pass"


def test_worker_writes_image_analysis_sidecar(client, monkeypatch):
    import app.main
    import app.processing

    png = base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk"
        "YAAAAAYAAjCB0C8AAAAASUVORK5CYII="
    )
    item = client.post(
        "/api/v1/items/upload",
        files={"file": ("photo.png", png, "image/png")},
    ).json()
    analysis = {
        "schema_version": 1,
        "kind": "image",
        "width": 1,
        "height": 1,
        "vision": {"enabled": False, "description": None, "notice": "不猜测"},
    }
    monkeypatch.setattr(
        app.processing,
        "extract_text",
        lambda path, media_type, progress: (
            "",
            [
                {
                    "page": 1,
                    "kind": "image",
                    "method": "ocr",
                    "characters": 0,
                    "text": "",
                    "assets": [{"path": "../01_original/photo.png", "role": "original"}],
                    "analysis": analysis,
                }
            ],
        ),
    )

    assert app.processing.process_one(app.main.SessionLocal, app.main.get_settings())
    item_dir = app.main.get_settings().archive_dir / item["item_path"]
    persisted = json.loads(
        (item_dir / "03_metadata" / "image-analysis.json").read_text("utf-8")
    )
    assert persisted["vision"]["enabled"] is False
    metadata = json.loads(
        (item_dir / "03_metadata" / "metadata.json").read_text("utf-8")
    )
    assert (
        metadata["derived_paths"]["image_analysis_file"]
        == "03_metadata/image-analysis.json"
    )


def test_hard_qa_failure_marks_processing_job_failed(client, monkeypatch):
    import app.main
    import app.processing

    item = client.post(
        "/api/v1/items/upload",
        files={"file": ("tampered.pdf", b"%PDF-original", "application/pdf")},
    ).json()
    item_dir = app.main.get_settings().archive_dir / item["item_path"]
    (item_dir / item["original_path"]).write_bytes(b"tampered")
    monkeypatch.setattr(
        app.processing,
        "extract_text",
        lambda path, media_type, progress: (
            "正文",
            [{"page": 1, "method": "native", "characters": 2, "text": "正文"}],
        ),
    )

    assert app.processing.process_one(app.main.SessionLocal, app.main.get_settings())
    detail = client.get(f"/api/v1/items/{item['id']}").json()
    assert detail["qa_status"] == "failed"
    assert detail["processing"]["status"] == "failed"
    assert detail["processing"]["stage"] == "qa_failed"
    assert detail["processing"]["error_message"] == "QA 硬检查失败"


def test_worker_persists_progress_after_each_page(client, monkeypatch):
    import app.main
    import app.processing
    from app.models import ProcessingJob

    item = client.post(
        "/api/v1/items/upload",
        files={"file": ("mixed.pdf", b"%PDF-test", "application/pdf")},
    ).json()
    observed = []

    def fake_extract(path, media_type, progress):
        progress({"page": 1, "method": "native", "characters": 5}, 2)
        with app.main.SessionLocal() as db:
            job = db.scalar(select(ProcessingJob))
            observed.append((job.progress_current, job.progress_total, job.method))
        progress({"page": 2, "method": "ocr", "characters": 7}, 2)
        with app.main.SessionLocal() as db:
            job = db.scalar(select(ProcessingJob))
            observed.append((job.progress_current, job.progress_total, job.method))
        return "原生文字\n\n扫描文字", [
            {"page": 1, "method": "native", "characters": 5},
            {"page": 2, "method": "ocr", "characters": 7},
        ]

    monkeypatch.setattr(app.processing, "extract_text", fake_extract)
    assert app.processing.process_one(app.main.SessionLocal, app.main.get_settings())

    assert observed == [(1, 2, "native"), (2, 2, "hybrid")]
    detail = client.get(f"/api/v1/items/{item['id']}").json()
    assert detail["processing"]["status"] == "succeeded"
    assert detail["processing"]["method"] == "hybrid"
    assert {"PDF", "混合提取"}.issubset(set(detail["tags"]))
    item_dir = app.main.get_settings().archive_dir / item["item_path"]
    document = (item_dir / "99_document" / "document.md").read_text("utf-8")
    assert "> 提取方式：OCR" in document
    assert "### 第 2 页" in document
    assert document.index("### 第 1 页") < document.index("### 第 2 页")
    assert (item_dir / "02_ocr" / "ocr.txt").read_text("utf-8") == (
        "第 2 页\n\n扫描文字\n"
    )
    metadata = json.loads(
        (item_dir / "03_metadata" / "metadata.json").read_text("utf-8")
    )
    assert metadata["derived_paths"]["ocr_file"] == "02_ocr/ocr.txt"


def test_startup_backfill_is_idempotent(client):
    import app.main
    import app.processing
    from app.models import ProcessingJob

    client.post(
        "/api/v1/items/upload",
        files={"file": ("legacy.jpg", b"image", "image/jpeg")},
    )
    with app.main.SessionLocal() as db:
        db.execute(delete(ProcessingJob))
        db.commit()

    assert app.processing.backfill_processing_jobs(
        app.main.SessionLocal, app.main.get_settings()
    ) == 1
    assert app.processing.backfill_processing_jobs(
        app.main.SessionLocal, app.main.get_settings()
    ) == 0
    with app.main.SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(ProcessingJob)) == 1


def test_startup_requeues_pre_033_result_without_analysis(client):
    import app.main
    import app.processing
    from app.models import ProcessingJob

    item = client.post(
        "/api/v1/items/upload",
        files={"file": ("old.png", b"legacy-image", "image/png")},
    ).json()
    with app.main.SessionLocal() as db:
        job = db.scalar(select(ProcessingJob).where(ProcessingJob.item_id == item["id"]))
        job.status = "succeeded"
        job.stage = "completed"
        db.commit()

    assert app.processing.backfill_processing_jobs(
        app.main.SessionLocal, app.main.get_settings()
    ) == 1
    assert app.processing.backfill_processing_jobs(
        app.main.SessionLocal, app.main.get_settings()
    ) == 0


def test_rerunning_completed_legacy_job_backfills_standard_artifacts(
    client, monkeypatch
):
    import app.main
    import app.processing

    item = client.post(
        "/api/v1/items/upload",
        files={"file": ("legacy.pdf", b"%PDF-test", "application/pdf")},
    ).json()
    monkeypatch.setattr(
        app.processing,
        "extract_text",
        lambda path, media_type, progress: (
            "补齐后的正文",
            [{"page": 1, "method": "ocr", "characters": 6}],
        ),
    )
    assert app.processing.process_one(app.main.SessionLocal, app.main.get_settings())

    item_dir = app.main.get_settings().archive_dir / item["item_path"]
    (item_dir / "99_document" / "document.md").unlink()
    (item_dir / "03_metadata" / "metadata.json").unlink()
    (item_dir / "02_ocr" / "ocr.txt").unlink()

    response = client.post(f"/api/v1/items/{item['id']}/processing/retry")
    assert response.status_code == 202
    assert app.processing.process_one(app.main.SessionLocal, app.main.get_settings())
    assert (item_dir / "99_document" / "document.md").is_file()
    assert (item_dir / "03_metadata" / "metadata.json").is_file()
    assert (item_dir / "02_ocr" / "ocr.txt").is_file()
