from __future__ import annotations

import json
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Callable

from sqlalchemy import delete, select, text
from sqlalchemy.orm import Session

from app.artifacts import atomic_text, write_document, write_metadata
from app.config import Settings
from app.document_analysis import analyze_image, analyze_pdf
from app.models import ArchiveItem, ItemTag, ProcessingJob
from app.qa import run_qa

PROCESSABLE_EXTENSIONS = {".pdf", ".jpg", ".jpeg", ".png"}
PROCESSABLE_MEDIA_TYPES = {"application/pdf", "image/jpeg", "image/png"}
RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("投资", ("投资", "估值", "收益率", "持仓", "研报")),
    ("A股", ("a股", "沪深", "上证", "深证", "创业板", "科创板")),
    ("港股", ("港股", "恒生", "港交所")),
    ("美股", ("美股", "纳斯达克", "标普", "纽交所")),
    ("公司研究", ("公司研究", "营业收入", "净利润", "财报", "业绩")),
    ("宏观经济", ("宏观", "通胀", "利率", "汇率", "央行")),
    ("发票", ("发票", "invoice", "税号", "价税合计")),
    ("合同", ("合同", "contract", "甲方", "乙方")),
    ("证件", ("身份证", "护照", "驾驶证", "passport")),
    ("财务", ("金额", "收据", "账单", "付款", "银行")),
    ("医疗", ("医院", "诊断", "处方", "病历")),
    ("教育", ("学校", "成绩单", "证书", "毕业")),
)


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def is_processable(filename: str, media_type: str | None) -> bool:
    return Path(filename).suffix.lower() in PROCESSABLE_EXTENSIONS or (
        media_type or ""
    ).lower() in PROCESSABLE_MEDIA_TYPES


def enqueue(db: Session, item: ArchiveItem) -> ProcessingJob | None:
    if not is_processable(item.original_filename, item.media_type):
        return None
    job = ProcessingJob(
        item=item,
        status="queued",
        stage="queued",
        progress_current=0,
        attempts=0,
        queued_at=utcnow(),
    )
    db.add(job)
    return job


def processing_payload(job: ProcessingJob, pages: list[dict] | None = None) -> dict:
    page_summaries = [
        {
            "page": page.get("page"),
            "method": page.get("method"),
            "characters": page.get("characters", 0),
        }
        for page in (pages or [])
    ]
    return {
        "schema_version": 1,
        "job_id": job.id,
        "item_id": job.item_id,
        "status": job.status,
        "stage": job.stage,
        "progress_current": job.progress_current,
        "progress_total": job.progress_total,
        "method": job.method,
        "page_count": job.page_count,
        "text_chars": job.text_chars,
        "attempts": job.attempts,
        "error_message": job.error_message,
        "queued_at": job.queued_at.isoformat() if job.queued_at else None,
        "started_at": job.started_at.isoformat() if job.started_at else None,
        "finished_at": job.finished_at.isoformat() if job.finished_at else None,
        # processing.json is a compact operational sidecar, never a text store.
        "pages": page_summaries,
    }


def write_processing_sidecar(
    settings: Settings,
    item: ArchiveItem,
    job: ProcessingJob,
    pages: list[dict] | None = None,
    *,
    update_metadata: bool = True,
) -> None:
    item_dir = settings.archive_dir / item.item_path
    path = item_dir / "03_metadata" / "processing.json"
    atomic_text(path, json.dumps(processing_payload(job, pages), ensure_ascii=False, indent=2) + "\n")
    if update_metadata:
        write_metadata(item, item_dir, job)


@lru_cache(maxsize=1)
def get_ocr_engine():
    try:
        from rapidocr import RapidOCR
    except ImportError as error:
        raise RuntimeError("RapidOCR 未安装，无法执行离线 OCR") from error
    return RapidOCR()


def _ocr_image(image) -> str:
    result = get_ocr_engine()(image)
    if hasattr(result, "txts"):
        return "\n".join(str(value) for value in (result.txts or []) if value)
    legacy = result[0] if isinstance(result, tuple) else result
    if not legacy:
        return ""
    return "\n".join(
        str(row[1]) for row in legacy if isinstance(row, (list, tuple)) and len(row) > 1
    )


def extract_image(
    path: Path, progress: Callable[[dict, int], None] | None = None
) -> tuple[str, list[dict]]:
    value, pages, _ = analyze_image(path, _ocr_image, progress)
    return value, pages


def extract_pdf(
    path: Path, progress: Callable[[dict, int], None] | None = None
) -> tuple[str, list[dict]]:
    try:
        import pymupdf  # noqa: F401
    except ImportError as error:
        raise RuntimeError("PyMuPDF 未安装，无法处理 PDF") from error
    value, pages, _ = analyze_pdf(path, _ocr_image, progress)
    return value, pages


def write_analysis_sidecar(item_dir: Path, pages: list[dict]) -> None:
    metadata_dir = item_dir / "03_metadata"
    image_page = next((page for page in pages if page.get("kind") == "image"), None)
    if image_page is not None:
        payload = image_page.get("analysis") or {}
        atomic_text(
            metadata_dir / "image-analysis.json",
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        )
        (metadata_dir / "pdf-analysis.json").unlink(missing_ok=True)
        return
    pdf_pages = [page for page in pages if page.get("kind") == "pdf"]
    if pdf_pages:
        payload = {
            "schema_version": 1,
            "kind": "pdf",
            "engine": "PyMuPDF",
            "page_count": len(pdf_pages),
            "pages": [
                {
                    key: value
                    for key, value in page.items()
                    if key not in {"text", "ocr_text"}
                }
                for page in pdf_pages
            ],
        }
        atomic_text(
            metadata_dir / "pdf-analysis.json",
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        )
        (metadata_dir / "image-analysis.json").unlink(missing_ok=True)


def extract_text(
    path: Path,
    media_type: str | None = None,
    progress: Callable[[dict, int], None] | None = None,
) -> tuple[str, list[dict]]:
    suffix = path.suffix.lower()
    if suffix == ".pdf" or media_type == "application/pdf":
        return extract_pdf(path, progress)
    if suffix in {".jpg", ".jpeg", ".png"} or media_type in {"image/jpeg", "image/png"}:
        return extract_image(path, progress)
    raise ValueError(f"不支持处理的文件类型：{suffix or media_type}")


def rule_tags(text_value: str, filename: str = "") -> list[str]:
    """Return at most five strong, explainable topic matches."""
    text_value = text_value.casefold()
    filename = filename.casefold()
    threshold = 1 if len(text_value) <= 500 else max(2, len(text_value) // 20_000)
    scored: list[tuple[int, str]] = []
    for name, keywords in RULES:
        filename_hit = any(word.casefold() in filename for word in keywords)
        count = sum(text_value.count(word.casefold()) for word in keywords)
        if filename_hit or count >= threshold:
            scored.append((count + (threshold * 2 if filename_hit else 0), name))
    scored.sort(key=lambda value: (-value[0], value[1]))
    return [name for _, name in scored[:5]]


def format_tag(filename: str, media_type: str | None = None) -> str:
    suffix = Path(filename).suffix.lower()
    if suffix == ".pdf" or media_type == "application/pdf":
        return "PDF"
    if suffix in {".jpg", ".jpeg"} or media_type == "image/jpeg":
        return "JPEG"
    if suffix == ".png" or media_type == "image/png":
        return "PNG"
    return (suffix.removeprefix(".") or "未知格式").upper()


def extraction_method(pages: list[dict]) -> str | None:
    methods = {str(page["method"]) for page in pages if page.get("method")}
    if not methods:
        return None
    return next(iter(methods)) if len(methods) == 1 else "hybrid"


def extraction_tag(method: str | None) -> str | None:
    if method is None:
        return None
    return {"native": "原生文本", "ocr": "OCR", "hybrid": "混合提取"}.get(method)


def page_texts(value: str, pages: list[dict]) -> list[dict]:
    """Keep page text in document artifacts while tolerating legacy extractors."""
    if not pages:
        return []
    if all("text" in page for page in pages):
        return pages
    chunks = value.split("\n\n")
    if len(chunks) != len(pages):
        chunks = [value, *([""] * (len(pages) - 1))]
    return [{**page, "text": page.get("text", chunks[index])} for index, page in enumerate(pages)]


def backfill_processing_jobs(
    session_factory: Callable[[], Session], settings: Settings | None = None
) -> int:
    """Create missing jobs and requeue results created before MVP 0.3.3."""
    with session_factory() as db:
        # The API and worker may start together. Serialize discovery and inserts
        # so the unique item_id constraint remains an idempotency guard.
        db.execute(text("BEGIN IMMEDIATE"))
        db.execute(
            text(
                "DELETE FROM item_tags "
                "WHERE item_id NOT IN (SELECT id FROM archive_items)"
            )
        )
        db.execute(
            text(
                "DELETE FROM processing_jobs "
                "WHERE item_id NOT IN (SELECT id FROM archive_items)"
            )
        )
        items = list(
            db.scalars(
                select(ArchiveItem)
                .outerjoin(ProcessingJob)
                .where(ProcessingJob.id.is_(None))
                .order_by(ArchiveItem.id)
            )
        )
        created: list[tuple[ArchiveItem, ProcessingJob]] = []
        for item in items:
            job = enqueue(db, item)
            if job is not None:
                created.append((item, job))
        refreshed: list[tuple[ArchiveItem, ProcessingJob]] = []
        if settings is not None:
            completed_jobs = list(
                db.scalars(
                    select(ProcessingJob)
                    .where(ProcessingJob.status == "succeeded")
                    .order_by(ProcessingJob.id)
                )
            )
            for job in completed_jobs:
                item = job.item
                suffix = Path(item.original_filename).suffix.lower()
                analysis_name = (
                    "pdf-analysis.json"
                    if suffix == ".pdf" or item.media_type == "application/pdf"
                    else "image-analysis.json"
                )
                analysis_path = (
                    settings.archive_dir
                    / item.item_path
                    / "03_metadata"
                    / analysis_name
                )
                if analysis_path.is_file():
                    continue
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
                refreshed.append((item, job))
        db.flush()
        if settings is not None:
            for item, job in [*created, *refreshed]:
                write_processing_sidecar(settings, item, job)
        db.commit()
        return len(created) + len(refreshed)


def recover_interrupted_jobs(session_factory: Callable[[], Session]) -> int:
    with session_factory() as db:
        jobs = list(
            db.scalars(
                select(ProcessingJob).where(ProcessingJob.status == "running")
            )
        )
        for job in jobs:
            job.status = "queued"
            job.stage = "queued"
            job.error_message = "Worker 中断，任务已自动恢复"
            job.started_at = None
        db.commit()
        return len(jobs)


def claim_next_job(session_factory: Callable[[], Session]) -> int | None:
    """Claim one job under SQLite's write lock; only one worker can win."""
    with session_factory() as db:
        db.execute(text("BEGIN IMMEDIATE"))
        job = db.scalar(
            select(ProcessingJob)
            .where(ProcessingJob.status == "queued")
            .order_by(ProcessingJob.queued_at, ProcessingJob.id)
            .limit(1)
        )
        if job is None:
            db.commit()
            return None
        job.status = "running"
        job.stage = "preparing"
        job.progress_current = 0
        job.progress_total = None
        job.method = None
        job.page_count = None
        job.text_chars = None
        job.attempts += 1
        job.error_message = None
        job.started_at = utcnow()
        job.finished_at = None
        job_id = job.id
        db.commit()
        return job_id


def process_job(
    job_id: int, session_factory: Callable[[], Session], settings: Settings
) -> bool:
    pages: list[dict] = []
    with session_factory() as db:
        job = db.get(ProcessingJob, job_id)
        if job is None:
            return False
        item_id = job.item_id
        item_path = job.item.item_path
        original_path = job.item.original_path
        original_filename = job.item.original_filename
        media_type = job.item.media_type
    original = settings.archive_dir / item_path / original_path

    def report_progress(page: dict, total: int) -> None:
        pages.append(page)
        with session_factory() as progress_db:
            progress_job = progress_db.get(ProcessingJob, job_id)
            if progress_job is None:
                return
            progress_job.stage = "ocr" if page["method"] == "ocr" else "extracting_text"
            progress_job.progress_current = len(pages)
            progress_job.progress_total = total
            progress_job.page_count = total
            progress_job.method = extraction_method(pages)
            progress_job.text_chars = sum(int(value["characters"]) for value in pages)
            progress_db.flush()
            write_processing_sidecar(
                settings,
                progress_job.item,
                progress_job,
                pages,
                update_metadata=False,
            )
            progress_db.commit()

    try:
        value, extracted_pages = extract_text(original, media_type, report_progress)
        if not pages:
            pages.extend(extracted_pages)
        pages = page_texts(value, pages)
        method = extraction_method(pages)
        with session_factory() as db:
            job = db.get(ProcessingJob, job_id)
            if job is None:
                return False
            item = job.item
            atomic_text(
                settings.archive_dir / item.item_path / "03_metadata" / "legacy" / "text.txt",
                value + ("\n" if value else ""),
            )
            db.execute(
                delete(ItemTag).where(
                    ItemTag.item_id == item.id,
                    ItemTag.source.in_(("format", "extraction", "rule", "analysis")),
                )
            )
            db.add(
                ItemTag(
                    item_id=item.id,
                    name=format_tag(original_filename, media_type),
                    source="format",
                    confidence=1.0,
                )
            )
            method_tag = extraction_tag(method)
            rule_names = rule_tags(value, item.original_filename)
            image_page = next(
                (page for page in pages if page.get("kind") == "image"), None
            )
            visual_names: list[str] = []
            if image_page is not None:
                analysis = image_page.get("analysis") or {}
                image_type = (analysis.get("classification") or {}).get("type")
                orientation = analysis.get("orientation")
                if image_type in {"text", "visual"}:
                    visual_names.append(
                        "文字截图" if image_type == "text" else "视觉图片"
                    )
                orientation_tag = {
                    "landscape": "横图",
                    "portrait": "竖图",
                    "square": "方图",
                }.get(orientation)
                if orientation_tag:
                    visual_names.append(orientation_tag)
            if method_tag is not None:
                db.add(
                    ItemTag(
                        item_id=item.id,
                        name=method_tag,
                        source="extraction",
                        confidence=1.0,
                    )
                )
            generated_tags = [format_tag(original_filename, media_type)]
            if method_tag is not None:
                generated_tags.append(method_tag)
            generated_tags.extend(rule_names)
            generated_tags.extend(visual_names)
            generated_tags = list(dict.fromkeys(generated_tags))
            for name in rule_names:
                db.add(ItemTag(item_id=item.id, name=name, source="rule", confidence=1.0))
            for name in visual_names:
                db.add(
                    ItemTag(
                        item_id=item.id,
                        name=name,
                        source="analysis",
                        confidence=1.0,
                    )
                )
            job.status = "succeeded"
            job.stage = "completed"
            job.progress_current = len(pages)
            job.progress_total = len(pages)
            job.method = method
            job.page_count = len(pages)
            job.text_chars = len(value)
            job.error_message = None
            job.finished_at = utcnow()
            db.flush()
            item_dir = settings.archive_dir / item.item_path
            ocr_pages = [
                page
                for page in pages
                if page.get("method") == "ocr" or page.get("ocr_text")
            ]
            ocr_path = item_dir / "02_ocr" / "ocr.txt"
            if ocr_pages:
                ocr_text = "\n\n".join(
                    f"第 {page['page']} 页\n\n"
                    f"{page.get('ocr_text') or page.get('text', '')}"
                    for page in ocr_pages
                ).rstrip()
                atomic_text(ocr_path, ocr_text + ("\n" if ocr_text else ""))
            else:
                ocr_path.unlink(missing_ok=True)
                if ocr_path.parent.is_dir() and not any(ocr_path.parent.iterdir()):
                    ocr_path.parent.rmdir()
            write_analysis_sidecar(item_dir, pages)
            write_document(item, item_dir, pages, generated_tags)
            write_processing_sidecar(settings, item, job, pages)
            qa = run_qa(item, job, item_dir, pages)
            item.qa_status = qa["status"]
            item.qa_report_path = "03_metadata/qa-report.json"
            if qa["status"] == "failed":
                job.status = "failed"
                job.stage = "qa_failed"
                job.error_message = "QA 硬检查失败"
                job.finished_at = utcnow()
                write_processing_sidecar(settings, item, job, pages)
                write_metadata(item, item_dir, job, has_ocr=bool(ocr_pages))
                db.commit()
                return False
            write_metadata(item, item_dir, job, has_ocr=bool(ocr_pages))
            db.commit()
            return True
    except Exception as error:
        with session_factory() as db:
            job = db.get(ProcessingJob, job_id)
            if job is not None:
                job.status = "failed"
                job.error_message = str(error)[:4000]
                job.finished_at = utcnow()
                db.flush()
                write_processing_sidecar(settings, job.item, job, pages)
                db.commit()
        return False


def process_one(session_factory: Callable[[], Session], settings: Settings) -> bool:
    job_id = claim_next_job(session_factory)
    if job_id is None:
        return False
    process_job(job_id, session_factory, settings)
    return True
