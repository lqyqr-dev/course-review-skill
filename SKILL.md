---
name: course-review
description: Use when the user asks to turn courseware into exam-review material — 课程复习, 期末复习, 复习笔记, 考点, 考点总结, 考点速记, 考前突击, 划重点, 课件整理, 把PPT/PDF/教材/实验指导书整理成复习资料, 出复习PDF/讲义/考点Word/PPT, 或者用户给出某门课的课件文件夹要求“整理/总结/提炼考点”。
---

# 课程复习 / 考点整理（course-review）

把一门课的课件（PDF 讲义、PPTX、DOCX、截图/教材照片）变成两份可直接背的材料：
**完整复习笔记**（按讲次/章节系统覆盖）和 **考点速记版**（考前突击，带 ★ 与【易错】），并输出 HTML/PDF（需要时 Word/PPT）。

写作规范与两种模板见 [references/note-format.md](references/note-format.md)，动笔前先读一遍。

## 何时用 / 不用

- 用：课件/教材 → 复习笔记、考点总结、速记版、自测题、术语表、期末串讲。
- 不用：单纯把一份 md/html 转 PDF（用 `scripts/md2pdf.py` 即可）；纯 Office 文件格式读写（用 `anthropic-skills:docx/pptx/xlsx/pdf`）。

## 工作流

### Step 0　确认范围（30 秒）

从用户话里提取：**课程名**、**课件路径**、**考试范围**（老师/用户说“不考”的章节必须遵守）、**要哪种产物**（默认：复习笔记 + 速记版 + PDF）。缺的信息合理推断并注明，不要停下来等；只有路径完全不知道时才问。

### Step 1　提取课件（脚本）

```powershell
python "~/.claude/skills/course-review/scripts/extract_course.py" "<课件目录或文件1>" "<...>" -o "<课程目录>\_extract"
```

- 自动识别 `.pdf / .pptx / .docx / 图片`，输出 `extracted.md`（合并稿）、`per_file/*.md`（带 `[pN]` / `[slide N]` 标记）、`images/`、`manifest.json`。
- 旧格式 `.ppt/.doc` 无法解析：提示用户用 PowerPoint/WPS 另存为 `.pptx` 或导出 PDF 后再跑。
- 先看 `manifest.json` 的 `needs_ocr`：
  - 扫描页/图片由 `--ocr` 处理（内部调用 `image-recognition` 技能的 `recognize.py`，多模态 API，按 3 页/批，慢且耗额度；上课拍的 PPT 导出 PDF 很常见）。
    `python extract_course.py <路径> -o <dir> --ocr`（会自动渲染扫描页）
  - 不跑 `--ocr` 时，对少量关键截图再用 `image-recognition` 技能手动识别。

### Step 2　读稿与梳理

- 用 Read 分段读 `extracted.md`（或 `per_file/`）；大课程可派子 agent 并行分批精读（每个 agent 负责几讲，回传结构化要点），主会话负责合并与统稿。
- 先产出**知识地图**（章 → 主题 → 核心内容 → 讲次）放进复习笔记开头，同时列出老师明确说“不考”的部分（速记版不收录，并在开头注明）。
- 以“用户给的/老师说的不考范围”为硬约束：例如用户说“网络拓扑不考”，速记正文里就不要出现拓扑章节。

### Step 3　撰写完整复习笔记

按 `references/note-format.md` 的**模板 A**，保存为 `<课程目录>/<课程名>_复习笔记.md`：
- 按讲次/章节顺序；每个知识点后标来源 `（L04 p18）` / `（PDF p12）`。
- 分类对比用表格；定义贴原文并加粗关键词；公式用 `$...$` / `$$...$$` 并给符号说明与适用条件；计算类配典型例题。
- 每章末尾 `【易错】`；最后加附录（公式速查/术语中英对照/关键数字）。
- 忠实材料：OCR 不清处标 `（OCR 不清）`，不编造公式和结论。

### Step 4　提炼考点速记版

按**模板 B**，保存为 `<课程目录>/<课程名>_考点速记版.md`：
- 只保留会考的定义、分类、对比、公式、易错点；`★` 标高频（约 25%～35%），`【易错】` 每节 1～3 条。
- 头部写“使用方法”和范围说明；附录：A 必背数字/公式、B 自测 N 问（附答案）、C 易混辨析表、D 术语中英对照。
- 从笔记中提炼，不新增材料里没有的“考点”；依据来自老师强调/重复出现/标题为“重点”的内容时优先打 ★。

### Step 5　排版输出（HTML + PDF）

```powershell
python "~/.claude/skills/course-review/scripts/md2pdf.py" "<课程目录>\<课程名>_复习笔记.md" "<课程目录>\<课程名>_考点速记版.md"
```

- 默认在 md 同目录生成同名 `.html` 和 `.pdf`（`--no-pdf` 只要 HTML，`--out-dir` 改输出目录，`--toc` 加目录）。
- 原理：pandoc（公式转 MathML，离线可渲染）→ 内嵌 `assets/review.css` → Edge/Chrome 无头打印 PDF；浏览器缺失时回退 pandoc + xelatex。
- 需要 Word / PPT 版本时，改用 `anthropic-skills:docx` / `anthropic-skills:pptx` 技能从同名 md 生成，保持文件名 `<课程名>_考点总结.docx/.pptx`。

### Step 6　交付

- 用 Read 抽查生成的 PDF/HTML（或看文件大小与页数），确认表格未溢出、公式渲染正常、中文不乱码。
- 向用户汇报：生成了哪些文件（绝对路径）、各多少字/页、覆盖范围与未收录范围、哪些页是 OCR 转写可能有误差。
- 若用户要更新（补新课件/改范围），重跑 Step 1（输出目录已存在时会覆盖生成的提取文件）再改 md 重新排版。

## 本机环境备忘（Windows）

- Python 3.11：已装 `python-pptx`、`python-docx`、`PyMuPDF(fitz)`、`pdfplumber`、`matplotlib`、`openpyxl`；**weasyprint 不可用**（缺 DLL），不要走 weasyprint 路线。
- `pandoc 3.10` 与 MiKTeX `xelatex` 在 PATH；`ctex` 可用（若用户要 LaTeX 版可自行写 `.tex` 用 xelatex 编译）。
- 浏览器：`C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe`（无头打印 PDF 已验证可用）。
- 终端是 GBK 时中文输出会乱码：脚本结果一律写 UTF-8 文件，用 Read 工具查看内容；不要把整篇提取稿直接打到终端。
- 中文路径没有问题（Python pathlib 直接处理）；不要用 OpenCV 在中文路径下 `imwrite`。
- `--ocr` 复用 `~/.claude/skills/image-recognition/recognize.py`（密钥自动从 cc-switch 读取，失败会自动降级本地 OCR）；批次别开太大，3 页/请求是原验证过的节奏。
  - 2026-12 实测：mimo 账户余额不足时 recognize.py 返回 HTTP 402，本地 OCR 兜底也可能失败；此时 `--ocr` 会打日志并跳过该页。遇到整份 PDF 全是扫描页且 OCR 不可用时，提醒用户给 image-recognition 充值/换 key，或改用可复制文字的 PPT/PDF 版本。

## 文件结构

```
skills/course-review/
├── SKILL.md
├── references/note-format.md      # 模板 A/B、写作规则、质量清单
├── assets/review.css              # 屏幕 + A4 打印样式
└── scripts/extract_course.py      # 课件 → markdown + images + manifest（可选 --ocr）
    scripts/md2pdf.py              # markdown → 单文件 HTML + PDF
```
