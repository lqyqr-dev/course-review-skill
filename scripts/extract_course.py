#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""course-review 课件提取器。

把一学期的课件（PDF 讲义 / PPTX / DOCX / 图片）统一提取为 Markdown 文本稿 + 图片，
供后续撰写复习笔记、考点速记版使用。

用法：
    python extract_course.py <课件目录或文件> [...] -o <输出目录> [--ocr] [--render-scanned] [--no-images]

输出（默认输出目录为第一个输入所在目录下的 _extract/）：
    extracted.md          合并后的全部文本稿（按文件名自然排序）
    per_file/<名称>.md    每个文件单独的文本稿（PDF 带 [pN] 页码标记）
    images/<名称>/        从 PPTX/PDF/DOCX 抽出的图片、扫描页渲染图
    ocr/                  --ocr 时的多模态转写结果（经 image-recognition 技能）
    manifest.json         文件清单、页数、扫描页列表、图片列表、需要 OCR 的图片

说明：
    - PDF 中几乎无文字层的页会被标记为“扫描页”，默认只标记；加 --render-scanned 渲染成 jpg，
      加 --ocr 则调用 image-recognition 技能的 recognize.py 做多模态转写。
    - 旧格式 .ppt/.doc 无法直接解析，会写入 manifest 的 legacy 列表并提示先另存为 .pptx/.pdf。
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
RECOGNIZE = Path.home() / ".claude" / "skills" / "image-recognition" / "recognize.py"

PDF_EXTS = {".pdf"}
PPTX_EXTS = {".pptx"}
DOCX_EXTS = {".docx"}
IMG_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff", ".gif"}
LEGACY_EXTS = {".ppt", ".doc", ".xls"}
SUPPORTED = PDF_EXTS | PPTX_EXTS | DOCX_EXTS | IMG_EXTS

MIN_SCAN_TEXT_CHARS = 15      # 去空白后少于该字数的 PDF 页视为扫描页 / 图片页
MIN_IMAGE_SIDE = 100          # 小于该边长（px）的图片不导出
SCAN_DPI = 150                # 扫描页渲染分辨率
OCR_BATCH = 3                 # 每次多模态请求最多送几张页面图


def log(msg: str = "") -> None:
    print(msg, flush=True)


def safe_name(stem: str) -> str:
    """把文件名转成 Windows 下安全的文件名片段。"""
    s = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", stem).strip(" .")
    return s or "untitled"


def natural_key(s: str):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", s)]


def md_cell(text: str) -> str:
    return re.sub(r"\s+", " ", text.replace("|", "\\|")).strip()


def md_table(rows: list[list[str]]) -> str:
    rows = [r for r in rows if any(c.strip() for c in r)]
    if not rows:
        return ""
    width = max(len(r) for r in rows)
    rows = [r + [""] * (width - len(r)) for r in rows]
    out = ["| " + " | ".join(md_cell(c) for c in rows[0]) + " |",
           "|" + "|".join([" --- "] * width) + "|"]
    for r in rows[1:]:
        out.append("| " + " | ".join(md_cell(c) for c in r) + " |")
    return "\n".join(out)


def clean_text(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


# --------------------------------------------------------------------------- PDF
def process_pdf(path: Path, img_dir: Path, extract_images: bool, render_scanned: bool,
                scanned_out: list[Path]) -> dict:
    import fitz  # PyMuPDF

    doc = fitz.open(str(path))
    parts: list[str] = []
    scanned_pages: list[int] = []
    images: list[str] = []
    seen_xrefs: set[int] = set()
    total_chars = 0

    for pno, page in enumerate(doc, 1):
        try:
            text = page.get_text("text") or ""
        except Exception:
            text = ""
        total_chars += len(text.strip())
        compact = re.sub(r"\s+", "", text)

        if len(compact) < MIN_SCAN_TEXT_CHARS:
            scanned_pages.append(pno)
            parts.append(f"### [p{pno}]\n<!-- 第 {pno} 页无可提取文字（扫描页/图片页），需 OCR 或看图 -->")
            if render_scanned:
                try:
                    pix = page.get_pixmap(dpi=SCAN_DPI)
                    img_dir.mkdir(parents=True, exist_ok=True)
                    img_path = img_dir / f"scan_p{pno:03d}.jpg"
                    pix.save(str(img_path))
                    images.append(str(img_path))
                    scanned_out.append(img_path)
                    parts.append(f"![第 {pno} 页](images/{img_dir.name}/scan_p{pno:03d}.jpg)")
                except Exception as e:  # pragma: no cover
                    parts.append(f"<!-- 渲染第 {pno} 页失败: {e} -->")
        else:
            parts.append(f"### [p{pno}]\n{clean_text(text)}")

        if extract_images:
            try:
                page_imgs = page.get_images(full=True)
            except Exception:
                page_imgs = []
            k = 0
            for info in page_imgs:
                xref = info[0]
                if xref in seen_xrefs:
                    continue
                seen_xrefs.add(xref)
                try:
                    pix = fitz.Pixmap(doc, xref)
                    if pix.width < MIN_IMAGE_SIDE or pix.height < MIN_IMAGE_SIDE:
                        continue
                    if pix.n - pix.alpha >= 4:
                        pix = fitz.Pixmap(fitz.csRGB, pix)
                    img_dir.mkdir(parents=True, exist_ok=True)
                    k += 1
                    img_path = img_dir / f"p{pno:03d}_img{k}.png"
                    pix.save(str(img_path))
                    images.append(str(img_path))
                    parts.append(f"![第 {pno} 页图 {k}](images/{img_dir.name}/p{pno:03d}_img{k}.png)")
                except Exception:
                    continue

    doc.close()
    body = "\n\n".join(parts) if parts else "<!-- 空文件 -->"
    return {
        "pages": pno if "pno" in locals() else 0,
        "text_chars": total_chars,
        "scanned_pages": scanned_pages,
        "images": images,
        "body": body,
    }


# -------------------------------------------------------------------------- PPTX
def _iter_shapes(shapes):
    from pptx.enum.shapes import MSO_SHAPE_TYPE
    for shape in shapes:
        if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
            yield from _iter_shapes(shape.shapes)
        else:
            yield shape


def process_pptx(path: Path, img_dir: Path, extract_images: bool) -> dict:
    from pptx import Presentation
    from pptx.enum.shapes import MSO_SHAPE_TYPE

    prs = Presentation(str(path))
    parts: list[str] = []
    images: list[str] = []
    total_chars = 0
    slides = 0

    for sno, slide in enumerate(prs.slides, 1):
        slides = sno
        lines: list[str] = []
        img_k = 0
        for shape in _iter_shapes(slide.shapes):
            try:
                if getattr(shape, "has_table", False) and shape.has_table:
                    rows = [[cell.text for cell in row.cells] for row in shape.table.rows]
                    tbl = md_table(rows)
                    if tbl:
                        lines.append(tbl)
                    continue
                if getattr(shape, "has_chart", False) and shape.has_chart:
                    lines.append(f"<!-- 图表对象: {getattr(shape.chart, 'chart_type', 'chart')} -->")
                    continue
                if shape.shape_type == MSO_SHAPE_TYPE.PICTURE and extract_images:
                    try:
                        blob = shape.image.blob
                        ext = (shape.image.ext or "png").lower()
                        img_dir.mkdir(parents=True, exist_ok=True)
                        img_k += 1
                        img_path = img_dir / f"slide{sno:03d}_img{img_k}.{ext}"
                        img_path.write_bytes(blob)
                        images.append(str(img_path))
                        lines.append(f"![第 {sno} 页图 {img_k}](images/{img_dir.name}/slide{sno:03d}_img{img_k}.{ext})")
                    except Exception:
                        pass
                    continue
                if getattr(shape, "has_text_frame", False) and shape.has_text_frame:
                    txt = clean_text(shape.text_frame.text)
                    if txt:
                        lines.append(txt)
            except Exception:
                continue
        # 备注页
        try:
            if slide.has_notes_slide:
                notes = clean_text(slide.notes_slide.notes_text_frame.text)
                if notes:
                    lines.append(f"> **备注**：{notes}")
        except Exception:
            pass
        block = "\n\n".join(lines) if lines else "<!-- 空白页 -->"
        total_chars += sum(len(x) for x in lines)
        parts.append(f"### [slide {sno}]\n{block}")

    return {
        "pages": slides,
        "text_chars": total_chars,
        "scanned_pages": [],
        "images": images,
        "body": "\n\n".join(parts) if parts else "<!-- 空文件 -->",
    }


# -------------------------------------------------------------------------- DOCX
def process_docx(path: Path, img_dir: Path, extract_images: bool) -> dict:
    from docx import Document
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    doc = Document(str(path))
    parts: list[str] = []
    images: list[str] = []
    total_chars = 0

    for child in doc.element.body.iterchildren():
        tag = child.tag.split("}")[-1]
        if tag == "p":
            para = Paragraph(child, doc)
            txt = clean_text(para.text)
            if not txt:
                continue
            style = (para.style.name or "") if para.style is not None else ""
            m = re.match(r"(?:Heading|标题)\s*(\d)", style, re.I)
            if m:
                txt = "#" * min(int(m.group(1)) + 1, 6) + " " + txt
            total_chars += len(txt)
            parts.append(txt)
        elif tag == "tbl":
            table = Table(child, doc)
            rows = [[cell.text for cell in row.cells] for row in table.rows]
            tbl = md_table(rows)
            if tbl:
                total_chars += len(tbl)
                parts.append(tbl)

    if extract_images:
        k = 0
        seen = set()
        for rel in doc.part.rels.values():
            try:
                if "image" not in rel.reltype:
                    continue
                blob = rel.target_part.blob
                ext = (rel.target_part.partname.ext or "png").lower().lstrip(".")
                if blob in seen:
                    continue
                seen.add(blob)
                img_dir.mkdir(parents=True, exist_ok=True)
                k += 1
                img_path = img_dir / f"doc_img{k}.{ext}"
                img_path.write_bytes(blob)
                images.append(str(img_path))
                parts.append(f"![文档图片 {k}](images/{img_dir.name}/doc_img{k}.{ext})")
            except Exception:
                continue

    return {
        "pages": 1,
        "text_chars": total_chars,
        "scanned_pages": [],
        "images": images,
        "body": "\n\n".join(parts) if parts else "<!-- 空文件 -->",
    }


# --------------------------------------------------------------------------- OCR
def run_recognize(images: list[Path], prompt: str, out_md: Path) -> str | None:
    """调用 image-recognition 技能的 recognize.py，返回识别文本；失败返回 None。"""
    if not RECOGNIZE.exists():
        log(f"[OCR] 未找到 {RECOGNIZE}，跳过。")
        return None
    out_md.parent.mkdir(parents=True, exist_ok=True)
    cmd = [sys.executable, str(RECOGNIZE), *[str(p) for p in images], "-p", prompt, "-o", str(out_md)]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    except Exception as e:
        log(f"[OCR] 调用失败: {e}")
        return None
    if r.returncode != 0 or not out_md.exists():
        detail = (r.stderr or r.stdout or "").strip().splitlines()[-3:]
        log("[OCR] 识别失败: " + " | ".join(detail)[-300:])
        return None
    text = out_md.read_text(encoding="utf-8", errors="replace").strip()
    if not text or "[本地OCR失败" in text:
        detail = (r.stderr or "").strip().splitlines()[-3:]
        log("[OCR] 未取得有效转写（多模态 API 不可用且本地 OCR 失败）: " + " | ".join(detail)[-300:])
        return None
    return text


def pdf_ocr_prompt(stem: str, a: int, b: int, n: int) -> str:
    pages = f"第 {a} 页" if n == 1 else f"第 {a}-{b} 页"
    return (
        f"下面 {n} 张图片是《{stem}》课件 {pages}的页面图。请按页分别输出，每页以【第 N 页】开头：\n"
        "1) 标题；\n"
        "2) 全部正文文字，忠实原文，公式用 LaTeX，列表保持结构；\n"
        "3) 图/表/示意图：说明结构、坐标轴、标签及其表达的知识点；\n"
        "4) 若为过渡页/习题页/空白页，照实说明。\n"
        "逐页完整提取，不要遗漏，不要编造图片中不存在的内容。"
    )


IMG_OCR_PROMPT = (
    "请提取并转写这张图片中的全部文字（保留标题、列表、表格结构与公式，公式用 LaTeX），"
    "并简要说明图中的图表/示意图内容。忠实原文，看不清的地方标注“不清”，不要编造。"
)


# -------------------------------------------------------------------------- main
def collect_inputs(raw_inputs: list[str], out_dir: Path):
    files: list[Path] = []
    legacy: list[Path] = []
    missing: list[str] = []
    for raw in raw_inputs:
        p = Path(raw).expanduser()
        if p.is_file():
            (legacy if p.suffix.lower() in LEGACY_EXTS else files).append(p)
        elif p.is_dir():
            for f in p.rglob("*"):
                if not f.is_file():
                    continue
                try:
                    rel = f.relative_to(p)
                except ValueError:
                    continue
                # 跳过下划线/点开头的中间目录（例如 _extract）
                if any(part.startswith(("_", ".")) for part in rel.parts[:-1]):
                    continue
                if out_dir.resolve() in f.resolve().parents:
                    continue
                suf = f.suffix.lower()
                if suf in SUPPORTED:
                    files.append(f)
                elif suf in LEGACY_EXTS:
                    legacy.append(f)
        else:
            missing.append(raw)
    uniq, seen = [], set()
    for f in files:
        key = str(f.resolve()).lower()
        if key not in seen:
            seen.add(key)
            uniq.append(f)
    uniq.sort(key=lambda f: natural_key(str(f)))
    return uniq, legacy, missing


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

    ap = argparse.ArgumentParser(description="course-review 课件提取器：PDF/PPTX/DOCX/图片 → Markdown 文本稿 + 图片")
    ap.add_argument("inputs", nargs="+", help="课件文件或目录（目录会递归扫描）")
    ap.add_argument("-o", "--out-dir", default=None, help="输出目录（默认：第一个输入所在目录下的 _extract）")
    ap.add_argument("--ocr", action="store_true", help="对扫描页和图片调用 image-recognition 技能转写（较慢，需多模态 API）")
    ap.add_argument("--render-scanned", action="store_true", help="把 PDF 扫描页渲染为 jpg（--ocr 时自动开启）")
    ap.add_argument("--no-images", action="store_true", help="不导出内嵌图片")
    ap.add_argument("--no-merge", action="store_true", help="不生成合并的 extracted.md（只生成 per_file/）")
    args = ap.parse_args()

    first = Path(args.inputs[0]).expanduser()
    out_dir = Path(args.out_dir).expanduser() if args.out_dir else (first if first.is_dir() else first.parent) / "_extract"
    out_dir = out_dir.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    files, legacy, missing = collect_inputs(args.inputs, out_dir)
    render_scanned = args.render_scanned or args.ocr
    extract_images = not args.no_images
    if args.ocr and not RECOGNIZE.exists():
        log(f"[警告] 未找到 image-recognition 技能的 recognize.py：{RECOGNIZE}，--ocr 将跳过。")

    manifest = {
        "out_dir": str(out_dir),
        "generated_by": "course-review/extract_course.py",
        "files": [],
        "legacy": [str(p) for p in legacy],
        "missing": missing,
        "needs_ocr": [],
    }
    merged: list[str] = []

    log(f"输出目录: {out_dir}")
    log(f"发现 {len(files)} 个可解析文件，{len(legacy)} 个旧格式文件" + (f"，{len(missing)} 个路径不存在" if missing else ""))
    for m in missing:
        log(f"  [不存在] {m}")
    for p in legacy:
        log(f"  [旧格式] {p.name} —— 请先用 PowerPoint/WPS 另存为 .pptx 或导出 .pdf 后再提取")

    for idx, f in enumerate(files, 1):
        stem = safe_name(f.stem)
        img_dir = out_dir / "images" / stem
        entry = {"index": idx, "source": str(f), "name": f.name}
        try:
            if f.suffix.lower() in PDF_EXTS:
                scanned_out: list[Path] = []
                res = process_pdf(f, img_dir, extract_images, render_scanned, scanned_out)
                entry["type"] = "pdf"
                entry["_scanned_out"] = scanned_out
            elif f.suffix.lower() in PPTX_EXTS:
                res = process_pptx(f, img_dir, extract_images)
                entry["type"] = "pptx"
            elif f.suffix.lower() in DOCX_EXTS:
                res = process_docx(f, img_dir, extract_images)
                entry["type"] = "docx"
            else:
                res = {"pages": 1, "text_chars": 0, "scanned_pages": [], "images": [],
                       "body": f"<!-- 图片文件，请用 image-recognition 技能识别：{f} -->"}
                entry["type"] = "image"
                entry["needs_ocr"] = True
            entry.update({k: v for k, v in res.items() if k != "body"})
            entry["md"] = f"per_file/{idx:02d}_{stem}.md"
        except Exception as e:
            log(f"  [{idx}/{len(files)}] 解析失败 {f.name}: {e}")
            entry.update({"type": f.suffix.lower().lstrip("."), "error": str(e), "md": None})
            manifest["files"].append(entry)
            continue

        body = res["body"]
        # ---- 扫描页 / 图片 OCR ----
        if args.ocr:
            ocr_texts: list[str] = []
            if entry["type"] == "pdf" and entry.get("_scanned_out"):
                pages = entry["_scanned_out"]
                nums = entry["scanned_pages"]
                for s in range(0, len(pages), OCR_BATCH):
                    batch = pages[s:s + OCR_BATCH]
                    bn = nums[s:s + len(batch)]
                    out_md = out_dir / "ocr" / f"{stem}_p{bn[0]:03d}-{bn[-1]:03d}.md"
                    prompt = pdf_ocr_prompt(f.stem, bn[0], bn[-1], len(batch))
                    log(f"  [{idx}/{len(files)}] OCR {f.name} p{bn[0]}-{bn[-1]} ...")
                    txt = run_recognize(batch, prompt, out_md)
                    if txt:
                        ocr_texts.append(f"### OCR 转写（p{bn[0]}-p{bn[-1]}）\n\n{txt}")
            elif entry["type"] == "image":
                out_md = out_dir / "ocr" / f"{stem}.md"
                log(f"  [{idx}/{len(files)}] OCR 图片 {f.name} ...")
                txt = run_recognize([f], IMG_OCR_PROMPT, out_md)
                if txt:
                    ocr_texts.append(txt)
            if ocr_texts:
                body += "\n\n## OCR 转写\n\n" + "\n\n".join(ocr_texts)
        entry.pop("_scanned_out", None)

        # ---- 写出 per_file ----
        per_file = out_dir / entry["md"]
        per_file.parent.mkdir(parents=True, exist_ok=True)
        head = (f"# {f.name}\n\n"
                f"> 类型: {entry['type']}｜页/张: {entry['pages']}｜提取字数: {entry['text_chars']}"
                + (f"｜扫描页: {len(entry['scanned_pages'])}" if entry.get("scanned_pages") else "")
                + "\n\n")
        per_file.write_text(head + body + "\n", encoding="utf-8")

        if entry.get("scanned_pages"):
            manifest["needs_ocr"].append({"file": str(f), "scanned_pages": entry["scanned_pages"]})
        if entry["type"] == "image":
            manifest["needs_ocr"].append({"file": str(f), "scanned_pages": []})

        merged.append(f"\n\n---\n\n# [{idx:02d}] {f.name}\n\n{body}\n")
        manifest["files"].append(entry)
        note = f"  扫描页 {len(entry['scanned_pages'])} 张" if entry.get("scanned_pages") else ""
        log(f"  [{idx}/{len(files)}] OK {entry['type']:<5} {entry['pages']:>3} 页 {entry['text_chars']:>6} 字 {note} {f.name}")

    if not args.no_merge:
        header = (f"<!-- course-review 提取稿：{len(manifest['files'])} 个文件，按文件名排序；"
                  f"PDF 页码标记形如 [p12]，PPTX 形如 [slide 12] -->\n")
        (out_dir / "extracted.md").write_text(header + "".join(merged), encoding="utf-8")
        log(f"已写出合并稿: {out_dir / 'extracted.md'}")

    (out_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    log(f"已写出清单: {out_dir / 'manifest.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
