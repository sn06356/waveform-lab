# 虚拟实验课程平台（waveform-lab）

基于 UVerse `uvapi` 搭建的 uvapp：**软件框架固定，课程内容由 JSON 课程包加载**。框架提供实验流程引擎、步骤/测量/报告界面、课程切换与进度持久化、Atlas 仪器操作和 Tron / AI Worker 交互；所有课程内容（步骤、固定理论值、判定标准、预习题、微课、清单确认项、测量字段、报告要求、助教知识库、快捷问题）都来自可替换的课程文件，不写死在程序里。

仓库内置一门示例课程 `waveform-oscillator`（波形发生电路设计实验），覆盖《波形发生电路设计实验流程》中的完整流程：仪器使用微课、预习题、器材与接线确认、RC 桥式正弦波振荡电路测量、方波/三角波发生器测量、更换电阻与集成运放、报告提交与批改。

## 核心特性

- **课程加载**：启动时扫描内置目录 `backend/courses/` 与平台数据目录下的 `custom_courses/`，读取并校验全部 `*.json`；页面支持课程选择、刷新课程、导入本地 JSON 课程，按课程分别持久化进度。课程在打包后的 `.pyz` 中也可读取。
- **固定理论值在课程内**：每个测量步骤的理论值、容差、字段位数均在课程 JSON 中定义；测量读数只来自 Atlas 真实仪器，判定与报告均以课程理论值为基准。
- **逐项勾选门槛**：微课确认、器材清单、接线自检、测量前准备、更换器件前的断电确认全部使用真实复选框；只有全部必确认项都勾选后才能进入下一步 / 读取数据 / 提交测量；勾选本身不会自动推进步骤。
- **仪器管理与操作（Atlas）**：通过 Atlas Action（`BaseActionProxy` 调用 `d0a9a7f6473948c6b5ee204c4d4dea10`）完成仪器发现、查询、连接测试、会话申请、SCPI 读写和会话释放；仪器角色、操作序列、测量方案与波形提取均由课程 JSON 声明（`instruments` / `actions` / `plans` / `operations` / `outputs` / `waveform_outputs`），由通用操作引擎解释执行，后端不直连 VISA。
- **AI 交互（Tron）**：预习题讲解、实验问答、报告批改优先通过 AI Worker / Tron（`d61cc09a1d8a48198ff5b6ab81dcbfd2`）的 `call_llm` 完成；同时注册通用课程助教 `WaveformLabAgent`（AgentSpec），将工具暴露给 Tron。AI 不可用时自动降级为课程内知识库与课程报告评分规则，并在返回中标记 `source=fallback/local`。
- **界面**：单主滚动区三栏布局（步骤导航 / 当前步骤内容 / Atlas 仪器与助教），答题选项使用按钮而不是原生单选标签，避免答题时页面跳动；所有标题、说明、公式与提示来自课程数据。

## 技术栈

| 类别 | 技术 |
|------|------|
| 后端框架 | uvapi 1.1.1（FastAPI） |
| Python | 3.13 |
| 数据库 | SQLModel + SQLite |
| 前端 | Vue 3 + TypeScript + Vite |
| 图表 | ECharts + vue-echarts |
| 仪器集成 | Atlas Action + SCPI |
| AI | Tron / AI Worker `call_llm` |

## 快速开始

```bash
cd waveform-lab
# 安装 Python 依赖（受限 Windows 环境可能需要用完整访问权限运行 uv sync）
uv sync

# 修改后端 Action / 属性后重新生成前端 stub
uvpkg stub

# 仅构建与预览前端
cd frontend
npm install
npm run build-only

# 在 UVerse 平台中联调（需要平台运行时与 messagebus）
cd ..
uvpkg run dev
```

本地调试可只启动后端：`uvpkg run backend`（平台会把应用注册到 UVerse 并连接 messagebus）。

## 项目结构

```
waveform-lab/
├── backend/
│   ├── courses/
│   │   └── waveform-oscillator.json   # 内置课程（全部课程内容数据）
│   ├── apis/waveform/
│   │   ├── course_loader.py           # 课程加载、JSON Schema 规范化与校验、课程仓库
│   │   ├── operation_engine.py        # 课程驱动通用仪器操作执行器（SCPI/transform/Atlas action）
│   │   ├── experiment_service.py      # 课程驱动的通用流程引擎与 Atlas 仪器采集
│   │   ├── waveform_api.py            # Action 注册与通用课程助教 AgentSpec
│   │   ├── atlas_client.py            # Atlas Action 封装与 SCPI 工具
│   │   └── ai_service.py              # Tron call_llm 封装 + 课程知识库/评分规则降级
│   ├── models/
│   │   ├── experiment_db_models.py    # experiment_record 表
│   │   └── experiment_attributes.py   # WaveformLabAttributes 属性组
│   └── db.py
├── frontend/src/
│   ├── components/experiment/
│   │   ├── ExperimentLab.vue          # 课程驱动的完整实验界面
│   │   ├── CircuitDiagram.vue         # 课程 step.diagram 可选的电路原理图
│   │   └── WaveformChart.vue          # 通用波形与 XY 图（按通道标签显示）
│   ├── pages/HomePage.vue
│   └── stub/self/                     # uvpkg stub 生成
├── docs/
│   ├── course-schema.md               # 完整课程 JSON 字段级说明与 AI 生成指南
│   └── course-template.json           # 最小可运行课程模板
├── tests/backend/apis/test_waveform_service.py
├── app_config.toml
└── pyproject.toml
```

## 课程加载与替换

课程是 UTF-8 编码的 JSON 对象。`validate_course` 会校验并规范化课程，无效课程会被跳过并记录到 `course_errors`，不影响其他课程。主要结构：

- **完整字段级规范**：`docs/course-schema.md`（字段默认值、运行时语义、操作类型、示例、常见错误与给 AI 的生成指南）。
- **最小可运行模板**：`docs/course-template.json`（可直接在启动页导入，已通过 loader 校验）。

- 基本信息：`id`（slug，如 `waveform-oscillator`）、`version`、`title`、`subtitle`、`badge`、`description`；
- 启动页与理论：`start`（标题、特性卡、按钮文案）、`theory`（`tolerance_percent`、`constants[]`、`formulas[]`）、`power`（`voltage`、`max_voltage`、`label`、`on_action`、`off_action`）；
- 仪器与操作：`instruments`（角色 → 仪器类型/索引/是否必需/是否申请会话）与 `actions`（命名操作序列，可含 `confirm` 确认要求）；`power.on_action`/`power.off_action` 引用其中的电源开关操作；
- `steps[]`：按顺序执行的步骤，类型为 `intro`、`checklist`、`measure`、`report`、`done`（有且仅有一个最后的 `done`）；
  - `intro`：可配置 `microcourse` 与 `quiz`；
  - `checklist`：`items[]`（每项含 `id`、`label`、`description`、`required` 等），`confirm_checklist` 只记录勾选，全部必确认项都勾选后 `complete_checklist` 才推进；
  - `measure`：`measurement` 包含 `fields[]`、可选 `computed[]`（表达式计算）、`theory` 或 `option_set`（分组选项及各自理论值）、`manual_checks[]`（测量前提勾选项）、可选 `power_required` / `required_components` / `replace_component`、`skip_tolerance`、`plans[]`（仪器采集方案，每个方案含 `name`、可选 `when.min_instruments`、`operations[]`）、`outputs{}`（测量字段 ← 变量）、`waveform_outputs[]`（从查询数据提取通道波形）和 `waveform`（波形展示配置：标题、说明、通道标签、XY 开关）。
- 公共内容：`microcourse`、`quiz`、`report`、`diagnostics[]`、`assistant`（快捷问题、知识库、默认回答）。

导入课程：

1. 前端顶栏“导入课程”选择 JSON 文件，调用 `import_course` 保存到可写课程目录并切换；
2. `GET/POST` 也可以通过 Action `import_course(course_data)` 或直接放入 `custom_courses/` 目录后调用 `reload_courses`；
3. 也可以用内置目录新增 `backend/courses/<id>.json` 后重新加载/重启。

进度按课程分别存到 `experiment_record` 表（`course:<id>`），当前选中的课程存为 `app:selected_course`；因此切换课程不会丢失另一门课程的进度。

### 课程声明的仪器操作

仪器采集由课程 JSON 声明、由 `backend/apis/waveform/operation_engine.py` 通用执行，不写死步骤或仪器：

- `operations[]` 支持 `scpi.write`、`scpi.query`、`scpi.batch`、`transform`、`atlas.action`。`scpi.query` 可用 `commands[]` 依次尝试，支持 `parse`（`number/integer/string/text/number_list/boolean`）、`scale`、`required`、`skip_zero`、`pattern` 和 `save`；`transform` 用安全表达式计算结果并保存变量；`atlas.action` 仅允许只读白名单 Action。
- 命令和表达式模板支持 `{path}` / `{path:spec}`，如 `{power.voltage:.3f}`、`{option.frequency_hz}`、`{constants.capacitor_uf}`、`{timebase_s:.9g}`；可用作用域为 `constants`、`settings`、`theory`、`option`、`power`、`state`。
- `measurement.plans` 按顺序匹配 `when.min_instruments`（例如要求至少两台万用表），首个满足方案执行；执行器按 `instruments` 角色经 Atlas 发现对应类型仪器、自动申请/释放会话。
- `measurement.outputs` 将保存的变量映射到测量字段（例如 `frequency_hz: "freq"`）；`waveform_outputs` 将 `number_list` 数据、起点 `x0`、步长 `dx` 转换为 `WaveformChart` 所需通道点（`x_unit`、`x_scale`、`max_points` 可配）。
- 缺少仪器、仪器离线、命令失败或必填字段无法解析时返回明确中文错误，不会伪造读数；波形查询失败时读数仍然有效，`waveform_source="none"` 并在 `note` 中记录原因，不生成合成波形。

## 内置课程：波形发生电路设计实验

内置文件为 `backend/courses/waveform-oscillator.json`。主要理论值与标准（仅作为该课程数据，可由其他课程覆盖）：

| 项目 | 理论值 |
|------|--------|
| 电容 C | 0.01 µF |
| RC 振荡频率公式 | `f0 = 1 / (2πRC)` |
| 10K / 20K / 100K | 1591.55 Hz / 795.77 Hz / 159.15 Hz |
| 正弦波幅值（Vpp） | 6.0 V |
| `Uo` / `Uf` | 2.10 V / 0.70 V |
| 正反馈系数 `Fu = Uf / Uo` | 0.3333 |
| 方波/三角波默认频率 | 1000 Hz |
| 方波 Vpp / 三角波 Vpp | 12 V / 6 V |
| 默认运放上升/下降时间 | 1.0 µs / 1.0 µs |
| 减小电阻 5K / 2K | 2000 Hz / 5000 Hz；上升/下降时间 0.5 µs / 0.2 µs |
| 更换 TL084（5K） | 2000 Hz；上升/下降时间 0.8 µs / 0.8 µs |

流程共 15 步：`intro → prepare → rc_wire → rc_sweep → rc_adjust → rc_feedback → rc_freq → rc_change → st_wire → st_wave → st_edges → st_change → st_tl084 → report → done`。测量结果相对该课程理论值任一字段偏差 **超过 10%** 则不通过并给出诊断问题；`rc_change` 只记录、不设 10% 门槛；`rc_sweep` 需 10K/20K/100K 三组全部通过；`st_tl084` 需断电、完成更换并重新上电后测量。

## 仪器采集（Atlas 真实仪器）

- 仪器发现、连接测试、会话占用、SCPI 读写全部通过 Atlas Action；所有仪器读数均来自 Atlas 真实仪器，不在本地合成读数。
- 内置课程 `waveform-oscillator` 中：示波器由 `scope` 角色声明，测量方案包含通道/时基/ASCII 设置、字段查询（频率、Vpp、上升/下降时间等）和双通道 ASCII 波形提取；万用表由 `dmm_main`/`dmm_aux` 角色声明，提供两台万用表与单台双通道 `(@1)`/`(@2)` 两种方案；电源由 `psu` 角色声明，通过 `power_on`/`power_off` 两个课程 action 控制。
- 若课程未配置 `plans`、Atlas 中没有对应仪器、仪器离线或不支持 SCPI，接口返回明确中文错误并提示先在 Atlas 中检查连接，不会伪造读数。波形查询失败时 `waveform_source="none"`、`waveforms` 为空，`note` 记录 `波形读取失败：…`，测量数值仍来自真实 SCPI。

> 仪器的 SCPI 命令由课程 JSON 提供，内置课程按常见 RIGOL 仪器语法编写；不同型号可直接修改课程 JSON 中的命令、解析或波形提取配置，无需改代码。当前平台中 Atlas 只有一台离线的 RIGOL MHO98 示波器，本次尚未在实体仪器上完成真实硬件端到端验证；Fake Atlas 单元测试已验证完整流程。

## 与 Atlas / Tron 的集成

- **Atlas**：`backend/apis/waveform/atlas_client.py` 使用 `BaseActionProxy(target_id=ATLAS_APP_ID)` 调用 `instrument_tree_search`、`insTree_summary_get`、`instrument_detail_get`、`instrument_test_connection`、`discovery_start/stop`、`session_request_device/release_device`、`scpi_execute`、`scpi_batch_execute` 等 Action。
- **Tron / AI Worker**：`backend/apis/waveform/ai_service.py` 通过 `BaseActionProxy(target_id=AI_WORKER_APP_ID).execute('call_llm', context={'user_prompt': ..., 'output_format': 'text'|'json', 'json_schema': ...}, timeout=...)` 调用；课程知识库、快捷问题、报告评分规则均来自课程 JSON。AI Worker 不在线或调用失败时降级为课程知识库与规则批改，并标记来源。
- **AgentSpec**：`WaveformLabAgent` 注册了 20 个通用课程工具和 7 个 Playbook（实验引导、课程管理、仪器管理、预习题帮助、清单辅助、测量辅助、报告检查）；`import_course` 与 `ask_tron` 不暴露给 Tron，避免递归或越权导入。
- **属性组**：`WaveformLabAttributes` 暴露课程 ID/标题、当前步骤、进度、评分、电源、器件、最新测量等字段。

## Action 一览

| Action | 风险级别 | 说明 |
|--------|----------|------|
| `get_experiment_state` | READ | 获取当前课程的完整状态、步骤与配置 |
| `get_theory_constants` | READ | 获取当前课程理论常量、公式与测量字段 |
| `list_courses` | READ | 获取可用课程列表 |
| `select_course(course_id)` | CONFIG | 切换课程并加载该课程进度 |
| `reload_courses` | READ | 重新扫描课程目录 |
| `import_course(course_data)` | DENY（不暴露给 Tron） | 校验、保存并切换导入课程 |
| `get_report_context` / `get_report_draft` | READ | 获取报告上下文 / 生成 Markdown 草稿 |
| `list_atlas_instruments` / `test_atlas_instrument` | READ | Atlas 仪器列表 / 连接测试 |
| `start_experiment` | CONFIG | 开始/恢复当前课程 |
| `reset_experiment()` | DESTRUCTIVE | 重置当前课程进度 |
| `mark_microcourse_watched(watched)` | CONFIG | 勾选/取消微课确认 |
| `submit_quiz(answers)` | EXECUTE | 提交预习题并按课程阈值判分 |
| `confirm_checklist(step_id, item_id, checked, option)` | EXECUTE | 勾选/取消清单项或测量前提（不推进） |
| `complete_checklist(step_id)` | EXECUTE | 所有必确认项勾选后完成清单步骤 |
| `replace_component(step_id, component_key, target, power_off, confirmed, option)` | EXECUTE | 断电后更换课程配置的器件 |
| `read_measurement(step_id, option)` | EXECUTE | 读取测量值与波形（经 Atlas） |
| `submit_measurement(step_id, values, option, note)` | EXECUTE | 提交测量值并按课程容差判定 |
| `power_supply_control(on, voltage)` | EXECUTE | 开关电源 |
| `run_course_action(action_id, option, confirmed)` | EXECUTE | 执行课程 `actions` 中声明的仪器操作（电源动作同步状态） |
| `submit_report(content)` | EXECUTE | 提交报告并批改 |
| `ask_tron(question, context)` | DENY（仅前端） | 向 Tron 问答 |

完整签名以 `frontend/src/stub/self/actions.ts` 与 `backend/apis/waveform/waveform_api.py` 为准。

## 测试与构建

```bash
# 后端测试（11 个测试：课程加载/切换、逐项清单门槛、真实仪器全流程（Fake Atlas）、通用操作引擎、电源动作、缺仪器报错、AI 降级、报告占位退回等）
.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider --no-cov

# Python lint
.\.venv\Scripts\ruff.exe check backend tests

# 前端类型检查
cd frontend
npm run type-check
npm run build-only

# 完整 uvapp 打包（前端 + 后端 + 内置课程，产物在 dist/）
cd ..
uvpkg build -y
```

Windows 下如果 `npm run build` 的 `run-p` / esbuild 因沙箱临时目录权限失败，可将 `TEMP`、`TMP` 指向工作区内的临时目录后再构建（并给命令完整访问权限）：

```powershell
$env:TEMP='D:\project\07_工大测控\.tmp\esbuild-tmp'; $env:TMP=$env:TEMP
uvpkg build -y
```

内置课程 JSON 会随 `backend/` 源码树进入打包的 `.pyz`；`course_loader` 在源码目录不可用时会从 `.pyz` 归档读取 `backend/courses/*.json`。若在实体仪器环境运行，请先确认平台内置应用 Atlas 在线，AI 交互则依赖平台 AI Worker / Tron 可用。

### 跨平台构建（Windows / macOS）

`uvpkg build` 只针对**当前构建机所在的平台**打包，产物文件名包含平台标识：

| 构建机 | 产物平台标识 | 示例文件名 |
| --- | --- | --- |
| Windows x64 | `win_amd64` | `waveform-lab_0.1.0_win_amd64_<id>.uvapp` |
| macOS Apple Silicon | `macosx_arm64` | `waveform-lab_0.1.0_macosx_arm64_<id>.uvapp` |
| macOS Intel | `macosx_x86_64` | `waveform-lab_0.1.0_macosx_x86_64_<id>.uvapp` |

`uvpkg build` 没有跨平台交叉编译选项；Windows 构建出的 `.uvapp` 里 `worker/venv_libs/` 带有 Windows 的 CPython 扩展（`.pyd` 等），改文件名不能在 macOS 上运行。反之亦然。另外 `.uvapp` 是安装包，不是可双击的桌面应用，应通过 UVerse Nexus 的“本地安装”导入。

在 macOS 上构建时，不要复制 Windows 工程里的 `.venv/`、`node_modules/`、`build/`、`dist/`、`frontend/dist/`，只保留源码/配置后重新安装依赖：

```bash
# 前置环境：Node.js 22.16+、uv、Python 3.13、Git 2.25+
npm install -g @openuverse/uvpkg
cd waveform-lab
uv python install 3.13     # 如果本机还没有 Python 3.13
uvpkg install              # 或 uv sync + (cd frontend && npm install)
uvpkg test
uvpkg build -y             # 生成 dist/waveform-lab_<version>_macosx_<arch>_<id>.uvapp
```

安装前需要确保 macOS 上已安装并运行 UVerse 平台客户端，然后在 Nexus 的“本地安装”中选择对应架构的 `.uvapp`。仪器操作需要平台内 Atlas 在线，AI 交互依赖 Tron / AI Worker；Tron 不可用时应用会回退到本地课程知识库。

## 已知限制

- 当前 Atlas 中只有一台离线示波器，硬件端到端流程尚未在实体仪器上验证；内置课程的 SCPI 命令需要按实验室实际仪器型号核对。
- 联调时平台可接收 `call_llm` 请求，但本次 Tron / AI Worker 返回 500“模型未返回预期的事件流”，因此问答与报告批改自动降级为课程知识库/规则（`source=fallback/local`）；部署时需要确保 Tron 模型服务正常，成功后会返回 `source=tron`。
- 内置课程测量正反馈系数需要两台万用表或一台支持双通道读数的万用表；单台单通道万用表会返回说明性错误。
- 前端按桌面浏览器布局；移动端未专门优化。
- 电路原理图 SVG（`CircuitDiagram.vue`）仅提供 `rc` 与 `st` 两种图形模板，课程可在 `step.diagram` 中引用；其他课程若不配置 `diagram` 则不显示该图。
- 创建工程时的模板示例（`demo_api`、`flatness` 后端旧示例、旧前端示例组件与国际化文件）已删除；当前工程仅保留课程实验平台代码。

## 许可证

Copyright © 2026 RIGOL Technology
