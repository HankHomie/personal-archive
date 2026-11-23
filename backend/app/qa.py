from __future__ import annotations

import json
import re
import unicodedata
from collections import Counter
from pathlib import Path
from urllib.parse import unquote

from app.artifacts import atomic_text
from app.layout import TOP_LEVEL_DIRS, sha256_file
from app.models import ArchiveItem, ProcessingJob


IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png"}
IMAGE_MEDIA_TYPES = {"image/jpeg", "image/png"}
MARKDOWN_IMAGE = re.compile(r"!\[[^\]]*\]\(([^)]+)\)")


def _garbled_score(text: str) -> float:
    if not text:
        return 0.0
    suspicious = sum(
        character == "\ufffd"
        or (unicodedata.category(character).startswith("C") and character not in "\n\r\t")
        for character in text
    )
    return suspicious / len(text)


def _image_check(item: ArchiveItem, original: Path) -> dict | None:
    if (
        original.suffix.lower() not in IMAGE_SUFFIXES
        and (item.media_type or "").lower() not in IMAGE_MEDIA_TYPES
    ):
        return None
    try:
        from PIL import Image

        with Image.open(original) as image:
            width, height = image.size
            image.verify()
        return {
            "status": "pass" if width > 0 and height > 0 else "fail",
            "width": width,
            "height": height,
        }
    except Exception as error:
        return {"status": "fail", "error": str(error)[:1000]}


def _resource_checks(item_dir: Path) -> tuple[dict, dict]:
    document = item_dir / "99_document" / "document.md"
    if not document.is_file():
        return (
            {"status": "fail", "references": [], "missing": ["99_document/document.md"]},
            {"status": "fail", "checked": [], "unreadable": ["99_document/document.md"]},
        )
    references = MARKDOWN_IMAGE.findall(document.read_text(encoding="utf-8"))
    missing: list[str] = []
    unreadable: list[dict] = []
    checked: list[str] = []
    root = item_dir.resolve()
    for reference in references:
        target = (document.parent / unquote(reference)).resolve()
        try:
            target.relative_to(root)
        except ValueError:
            missing.append(reference)
            continue
        if not target.is_file():
            missing.append(reference)
            continue
        checked.append(reference)
        try:
            from PIL import Image

            with Image.open(target) as image:
                width, height = image.size
                image.verify()
            if width <= 0 or height <= 0:
                unreadable.append({"path": reference, "error": "图片尺寸无效"})
        except Exception as error:
            unreadable.append({"path": reference, "error": str(error)[:500]})
    return (
        {
            "status": "fail" if missing else "pass",
            "references": references,
            "missing": missing,
        },
        {
            "status": "fail" if unreadable else "pass",
            "checked": checked,
            "unreadable": unreadable,
        },
    )


def run_qa(
    item: ArchiveItem, job: ProcessingJob | None, item_dir: Path, pages: list[dict]
) -> dict:
    original = item_dir / item.original_path
    actual_hash = sha256_file(original) if original.is_file() else None
    page_values = [str(page.get("text") or "") for page in pages]
    normalized = [" ".join(value.split()) for value in page_values]
    counts = Counter(value for value in normalized if value)
    duplicate_pages = [
        pages[index].get("page", index + 1)
        for index, value in enumerate(normalized)
        if value and counts[value] > 1
    ]
    empty_pages = [
        pages[index].get("page", index + 1)
        for index, value in enumerate(normalized)
        if not value
    ]
    garbled_pages = [
        pages[index].get("page", index + 1)
        for index, value in enumerate(page_values)
        if _garbled_score(value) > 0.01
    ]
    allowed = set(TOP_LEVEL_DIRS)
    unexpected = sorted(path.name for path in item_dir.iterdir() if path.name not in allowed)
    required_missing = [
        name
        for name in ("01_original", "03_metadata", "99_document")
        if not (item_dir / name).is_dir()
    ]
    checks = {
        "hash": {
            "status": "pass" if actual_hash == item.sha256 else "fail",
            "expected": item.sha256,
            "actual": actual_hash,
        },
        "page_count": {
            "status": "pass" if job is None or job.page_count == len(pages) else "fail",
            "applicable": job is not None,
            "expected": job.page_count if job is not None else None,
            "actual": len(pages),
        },
        "duplicate_pages": {
            "status": "warning" if duplicate_pages else "pass",
            "pages": duplicate_pages,
        },
        "empty_pages": {
            "status": "warning" if empty_pages else "pass",
            "pages": empty_pages,
        },
        "garbled_text": {
            "status": "warning" if garbled_pages else "pass",
            "pages": garbled_pages,
        },
        "structure": {
            "status": "fail" if required_missing or unexpected else "pass",
            "missing": required_missing,
            "unexpected": unexpected,
        },
    }
    references_check, readability_check = _resource_checks(item_dir)
    checks["resource_references"] = references_check
    checks["referenced_images"] = readability_check
    image_check = _image_check(item, original)
    if image_check is not None:
        checks["image"] = image_check
    statuses = {check["status"] for check in checks.values()}
    status = "failed" if "fail" in statuses else "warning" if "warning" in statuses else "passed"
    report = {
        "schema_version": 1,
        "item_id": item.id,
        "status": status,
        "checks": checks,
    }
    atomic_text(
        item_dir / "03_metadata" / "qa-report.json",
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
    )
    return report
