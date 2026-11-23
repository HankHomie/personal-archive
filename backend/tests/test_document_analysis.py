import json
from datetime import datetime, timezone
from pathlib import Path

from PIL import Image

from app.artifacts import build_document
from app.document_analysis import DisabledVisionProvider, analyze_image, analyze_pdf
from app.models import ArchiveItem


def test_image_analysis_reports_geometry_color_ocr_and_no_vision_guess(tmp_path: Path):
    source = tmp_path / "01_original" / "poster.png"
    source.parent.mkdir()
    Image.new("RGB", (120, 60), "#336699").save(source)

    text, pages, analysis = analyze_image(
        source, lambda image: "这是一张包含较多文字的测试图片内容"
    )

    assert text.startswith("这是一张")
    assert analysis["width"] == 120
    assert analysis["height"] == 60
    assert analysis["aspect_ratio"] == 2.0
    assert analysis["orientation"] == "landscape"
    assert analysis["dominant_colors"][0]["hex"] == "#336699"
    assert analysis["classification"]["type"] == "text"
    assert analysis["vision"]["enabled"] is False
    assert analysis["vision"]["description"] is None
    assert pages[0]["assets"][0]["path"] == "../01_original/poster.png"


def test_disabled_vision_provider_explicitly_refuses_to_guess(tmp_path: Path):
    result = DisabledVisionProvider().describe(tmp_path / "unknown.jpg")
    assert result["enabled"] is False
    assert result["description"] is None
    assert "不猜测" in result["notice"]


def test_image_markdown_contains_preview_facts_ocr_and_honest_notice(tmp_path: Path):
    source = tmp_path / "01_original" / "design.png"
    source.parent.mkdir()
    Image.new("RGB", (80, 160), "#224466").save(source)
    _, pages, _ = analyze_image(source, lambda image: "")
    item = ArchiveItem(
        id=1,
        source_type="file",
        item_key="12345678-1234-1234-1234-123456789012",
        item_path="item",
        original_path="01_original/design.png",
        original_filename="design.png",
        media_type="image/png",
        size_bytes=source.stat().st_size,
        sha256="0" * 64,
        title="设计图",
        status="stored",
        created_at=datetime.now(timezone.utc),
    )
    markdown = build_document(item, pages, ["PNG", "视觉图片", "竖图"])
    assert "## 图片预览" in markdown
    assert "## 图片信息" in markdown
    assert "80 × 160 px" in markdown
    assert "视觉型图片" in markdown
    assert "未配置视觉 AI，不猜测" in markdown
    assert "## OCR 文字" in markdown
    assert "未识别到文字" in markdown


def test_pdf_uses_pymupdf_extracts_image_table_and_complex_page_snapshot(tmp_path: Path):
    import pymupdf as fitz

    source = tmp_path / "01_original" / "sample.pdf"
    source.parent.mkdir()
    image_path = tmp_path / "tiny.png"
    Image.new("RGB", (120, 120), "red").save(image_path)

    document = fitz.open()
    first = document.new_page()
    first.insert_text((50, 50), "Header")
    for value in (100, 150, 200):
        first.draw_line((50, value), (250, value))
    for value in (50, 150, 250):
        first.draw_line((value, 100), (value, 200))
    first.insert_text((60, 125), "Name")
    first.insert_text((160, 125), "Value")
    first.insert_text((60, 175), "Alpha")
    first.insert_text((160, 175), "42")
    first.insert_image(fitz.Rect(300, 50, 340, 90), filename=str(image_path))

    second = document.new_page()
    for index in range(45):
        y = 20 + index * 4
        second.draw_line((20, y), (300, y))
    document.save(source)
    document.close()

    text, pages, analysis = analyze_pdf(source, lambda image: "矢量页OCR")

    assert analysis["engine"] == "PyMuPDF"
    assert analysis["page_count"] == 2
    assert pages[0]["method"] == "native"
    assert pages[0]["table_count"] >= 1
    assert any(asset["role"] == "embedded" for asset in pages[0]["assets"])
    assert "| Name | Value |" in text
    assert pages[1]["method"] == "ocr"
    assert pages[1]["fallback_reason"] == "complex_vector"
    snapshot = next(
        asset["path"] for asset in pages[1]["assets"] if asset["role"] == "page_snapshot"
    )
    assert (source.parent.parent / "99_document" / snapshot).is_file()


def test_analysis_json_is_serializable(tmp_path: Path):
    source = tmp_path / "01_original" / "square.jpg"
    source.parent.mkdir()
    Image.new("RGB", (32, 32), "white").save(source)
    _, _, analysis = analyze_image(source, lambda image: "")
    assert json.loads(json.dumps(analysis, ensure_ascii=False))["orientation"] == "square"
