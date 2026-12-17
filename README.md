# course-review

一个 [Claude Code](https://claude.com/claude-code) Skill：把一门课的课件（PDF / PPTX / DOCX / 图片）整理成**完整复习笔记**和**考点速记版**，并输出可直接打印的 HTML / PDF。

> 触发词：课程复习、期末复习、复习笔记、考点、考点总结、考点速记、考前突击、划重点、课件整理、把 PPT/PDF/教材整理成复习资料。

## 它能做什么

1. **提取课件**：批量解析 PDF 讲义、PPTX、DOCX，输出带页码标记的 Markdown 文本稿，并导出内嵌图片；自动识别没有文字层的扫描页并提示 OCR。
2. **写完整复习笔记**：按讲次/章节系统覆盖，知识点标注来源页码，对比用表格、公式用 LaTeX、每章带【易错】、附录含公式速查与术语中英对照。
3. **提炼考点速记版**：只留会考的定义、分类、对比、公式、易错点；`★` 标高频，附录含必背数字/公式、自测题及答案、易混辨析表。
4. **排版输出**：Markdown → 单文件 HTML（公式离线渲染）→ PDF（Edge/Chrome 无头打印，A4 排版）。

写作模板与规范见 [`references/note-format.md`](references/note-format.md)。

## 安装

把本目录放到 Claude Code 的个人技能目录：

```powershell
git clone https://github.com/lqyqr-dev/course-review-skill.git "$HOME/.claude/skills/course-review"
```

（或直接复制本文件夹到 `~/.claude/skills/course-review`。）重启 Claude Code 后生效。

### 依赖

| 组件 | 用途 | 必需 |
|---|---|---|
| Python 3.10+，`python-pptx`、`python-docx`、`PyMuPDF` | 课件提取 | 是 |
| `pandoc`（3.x） | Markdown → HTML（含 MathML 公式） | 推荐（缺失时回退 python-markdown，公式不渲染） |
| Microsoft Edge 或 Google Chrome | HTML → PDF（无头打印） | 生成 PDF 时必需（缺失时回退 pandoc + xelatex） |
| MiKTeX / TeX Live（`xelatex`） | 浏览器不可用时的 PDF 回退 | 否 |
| 另一个 `image-recognition` 技能 | `--ocr` 对扫描页/图片做多模态转写 | 否（`--ocr` 才需要） |

## 使用

在 Claude Code 里直接说需求即可，例如：

> 把 `D:\课程\自动控制理论` 里的课件整理成复习笔记和考点速记版，网络拓扑那章不考。

Claude 会按 `SKILL.md` 的六步工作流执行：确认范围 → 提取课件 → 读稿梳理 → 写复习笔记 → 提炼速记版 → 排版输出。

也可以直接调用脚本：

```powershell
# 1) 提取课件 → _extract/extracted.md、per_file/、images/、manifest.json
python "$HOME/.claude/skills/course-review/scripts/extract_course.py" "<课件目录或文件>" -o "<课程目录>\_extract"

# 扫描版 PDF / 图片（需要 image-recognition 技能可用）
python "$HOME/.claude/skills/course-review/scripts/extract_course.py" "<课件目录>" -o "<课程目录>\_extract" --ocr

# 2) Markdown → HTML + PDF（默认输出到 md 同目录）
python "$HOME/.claude/skills/course-review/scripts/md2pdf.py" "<课程名>_复习笔记.md" "<课程名>_考点速记版.md"
```

`extract_course.py` 常用选项：`--ocr`（多模态转写扫描页/图片）、`--render-scanned`（扫描页渲染为 jpg）、`--no-images`、`--no-merge`。
`md2pdf.py` 常用选项：`--no-pdf`、`--out-dir`、`--css`、`--toc`（生成目录）。

## 产物约定

| 产物 | 文件名 |
|---|---|
| 完整复习笔记 | `<课程名>_复习笔记.md`（+ 同名 `.html` / `.pdf`） |
| 考点速记版 | `<课程名>_考点速记版.md`（+ 同名 `.html` / `.pdf`） |
| 中间提取稿 | `<课程目录>\_extract\` |

## 目录结构

```
course-review/
├── SKILL.md                    # 工作流与使用说明（Claude 自动读取）
├── README.md
├── references/
│   └── note-format.md          # 复习笔记 / 考点速记版模板、写作规则、质量清单
├── assets/
│   └── review.css              # 屏幕 + A4 打印样式
└── scripts/
    ├── extract_course.py       # PDF / PPTX / DOCX / 图片 → Markdown + images + manifest
    └── md2pdf.py               # Markdown → 单文件 HTML + PDF
```

## 已知限制

- 旧格式 `.ppt` / `.doc` 不能直接解析，需先另存为 `.pptx` 或导出 PDF。
- `--ocr` 依赖单独的 `image-recognition` 技能及其多模态 API，余额不足或不可用时会在日志中提示并跳过该页。
- 生成的 PDF 依赖本机 Edge/Chrome；没有浏览器时回退 `pandoc + xelatex`，再失败则只保留 HTML（可用浏览器 Ctrl+P 另存为 PDF）。
