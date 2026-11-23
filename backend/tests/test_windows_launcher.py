import sys

import pytest

import windows_launcher


def test_instance_lock_rejects_second_process(tmp_path):
    first = windows_launcher.acquire_instance_lock(tmp_path)
    try:
        with pytest.raises(RuntimeError, match="已在运行"):
            windows_launcher.acquire_instance_lock(tmp_path)
    finally:
        windows_launcher.release_instance_lock(first)

    second = windows_launcher.acquire_instance_lock(tmp_path)
    windows_launcher.release_instance_lock(second)


def test_worker_mode_does_not_run_migration(monkeypatch, tmp_path):
    import worker.main

    called = []
    monkeypatch.setattr(windows_launcher, "configure_data_paths", lambda: tmp_path)
    monkeypatch.setattr(
        windows_launcher,
        "migrate",
        lambda: pytest.fail("后台进程不应执行迁移"),
    )
    monkeypatch.setattr(worker.main, "run", lambda: called.append("worker"))
    monkeypatch.setattr(sys, "argv", ["PersonalArchive.exe", "--worker"])

    windows_launcher.main()

    assert called == ["worker"]
