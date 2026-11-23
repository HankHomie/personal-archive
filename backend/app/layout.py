from __future__ import annotations

import hashlib
import json
import re
import shutil
from pathlib import Path
from typing import Callable

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import ArchiveItem

TOP_LEVEL_DIRS = ("01_original", "02_ocr", "03_metadata", "99_document")
INVALID_PATH_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]+')
WHITESPACE = re.compile(r"\s+")


def safe_title(value: str | None) -> str:
    title = INVALID_PATH_CHARS.sub("_", value or "")
    title = WHITESPACE.sub("_", title).strip(" ._")
    return title[:80].rstrip(" ._") or "未命名"


def canonical_item_path(item: ArchiveItem) -> str:
    created = item.created_at.strftime("%Y-%m-%d_%H%M")
    title = item.title
    if not title or title == item.original_filename:
        title = Path(item.original_filename).stem
    return f"{created}_{safe_title(title)}_{item.item_key[:8]}"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        while chunk := source.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def _merge_tree(source: Path, target: Path) -> None:
    if not source.exists():
        return
    target.mkdir(parents=True, exist_ok=True)
    for child in source.iterdir():
        destination = target / child.name
        if child.is_dir():
            _merge_tree(child, destination)
        elif not destination.exists():
            child.replace(destination)
        else:
            if child.stat().st_size != destination.stat().st_size or sha256_file(
                child
            ) != sha256_file(destination):
                raise RuntimeError(f"迁移发现冲突文件且内容不同：{destination}")
            child.unlink()
    source.rmdir()


def _migrate_contents(item_dir: Path) -> None:
    mappings = (
        ("original", "01_original"),
        ("ocr", "02_ocr"),
        ("metadata", "03_metadata"),
        ("document", "99_document"),
    )
    for old, new in mappings:
        source = item_dir / old
        if source.exists():
            _merge_tree(source, item_dir / new)

    nested_metadata = item_dir / "03_metadata" / "03_metadata"
    if nested_metadata.is_dir():
        _merge_tree(nested_metadata, item_dir / "03_metadata")

    legacy = item_dir / "03_metadata" / "legacy"
    for source, destination in (
        (item_dir / "processing.json", item_dir / "03_metadata" / "processing.json"),
        (item_dir / "qa-report.json", item_dir / "03_metadata" / "qa-report.json"),
        (item_dir / "derived" / "text.txt", legacy / "text.txt"),
        (item_dir / "metadata.json", legacy / "metadata.json"),
        (item_dir / "item.md", legacy / "item.md"),
    ):
        if source.is_file():
            destination.parent.mkdir(parents=True, exist_ok=True)
            if not destination.exists():
                source.replace(destination)
            else:
                source.unlink()
    derived = item_dir / "derived"
    if derived.is_dir() and not any(derived.iterdir()):
        derived.rmdir()
    # Keep the item root strictly limited to the four versioned directories.
    for child in list(item_dir.iterdir()):
        if child.name in TOP_LEVEL_DIRS:
            continue
        destination = legacy / child.name
        destination.parent.mkdir(parents=True, exist_ok=True)
        if child.is_dir():
            _merge_tree(child, destination)
        elif not destination.exists():
            child.replace(destination)
        else:
            child.unlink()


def _original_candidates(item: ArchiveItem, archive_dir: Path) -> list[Path]:
    """Return every plausible registered-original location without touching disk."""
    old_dir = archive_dir / item.item_path
    new_dir = archive_dir / canonical_item_path(item)
    name = Path(item.original_path).name
    candidates = (
        old_dir / item.original_path,
        old_dir / "original" / name,
        old_dir / "01_original" / name,
        new_dir / item.original_path,
        new_dir / "original" / name,
        new_dir / "01_original" / name,
    )
    unique: list[Path] = []
    for candidate in candidates:
        if candidate not in unique:
            unique.append(candidate)
    return unique


def _preflight_originals(items: list[ArchiveItem], archive_dir: Path) -> None:
    """Reject unsafe migrations before any database or filesystem modification."""
    available_hashes: set[str] = set()
    missing: list[ArchiveItem] = []
    for item in items:
        existing = [path for path in _original_candidates(item, archive_dir) if path.is_file()]
        if not existing:
            missing.append(item)
            continue
        for path in existing:
            actual = sha256_file(path)
            if actual != item.sha256:
                raise RuntimeError(
                    f"迁移前原件哈希校验失败：item {item.id}，"
                    f"期望 {item.sha256}，实际 {actual}"
                )
        available_hashes.add(item.sha256)
    without_donor = [str(item.id) for item in missing if item.sha256 not in available_hashes]
    if without_donor:
        raise RuntimeError(
            "迁移前发现缺失原件且没有同 SHA-256 供体：item "
            + ", ".join(without_donor)
        )


def _needs_content_migration(item_dir: Path) -> bool:
    legacy_names = {
        "original",
        "ocr",
        "metadata",
        "document",
        "processing.json",
        "qa-report.json",
        "derived",
        "metadata.json",
        "item.md",
    }
    return item_dir.is_dir() and (
        (item_dir / "03_metadata" / "03_metadata").is_dir()
        or any(
            child.name in legacy_names or child.name not in TOP_LEVEL_DIRS
            for child in item_dir.iterdir()
        )
    )


def migrate_archive_layout(
    session_factory: Callable[[], Session], archive_dir: Path
) -> int:
    """Migrate every database-backed item to the 0.3.3 layout, idempotently."""
    from app.artifacts import atomic_text, refresh_document_attachment, write_metadata
    from app.processing import enqueue, is_processable, processing_payload, utcnow
    from app.qa import run_qa

    with session_factory() as db:
        items = list(db.scalars(select(ArchiveItem).order_by(ArchiveItem.id)))
        _preflight_originals(items, archive_dir)
        changed_items: list[ArchiveItem] = []
        for item in items:
            old_dir = archive_dir / item.item_path
            old_original_name = Path(item.original_path).name
            new_path = canonical_item_path(item)
            new_dir = archive_dir / new_path
            item_changed = (
                item.item_path != new_path
                or item.original_path != f"01_original/{item.original_filename}"
                or _needs_content_migration(old_dir)
            )
            if old_dir != new_dir and old_dir.exists():
                if new_dir.exists():
                    _merge_tree(old_dir, new_dir)
                else:
                    old_dir.replace(new_dir)
            new_dir.mkdir(parents=True, exist_ok=True)
            _migrate_contents(new_dir)
            expected_original = f"01_original/{item.original_filename}"
            migrated_original = new_dir / "01_original" / old_original_name
            expected_original_file = new_dir / expected_original
            if migrated_original.is_file() and migrated_original != expected_original_file:
                expected_original_file.parent.mkdir(parents=True, exist_ok=True)
                if not expected_original_file.exists():
                    migrated_original.replace(expected_original_file)
            if item.item_path != new_path or item.original_path != expected_original:
                item.item_path = new_path
                item.original_path = expected_original
            if item_changed:
                changed_items.append(item)

        # Restore a missing original from another item with the same database SHA.
        by_hash: dict[str, list[Path]] = {}
        for item in items:
            candidate = archive_dir / item.item_path / item.original_path
            if candidate.is_file():
                by_hash.setdefault(item.sha256, []).append(candidate)
        for item in items:
            destination = archive_dir / item.item_path / item.original_path
            if destination.is_file():
                continue
            source = next(
                (
                    path
                    for path in by_hash.get(item.sha256, [])
                    if path.is_file() and sha256_file(path) == item.sha256
                ),
                None,
            )
            if source is not None:
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, destination)
                if item not in changed_items:
                    changed_items.append(item)

        db.flush()
        for item in changed_items:
            job = item.processing_job
            if is_processable(item.original_filename, item.media_type):
                if job is None:
                    job = enqueue(db, item)
                else:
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
                item.qa_status = None
                item.qa_report_path = None
                (
                    archive_dir
                    / item.item_path
                    / "03_metadata"
                    / "qa-report.json"
                ).unlink(missing_ok=True)
            db.flush()
            refresh_document_attachment(item, archive_dir / item.item_path)
            if job is not None:
                atomic_text(
                    archive_dir / item.item_path / "03_metadata" / "processing.json",
                    json.dumps(
                        processing_payload(job), ensure_ascii=False, indent=2
                    )
                    + "\n",
                )
            write_metadata(item, archive_dir / item.item_path, job)
            if not is_processable(item.original_filename, item.media_type):
                qa = run_qa(item, None, archive_dir / item.item_path, [])
                item.qa_status = qa["status"]
                item.qa_report_path = "03_metadata/qa-report.json"
                write_metadata(item, archive_dir / item.item_path, None)
        db.commit()
        return len(changed_items)
