from __future__ import annotations

import json
import os
import time
import re
from pathlib import Path
from typing import Callable
from urllib.parse import quote
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models import ArchiveItem, ProcessingJob


def atomic_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{uuid4().hex}.part")
    try:
        with temporary.open("x", encoding="utf-8", newline="\n") as destination:
            destination.write(content)
            destination.flush()
            os.fsync(destination.fileno())
        for attempt in range(10):
            try:
                temporary.replace(path)
                break
            except PermissionError:
                if attempt == 9:
                    raise
                time.sleep(0.05 * (attempt + 1))
    finally:
        temporary.unlink(missing_ok=True)


def derived_paths(item: ArchiveItem, item_dir: Path, has_ocr: bool | None = None) -> dict:
    document = "99_document/document.md"
    ocr = "02_ocr/ocr.txt"
    return {
        "original_file": item.original_path,
        "document_file": document if (item_dir / document).is_file() else None,
        "ocr_file": ocr if (has_ocr is True or (item_dir / ocr).is_file()) else None,
        "derived_text_file": (
            "03_metadata/legacy/text.txt"
            if (item_dir / "03_metadata/legacy/text.txt").is_file()
            else None
        ),
        "processing_file": (
            "03_metadata/processing.json"
            if (item_dir / "03_metadata/processing.json").is_file()
            else None
        ),
        "qa_report_file": (
            "03_metadata/qa-report.json"
            if (item_dir / "03_metadata/qa-report.json").is_file()
            else None
        ),
        "pdf_analysis_file": (
            "03_metadata/pdf-analysis.json"
            if (item_dir / "03_metadata/pdf-analysis.json").is_file()
            else None
        ),
        "image_analysis_file": (
            "03_metadata/image-analysis.json"
            if (item_dir / "03_metadata/image-analysis.json").is_file()
            else None
        ),
        "compatibility_metadata_file": "03_metadata/legacy/metadata.json",
        "compatibility_document_file": "03_metadata/legacy/item.md",
    }


def metadata_payload(
    item: ArchiveItem,
    item_dir: Path,
    job: ProcessingJob | None = None,
    *,
    has_ocr: bool | None = None,
) -> dict:
    processing_status = job.status if job is not None else None
    paths = derived_paths(item, item_dir, has_ocr)
    return {
        "schema_version": 3,
        "id": item.id,
        "item_key": item.item_key,
        "title": item.title,
        "source_type": item.source_type,
        "source_uri": item.source_uri,
        "source_url": item.source_uri,
        "source_platform": None,
        "author": None,
        "published_at": None,
        "captured_at": item.created_at.isoformat(),
        "created_at": item.created_at.isoformat(),
        "language": None,
        "content_type": item.media_type,
        "original_filename": item.original_filename,
        "original_path": item.original_path,
        "original_file": paths["original_file"],
        "document_file": paths["document_file"],
        "transcript_file": None,
        "ocr_file": paths["ocr_file"],
        "media_type": item.media_type,
        "size_bytes": item.size_bytes,
        "hash": item.sha256,
        "sha256": item.sha256,
        "item_status": item.status,
        "processing_status": processing_status,
        "qa_status": item.qa_status,
        "status": processing_status or item.status,
        "derived_paths": paths,
    }


def write_metadata(
    item: ArchiveItem,
    item_dir: Path,
    job: ProcessingJob | None = None,
    *,
    has_ocr: bool | None = None,
) -> None:
    content = json.dumps(
        metadata_payload(item, item_dir, job, has_ocr=has_ocr),
        ensure_ascii=False,
        indent=2,
    ) + "\n"
    atomic_text(item_dir / "03_metadata" / "metadata.json", content)


def _metadata_lines(item: ArchiveItem) -> list[str]:
    source = item.source_uri or item.original_filename
    return [
        "## Metadata",
        "",
        f"- ID: {item.id}",
        f"- Source: {source}",
        f"- URL: {item.source_uri or '—'}",
        "- Platform: —",
        "- Author: —",
        "- Published: —",
        f"- Captured: {item.created_at.isoformat()}",
        "- Language: —",
        f"- Type: {item.media_type or item.source_type}",
    ]


def build_document(
    item: ArchiveItem,
    pages: list[dict] | None = None,
    tags: list[str] | None = None,
) -> str:
    title = item.title or item.original_filename
    lines = [f"# {title}", "", *_metadata_lines(item)]
    pages = pages or []

    def asset_lines(page: dict) -> list[str]:
        result: list[str] = []
        for index, asset in enumerate(page.get("assets") or [], start=1):
            path = str(asset.get("path") or "")
            if not path:
                continue
            role = asset.get("role", "image")
            alt = (
                f"第 {page.get('page', 1)} 页页面快照"
                if role == "page_snapshot"
                else f"第 {page.get('page', 1)} 页图片 {index}"
            )
            encoded_path = quote(path, safe="/._-")
            result.extend(["", f"![{alt}]({encoded_path})"])
        return result

    image_page = next((page for page in pages if page.get("kind") == "image"), None)
    if image_page is not None:
        analysis = image_page.get("analysis") or {}
        classification = analysis.get("classification") or {}
        vision = analysis.get("vision") or {}
        orientation = {
            "landscape": "横图",
            "portrait": "竖图",
            "square": "方图",
        }.get(analysis.get("orientation"), "未知")
        colors = ", ".join(
            str(color.get("hex"))
            for color in (analysis.get("dominant_colors") or [])
            if color.get("hex")
        ) or "—"
        image_type = {
            "text": "文字型图片",
            "visual": "视觉型图片",
        }.get(classification.get("type"), "未判断")
        lines.extend(
            [
                "",
                "---",
                "",
                "## 图片预览",
                *asset_lines(image_page),
                "",
                "---",
                "",
                "## 图片信息",
                "",
                f"- 尺寸：{analysis.get('width', '—')} × {analysis.get('height', '—')} px",
                f"- 宽高比：{analysis.get('aspect_ratio', '—')}",
                f"- 方向：{orientation}",
                f"- 判断：{image_type}",
                f"- 主要颜色：{colors}",
                "",
                "## 图片说明",
                "",
                str(
                    vision.get("description")
                    or vision.get("notice")
                    or "未启用视觉 AI，不对图片内容作猜测。"
                ),
                "",
                "## OCR 文字",
                "",
                str(image_page.get("text") or "未识别到文字。"),
            ]
        )

    document_pages = [page for page in pages if page.get("kind") != "image"]
    if document_pages:
        lines.extend(["", "---", "", "## Original Content"])
        for page in sorted(document_pages, key=lambda value: value.get("page", 0)):
            method_note = {
                "native": "原生文字",
                "ocr": "OCR",
                "hybrid": "原生文字 + 视觉区域 OCR",
            }.get(page.get("method"), "文字提取")
            lines.extend(
                [
                    "",
                    f"### 第 {page['page']} 页",
                    "",
                    f"> 提取方式：{method_note}",
                    "",
                    *asset_lines(page),
                    str(page.get("text") or ""),
                ]
            )
    elif item.source_type == "url":
        lines.extend(
            [
                "",
                "---",
                "",
                "## Original Content",
                "",
                item.source_uri or "",
                "",
                "> MVP 0.3 仅记录网址，不联网抓取网页内容。",
            ]
        )

    lines.extend(
        [
            "",
            "---",
            "",
            "## Attachments",
            "",
            f"- [{item.original_filename}](../{item.original_path})",
            "",
            "---",
            "",
            "## Tags",
            "",
        ]
    )
    lines.extend([f"- {tag}" for tag in (tags or [])] or ["- 暂无"])
    return "\n".join(lines).rstrip() + "\n"


def write_document(
    item: ArchiveItem,
    item_dir: Path,
    pages: list[dict] | None = None,
    tags: list[str] | None = None,
) -> None:
    content = build_document(item, pages, tags)
    atomic_text(item_dir / "99_document" / "document.md", content)


def refresh_document_attachment(item: ArchiveItem, item_dir: Path) -> None:
    """Refresh a migrated document's title and original-file link without losing its body."""
    path = item_dir / "99_document" / "document.md"
    if not path.is_file():
        write_document(item, item_dir)
        return
    content = path.read_text(encoding="utf-8")
    title = item.title or Path(item.original_filename).stem
    lines = content.splitlines()
    if lines and lines[0].startswith("# "):
        lines[0] = f"# {title}"
        content = "\n".join(lines) + ("\n" if content.endswith("\n") else "")
    attachment = f"- [{item.original_filename}](../{item.original_path})"
    refreshed, replacements = re.subn(
        r"(?m)^- \[[^\]]*\]\(\.\./[^)\r\n]+\)$", attachment, content, count=1
    )
    if replacements == 0:
        refreshed = content
    if refreshed != path.read_text(encoding="utf-8"):
        atomic_text(path, refreshed)


def backfill_standard_artifacts(
    session_factory: Callable[[], Session], archive_dir: Path
) -> int:
    """Give every legacy item a readable Markdown document and metadata folder."""
    with session_factory() as db:
        items = list(
            db.scalars(
                select(ArchiveItem).options(selectinload(ArchiveItem.processing_job))
            )
        )
        updated = 0
        for item in items:
            item_dir = archive_dir / item.item_path
            document_path = item_dir / "99_document" / "document.md"
            metadata_path = item_dir / "03_metadata" / "metadata.json"
            if not document_path.is_file():
                write_document(item, item_dir)
                updated += 1
            if not metadata_path.is_file():
                write_metadata(item, item_dir, item.processing_job)
                updated += 1
        return updated
