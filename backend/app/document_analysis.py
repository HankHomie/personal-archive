from __future__ import annotations

import io
import shutil
from abc import ABC, abstractmethod
from collections import Counter
from pathlib import Path
from typing import Callable


Progress = Callable[[dict, int], None]


class VisionProvider(ABC):
    """可选视觉理解扩展点；MVP 0.3.3 默认不启用，也不猜测图像语义。"""

    enabled = False

    @abstractmethod
    def describe(self, image_path: Path) -> dict:
        raise NotImplementedError


class DisabledVisionProvider(VisionProvider):
    enabled = False

    def describe(self, image_path: Path) -> dict:
        return {
            "enabled": False,
            "description": None,
            "notice": "未配置视觉 AI，不猜测图片人物、场景、物体或事件内容。",
        }


def _asset_dir(path: Path) -> tuple[Path, Path]:
    document_dir = path.parent.parent / "99_document"
    working = document_dir / ".assets-next"
    final = document_dir / "assets"
    if working.exists():
        shutil.rmtree(working)
    working.mkdir(parents=True, exist_ok=True)
    return working, final


def _commit_assets(working: Path, final: Path) -> None:
    previous = final.with_name(".assets-previous")
    if previous.exists():
        shutil.rmtree(previous)
    if not any(working.iterdir()):
        shutil.rmtree(working)
        if final.exists():
            shutil.rmtree(final)
        return
    if final.exists():
        final.replace(previous)
    try:
        working.replace(final)
    except Exception:
        if previous.exists() and not final.exists():
            previous.replace(final)
        raise
    if previous.exists():
        shutil.rmtree(previous)


def _ocr(image, ocr_image: Callable) -> str:
    return (ocr_image(image.convert("RGB")) or "").strip()


def _dominant_colors(image, count: int = 5) -> list[dict]:
    sample = image.convert("RGB")
    sample.thumbnail((256, 256))
    quantized = sample.quantize(colors=count)
    palette = quantized.getpalette() or []
    colors = sorted(quantized.getcolors() or [], reverse=True)
    total = sum(amount for amount, _ in colors) or 1
    result = []
    for amount, index in colors[:count]:
        offset = index * 3
        rgb = palette[offset : offset + 3]
        if len(rgb) != 3:
            continue
        result.append(
            {
                "hex": "#{:02X}{:02X}{:02X}".format(*rgb),
                "ratio": round(amount / total, 4),
            }
        )
    return result


def _orientation(width: int, height: int) -> str:
    if width == height:
        return "square"
    return "landscape" if width > height else "portrait"


def analyze_image(
    path: Path,
    ocr_image: Callable,
    progress: Progress | None = None,
    vision_provider: VisionProvider | None = None,
) -> tuple[str, list[dict], dict]:
    from PIL import Image, ImageOps

    provider = vision_provider or DisabledVisionProvider()
    with Image.open(path) as source:
        source.load()
        image = ImageOps.exif_transpose(source).convert("RGB")
        width, height = image.size
        text = _ocr(image, ocr_image)
        megapixels = max((width * height) / 1_000_000, 0.01)
        text_density = len("".join(text.split())) / megapixels
        content_type = "text" if len(text) >= 12 and text_density >= 20 else "visual"
        analysis = {
            "schema_version": 1,
            "kind": "image",
            "format": source.format,
            "width": width,
            "height": height,
            "aspect_ratio": round(width / height, 4) if height else None,
            "orientation": _orientation(width, height),
            "dominant_colors": _dominant_colors(image),
            "ocr": {"characters": len(text), "text": text},
            "classification": {
                "type": content_type,
                "basis": "OCR 文本密度启发式，仅判断文字型/视觉型，不推断画面语义。",
            },
            "vision": provider.describe(path),
        }
    page = {
        "page": 1,
        "kind": "image",
        "method": "ocr",
        "characters": len(text),
        "text": text,
        "assets": [{"path": f"../01_original/{path.name}", "role": "original"}],
        "analysis": analysis,
    }
    if progress:
        progress(page, 1)
    return text, [page], analysis


def _markdown_table(rows: list[list[str | None]]) -> str:
    if not rows:
        return ""
    width = max(len(row) for row in rows)
    normalized = [
        [str(cell or "").replace("|", r"\|").replace("\n", "<br>") for cell in row]
        + [""] * (width - len(row))
        for row in rows
    ]
    header = normalized[0]
    body = normalized[1:]
    lines = [
        "| " + " | ".join(header) + " |",
        "| " + " | ".join("---" for _ in range(width)) + " |",
    ]
    lines.extend("| " + " | ".join(row) + " |" for row in body)
    return "\n".join(lines)


def _sorted_text(page, excluded_boxes: list[tuple] | None = None) -> str:
    blocks = page.get_text("blocks", sort=False)
    text_blocks = []
    for block in blocks:
        if len(block) < 7 or block[6] != 0 or not str(block[4]).strip():
            continue
        center_x = (float(block[0]) + float(block[2])) / 2
        center_y = (float(block[1]) + float(block[3])) / 2
        if any(
            left <= center_x <= right and top <= center_y <= bottom
            for left, top, right, bottom in (excluded_boxes or [])
        ):
            continue
        text_blocks.append(block)
    text_blocks.sort(key=lambda block: (round(float(block[1]), 1), float(block[0])))
    lines: list[str] = []
    for block in text_blocks:
        for line in str(block[4]).strip().splitlines():
            cleaned = line.strip()
            if cleaned and lines and cleaned == lines[-1] and len(cleaned) >= 20:
                continue
            if cleaned:
                lines.append(cleaned)
    return "\n".join(lines)


def _tables(page) -> list[dict]:
    try:
        finder = page.find_tables()
    except Exception:
        return []
    tables = []
    for table in finder.tables:
        markdown = _markdown_table(table.extract())
        if markdown:
            tables.append({"markdown": markdown, "bbox": tuple(table.bbox)})
    return tables


def _raster_coverage(page) -> float:
    area = max(page.rect.width * page.rect.height, 1)
    covered = 0.0
    for info in page.get_image_info():
        bbox = info.get("bbox")
        if bbox and len(bbox) == 4:
            covered += max(0, bbox[2] - bbox[0]) * max(0, bbox[3] - bbox[1])
    return min(covered / area, 1.0)


def _is_complex_vector(page, native_text: str) -> tuple[bool, int, float]:
    try:
        drawings = page.get_drawings()
    except Exception:
        drawings = []
    page_area = max(page.rect.width * page.rect.height, 1)
    vector_area = sum(
        max(0, drawing["rect"].width) * max(0, drawing["rect"].height)
        for drawing in drawings
        if drawing.get("rect")
    )
    ratio = min(vector_area / page_area, 1.0)
    complex_page = len(drawings) >= 40 or (
        len(drawings) >= 12 and ratio >= 0.35 and len(native_text) < 500
    )
    return complex_page, len(drawings), ratio


def _save_snapshot(page, target: Path):
    from PIL import Image

    pixmap = page.get_pixmap(dpi=144, alpha=False)
    image = Image.open(io.BytesIO(pixmap.tobytes("png"))).convert("RGB")
    image.save(target, format="PNG")
    return image


def analyze_pdf(
    path: Path,
    ocr_image: Callable,
    progress: Progress | None = None,
) -> tuple[str, list[dict], dict]:
    import pymupdf as fitz

    assets_dir, final_assets_dir = _asset_dir(path)
    pages: list[dict] = []
    texts: list[str] = []
    document = fitz.open(path)
    try:
        total = document.page_count
        image_occurrences: Counter[int] = Counter()
        for preflight_index in range(total):
            preflight_page = document.load_page(preflight_index)
            image_occurrences.update(
                int(info[0]) for info in preflight_page.get_images(full=True)
            )
        saved_images: dict[int, str] = {}
        for index in range(total):
            page = document.load_page(index)
            page_number = index + 1
            initial_native = _sorted_text(page).strip()
            raster_coverage = _raster_coverage(page)
            complex_vector, drawing_count, vector_ratio = _is_complex_vector(
                page, initial_native
            )
            tables = _tables(page) if drawing_count >= 4 else []
            native = _sorted_text(
                page, [table["bbox"] for table in tables]
            ).strip()
            scanned = len("".join(native.split())) < 20 and raster_coverage >= 0.45
            assets: list[dict] = []

            image_infos = [] if scanned else page.get_images(full=True)
            for image_index, image_info in enumerate(image_infos, start=1):
                xref = image_info[0]
                if image_occurrences[xref] >= 3:
                    continue
                if xref in saved_images:
                    assets.append(
                        {"path": saved_images[xref], "role": "embedded"}
                    )
                    continue
                try:
                    extracted = document.extract_image(xref)
                    if (
                        int(extracted.get("width") or 0)
                        * int(extracted.get("height") or 0)
                        < 10_000
                    ):
                        continue
                    extension = extracted.get("ext", "png").lower()
                    payload = extracted["image"]
                    if extension not in {"png", "jpg", "jpeg"}:
                        from PIL import Image

                        converted = Image.open(io.BytesIO(payload)).convert("RGB")
                        buffer = io.BytesIO()
                        converted.save(buffer, format="PNG")
                        payload = buffer.getvalue()
                        extension = "png"
                    filename = f"page-{page_number:04d}-image-{image_index:02d}.{extension}"
                    target = assets_dir / filename
                    target.write_bytes(payload)
                    asset_path = f"assets/{filename}"
                    saved_images[xref] = asset_path
                    assets.append({"path": asset_path, "role": "embedded"})
                except Exception:
                    continue

            reason = None
            ocr_text = ""
            if scanned:
                filename = f"page-{page_number:04d}-snapshot.png"
                snapshot = _save_snapshot(page, assets_dir / filename)
                ocr_text = _ocr(snapshot, ocr_image)
                assets.append({"path": f"assets/{filename}", "role": "page_snapshot"})
                reason = "scanned"
                value = ocr_text
                method = "ocr"
            elif complex_vector:
                filename = f"page-{page_number:04d}-snapshot.png"
                snapshot = _save_snapshot(page, assets_dir / filename)
                ocr_text = _ocr(snapshot, ocr_image)
                assets.append({"path": f"assets/{filename}", "role": "page_snapshot"})
                reason = "complex_vector"
                native_compact = "".join(native.split())
                ocr_compact = "".join(ocr_text.split())
                has_supplement = bool(
                    ocr_compact
                    and ocr_compact not in native_compact
                    and native_compact not in ocr_compact
                )
                if native and has_supplement:
                    value = native + "\n\n#### 视觉区域 OCR 补充\n\n" + ocr_text
                    method = "hybrid"
                elif native:
                    value = native
                    method = "native"
                else:
                    value = ocr_text
                    method = "ocr"
            else:
                value = native
                method = "native"
            if tables:
                value = (
                    value
                    + "\n\n"
                    + "\n\n".join(table["markdown"] for table in tables)
                ).strip()
            result = {
                "page": page_number,
                "kind": "pdf",
                "method": method,
                "characters": len(value),
                "text": value,
                "native_characters": len(native),
                "ocr_characters": len(ocr_text),
                "ocr_text": ocr_text,
                "fallback_reason": reason,
                "table_count": len(tables),
                "assets": assets,
                "drawing_count": drawing_count,
                "raster_coverage": round(raster_coverage, 4),
                "vector_coverage": round(vector_ratio, 4),
            }
            pages.append(result)
            texts.append(value)
            if progress:
                progress(result, total)
    finally:
        document.close()
    analysis = {
        "schema_version": 1,
        "kind": "pdf",
        "engine": "PyMuPDF",
        "page_count": len(pages),
        "pages": [
            {
                key: value
                for key, value in page.items()
                if key not in {"text", "ocr_text"}
            }
            for page in pages
        ],
    }
    _commit_assets(assets_dir, final_assets_dir)
    return "\n\n".join(texts).strip(), pages, analysis
