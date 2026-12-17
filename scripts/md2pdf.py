#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""course-review 排版输出器：Markdown 复习资料 → 单文件 HTML / PDF。

用法：
    python md2pdf.py <笔记.md> [<速记版.md> ...] [--no-pdf | --no-html] [--out-dir DIR] [--css 自定义.css] [--toc]

默认在 Markdown 同目录生成同名 .html 和 .pdf：
    - HTML：pandoc（优先，公式转 MathML 离线可渲染）或 python-markdown 回退，内嵌 review.css
    - PDF ：Edge / Chrome 无头模式打印 HTML（保留表格、公式、代码块、分页控制）
            找不到浏览器时回退 pandoc + xelatex（MiKTeX）
"""
from __future__ import annotations

import argparse
import html as html_mod
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
DEFAULT_CSS = SKILL_DIR / "assets" / "review.css"

BROWSER_CANDIDATES = [
    os.environ.get("COURSE_REVIEW_BROWSER", ""),
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
]


def log(msg: str = "") -> None:
    print(msg, flush=True)


def find_browser() -> str | None:
    for c in BROWSER_CANDIDATES:
        if c and Path(c).is_file():
            return c
    for name in ("msedge", "chrome", "google-chrome", "chromium", "chromium-browser"):
        p = shutil.which(name)
        if p:
            return p
    return None


def md_to_html_body_pandoc(pandoc: str, md_text: str, toc: bool) -> str | None:
    """用 pandoc 把 Markdown 转为 HTML 片段（带 --toc 时取 standalone 输出的 body 内部）。"""
    import re
    with tempfile.TemporaryDirectory() as td:
        src = Path(td) / "in.md"
        src.write_text(md_text, encoding="utf-8")
        cmd = [pandoc, str(src), "-f", "markdown+tex_math_dollars+pipe_tables+raw_html",
               "-t", "html5", "--mathml"]
        if toc:
            cmd += ["-s", "--toc", "--toc-depth=2"]
        r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
        if r.returncode != 0:
            log(f"[pandoc] 失败: {(r.stderr or '').strip()[-300:]}")
            return None
        out = r.stdout
        if toc:
            m = re.search(r"<body[^>]*>(.*)</body>", out, re.S)
            if m:
                out = m.group(1)
        return out


def md_to_html_body_pymd(md_text: str, toc: bool) -> str | None:
    try:
        import markdown
    except Exception:
        return None
    exts = ["tables", "fenced_code", "sane_lists", "nl2br", "attr_list"]
    if toc:
        exts.append("toc")
    return markdown.markdown(md_text, extensions=exts)


def wrap_html(title: str, body: str, css: str) -> str:
    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<meta name="generator" content="course-review/md2pdf.py" />
<title>{html_mod.escape(title)}</title>
<style>
{css}
</style>
</head>
<body>
{body}
</body>
</html>
"""


def html_to_pdf(browser: str, html_path: Path, pdf_path: Path) -> bool:
    with tempfile.TemporaryDirectory() as profile:
        cmd = [
            browser,
            "--headless=new",
            "--disable-gpu",
            "--no-first-run",
            "--no-default-browser-check",
            "--disable-extensions",
            f"--user-data-dir={profile}",
            "--no-pdf-header-footer",
            "--virtual-time-budget=8000",
            f"--print-to-pdf={pdf_path}",
            html_path.resolve().as_uri(),
        ]
        try:
            r = subprocess.run(cmd, capture_output=True, timeout=180)
        except Exception as e:
            log(f"[PDF] 浏览器打印失败: {e}")
            return False
        # 有些版本会稍后落盘，稍等片刻
        for _ in range(20):
            if pdf_path.exists() and pdf_path.stat().st_size > 1000:
                return True
            time.sleep(0.25)
        err = (r.stderr or b"").decode("utf-8", "replace").strip().splitlines()[-2:]
        log(f"[PDF] 未生成文件（exit={r.returncode}）: {' | '.join(err)[-300:]}")
        return False


def md_to_pdf_latex(pandoc: str, md_path: Path, pdf_path: Path) -> bool:
    cmd = [pandoc, str(md_path), "-o", str(pdf_path), "--pdf-engine=xelatex",
           "-V", "CJKmainfont=Microsoft YaHei", "-V", "geometry:margin=2cm", "-V", "fontsize=11pt"]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
    except Exception as e:
        log(f"[PDF-LaTeX] 失败: {e}")
        return False
    if r.returncode != 0:
        log(f"[PDF-LaTeX] xelatex 失败: {(r.stderr or '').strip()[-300:]}")
        return False
    return pdf_path.exists() and pdf_path.stat().st_size > 1000


def convert(md_path: Path, out_dir: Path, css: str, want_html: bool, want_pdf: bool,
            toc: bool, title: str | None) -> None:
    md_path = md_path.resolve()
    if not md_path.is_file():
        log(f"[跳过] 文件不存在: {md_path}")
        return
    md_text = md_path.read_text(encoding="utf-8", errors="replace")
    title = title or md_path.stem
    out_dir.mkdir(parents=True, exist_ok=True)
    html_path = out_dir / (md_path.stem + ".html")
    pdf_path = out_dir / (md_path.stem + ".pdf")

    pandoc = shutil.which("pandoc")
    body = md_to_html_body_pandoc(pandoc, md_text, toc) if pandoc else None
    if body is None:
        body = md_to_html_body_pymd(md_text, toc)
    if body is None:
        log("[错误] 既没有 pandoc 也没有 python-markdown，无法转换 HTML。")
        return
    doc = wrap_html(title, body, css)
    html_path.write_text(doc, encoding="utf-8")
    log(f"[HTML] {html_path}  ({len(doc.encode('utf-8')) / 1024:.1f} KB)")

    if not want_pdf:
        return
    browser = find_browser()
    ok = html_to_pdf(browser, html_path, pdf_path) if browser else False
    if ok:
        log(f"[PDF ] {pdf_path}  ({pdf_path.stat().st_size / 1024:.1f} KB, via {Path(browser).name})")
        return
    if pandoc:
        log("[PDF ] 浏览器方式不可用，尝试 pandoc + xelatex ...")
        if md_to_pdf_latex(pandoc, md_path, pdf_path):
            log(f"[PDF ] {pdf_path}  ({pdf_path.stat().st_size / 1024:.1f} KB, via xelatex)")
            return
    log("[警告] PDF 未生成：请把上面的 .html 用 Edge/Chrome 打开后 Ctrl+P 另存为 PDF。")


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

    ap = argparse.ArgumentParser(description="course-review 排版输出器：Markdown → 单文件 HTML / PDF")
    ap.add_argument("md", nargs="+", help="Markdown 文件（可多个）")
    ap.add_argument("-o", "--out-dir", default=None, help="输出目录（默认与 md 同目录）")
    ap.add_argument("--css", default=str(DEFAULT_CSS), help="自定义 CSS 文件路径")
    ap.add_argument("--no-pdf", action="store_true", help="只生成 HTML")
    ap.add_argument("--no-html", action="store_true", help="只生成 PDF（HTML 作为中间产物仍会生成）")
    ap.add_argument("--toc", action="store_true", help="生成目录")
    ap.add_argument("--title", default=None, help="HTML <title>（默认取文件名）")
    args = ap.parse_args()

    css_path = Path(args.css).expanduser()
    css = css_path.read_text(encoding="utf-8") if css_path.is_file() else ""
    if not css:
        log(f"[警告] CSS 不存在: {css_path}")

    for m in args.md:
        p = Path(m).expanduser()
        out_dir = Path(args.out_dir).expanduser() if args.out_dir else p.resolve().parent
        convert(p, out_dir, css, not args.no_html, not args.no_pdf, args.toc, args.title)
    return 0


if __name__ == "__main__":
    sys.exit(main())
