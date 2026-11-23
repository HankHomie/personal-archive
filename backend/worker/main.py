import logging
import os
import time
from pathlib import Path
from typing import BinaryIO

from app.config import get_settings
from app.db import SessionLocal
from app.processing import backfill_processing_jobs, process_one, recover_interrupted_jobs


def acquire_worker_lock(path: Path) -> BinaryIO:
    """Hold an OS-level lock so a SQLite archive has exactly one worker."""
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = path.open("a+b")
    handle.seek(0)
    if path.stat().st_size == 0:
        handle.write(b"0")
        handle.flush()
    handle.seek(0)
    try:
        if os.name == "nt":
            import msvcrt

            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as error:
        handle.close()
        raise RuntimeError("已有 Worker 正在处理此 SQLite 归档") from error
    return handle


def run() -> None:
    settings = get_settings()
    logging.basicConfig(level=settings.log_level)
    logger = logging.getLogger("personal-archive.worker")
    settings.ensure_directories()
    worker_lock = acquire_worker_lock(settings.data_dir / "worker.lock")
    backfilled = backfill_processing_jobs(SessionLocal, settings)
    recovered = recover_interrupted_jobs(SessionLocal)
    logger.info(
        "Worker started; queued %d legacy item(s), recovered %d interrupted job(s).",
        backfilled,
        recovered,
    )
    try:
        while True:
            try:
                if not process_one(SessionLocal, settings):
                    time.sleep(settings.worker_poll_seconds)
            except Exception:
                logger.exception("Worker loop failed")
                time.sleep(settings.worker_poll_seconds)
    finally:
        worker_lock.close()


if __name__ == "__main__":
    run()
