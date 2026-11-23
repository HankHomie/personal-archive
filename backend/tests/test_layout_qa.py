import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import select


def test_legacy_layout_migration_is_idempotent_and_restores_original(client):
    import app.main
    from app.layout import migrate_archive_layout
    from app.models import ArchiveItem, ProcessingJob

    payload = b"recover me"
    digest = hashlib.sha256(payload).hexdigest()
    created = datetime(2024, 5, 6, tzinfo=timezone.utc)
    with app.main.SessionLocal() as db:
        source = ArchiveItem(
            source_type="file",
            item_key="11111111-1111-1111-1111-111111111111",
            item_path="legacy-source",
            original_path="original/a.pdf",
            original_filename="a.pdf",
            media_type="application/pdf",
            size_bytes=len(payload),
            sha256=digest,
            title="源文件",
            status="stored",
            created_at=created,
        )
        missing = ArchiveItem(
            source_type="file",
            item_key="22222222-2222-2222-2222-222222222222",
            item_path="legacy-missing",
            original_path="original/b.pdf",
            original_filename="b.pdf",
            media_type="application/pdf",
            size_bytes=len(payload),
            sha256=digest,
            title="报告/副本",
            status="stored",
            created_at=created,
        )
        db.add_all([source, missing])
        db.commit()

    archive = app.main.get_settings().archive_dir
    source_dir = archive / "legacy-source"
    (source_dir / "original").mkdir(parents=True)
    (source_dir / "original" / "a.pdf").write_bytes(payload)
    (source_dir / "derived").mkdir()
    (source_dir / "derived" / "text.txt").write_text("正文", encoding="utf-8")
    (source_dir / "item.md").write_text("# 旧文档", encoding="utf-8")
    (source_dir / "processing.json").write_text("{}", encoding="utf-8")
    (archive / "legacy-missing").mkdir()

    assert migrate_archive_layout(app.main.SessionLocal, archive) > 0
    assert migrate_archive_layout(app.main.SessionLocal, archive) == 0

    with app.main.SessionLocal() as db:
        items = list(db.scalars(select(ArchiveItem).order_by(ArchiveItem.id)))
        assert items[0].item_path == "2024-05-06_0000_源文件_11111111"
        assert items[1].item_path == "2024-05-06_0000_报告_副本_22222222"
        restored = archive / items[1].item_path / items[1].original_path
        assert restored.read_bytes() == payload
        migrated = archive / items[0].item_path
        assert (migrated / "03_metadata" / "legacy" / "text.txt").is_file()
        assert (migrated / "03_metadata" / "legacy" / "item.md").is_file()
        assert (migrated / "03_metadata" / "processing.json").is_file()
        assert (
            f"[{items[0].original_filename}](../{items[0].original_path})"
            in (migrated / "99_document" / "document.md").read_text("utf-8")
        )
        assert db.scalar(
            select(ProcessingJob).where(ProcessingJob.item_id == items[0].id)
        ).status == "queued"
        assert {path.name for path in migrated.iterdir()} <= {
            "01_original",
            "02_ocr",
            "03_metadata",
            "99_document",
        }


def test_migration_hash_failure_makes_zero_modifications(client):
    import app.main
    from app.layout import migrate_archive_layout
    from app.models import ArchiveItem

    with app.main.SessionLocal() as db:
        item = ArchiveItem(
            source_type="file",
            item_key="33333333-3333-3333-3333-333333333333",
            item_path="legacy-corrupt",
            original_path="original/report.pdf",
            original_filename="report.pdf",
            media_type="application/pdf",
            size_bytes=4,
            sha256=hashlib.sha256(b"good").hexdigest(),
            title="报告",
            status="stored",
            created_at=datetime(2024, 5, 6, tzinfo=timezone.utc),
        )
        db.add(item)
        db.commit()
        item_id = item.id

    archive = app.main.get_settings().archive_dir
    original = archive / "legacy-corrupt" / "original" / "report.pdf"
    original.parent.mkdir(parents=True)
    original.write_bytes(b"evil")

    import pytest

    with pytest.raises(RuntimeError, match="哈希校验失败"):
        migrate_archive_layout(app.main.SessionLocal, archive)
    assert original.read_bytes() == b"evil"
    assert not (archive / "2024-05-06_0000_报告_33333333").exists()
    with app.main.SessionLocal() as db:
        assert db.get(ArchiveItem, item_id).item_path == "legacy-corrupt"


def test_migration_missing_original_without_donor_makes_zero_modifications(client):
    import app.main
    from app.layout import migrate_archive_layout
    from app.models import ArchiveItem

    with app.main.SessionLocal() as db:
        item = ArchiveItem(
            source_type="file",
            item_key="44444444-4444-4444-4444-444444444444",
            item_path="legacy-missing-only",
            original_path="original/missing.pdf",
            original_filename="missing.pdf",
            media_type="application/pdf",
            size_bytes=4,
            sha256=hashlib.sha256(b"gone").hexdigest(),
            title="缺失",
            status="stored",
            created_at=datetime(2024, 5, 6, tzinfo=timezone.utc),
        )
        db.add(item)
        db.commit()
        item_id = item.id

    archive = app.main.get_settings().archive_dir
    legacy = archive / "legacy-missing-only"
    legacy.mkdir()
    import pytest

    with pytest.raises(RuntimeError, match="没有同 SHA-256 供体"):
        migrate_archive_layout(app.main.SessionLocal, archive)
    assert list(legacy.iterdir()) == []
    with app.main.SessionLocal() as db:
        assert db.get(ArchiveItem, item_id).item_path == "legacy-missing-only"


def test_qa_reports_duplicate_empty_and_garbled_pages(client, monkeypatch):
    import app.main
    import app.processing

    item = client.post(
        "/api/v1/items/upload",
        files={"file": ("quality.pdf", b"%PDF-quality", "application/pdf")},
    ).json()
    pages = [
        {"page": 1, "method": "native", "characters": 2, "text": "相同"},
        {"page": 2, "method": "native", "characters": 2, "text": "相同"},
        {"page": 3, "method": "native", "characters": 0, "text": ""},
        {"page": 4, "method": "native", "characters": 3, "text": "\ufffd\ufffd文"},
    ]
    monkeypatch.setattr(
        app.processing,
        "extract_text",
        lambda path, media_type, progress: ("相同\n\n相同\n\n\n\n\ufffd\ufffd文", pages),
    )

    assert app.processing.process_one(app.main.SessionLocal, app.main.get_settings())
    detail = client.get(f"/api/v1/items/{item['id']}").json()
    assert detail["qa_status"] == "warning"
    report_path = (
        app.main.get_settings().archive_dir
        / detail["item_path"]
        / detail["qa_report_path"]
    )
    report = json.loads(report_path.read_text("utf-8"))
    assert report["checks"]["duplicate_pages"]["pages"] == [1, 2]
    assert report["checks"]["empty_pages"]["pages"] == [3]
    assert report["checks"]["garbled_text"]["pages"] == [4]


def test_qa_fails_when_markdown_image_reference_is_missing(client, monkeypatch):
    import app.main
    import app.processing

    item = client.post(
        "/api/v1/items/upload",
        files={"file": ("missing-asset.pdf", b"%PDF-test", "application/pdf")},
    ).json()
    monkeypatch.setattr(
        app.processing,
        "extract_text",
        lambda path, media_type, progress: (
            "正文",
            [
                {
                    "page": 1,
                    "kind": "pdf",
                    "method": "native",
                    "characters": 2,
                    "text": "正文",
                    "assets": [
                        {"path": "assets/not-created.png", "role": "embedded"}
                    ],
                }
            ],
        ),
    )

    assert app.processing.process_one(app.main.SessionLocal, app.main.get_settings())
    detail = client.get(f"/api/v1/items/{item['id']}").json()
    assert detail["processing"]["status"] == "failed"
    item_dir = app.main.get_settings().archive_dir / item["item_path"]
    report = json.loads(
        (item_dir / "03_metadata" / "qa-report.json").read_text("utf-8")
    )
    assert report["checks"]["resource_references"]["status"] == "fail"
    assert report["checks"]["resource_references"]["missing"] == [
        "assets/not-created.png"
    ]
