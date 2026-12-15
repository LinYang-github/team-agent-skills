# AGENTS.md — 软著材料编写技能包（Codex / 通用 AI 编程工具入口）

本目录是一个**自包含的技能包**：给定源工程，使用内置模板生成软件著作权申报的 01~08 全套文档。

> 详细工作流、硬性规则与排障见 **`SKILL.md`**；各文档的编写细节见 `references/`。
> 若你的工具支持读取 `AGENTS.md`，按本文件执行即可；其余细节按需打开 `SKILL.md` / `references/`。

项目配置、内容、截图和输出放在独立项目工作目录；模板、脚本和示例保留在技能包中。以下相对路径均指项目工作目录中的项目数据；从该目录运行时，`scripts/...` 应替换为技能包脚本的绝对路径。内容 YAML 的相对模板与图片路径按 `base_dir` 或 YAML 所在目录解析。

## 输入

- 源工程路径（例：`D:\projects\example-app`）
- 基础登记信息（软件全称/简称/版本号/著作权人）、编号与主体（项目号、流水号、前缀、封面单位）、时间（开发/完成/首次发表、封面年月）
- 模板（本包已内置 `templates/`，无需外部目录；如用户明确提供自定义模板，可按其覆盖）

**首次调用（新项目）只采集上面三类**：把 1 基础登记信息、2 编号与主体、3 时间整理成带编号的清单发给用户，等待填写或确认后再执行；用户未回复前不扫描、不撰写、不渲染，也不得臆造人名、公司、日期或编号。人员名单、01/05/06 专属字段、07 截图等正文表格字段不首次追问，模板表格保留空栏由用户自行填写，确需预填时再单独确认。用户已一次性给全或恢复已有配置时，不再重复追问。无法提供的项标注“待填写”。交付统一 `.docx`，默认不生成 PDF。

## 依赖

```bash
python -m pip install python-docx pyyaml pypdf pillow
# 可选：07 截图采集
python -m pip install playwright && playwright install chromium
```

文档转 PDF / 更新目录域：优先 WPS（Windows）。LibreOffice 可转换，但 macOS 上目录/页码域更新不可靠，需用“目录重建 + 临时 PDF 回填”并复核，不能仅依赖 `--update-fields`。

## 执行顺序（照做）

```bash
# 0. 采集工程事实
python scripts/scan_project.py --repo "<源工程>" --out project_info.json

# 1. 依 references/00-总览与命名规范.md 固化 config/project.config.yaml

# 2. 逐份渲染 01~06（每份写一个 content/*.yaml，字段见 references/01~06）
python scripts/render_docx.py --content content/02-项目计划书.yaml
python scripts/render_docx.py --content content/03-项目研究成果.yaml
python scripts/render_docx.py --content content/05-登记表.yaml
# … 01 04 06 同理

# 3. 07 使用手册：先截图，再渲染
python scripts/capture_screenshots.py --config shoot.json --verify
python scripts/render_docx.py --content content/07-使用手册.yaml

# 4. 08 源代码（每页 >=50 行、>=60 页，脚本自带实测校准与校验）
python scripts/gen_08_source_code.py --repo "<源工程>" \
  --out "output/08 HRP4414B-001-RR 源代码.docx" \
  --name "<软著名称>" --version V1.0 --company "<公司名>" --date "2025年07月" \
  --min-lines-per-page 50 --min-pages 60 --max-pages 70 --verify

# 5. 校验（统一 .docx；默认不导出 PDF，仅用户明确要求时再加 --to pdf）
python scripts/doc_convert.py -i output --update-fields   # 仅 WPS/Word；macOS 用目录重建+PDF 回填
python scripts/verify_outputs.py --dir output --min-pages 60 --min-lines-per-page 50
python scripts/check_consistency.py --config config/project.config.yaml --content-dir content --output-dir output
```

> 校验 PDF 在独立临时目录生成并自动清理，不覆盖已有 PDF。
> 一致性脚本只检查可识别字段；未定位内容、其他跨文档信息及版式均按 `references/10-校验与交付清单.md` 人工核对。目录更新或转换失败时记录为未完成，处理后重新校验。

## 不可违反的约束

1. **08 源代码**：每页 ≥50 行（空行不计）、≥60 页；必须 `--verify` 通过。正文五号；封面无页眉；正文页眉左上“名称+版本”小五，页码右上。
2. **07 使用手册**：登录界面与所有截图中的软件名称必须与软著名称**完全一致**；截图 PNG、2 倍缩放、有效 DPI ≥150。章节按“业务大模块 → 功能域 → 具体功能”三级，每个独立功能单独设三级标题；A4、标题三号/小三/四号宋体、正文五号、每页 ≥30 行、目录/图目录独立编号、题注宋体四号。
3. **05 登记表**：软件全称以“软件/平台/分系统”结尾；简称留空或与全称不同；主要功能和技术特点各 ≤200 字。
4. 软件名称 / 版本 / 公司 / 编号 / 时间 在 8 份文档中**完全一致**。
5. **章节版式以模板为准**：模板用“正文 + 字母序列”的章节（如 02 的技术指标、项目进度安排，03 的达成的技术指标与参数）不得改写成表格；模板自带表格的（如 02/04 主要研究人员名单、03 项目执行情况表）保留表格，并沿用模板表头与列序。列表序号在每个标题下重新从 a)（或 一、）开始，不跨标题连续编号。
6. **禁止随意扩充内容**：模板已有章节、引导句与表格列不得增删、改写或“丰富”；模板中的通用表述与占位内容必须替换为本项目事实，不得原样照抄。列表条目与正文段落按系统实际情况编写，数量可与模板不同；空白表格行可按实际填写，但不得增加模板没有的字段或列；确需增加章节或表格列时先说明理由并取得用户确认。
7. 内容必须用**模板中真实存在的样式名**（见 `references/01~07` 的“样式名”表）；`render_docx.py` 会按名取样式。
8. 不得残留模板示例文本：`智能实验方案设计工具`、`××系统`、`×××配置项`、`华如慧云（北京）科技有限公司`。
9. 不得编造真实人名与登记主体——向用户确认。
10. 交付统一 `.docx`，默认不生成 PDF；校验产生的临时 PDF 须清理，仅在用户明确要求时导出 PDF。

## 目录结构

```
software-copyright-writer/
├── SKILL.md                # 完整技能说明（首选阅读）
├── AGENTS.md               # 本文件（通用 agent 入口）
├── README.md               # 人读的快速开始
├── config/                 # 项目配置示例
├── templates/              # 01~08 模板（已标准化命名）
├── references/             # 各文档编写指南（00~10）
├── scripts/                # 可执行脚本
└── examples/               # 可直接运行的示例（content + screenshots）
```

## 自检

完成任一份文档后，至少执行：

```bash
python scripts/verify_outputs.py --file "output/<文档名>.docx"
```

`08` 需出现 `每页行数 最少 >= 50`、`页数 >= 60`；`07` 需出现 `DPI [OK]` 与 `题注数量 > 0`。同时人工核对 07 的三级章节结构、标题字号、页眉页码、目录/图目录页码，以及 05 的 200 字限制与简称。
