"""Windows desktop entry point for the self-contained MVP release."""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path
from typing import BinaryIO


HOST = "127.0.0.1"
PORT = 8000


def executable_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[1]


def bundle_dir() -> Path:
    return Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1]))


def configure_data_paths() -> Path:
    base = executable_dir()
    data_dir = base / "data"
    archive_dir = base / "archive"
    data_dir.mkdir(parents=True, exist_ok=True)
    archive_dir.mkdir(parents=True, exist_ok=True)
    os.environ["PA_DATA_DIR"] = str(data_dir)
    os.environ["PA_ARCHIVE_DIR"] = str(archive_dir)
    os.environ["PA_DATABASE_URL"] = f"sqlite:///{(data_dir / 'personal-archive.db').as_posix()}"
    os.environ["PA_HOST"] = HOST
    os.environ["PA_API_PORT"] = str(PORT)
    return base


def acquire_instance_lock(base: Path) -> BinaryIO:
    """阻止多个桌面实例同时迁移或写入同一份数据。"""
    import msvcrt

    lock_path = base / "data" / "app.lock"
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    handle = lock_path.open("a+b")
    if lock_path.stat().st_size == 0:
        handle.write(b"\0")
        handle.flush()
    handle.seek(0)
    try:
        msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
    except OSError as error:
        handle.close()
        raise RuntimeError(
            "Personal Archive 已在运行，请使用已经打开的窗口，不要重复启动。"
        ) from error
    return handle


def release_instance_lock(handle: BinaryIO) -> None:
    import msvcrt

    try:
        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
    finally:
        handle.close()


def migrate() -> None:
    from alembic import command
    from alembic.config import Config

    root = bundle_dir()
    config = Config(str(root / "backend" / "alembic.ini"))
    config.set_main_option("script_location", str(root / "backend" / "migrations"))
    command.upgrade(config, "head")

    # Complete the filesystem migration in the parent process before a worker
    # can observe or claim jobs that still point at the legacy layout.
    from app.config import get_settings
    from app.db import SessionLocal
    from app.layout import migrate_archive_layout

    settings = get_settings()
    settings.ensure_directories()
    migrate_archive_layout(SessionLocal, settings.archive_dir)


def ensure_port_available() -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        try:
            probe.bind((HOST, PORT))
        except OSError as error:
            raise RuntimeError(
                f"端口 {PORT} 已被占用。请关闭已运行的 Personal Archive 后重试。"
            ) from error


def open_when_ready(url: str) -> None:
    for _ in range(80):
        try:
            with urllib.request.urlopen(
                f"http://{HOST}:{PORT}/api/v1/health/live", timeout=1
            ) as response:
                if response.status == 200:
                    webbrowser.open(url)
                    return
        except OSError:
            time.sleep(0.25)


def main() -> None:
    base = configure_data_paths()
    if "--worker" in sys.argv[1:]:
        # 主进程已完成迁移。后台进程只能处理任务，不能再次移动归档目录。
        from worker.main import run

        run()
        return

    instance_lock = acquire_instance_lock(base)
    worker = None
    try:
        ensure_port_available()
        migrate()
        # FastAPI lifespan 不再重复执行本次已经完成的文件迁移。
        os.environ["PA_LAYOUT_MIGRATED"] = "1"

        # Import only after configuring paths so the database engine uses exe-local data.
        from app.main import app

        import uvicorn

        if getattr(sys, "frozen", False):
            worker_command = [sys.executable, "--worker"]
        else:
            worker_command = [sys.executable, str(Path(__file__).resolve()), "--worker"]
        worker = subprocess.Popen(worker_command)
        url = f"http://{HOST}:{PORT}/"
        if os.environ.get("PA_NO_BROWSER") != "1":
            threading.Thread(target=open_when_ready, args=(url,), daemon=True).start()
        print(f"Personal Archive 已启动：{url}")
        print(f"数据目录：{executable_dir()}")
        print("关闭此窗口即可停止服务。")
        uvicorn.run(app, host=HOST, port=PORT, log_level="info")
    finally:
        if worker is not None:
            worker.terminate()
            try:
                worker.wait(timeout=5)
            except subprocess.TimeoutExpired:
                worker.kill()
        release_instance_lock(instance_lock)


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print(f"\n启动失败：{error}")
        input("按回车键退出...")
        raise
