# 软著材料编写技能包（software-copyright-writer）

给定 **源工程代码**，使用技能内置模板和分步流程编写软件著作权申报的 01~08 全套文档，并进行自动与人工核对。
适用于 WorkBuddy、Claude、Codex、Grok、Cursor 等支持脚本化执行的 AI 编程工具。

## 它解决什么问题

软著申报材料共 8 份，版式与篇幅要求严格，人工编写费时且极易出错：

- **08 源代码**：每页不少于 50 行、不少于 60 页；封面无页眉，正文页眉“名称+版本”小五，页码右上；
- **07 使用手册**：按“业务大模块 → 功能域 → 具体功能”三级组织；标题三号/小三/四号宋体，正文五号，每页 ≥30 行；目录/图目录独立编号；题注宋体四号；截图名称与软著一致且清晰；
- **05 登记表**：软件名称以“软件/平台/分系统”结尾，简称留空或不同，主要功能和技术特点各 ≤200 字。

本技能把这些要求变成**可复现的脚本**：
- 08 用「预折行 + 探针实测 + 精确分页」保证每页恒定 ≥50 行、总页数 ≥60，并能自动校验；
- 07 用 Playwright 采集高分辨率截图并把「登录/功能界面」插入模板，自动生成题注与“图目录”；
- 01~06 由「AI 写内容（YAML）+ 脚本按模板样式排版」完成，既不丢模板样式，又便于版本管理。

## 目录结构

```
software-copyright-writer/
├── SKILL.md                         # 完整技能说明（先读这个）
├── AGENTS.md                        # Codex / 通用 agent 入口
├── README.md                        # 本文件
├── config/
│   └── project.config.example.yaml  # 项目信息配置模板
├── templates/                       # 01~08 内置模板（已标准化命名）
├── references/                      # 00~10 编写指南
│   ├── 00-总览与命名规范.md
│   ├── 01-立项评审表.md … 08-源代码.md
│   ├── 09-代码信息采集指南.md
│   └── 10-校验与交付清单.md
├── scripts/
│   ├── scan_project.py              # 采集工程信息
│   ├── render_docx.py               # 渲染 01~07
│   ├── gen_08_source_code.py        # 生成 08 源代码
│   ├── capture_screenshots.py       # 采集截图（07）
│   ├── doc_convert.py               # doc/docx/pdf 转换 + 域更新
│   ├── verify_outputs.py            # 交付校验
│   └── scwlib.py                    # 公共库
├── examples/
│   ├── content/                     # 可运行的示例内容（03/05/07）
│   └── screenshots/                 # 示例截图
└── _output/                         # 示例产物（可删除）
```

## 快速开始

技能包存放模板和脚本；每个项目的配置、内容文件、截图、扫描结果和交付物存放于独立项目工作目录。下列 `scripts/...` 从项目目录运行时须改为技能包脚本的绝对路径；内容 YAML 中的相对模板和图片路径按 `base_dir` 或 YAML 所在目录解析。完整约束与核对要求以 `SKILL.md` 和 `references/` 为准。

> 首次调用只采集三类信息：基础登记信息（名称/简称/版本/著作权人）、编号与主体、时间；确认后再执行，不得臆造。人员名单等正文表格保留空栏由用户在文档中填写，不首次追问。全部文档统一输出 `.docx`，默认不生成 PDF。

```bash
# 依赖
python -m pip install python-docx pyyaml pypdf pillow

# 1) 采集工程信息
python scripts/scan_project.py --repo "D:\projects\example-app" --out project_info.json

# 2) 生成 08 源代码（并实测校验每页行数/页数）
python scripts/gen_08_source_code.py --repo "D:\projects\example-app" \
  --out "output/08 HRP4414B-001-RR 源代码.docx" \
  --name "Aegis 统一身份认证平台" --version V1.0 \
  --company "北京华如科技股份有限公司" --date "2025年07月" --verify

# 3) 渲染 07 使用手册（示例）
python scripts/render_docx.py --content examples/content/07-使用手册.example.yaml

# 4) 校验全部产物
python scripts/verify_outputs.py --dir output --min-pages 60 --min-lines-per-page 50
python scripts/check_consistency.py --config config/project.config.yaml --content-dir content --output-dir output
```

## 实测效果（示例工程 aegis-auth，54k 行）

| 产物 | 结果 |
| :--- | :--- |
| 08 源代码 | 71 页；每页 53 行（最少 53 / 平均 53.0）→ 达标 |
| 07 使用手册 | 图片 2 张，1600×900px @15cm ≈ 271 DPI → 清晰；目录与图目录自动生成 |
| 03 项目研究成果 | 正文重建 + 目录页码自动更新 |

## 前提与限制

- **转换/域更新**优先在装有 WPS（Windows）的机器上执行；macOS 仅有 LibreOffice 时，目录/页码域更新不可靠，需按 07 指南执行“目录重建 + 临时 PDF 回填”并复核；
- 07 的截图采集需要目标系统可访问（本地或内网）；
- 人员名单、登记主体、时间、编号等**真实信息必须由用户提供**，技能不会编造。

## 许可

内部使用。
