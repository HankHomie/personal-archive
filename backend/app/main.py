import os
import platform
import sys
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import Annotated, Generator, Literal

from fastapi import Depends, FastAPI, File, Form, HTTPException, Query, Response, UploadFile, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, HttpUrl
from sqlalchemy import select, text
from sqlalchemy.orm import selectinload
from sqlalchemy.orm import Session

from app import __version__
from app.archive import store_upload, store_url
from app.artifacts import backfill_standard_artifacts
from app.config import get_settings
from app.db import SessionLocal, engine
from app.layout import migrate_archive_layout
from app.models import ArchiveItem, ProcessingJob
from app.processing import backfill_processing_jobs, utcnow, write_processing_sidecar


class LiveResponse(BaseModel):
    status: str


class ReadyResponse(BaseModel):
    status: str
    database: str
    archive: str


class UrlCreate(BaseModel):
    url: HttpUrl
    title: str | None = Field(default=None, max_length=300)


class ProcessingResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    status: Literal["queued", "running", "succeeded", "failed"]
    stage: str | None
    progress_current: int
    progress_total: int | None
    method: Literal["native", "ocr", "hybrid"] | None
    page_count: int | None
    text_chars: int | None
    error_message: str | None


class ItemResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    item_key: str
    source_type: str
    source_uri: str | None
    original_filename: str
    media_type: str | None
    size_bytes: int
    sha256: str
    title: str | None
    status: str
    created_at: datetime
    processing: ProcessingResponse | None = None
    tags: list[str] = Field(default_factory=list)
    text_preview: str | None = None
    item_path: str
    original_path: str
    qa_status: Literal["passed", "warning", "failed"] | None = None
    qa_report_path: str | None = None


class ItemListResponse(BaseModel):
    items: list[ItemResponse]
    total: int


class UrlItemResponse(ItemResponse):
    notice: str = "仅记录网址，MVP 0.3 不联网抓取网页内容。"


def get_db() -> Generator[Session, None, None]:
    with SessionLocal() as session:
        yield session


def _text_path(item: ArchiveItem) -> Path:
    return get_settings().archive_dir / item.item_path / "03_metadata" / "legacy" / "text.txt"


def _document_path(item: ArchiveItem) -> Path:
    return get_settings().archive_dir / item.item_path / "99_document" / "document.md"


def _serialize_item(item: ArchiveItem) -> ItemResponse:
    preview = None
    path = _text_path(item)
    if path.is_file():
        with path.open("r", encoding="utf-8") as source:
            preview = source.read(500)
    return ItemResponse(
        id=item.id,
        item_key=item.item_key,
        source_type=item.source_type,
        source_uri=item.source_uri,
        original_filename=item.original_filename,
        media_type=item.media_type,
        size_bytes=item.size_bytes,
        sha256=item.sha256,
        title=item.title,
        status=item.status,
        created_at=item.created_at,
        processing=(
            ProcessingResponse.model_validate(item.processing_job)
            if item.processing_job is not None
            else None
        ),
        tags=[tag.name for tag in item.tags],
        text_preview=preview,
        item_path=item.item_path,
        original_path=item.original_path,
        qa_status=item.qa_status,
        qa_report_path=item.qa_report_path,
    )


def directory_is_writable(path: Path) -> bool:
    path.mkdir(parents=True, exist_ok=True)
    probe = path / ".write-check"
    try:
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        return True
    except OSError:
        return False


def readiness() -> tuple[bool, dict[str, str]]:
    checks = {"database": "ok", "archive": "ok"}
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    except Exception:
        checks["database"] = "error"

    if not directory_is_writable(get_settings().archive_dir):
        checks["archive"] = "error"
    ready = all(value == "ok" for value in checks.values())
    return ready, {"status": "ready" if ready else "not_ready", **checks}


@asynccontextmanager
async def lifespan(_: FastAPI):
    settings = get_settings()
    settings.ensure_directories()
    if os.environ.get("PA_LAYOUT_MIGRATED") != "1":
        migrate_archive_layout(SessionLocal, settings.archive_dir)
    backfill_processing_jobs(SessionLocal, settings)
    backfill_standard_artifacts(SessionLocal, settings.archive_dir)
    yield


app = FastAPI(
    title="Personal Archive API",
    version=__version__,
    docs_url="/api/docs",
    openapi_url="/api/openapi.json",
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)


def _web_dist_dir() -> Path | None:
    """Locate Vite output both in the source tree and a PyInstaller bundle."""
    bundle_root = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[2]))
    candidates = (
        bundle_root / "web" / "dist",
        Path(__file__).resolve().parents[2] / "web" / "dist",
    )
    return next((path for path in candidates if (path / "index.html").is_file()), None)


@app.get("/api/v1/health/live", response_model=LiveResponse, tags=["health"])
def health_live() -> LiveResponse:
    return LiveResponse(status="alive")


@app.get("/api/v1/health/ready", response_model=ReadyResponse, tags=["health"])
def health_ready(response: Response) -> ReadyResponse:
    ready, checks = readiness()
    if not ready:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return ReadyResponse(**checks)


@app.get("/api/v1/system/info", tags=["system"])
def system_info() -> dict[str, object]:
    ready, checks = readiness()
    return {
        "name": get_settings().app_name,
        "version": __version__,
        "python": platform.python_version(),
        "platform": platform.system().lower(),
        "pid": os.getpid(),
        "ready": ready,
        "components": checks,
        "features": {"ocr": True, "ai": False},
    }


@app.post(
    "/api/v1/items/upload",
    response_model=ItemResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["items"],
)
def upload_item(
    file: Annotated[UploadFile, File()],
    title: Annotated[str | None, Form(max_length=300)] = None,
    db: Session = Depends(get_db),
) -> ItemResponse:
    return _serialize_item(store_upload(db, get_settings(), file, title))


@app.post(
    "/api/v1/items/url",
    response_model=UrlItemResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["items"],
)
def create_url_item(payload: UrlCreate, db: Session = Depends(get_db)) -> dict[str, object]:
    item = store_url(db, get_settings(), str(payload.url), payload.title)
    return {
        **_serialize_item(item).model_dump(),
        "notice": "仅记录网址，MVP 0.3 不联网抓取网页内容。",
    }


@app.get("/api/v1/items", response_model=ItemListResponse, tags=["items"])
def list_items(
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
    db: Session = Depends(get_db),
) -> ItemListResponse:
    total = db.query(ArchiveItem).count()
    items = list(
        db.scalars(
            select(ArchiveItem)
            .options(
                selectinload(ArchiveItem.processing_job),
                selectinload(ArchiveItem.tags),
            )
            .order_by(ArchiveItem.created_at.desc(), ArchiveItem.id.desc())
            .offset(offset)
            .limit(limit)
        )
    )
    return ItemListResponse(items=[_serialize_item(item) for item in items], total=total)


@app.get("/api/v1/items/{item_id}", response_model=ItemResponse, tags=["items"])
def get_item(item_id: int, db: Session = Depends(get_db)) -> ItemResponse:
    item = db.scalar(
        select(ArchiveItem)
        .where(ArchiveItem.id == item_id)
        .options(
            selectinload(ArchiveItem.processing_job),
            selectinload(ArchiveItem.tags),
        )
    )
    if item is None:
        raise HTTPException(status_code=404, detail="归档条目不存在")
    return _serialize_item(item)


@app.get(
    "/api/v1/items/{item_id}/text",
    response_class=PlainTextResponse,
    tags=["items"],
)
def get_item_text(item_id: int, db: Session = Depends(get_db)) -> str:
    item = db.get(ArchiveItem, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="归档条目不存在")
    path = _text_path(item)
    if not path.is_file():
        raise HTTPException(status_code=404, detail="尚无可用全文")
    return path.read_text(encoding="utf-8")


@app.get(
    "/api/v1/items/{item_id}/document",
    response_class=PlainTextResponse,
    tags=["items"],
)
def get_item_document(item_id: int, db: Session = Depends(get_db)) -> str:
    item = db.get(ArchiveItem, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="归档条目不存在")
    path = _document_path(item)
    if not path.is_file():
        raise HTTPException(status_code=404, detail="尚无标准 Markdown 文档")
    return path.read_text(encoding="utf-8")


@app.post(
    "/api/v1/items/{item_id}/processing/retry",
    response_model=ProcessingResponse,
    status_code=status.HTTP_202_ACCEPTED,
    tags=["items"],
)
def retry_processing(item_id: int, db: Session = Depends(get_db)) -> ProcessingJob:
    job = db.scalar(
        select(ProcessingJob)
        .where(ProcessingJob.item_id == item_id)
        .options(selectinload(ProcessingJob.item))
    )
    if job is None:
        if db.get(ArchiveItem, item_id) is None:
            raise HTTPException(status_code=404, detail="归档条目不存在")
        raise HTTPException(status_code=409, detail="该文件类型不支持处理")
    if job.status in {"queued", "running"}:
        raise HTTPException(status_code=409, detail="任务已在队列中或正在处理")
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
    db.flush()
    write_processing_sidecar(get_settings(), job.item, job)
    db.commit()
    db.refresh(job)
    return job


# Keep this last: "/" serves the built React application while /api routes retain priority.
web_dist = _web_dist_dir()
if web_dist is not None:
    app.mount("/", StaticFiles(directory=web_dist, html=True), name="web")
