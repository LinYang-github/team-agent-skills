---
name: software-copyright-writer
description: >
  编写/生成软件著作权（软著）申报材料全套文档（01~08：立项评审表、项目计划书、
  项目研究成果、专业人员名单、登记表、功能点及测试环境、使用手册、源代码）。
  当用户提供源工程路径并要求“生成软著材料 /
  软著文档 / 软著源代码 / 使用手册 / 登记表 / 项目计划书 / 项目研究成果 / 专业人员名单 /
  功能点及测试环境”，或提到“软著”“著作权登记”“HRPXXXB-XXX-RR”“源代码每页不少于50行、
  不少于60页”“登录界面截图与软著名称一致”时使用本技能。
  Use when authoring Chinese software copyright (软著) registration documents from a source
  code repository using the bundled document template set: application review form, project plan,
  research results, personnel list, registration form, feature/test-environment list,
  user manual (with screenshots), and the source-code document (>=50 lines per page,
  >=60 pages).
license: 内部使用
---

# 软著材料编写（Software Copyright Writer）

给定 **源工程代码**，按技能内置 `templates/` 逐个生成 01~08 全套软著申报文档。模板随技能分发，无需从外部目录复制；如用户明确提供自定义模板目录，可按其覆盖内置模板。

技能包只存放说明、模板、脚本与示例。每个项目使用独立的项目工作目录，`config/project.config.yaml`、`project_info.json`、`content/`、截图及 `output/` 均保存在该目录；不在技能包内写入项目数据。下文 `python scripts/...` 表示调用技能包的脚本：从项目工作目录运行时，将 `scripts/...` 换成技能目录下对应脚本的绝对路径。内容 YAML 的模板和图片相对路径按该 YAML 的 `base_dir` 或文件所在目录解析，建议模板使用绝对路径；截图配置中的相对输出路径以运行时工作目录为基准。

| 编号 | 文档 | 生成方式 |
| :--- | :--- | :--- |
| 01 | Y类立项评审表 | `render_docx.py`（form 模式） |
| 02 | 项目计划书 | `render_docx.py`（document 模式） |
| 03 | 项目研究成果 | `render_docx.py`（document 模式） |
| 04 | 专业人员名单 | `render_docx.py`（document / tables 模式） |
| 05 | 登记表 | `render_docx.py`（form 模式） |
| 06 | 功能点及测试环境 | `render_docx.py`（form + sections） |
| 07 | 使用手册 | `capture_screenshots.py` + `render_docx.py`（按三级业务结构编写） |
| 08 | 源代码 | `gen_08_source_code.py`（专用分页引擎） |
| — | 转换/校验 | `doc_convert.py`、`verify_outputs.py` |

---

## 0. 首次调用先采集输入（强制）

**触发条件**：新项目首次调用，或用户未一次性给出全部必填信息，或工作区尚无填写完成的 `config/project.config.yaml`。
**处理方式**：先按下面清单整理成一份带编号的《信息采集清单》发给用户，逐项说明用途和格式要求，等待用户填写或确认；**在用户回复前，不扫描工程、不写内容、不渲染文档，也不臆造任何名称、人名、公司、日期、编号**。用户已一次性给全的项目，可直接进入标准工作流；恢复已有项目时读取现有配置，不重复追问。

### 首次采集范围（只问 1–3 类）

1. **基础登记信息**（05/07/08 封面与正文）
   - 软件全称（须以“软件 / 平台 / 分系统”结尾）、软件简称（须与全称不同，无则留空）；
   - 版本号（8 份文档统一，如 `V1.0`）；
   - 著作权人 / 登记主体全称。
2. **编号与主体**（01/02/03/04/05/06/07/08）
   - 项目号（如 `7202`）、流水号（如 `001`）、文档编号前缀（如 `HRP`、`P`）；
   - 封面单位名称与登记主体是否同一家；不一致时分别给出。
3. **时间**（02/03/05/06/07/08）
   - 开发起始日、完成日、首次发表日期（须满足 开发 ≤ 完成 ≤ 首次发表）；
   - 封面上标注的年月（如 `2026年12月`）。

> **正文表格不作为首次输入**：02/04 主要研究人员名单、01 立项评审表专属字段、05 登记表明细、06 功能点及测试环境、07 截图与登录信息等，不在首次清单中追问。模板中的表格按原样保留空栏，由用户拿到文档后自行填写；确需我方预填时，再按对应 reference 单独确认（如 05 的主要功能/技术特点各 ≤200 字，可由我方起草后交用户确认，不得擅自定稿）。
> 源工程路径在步骤 0 前确认；输出目录默认 `output/`，全部文档统一 `.docx`，**默认不生成 PDF**，仅当用户明确要求时再导出。

> 用户暂时无法提供的项，写入配置并标注“待填写”，在对应文档中保留空栏；**不得用示例值、真实人名或公司名代为填写**。
> 模板统一使用技能内置 `templates/`，无需询问或复制外部模板目录。
> 信息收集完成后固化为 `config/project.config.yaml`（模板见 `config/project.config.example.yaml`），作为 8 份文档的唯一信息源，再进入标准工作流。

---

## 1. 环境准备

```bash
python -m pip install python-docx pyyaml pypdf pillow
# 07 截图采集（可选）
python -m pip install playwright && playwright install chromium
```

文档转换与“目录/图表目录域更新”依赖 **WPS（Windows）**。LibreOffice 可完成转换，但 macOS 上的目录/页码域更新不可靠，不能作为最终依据；此时应使用“目录重建 + 导出临时 PDF 回填页码”的流程，并连跑至第二次回填 0 处，详见 `references/07-使用手册.md`。有 WPS/Word 时优先在 Windows 上更新域并复核。

---

## 2. 标准工作流

### 步骤 -1 · 采集项目输入（首次调用必做）

按第 0 节只向用户收集 1–3 类信息（基础登记信息、编号与主体、时间），收到回复并确认后再执行后续步骤；其余表格字段留空待用户在文档中填写，缺项标注“待填写”，不得臆造。

### 步骤 0 · 采集工程信息

```bash
python scripts/scan_project.py --repo "<源工程路径>" --out project_info.json
```

得到语言分布、代码行数、框架、数据库、接口、路由、表名、名称候选、README 摘要。
**字段含义与如何映射到各文档 → `references/09-代码信息采集指南.md`**

### 步骤 1 · 固化配置

复制 `config/project.config.example.yaml` 为 `config/project.config.yaml`，填入名称/编号/时间/公司等；人员名单等表格字段可留空，待用户在文档中填写。
**命名规则与 6 项跨文档一致性铁律 → `references/00-总览与命名规范.md`**

### 步骤 2~7 · 逐份编写 01~06

为每份文档写一个内容文件（YAML），再渲染：

```bash
python scripts/render_docx.py --content content/02-项目计划书.yaml
```

各文档的字段/章节/样式/写作要点：`references/01` ~ `references/06`。

**关键：内容由你（AI）撰写，脚本只负责排版。** 撰写时必须：
- 使用该模板真实存在的样式名（见各 reference 的“样式名”表）；
- 技术描述来自 `project_info.json`，不要编造技术栈；
- 封面/文档编号占位符全部替换。

### 步骤 8 · 使用手册（07）

```bash
# 8.1 采集截图（系统名称必须与软著名称一致，2 倍缩放）
python scripts/capture_screenshots.py --config shoot.json --verify
# 8.2 渲染手册（含图片、题注、图目录）
python scripts/render_docx.py --content content/07-使用手册.yaml
```

**章节结构、版式、截图与目录要求 → `references/07-使用手册.md`**。手册必须按“业务大模块 → 功能域 → 具体功能”组织三级标题，不得按界面逐章堆叠，也不得用“功能说明 / 操作步骤”作为通用二级标题。

### 步骤 9 · 源代码（08）

```bash
python scripts/gen_08_source_code.py \
  --repo "<源工程路径>" \
  --out "output/08 HRP4414B-001-RR 源代码.docx" \
  --name "<软著名称>" --version "V1.0" \
  --company "<公司名>" --date "2025年07月" \
  --min-lines-per-page 50 --min-pages 60 --max-pages 70 --verify
```

脚本会自动：预折行 → 探针实测每页行数 → 精确分页（每页恒 ≥50 行）→ 删空行 → 重建页眉 → 导出并回读校验。
**原理、参数、排障 → `references/08-源代码.md`**

### 步骤 10 · 校验与交付

```bash
python scripts/doc_convert.py -i "output" --update-fields    # 仅 WPS/Word 环境；macOS 见 07 指南的回填流程
python scripts/verify_outputs.py --dir output --min-pages 60 --min-lines-per-page 50
python scripts/check_consistency.py --config config/project.config.yaml --content-dir content --output-dir output
```

交付统一为 `.docx`，**默认不导出 PDF**；校验在独立临时目录生成 PDF，结束后自动清理，不覆盖已有 PDF。仅当用户明确要求 PDF 电子件时再执行 `doc_convert.py -i "output" --to pdf`。

配置是人工确认的项目事实来源；内容 YAML 与脚本参数仍须从配置填写。一致性脚本核对已识别的内容占位符、登记表字段，并提示成稿中未找到的名称和版本；找到文本不代表位置正确或全文一致。未定位、未检查及其余跨文档信息按交付清单人工核对，不能将脚本退出码 0 视作全部完成。更新目录域或转换失败应记录为未完成：按对应指南处理后重新校验，不能仅凭生成成功交付。

**验收清单与交付物结构 → `references/10-校验与交付清单.md`**

---

## 3. 脚本清单

| 脚本 | 作用 |
| :--- | :--- |
| `scripts/scan_project.py` | 采集工程信息 → `project_info.json` |
| `scripts/render_docx.py` | 按模板样式渲染 01~07（document / form 两种模式） |
| `scripts/gen_08_source_code.py` | 生成 08 源代码（≥50 行/页、≥60 页） |
| `scripts/capture_screenshots.py` | Playwright 采集系统截图 |
| `scripts/doc_convert.py` | doc/docx/pdf 互转 + 域更新 |
| `scripts/verify_outputs.py` | 页数/每页行数/图片清晰度/题注校验 |
| `scripts/check_consistency.py` | 对照项目配置检查可定位字段，并列出人工核对项 |
| `scripts/scwlib.py` | 公共库（被其它脚本引用，勿直接运行） |

所有脚本 `python scripts/xxx.py --help` 可查看完整参数。

---

## 4. 硬性规则（不可妥协）

1. **08 源代码**：每页 ≥50 行（空行不计）、总页数 ≥60。必须用 `--verify` 实测通过。正文五号；封面无页眉；正文页眉左上为“软件名称+版本号”小五号，页码位于右上方。
2. **07 使用手册**：
   - 登录界面及所有截图中的**软件名称必须与软著名称完全一致**；截图转 PDF 后清晰（有效 DPI ≥150，建议 ≥200）。
   - 章节按“业务大模块 → 功能域 → 具体功能”三级组织；每个独立功能单独设三级标题，不得全部塞进一个最小标题，也不得按界面逐章命名。
   - A4；H1 宋体三号、H2 宋体小三、H3 宋体四号，最多三级；正文五号，每页 ≥30 行（整页图片页除外）。
   - 封面无页眉页码；其余每页均有页眉与页码，正文页眉左上为“软件名称+版本号”小五号，页码在右上方；目录与图目录使用独立于正文的编号（连续罗马数字或各自从 I 开始，以模板为准）。
   - 图题注宋体四号；正文先写“××界面如下图 N 所示。”再放图；表格先写“如下表 N 所示”再放表。文字、图/表、题注一一对应。
3. **05 登记表**：“软件的主要功能”和“软件的技术特点”各不超过 200 字（含标点）；简称留空或与全称不同。
4. **名称/版本/公司/时间** 在 8 份文档中必须完全一致（见 `references/00`）。
5. **内容结构以模板为准**：每章用段落、字母序列还是表格，沿用模板原有写法，不得自行替换版式。模板用“正文 + 字母序列”的（如 02 的技术指标、项目进度安排，03 的达成的技术指标与参数），不得改写成表格；模板自带表格的（如 02/04 的主要研究人员名单、03 的项目执行情况表），保留表格并沿用模板表头与列序。列表序号在每个标题下重新从 a)（或 一、）开始，同一文档内不跨标题连续编号。新增或改动前先对照模板同名章节核对。
6. **禁止随意扩充内容**：模板已有的章节、引导句与表格列不得增删、改写或“丰富”；模板中的通用表述与占位内容必须替换为本项目事实，不得原样照抄。列表条目与正文段落按系统实际情况编写，数量可与模板不同，不以模板条数为准。只在模板预留位置填写项目事实；空白表格行可按实际填写，但不得增加模板没有的字段或列。确需增加章节或表格列时先说明理由并取得用户确认。
7. **不得残留模板示例文本**（如“智能实验方案设计工具”“××系统”“华如慧云（北京）科技有限公司”）：交付校验会检查文档正文、表格、页眉及页脚中的已知示例文本；其他示例仍须人工核对。
8. **不得编造** 真实人名、公司主体、登记编号；这些必须来自用户。
9. 输出文件名遵循 `{两位序号} {文档编号} {文档名称}.docx`，01~08 **统一输出 `.docx`**；默认不生成 PDF，仅用户明确要求时另行导出。

---

## 5. 常见坑（先看这里再排障）

| 症状 | 原因 / 处理 |
| :--- | :--- |
| 目录显示“错误！未定义书签” | 域未更新 → `doc_convert.py --update-fields`（需 WPS/Word） |
| 目录里出现重复标题 | `body_start` 误命中目录条目 → 已修复（只匹配标题样式）；确认用最新脚本 |
| 08 每页行数不足 50 | 保留了空行 → 去掉 `--keep-blanks`；或调小 `--font-size` |
| 07 图片模糊 | 采集分辨率低 / JPG 压缩 → 用 2 倍缩放 PNG 重新采集 |
| 成稿版式与模板不一致（如模板为文字、成稿写成表格，或把模板字面 `a)`/`b)`/`c)` 改成自动列表并增删条目） | 对照模板同名章节恢复“正文 + 字母序列”或表格，保留模板引导句与字面条目；规则见 `references/00` 第 7 条，02/03 指南附“版式红线” |
| 成稿比模板多出章节、条目或表格列 | 属于随意扩充 → 删回模板范围；确需增加时先取得用户确认，规则见 `references/00` 第 8 条 |
| 图表目录报“未找到图形项目表” | 题注未带 `SEQ 图` 域 → 用 `caption_label: "图"` 且 `caption` 不写编号 |
| 用户要求 `.doc` 旧格式 | 默认统一 `.docx`；确认确需 `.doc` 后再用 `doc_convert.py --to doc` 转换 |
| 转换脚本报 win32com 错误 | 未装 pywin32 或 WPS → `pip install pywin32`；Linux 用 LibreOffice |

---

## 6. 参考文档索引

| 文件 | 内容 |
| :--- | :--- |
| `references/00-总览与命名规范.md` | 文档体系、编号/命名规则、一致性铁律、工作流 |
| `references/01-立项评审表.md` | 01 字段清单与填写方法 |
| `references/02-项目计划书.md` | 02 章节骨架、样式、写作要点 |
| `references/03-项目研究成果.md` | 03 章节骨架与写作要点 |
| `references/04-专业人员名单.md` | 04 写法与名单表 |
| `references/05-登记表.md` | 05 全部字段与生成示例 |
| `references/06-功能点及测试环境.md` | 06 功能点表与测试环境 + **内容块速查** |
| `references/07-使用手册.md` | 07 章节结构、版式、页眉页码、目录/题注、截图与清晰度规范 |
| `references/08-源代码.md` | 08 分页引擎原理、参数、排障、申报取舍 |
| `references/09-代码信息采集指南.md` | `scan_project.json` 字段含义与人工补充项 |
| `references/10-校验与交付清单.md` | 专项验收、一致性核对、交付清单 |
| `examples/content/*.yaml` | 内容块和渲染示例（03/05/07）；实际成稿须对照模板和各指南 |

---

## 7. 给非 WorkBuddy 工具（Codex / Claude / Grok / Cursor）的说明

本技能不依赖任何专有工具，只依赖 `python` + 上述 pip 包 + （推荐）WPS/LibreOffice：

1. 把本目录当作一个"技能包"整体拷贝到目标机器；
2. 阅读 `SKILL.md`（本文件）与 `references/` 下对应文档；
3. 用 `python scripts/xxx.py` 按第 2 节工作流执行；
4. 若工具支持 `AGENTS.md`（Codex/通用 agent），见同目录 `AGENTS.md`；
5. 所有路径可用绝对路径；Windows 路径含空格/中文时务必加引号。

**最小可执行路径**（已实测）：

```bash
python scripts/scan_project.py --repo "D:\projects\example-app" --out project_info.json
python scripts/gen_08_source_code.py --repo "D:\projects\example-app" \
  --out "output/08 源代码.docx" --name "Aegis 统一身份认证平台" --version V1.0 \
  --company "北京华如科技股份有限公司" --date "2025年07月" --verify
python scripts/render_docx.py --content examples/content/07-使用手册.example.yaml
python scripts/verify_outputs.py --dir output
```
