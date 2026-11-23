import hashlib
import os
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from fastapi import HTTPException, UploadFile, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.artifacts import write_document, write_metadata
from app.config import Settings
from app.layout import canonical_item_path
from app.models import ArchiveItem
from app.processing import enqueue, is_processable, utcnow, write_processing_sidecar
from app.qa import run_qa

CHUNK_SIZE = 1024 * 1024
UNSAFE_FILENAME = re.compile(r"[^0-9A-Za-z\u0080-\uffff._ -]+")


def safe_filename(value: str | None) -> str:
    """Return a leaf filename that cannot escape an item directory."""
    candidate = (value or "upload.bin").replace("\\", "/").split("/")[-1]
    candidate = UNSAFE_FILENAME.sub("_", candidate).strip(" .")
    return candidate[:240] or "upload.bin"


def _new_item_dir(
    settings: Settings, title: str | None, filename: str, created_at: datetime
) -> tuple[str, str, Path]:
    for _ in range(5):
        item_key = str(uuid4())
        provisional = ArchiveItem(
            item_key=item_key,
            title=title,
            original_filename=filename,
            created_at=created_at,
        )
        item_path = canonical_item_path(provisional)
        item_dir = settings.archive_dir / item_path
        try:
            item_dir.mkdir(parents=True, exist_ok=False)
            return item_key, item_path, item_dir
        except FileExistsError:
            continue
    raise RuntimeError("无法创建唯一的归档目录")


def _write_text_atomic(path: Path, content: str) -> None:
    temporary = path.with_name(f".{path.name}.{uuid4().hex}.part")
    try:
        with temporary.open("x", encoding="utf-8", newline="\n") as destination:
            destination.write(content)
            destination.flush()
            os.fsync(destination.fileno())
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def _reset_processing_job(item: ArchiveItem) -> None:
    job = item.processing_job
    if job is None:
        return
    job.status = "queued"
    job.stage = "queued"
    job.progress_current = 0
    job.progress_total = None
    job.method = None
    job.page_count = None
    job.text_chars = None
    job.error_message = None
    job.queued_at = utcnow()
    job.started_at = None
    job.finished_at = None


def _find_existing_file_item(
    db: Session, sha256: str, size_bytes: int
) -> ArchiveItem | None:
    return db.scalar(
        select(ArchiveItem)
        .where(
            ArchiveItem.source_type == "file",
            ArchiveItem.sha256 == sha256,
            ArchiveItem.size_bytes == size_bytes,
        )
        .order_by(ArchiveItem.created_at.desc(), ArchiveItem.id.desc())
        .limit(1)
    )


def _reuse_existing_upload(
    db: Session,
    settings: Settings,
    item: ArchiveItem,
    upload_content_type: str | None,
    uploaded_file: Path,
) -> ArchiveItem:
    item_dir = settings.archive_dir / item.item_path
    original_file = item_dir / item.original_path
    original_file.parent.mkdir(parents=True, exist_ok=True)
    if original_file.exists():
        uploaded_file.unlink(missing_ok=True)
    else:
        uploaded_file.replace(original_file)

    item.media_type = upload_content_type or item.media_type
    item.status = "stored"
    is_supported = is_processable(item.original_filename, item.media_type)
    job = item.processing_job
    if is_supported:
        if job is None:
            job = enqueue(db, item)
        elif job.status not in {"queued", "running"}:
            _reset_processing_job(item)
        item.qa_status = None
        item.qa_report_path = None
        (item_dir / "03_metadata" / "qa-report.json").unlink(missing_ok=True)
    db.flush()
    write_document(item, item_dir)
    if job is not None:
        write_processing_sidecar(settings, item, job)
    write_metadata(item, item_dir, job)
    if job is None:
        qa = run_qa(item, None, item_dir, [])
        item.qa_status = qa["status"]
        item.qa_report_path = "03_metadata/qa-report.json"
        write_metadata(item, item_dir, None)
    db.commit()
    db.refresh(item)
    return item


def _commit_item(
    db: Session,
    settings: Settings,
    item: ArchiveItem,
    item_dir: Path,
    queue_processing: bool = False,
) -> ArchiveItem:
    try:
        db.add(item)
        db.flush()
        job = enqueue(db, item) if queue_processing else None
        db.flush()
        write_document(item, item_dir)
        if job is not None:
            write_processing_sidecar(settings, item, job)
        write_metadata(item, item_dir, job)
        if job is None:
            qa = run_qa(item, None, item_dir, [])
            item.qa_status = qa["status"]
            item.qa_report_path = "03_metadata/qa-report.json"
            write_metadata(item, item_dir, None)
        db.commit()
        db.refresh(item)
        return item
    except Exception:
        db.rollback()
        shutil.rmtree(item_dir, ignore_errors=True)
        raise


def store_upload(
    db: Session,
    settings: Settings,
    upload: UploadFile,
    title: str | None,
) -> ArchiveItem:
    filename = safe_filename(upload.filename)
    now = datetime.now(timezone.utc)
    item_title = title.strip() if title and title.strip() else Path(filename).stem
    item_key, item_path, item_dir = _new_item_dir(settings, item_title, filename, now)
    original_dir = item_dir / "01_original"
    original_dir.mkdir()
    original_file = original_dir / filename
    temporary_file = original_dir / f".{filename}.part"
    digest = hashlib.sha256()
    size = 0

    try:
        with temporary_file.open("xb") as destination:
            while chunk := upload.file.read(CHUNK_SIZE):
                size += len(chunk)
                if size > settings.max_upload_bytes:
                    raise HTTPException(
                        status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                        detail=f"文件超过 {settings.max_upload_bytes} bytes 限制",
                    )
                digest.update(chunk)
                destination.write(chunk)
            destination.flush()
            os.fsync(destination.fileno())
        temporary_file.replace(original_file)
    except Exception:
        shutil.rmtree(item_dir, ignore_errors=True)
        raise
    finally:
        upload.file.close()

    digest_value = digest.hexdigest()
    existing = _find_existing_file_item(db, digest_value, size)
    if existing is not None:
        staged_upload = settings.archive_dir / f".reuse-upload-{uuid4().hex}.part"
        original_file.replace(staged_upload)
        shutil.rmtree(item_dir, ignore_errors=True)
        try:
            return _reuse_existing_upload(
                db,
                settings,
                existing,
                upload.content_type,
                staged_upload,
            )
        finally:
            staged_upload.unlink(missing_ok=True)

    item = ArchiveItem(
        source_type="file",
        source_uri=None,
        item_key=item_key,
        item_path=item_path,
        original_path=f"01_original/{filename}",
        original_filename=filename,
        media_type=upload.content_type,
        size_bytes=size,
        sha256=digest_value,
        title=item_title,
        status="stored",
        created_at=now,
    )
    return _commit_item(db, settings, item, item_dir, queue_processing=True)


def store_url(
    db: Session,
    settings: Settings,
    url: str,
    title: str | None,
) -> ArchiveItem:
    now = datetime.now(timezone.utc)
    item_title = title.strip() if title and title.strip() else url
    item_key, item_path, item_dir = _new_item_dir(settings, item_title, "url.txt", now)
    original_dir = item_dir / "01_original"
    original_dir.mkdir()
    payload = (url + "\n").encode("utf-8")
    original_file = original_dir / "url.txt"
    temporary_file = original_dir / ".url.txt.part"
    try:
        with temporary_file.open("xb") as destination:
            destination.write(payload)
            destination.flush()
            os.fsync(destination.fileno())
        temporary_file.replace(original_file)
    except Exception:
        shutil.rmtree(item_dir, ignore_errors=True)
        raise

    item = ArchiveItem(
        source_type="url",
        source_uri=url,
        item_key=item_key,
        item_path=item_path,
        original_path="01_original/url.txt",
        original_filename="url.txt",
        media_type="text/uri-list",
        size_bytes=len(payload),
        sha256=hashlib.sha256(payload).hexdigest(),
        title=item_title,
        status="recorded_not_fetched",
        created_at=now,
    )
    return _commit_item(db, settings, item, item_dir)
