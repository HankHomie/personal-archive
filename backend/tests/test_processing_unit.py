from pathlib import Path
from types import SimpleNamespace
import sys

import pytest

from app.processing import (
    extraction_method,
    extraction_tag,
    format_tag,
    get_ocr_engine,
    is_processable,
    rule_tags,
)
from worker.main import acquire_worker_lock


def test_processable_file_detection_uses_extension_or_media_type():
    assert is_processable("scan.PDF", None)
    assert is_processable("unknown.bin", "image/png")
    assert not is_processable("notes.txt", "text/plain")


def test_rule_tags_are_deterministic_and_deduplicated():
    tags = rule_tags("甲方与乙方签订合同，付款金额见发票。", "agreement.pdf")
    assert tags == ["合同", "财务", "发票"]


def test_format_and_extraction_tags_cover_hybrid_documents():
    pages = [
        {"page": 1, "method": "native", "characters": 10},
        {"page": 2, "method": "ocr", "characters": 20},
    ]
    assert format_tag("report.PDF") == "PDF"
    assert extraction_method(pages) == "hybrid"
    assert extraction_tag("hybrid") == "混合提取"


def test_rapidocr_instance_is_cached(monkeypatch):
    created = []

    class FakeRapidOCR:
        def __init__(self):
            created.append(self)

    get_ocr_engine.cache_clear()
    monkeypatch.setitem(sys.modules, "rapidocr", SimpleNamespace(RapidOCR=FakeRapidOCR))
    try:
        assert get_ocr_engine() is get_ocr_engine()
        assert len(created) == 1
    finally:
        get_ocr_engine.cache_clear()


def test_worker_lock_allows_only_one_worker(tmp_path: Path):
    first = acquire_worker_lock(tmp_path / "worker.lock")
    try:
        with pytest.raises(RuntimeError, match="已有 Worker"):
            acquire_worker_lock(tmp_path / "worker.lock")
    finally:
        first.close()
