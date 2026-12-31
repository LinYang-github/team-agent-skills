# UI/UX 自动化质量门禁

只在已授权的项目和测试页面运行。已有页面的密度、品牌和交互状态以项目基线为准。先看[验收清单](review-checklist.md)，选择有业务意义的页面、操作与颜色对。建议先让存量项目以报告方式试跑，再把团队认可的硬性规则接入 CI。

## 接入

以下命令从团队仓库根目录执行。使用插件时将 `skills/ui-ux-standards` 替换为该技能所在目录。建议 CI 使用锁定版本的独立副本，避免把依赖装进只读插件目录。

1. 在可写的技能副本中使用 Node.js 20+ 和随附的锁文件安装依赖。已准备好依赖时可跳过。

```sh
npm ci --prefix skills/ui-ux-standards --ignore-scripts --no-audit --no-fund
node skills/ui-ux-standards/node_modules/playwright/cli.js install chromium
```

内网可预热 npm 缓存后用 `npm ci --offline`，或准备相同 OS、架构及锁版本的离线运行目录。用 `UI_GATE_CHROMIUM` 指向已有 Chrome/Chromium 可执行文件时无需下载浏览器。检查命令本身不安装依赖。组件与浏览器缺失按执行异常处理。

2. 复制[最小配置](../examples/ui-gate.json)到业务前端根目录，命名为 `ui-gate.json`。编辑 `sources`、测试站点、路由和就绪选择器。配置内文件路径相对配置文件，统一用正斜杠。确保源码范围、报告目录和截图基线不互相覆盖。
3. 提交前可以只跑静态检查。CI 等测试服务就绪后再跑完整门禁。脚本不启动业务服务，不修改 Git 钩子。

```sh
node skills/ui-ux-standards/scripts/ui-gate.cjs --config ./web/ui-gate.json --static
node skills/ui-ux-standards/scripts/ui-gate.cjs --config ./web/ui-gate.json
```

在业务仓库根目录调用时也可以省略 `--config`，使用当前目录的 `ui-gate.json`。每次在项目 `test-results/ui-gate/` 下生成独立目录，或通过 `--output` 指定相对命令执行目录的报告父目录。保留退出码，CI 即使失败也应保存受控的报告。

| 退出码 | 含义 | 处置 |
| --- | --- | --- |
| 0 | 已执行的硬门禁通过 | 仍须查看提示、例外、未覆盖范围及截图 |
| 1 | 有硬性违规 | 修复并复跑，项目确认的例外限定在原范围 |
| 2 | 配置、源码解析、浏览器、登录跳转、主题验证或基线等异常 | 检查不完整，优先修复环境和覆盖，不能降级成通过 |

## 项目差异怎么处理

- 只扫描 `sources` 中的文件或目录，跳过符号链接、依赖、构建和报告目录。支持 Vue、HTML、CSS/SCSS、JS/TS、JSX/TSX 常见写法。无法解析的语法需改用项目工具另验。全量扫描所选文件，未自动区分 Git 新旧行。
- `tokenFiles` 指定允许定义原始颜色、间距与圆角的文件，外链仍检查。默认令牌依据[设计基础](design-foundation.md)，可用 `heights`、`radii`、`spacing` 数组及 `minFont` 数值覆盖，单位 px。禁用组件名由 `forbiddenTags` 指定，默认空。
- `rules` 按项目调整为 `fail` 或 `review` 并填写理由。`exceptions` 只豁免报告中完全匹配的规则和目标，可加 `caseId` 限定单次页面组合。`count` 默认 1，超出后按原级别处理。未命中例外在报告中提示清理。执行异常与无法计算的颜色不能靠例外改成已验证。
- 以下为配置片段，可分别合入示例。设置 `fullHeight` 的页面才检查根页面纵向滚动，普通阅读页和内部滚动面板不会套用固定工作台的规则。

```json
{
  "heights": [24, 28, 32],
  "minFont": 12,
  "tokenFiles": ["src/theme/tokens.css"],
  "rules": {
    "raw-color": {"level": "fail", "reason": "新模块已完成令牌迁移"},
    "horizontal-overflow": {"level": "review", "reason": "全景画布需要人工区分拖动和页面溢出"}
  },
  "exceptions": [
    {"rule": "raw-color", "target": "src/legacy/Chart.vue", "count": 2, "reason": "保留两种外部数据色"},
    {"rule": "workbench-scroll", "target": "board html:nth-child(1)", "caseId": "board-1280x720-light", "reason": "小窗口允许纵向滚动"}
  ]
}
```

## 运行时覆盖

`baseURL` 填写 HTTP(S) 源，如 `http://127.0.0.1:5173`，路径统一放在 `pages[].path`。每页需有唯一 `id`。导航后检查完整 URL，包含查询和哈希。用最终路由及能唯一识别业务内容的 `ready`，避免误验登录页、骨架屏或空壳。页面状态通过独立测试路由或夹具准备。`actions` 只放当前应能点击的按钮，使用 Playwright 试点检查，不触发真实点击。业务结果另走交互测试。

含可用组合框的页面需显式配置 `"pickers": ["#department", "#region"]`，仅放已确认可安全展开且唯一的只读触发器。此项会真实点击，按 `aria-controls` 定位可见的 listbox 和选项，检查视口与遮挡，按原遮罩截图，再按 Esc 核对关闭和焦点。不会选择选项。未配置时不点击。仅使用隔离的只读环境，展开阶段禁止导航和非只读 HTTP 方法。非标准结构和业务变更请提供项目等效测试。

```json
{
  "pages": [{
    "id": "board",
    "path": "/board",
    "ready": "[data-testid=board-loaded]",
    "fullHeight": true,
    "actions": ["#open-filter"],
    "mask": ["#user-name"],
    "contrast": [
      {"selector": "#status-icon", "part": "color", "against": "#toolbar"}
    ]
  }]
}
```

- 默认浅深色 × 1280×720、1920×1080，按 `themes` 和 `viewports` 取组合。固定终端可配置 `"themes": ["light"]` 或单个窗口，同时用 `scopeReason` 写明依据。写明项目约定与本轮实测范围。明确不支持的范围记为不适用，支持但未测的记为未验证。`scopeReason` 仅说明取样范围，不能取消已有验收要求。不同模块可分配置运行。
- 默认模拟系统配色。项目从 localStorage 读主题时设置 `themeStorageKey`，必要时设置 `themeValues` 如 `{"light":"day","dark":"night"}`。用 `themeProbe` 指定切换时文字或背景颜色确实改变的唯一可见元素，默认 body。双主题取样相同标为未验证。需要特殊切换逻辑时先用项目夹具准备相应状态。
- `timeoutMs` 默认 10000，按操作等待。用环境变量 `UI_GATE_STORAGE_STATE` 引用只读测试登录态文件。页面加载可能触发业务请求，应使用隔离、脱敏、无写权限的测试环境。跨源 HTTP(S) 默认拦截，`apiOrigins` 允许指定源的 fetch、XHR、EventSource，`assetOrigins` 允许已批准的资源源，均按完整源匹配。浏览器检查不代替网络隔离。
- `mask` 是截图前必须存在的遮罩选择器。截图仅覆盖当前视口，使用测试数据，报告和登录态不得提交或上传到未经批准的系统。脚本不向模型服务发送数据。
- 默认只留图。需要像素回归时另配 `"baseline": {"dir":"ui-baseline","maxDiffRatio":0.001}`。先在相同浏览器、字体、数据、主题和窗口下生成截图，经人工确认后按原文件名放入基线目录。任一 RGBA 通道变化计一个变化像素。示例容忍度 0.1%，按项目定。尺寸变化或超过容忍度触发 `screenshot`，缺少基线为执行异常，脚本不会更新基线。

## 规则与边界

| 默认分级 | 规则名 | 覆盖范围 |
| --- | --- | --- |
| 阻断 | external-asset、external-request、component、native-dialog | 常见静态资源引用、实际跨源请求、禁用标签、直接 alert/confirm 与捕获到的原生弹窗。动态拼接不保证静态命中 |
| 阻断 | native-control | 源码检查常见 HTML、JSX、字符串片段中的选择面板、滑块和 title。浏览器补查动态控件、带 list 的输入及未统一外观的勾选框和单选框。仅允许针对已确认目标的 exceptions，须写理由，禁止全局降级 |
| 阻断 | picker-evidence | 可用的 combobox 或 aria-haspopup=listbox 缺少显式配置、展开失败、面板或焦点验收失败。未覆盖的业务场景仍需另验 |
| 阻断 | resource、page-error、action | HTTP 错误、非主动取消的请求失败、未捕获异常、指定关键控件缺失或不满足点击条件 |
| 阻断 | horizontal-overflow、workbench-scroll | 根页面溢出超过 1px。纵向只用于显式指定的固定工作台 |
| 阻断 | color-contrast、button-name、link-name、label | axe-core 对主文档检查文字对比度（普通 4.5:1、大字 3:1）、按钮、链接名称和表单标签。无法确定的项交复核 |
| 阻断 | non-text-contrast | 只核对明确配置的可见控件 `color`、`backgroundColor` 或 `borderTopColor` 与唯一相邻背景的纯色对比度，低于 3:1 报错。透明色、合成效果等交复核 |
| 复核 | raw-color、spacing、radius | 常见十六进制及函数颜色、间距和圆角 px 字面量。动态表达式、图形颜色及品牌例外需结合项目判断 |
| 复核 | small-font、control-height、control-radius | 可见文字最小字号、常见控件高度与左上圆角采样 |
| 复核 | text-clipped、text-covered、dialog-bounds | 裁切、文字中点命中其他元素、弹窗越界。只提供线索，无法穷举所有布局关系 |

`report.json` 记录实际策略、例外命中、页面组合、步骤和问题定位。`report.md` 提供截图索引与复核清单。以上检查不等同于完整 WCAG 验收。AI 或人工需对照任务检查视觉层级、操作可发现性、浮层、图表/画布、键盘焦点、加载与失败状态等。获准使用多模态模型时只提交脱敏证据，记录未验证项，不以模型评分直接阻断交付。
