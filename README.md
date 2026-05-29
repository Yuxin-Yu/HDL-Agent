# HDLAgent 增强生成与验证自动化框架

本项目基于 CrewAI，实现了面向 HDL 开发（SpinalHDL / Verilog / Chisel）的“检索增强生成 + 转换 + 验证 + 失败反馈重生成”闭环自动化流程。

核心能力（HDLAgent）：
- 提示词解析（LLM2）提取主题
- MinerU-PDFHub MCP 检索增强上下文
- LLM1 生成 SpinalHDL / Verilog / Chisel
- SpinalHDL 模式：基于 `SpinalTemplateSbt` 自动转换 Verilog
- Verilog 模式：直接开发 Verilog，自动跳过转换流程
- Chisel 模式：使用 `https://github.com/chipsalliance/chisel-template` 转换 Verilog
- 生成 Verilog testbench 并通过 Verilator/iverilog 验证
- Verilator 语法检查与仿真支持开关化配置
- 仿真自动保存 VCD 波形文件，支持 GTKWave 打开查看
- WebUI 支持 PDF/图片上传作为 prompt 输入（对齐 CLI）
- 语法或仿真失败时自动反馈并重试（最多 3 轮）
- 第二、三轮重试时携带历史问题、历史生成代码、历史报错信息
- **多任务处理机制**：自动检测并拆分用户 prompt 为多个独立设计子任务，支持顺序/并行执行
- **Markdown 大文档支持**：对超长 Markdown 规格文档（>12000 字符），提供大纲读取、章节定位和关键词搜索三种文档工具

当前已实现的扩展能力（对应 TRD Phase 1-3）：
- `ExecutionConfig` 显式运行配置对象，CLI/Web/Service 层不再依赖 env patch 传递核心参数
- `DesignSession` 统一会话模型与 `design_session.json` 落盘
- `CodeAssistService` / `LintAssistService` / `PropertyAssistService`
- `/api/code/generate`、`/api/lint/analyze`、`/api/lint/fix`、`/api/property/generate`、`/api/property/validate`
- 标准化 artifacts 目录：`artifacts/rtl`、`artifacts/verilog`、`artifacts/testbench`、`artifacts/reports`
- 标准化 lint/property 证据目录：`lint/`、`property/`
- `utils/shared.py` 统一工具模块，消除跨服务的代码重复（端口解析、模块名提取、路径解析等）
- `utils/lint_rules.py` 企业级 lint 规则分级体系：13 条规则覆盖 P0/P1/P2，支持 auto_fixable / exemption_candidate / requires_review 分类与自动豁免建议
- Lint Assist 增强：修复预览 dry_run 模式、规则分级输出、豁免建议生成、diff_preview 返回
- Property Assist 增强：7 种场景属性生成（Counter/FIFO/FSM/ALU/握手协议等）、属性分类与分组、失败诊断与精化建议
- 自动化测试已覆盖 Code / Lint / Property 主链路与 Web API request/response
- **多任务处理机制**（`MultiTaskService`）：LLM 驱动 + 结构化启发的智能任务拆分，支持长文档的顺序/并行子任务编排
- **Markdown 文档阅读工具**（`ReadMarkdownOutlineTool` / `ReadFileSectionTool` / `DocumentSearchTool`）：超长规格文档的三阶段阅读策略（大纲→章节定位→关键词搜索）
- **DeepSeek API 兼容**（`DeepSeekReasoningInterceptor`）：自动清理 `reasoning_content`，确保多轮对话与 CrewAI memory 兼容

## 目录

- [当前实现状态（Phase 1-3）](#当前实现状态phase-1-3)
- [1. 环境与安装](#1-环境与安装)
- [2. 模型配置（.env）](#2-模型配置env)
- [2.1 HDL 目标模式说明](#21-hdl-目标模式说明)
- [2.2 WORKFLOW.md 工作流契约](#22-workflowmd-工作流契约)
- [3. MCP/MinerU-PDFHub 配置](#3-mcpmineru-pdfhub-配置)
- [4. 提示词输入方式（新增文件/目录支持）](#4-提示词输入方式新增文件目录支持)
- [4.1 直接输入](#41-直接输入)
- [4.2 文件输入](#42-文件输入)
- [4.3 目录输入（批量）](#43-目录输入批量)
- [4.4 相关环境变量](#44-相关环境变量)
- [4.5 运行界面（终端状态面板 + Web GUI）](#45-运行界面终端状态面板--web-gui)
- [4.5.1 终端状态面板](#451-终端状态面板)
- [4.5.2 Web GUI ](#452-web-guin8n-风格)
- [4.5.3 子能力 API（Phase 1-3）](#453-子能力-apiphase-1-3)
- [4.6 MinerU 参数（可选）](#46-mineru-参数可选)
- [5. 多级反馈与 Memory 机制（重点）](#5-多级反馈与-memory-机制重点)
- [5.1 多任务处理机制](#51-多任务处理机制)
- [5.2 Markdown 大文档阅读工具](#52-markdown-大文档阅读工具)
- [5.3 DeepSeek API 兼容](#53-deepseek-api-兼容)
- [6. 架构图](#6-架构图)
- [6.1 Crew/Task 执行架构](#61-crewtask-执行架构)
- [6.2 Agent 架构图](#62-agent-架构图)
- [7. 代码文件功能说明](#7-代码文件功能说明)
- [7.1 Phase 1-3 新增模块](#71-phase-1-3-新增模块)
- [8. 输出目录说明](#8-输出目录说明)
- [8.1 自动化测试](#81-自动化测试)
- [9. 常见问题](#9-常见问题)

## 当前实现状态（Phase 1-3）

当前仓库已完成 TRD 中的三个 MVP Phase：

- Phase 1：统一模型与 Code Assist MVP
  - 已引入 `ExecutionConfig`
  - 已引入 `DesignSession`
  - 已抽取 `FullPipelineService` 和 `CodeAssistService`
  - 已新增 `POST /api/code/generate`
  - 每次运行都会额外输出 `design_session.json`

- Phase 2：Lint Assist MVP
  - 已引入 `VerilatorLintAdapter`、`NoopLintAdapter`、`WeakEquivalenceAdapter`
  - 已新增结构化 `LintRun` / `FixRun` 数据写入
  - 已实现 `LintAssistService`
  - 已新增 `POST /api/lint/analyze` 和 `POST /api/lint/fix`
  - 已支持有限自动修复与修复后 compile/equivalence 证据落盘
  - **本次增强**：企业级 lint 规则分级体系（`utils/lint_rules.py`），13 条规则覆盖 P0/P1/P2
  - **本次增强**：修复预览 dry_run 模式、规则分级输出（priority_summary / fix_candidates / exemption_suggestions）
  - **本次增强**：diff_preview 返回，支持前置预览修复效果

- Phase 3：Property Assist MVP
  - 已引入 `MockFormalAdapter`
  - 已实现 `PropertyAssistService`
  - 已新增 `POST /api/property/generate` 和 `POST /api/property/validate`
  - 已支持结构化 `PropertySpec` / `PropertyRun`
  - 已支持一轮可解释的属性验证闭环
  - **本次增强**：7 种场景属性生成（Counter/FIFO/FSM/ALU/握手协议/Reset/Clock）
  - **本次增强**：属性分类（assert/assume/cover × spec/rtl 交叉）与分组输出
  - **本次增强**：失败诊断引擎（8 种失败类型），输出 debugs 精化建议
  - **本次增强**：`utils/shared.py` 统一工具模块，消除 `_extract_module_name` / `_extract_ports` / `_resolve_verilog_path` 重复代码

说明：
- 现有 HDL 生成主链路仍保留兼容实现，底层仍可复用 `SpinalHDLCodeGeneratorOrchestrator`
- 当前 formal/equivalence 仍属于 MVP 级实现：
  - equivalence：弱等效（模块名/端口签名）
  - property validate：mock formal（属性语法/作用域/信号存在性）
- 这套实现重点是把服务边界、数据模型、证据产物和 API 先固定下来，便于后续替换成真实工具链

## 1. 环境与安装

要求：
- Python `>=3.10,<3.14`
- `uv`
- `sbt`
- `verilator`（推荐）或 `iverilog + vvp`
- crewai

安装crewai

```
uv pip install crewai
```
安装依赖：

```bash
crewai install
```

默认运行（使用环境变量或默认提示词）：

```bash
crewai run
```

## 2. 模型配置（.env）

项目默认从 `.env` 读取模型、目标 HDL、验证开关、MCP 配置。建议直接使用仓库内 `.env` 的 Demo 模板再按需覆盖。

示例（按需修改）：

```env
HDL_AGENT_NAME=HDLAgent
HDL_TARGET=spinalhdl

MODEL=openai/gpt-4o-mini
OPENAI_MODEL_NAME=openai/gpt-4o-mini
OPENAI_API_BASE=https://api.openai.com/v1
OPENAI_API_KEY=<YOUR_OPENAI_API_KEY>

ENABLE_VERILATOR_SYNTAX_CHECK=1
ENABLE_VERILATOR_SIMULATION=1
ENABLE_WAVEFORM=1
```

说明：
- 代码优先读取 `MODEL`，其次 `OPENAI_MODEL_NAME`
- `HDL_TARGET` 支持 `spinalhdl` / `verilog` / `chisel`
- `ENABLE_VERILATOR_SYNTAX_CHECK` 与 `ENABLE_VERILATOR_SIMULATION` 控制验证模块化开关
- `ENABLE_WAVEFORM` 控制仿真波形 VCD 文件保存（默认开启），用于 GTKWave 波形查看

NIM 推荐配置（避免模型路由歧义）：

```env
MODEL=nvidia_nim/qwen/qwen3.5-397b-a17b
OPENAI_MODEL_NAME=nvidia_nim/qwen/qwen3.5-397b-a17b
OPENAI_API_BASE=https://integrate.api.nvidia.com/v1
OPENAI_API_KEY=<YOUR_NVIDIA_NIM_API_KEY>
NVIDIA_NIM_API_KEY=<YOUR_NVIDIA_NIM_API_KEY>
```

### 2.1 HDL 目标模式说明

- `HDL_TARGET=spinalhdl`  
  生成 SpinalHDL，再经 `temp_template` 转换 Verilog，最后进入 testbench + 验证。

- `HDL_TARGET=verilog`  
  直接生成 Verilog，自动关闭“源码到 Verilog”的转换流程，直接进入 testbench + 验证。

- `HDL_TARGET=chisel`  
  生成 Chisel（Scala），再使用 `chipsalliance/chisel-template` 转换 Verilog，最后进入验证。  
  生成提示词会强制约束 `chisel-template` 兼容性（`package projectname`、`import chisel3._/util._`、单一顶层 `Module/RawModule`、禁止直接输出 Verilog）。
  可选配置：
  - `CHISEL_TEMPLATE_PATH`：指定本地模板路径
  - `CHISEL_TEMPLATE_REPO` / `CHISEL_TEMPLATE_REF`：未指定本地路径时自动拉取模板

### 2.2 WORKFLOW.md 工作流契约

项目根目录新增 `WORKFLOW.md`，参考 `openai/symphony` 的 workflow/prompt-builder 思路：
- front matter 用于声明运行期配置，如 `topic_count`、`context_max_snippets`、`history_window`
- markdown 正文作为共享 workflow 指令，会自动注入到 `parse_prompt`、代码生成、testbench 生成、失败分析等 stage prompt 中
- 可通过 `SPINALHDL_WORKFLOW_FILE=/path/to/WORKFLOW.md` 切换到自定义 workflow 文件

默认 `WORKFLOW.md` 会约束：
- retry 时优先“延续当前 run”而不是完全重写
- 修改要尽量聚焦最近一次 syntax/simulation 失败
- verification log 和 tool 输出优先于模型臆测

## 3. MCP/MinerU-PDFHub 配置

`MinerUPDFHubMCPTool`支持两种模式：
- 本地回退模式（默认）：内置 HDL 片段库（含 SpinalHDL/Chisel 示例），离线可用
- 远程 MCP 模式（可选）：支持 MinerU-PDFHub 的 `http` / `sse` 两种传输协议

```env
CONTEXT7_API_URL=https://your-mineru-pdfhub-mcp-endpoint
CONTEXT7_API_TOKEN=...

# MinerU-PDFHub
CONTEXT7_MCP_SOURCE_PATH=~/llm/mineru-pdfhub
CONTEXT7_MCP_TRANSPORT=http
CONTEXT7_MCP_BASE_URL=http://127.0.0.1:8080
CONTEXT7_MCP_URL=
CONTEXT7_MCP_TOKEN=...
CONTEXT7_MCP_LIBRARY=spinalhdl-docs
CONTEXT7_MCP_LIBRARY_SPINALHDL=spinalhdl-docs
CONTEXT7_MCP_LIBRARY_CHISEL=chisel-docs
CONTEXT7_MCP_LIBRARY_VERILOG=spinalhdl-docs
CONTEXT7_MCP_LIBRARY_VERSION=latest
CONTEXT7_MCP_MAX_CHARACTERS=6000
CONTEXT7_MCP_TOPIC_MATCH=literal
CONTEXT7_MCP_TIMEOUT=20
```

未配置 `CONTEXT7_API_URL` 时自动使用本地检索，保证流程可运行。
当 `CONTEXT7_MCP_TRANSPORT=http` 时，工具调用 MinerU-PDFHub `POST /api/tools`。  
若该端点不存在会自动回退到 `POST /ui/actions`，再回退到 MCP JSON-RPC 根路径 `POST /`。  
当 `CONTEXT7_MCP_TRANSPORT=sse` 时，工具调用 `GET /sse` + `POST /messages`。

推荐在 `~/llm/mineru-pdfhub` 启动服务：

```bash
./mineru-pdfhub server
```

并在 `~/.mineru-pdfhub/config.yaml` 中设置 `server.transport` 为 `http` 或 `sse`。

## 4. 提示词输入方式（新增文件/目录支持）

### 4.1 直接输入

```bash
uv run run_crew --prompt "Implement an 8-bit counter with asynchronous reset in SpinalHDL"
```

切换目标 HDL 与验证开关：

```bash
uv run run_crew \
  --prompt "Implement an 8-bit counter with asynchronous reset" \
  --hdl-target verilog \
  --status-ui 1 \
  --enable-verilator-syntax-check 1 \
  --enable-verilator-simulation 0
```

### 4.2 文件输入

```bash
uv run run_crew --prompt-path prompts/counter.txt
```

支持后缀：
- 文本：`.txt` `.md` `.markdown` `.mdx` `.prompt` `.json`
- 文档：`.pdf` `.png` `.jpg` `.jpeg` `.bmp` `.webp` `.gif` `.tiff` `.jp2`（通过 MinerU 自动抽取文本）

说明：
- 文本文件可用 `---` 分隔多个提示词
- JSON 可使用数组或 `{"prompts":[...]}` 格式
- PDF/图片会先走 MinerU 提取 markdown，再作为提示词输入流水线

### 4.3 目录输入（批量）

```bash
uv run run_crew --prompt-path prompts/
```

框架将递归读取目录内支持的文件并逐条运行，结果分别写入 `output/run_xx_*` 目录。

说明：`crewai run` CLI 不支持自定义参数透传，因此需要用 `uv run run_crew` 来使用 `--prompt` / `--prompt-path`。

### 4.4 相关环境变量

```env
HDL_AGENT_NAME=HDLAgent
HDL_TARGET=spinalhdl
SPINAL_PROMPT=...
SPINAL_PROMPT_PATH=prompts/
SPINAL_PROMPT_MINERU_BACKEND=pipeline
SPINAL_PROMPT_MINERU_METHOD=auto
SPINAL_PROMPT_MINERU_LANG=ch
SPINAL_PROMPT_MAX_CHARS=12000
MAX_ITERATIONS=3
SPINALHDL_ENHANCE_SKIP_LLM=1
SPINALHDL_ENABLE_MEMORY=0
HDL_AGENT_STATUS_UI=1
SPINALHDL_WORKFLOW_FILE=
ENABLE_VERILATOR_SYNTAX_CHECK=1
ENABLE_VERILATOR_SIMULATION=1
ENABLE_WAVEFORM=1
CHISEL_TEMPLATE_PATH=
CHISEL_TEMPLATE_REPO=https://github.com/chipsalliance/chisel-template.git
CHISEL_TEMPLATE_REF=main
# 多任务处理
SPINALHDL_MULTITASK_ISOLATE_MEMORY=1
SPINALHDL_TASK_SPLIT_TIMEOUT=45
CONTEXT7_API_URL=
CONTEXT7_API_TOKEN=
CONTEXT7_MCP_SOURCE_PATH=~/llm/mineru-pdfhub
CONTEXT7_MCP_TRANSPORT=http
CONTEXT7_MCP_BASE_URL=http://127.0.0.1:8080
CONTEXT7_MCP_URL=
CONTEXT7_MCP_TOKEN=
CONTEXT7_MCP_LIBRARY=spinalhdl-docs
CONTEXT7_MCP_LIBRARY_SPINALHDL=spinalhdl-docs
CONTEXT7_MCP_LIBRARY_CHISEL=chisel-docs
CONTEXT7_MCP_LIBRARY_VERILOG=spinalhdl-docs
CONTEXT7_MCP_LIBRARY_VERSION=latest
CONTEXT7_MCP_MAX_CHARACTERS=6000
CONTEXT7_MCP_TOPIC_MATCH=literal
CONTEXT7_MCP_TIMEOUT=20
```

其中 `SPINALHDL_ENHANCE_SKIP_LLM=1` 用于离线/快速验证（不调用在线 LLM）。
`SPINALHDL_ENABLE_MEMORY` 可显式控制 CrewAI Unified Memory（`1` 开启，`0` 关闭）。

### 4.5 运行界面（终端状态面板 + Web GUI）

项目同时提供两种“运行时可视化”界面：
- 终端状态面板：适合 SSH/纯终端环境，和命令行输出在同一屏内。
- Web GUI：适合本地调试/演示，可视化结构图、状态与日志，且支持在线编辑 `.env`。

#### 4.5.1 终端状态面板

开启方式：

```env
HDL_AGENT_STATUS_UI=1
```

交互说明：
- 左侧日志默认居中显示并自动跟随最新输出（滚动）
- 支持键盘翻页：`↑/↓`、`PgUp/PgDn`、`Home/End`（也支持 `k/j/u/d/g/G`）
- 右侧 `Step` 在运行中会脉动闪烁（`●/○`）用于提示当前执行阶段

#### 4.5.2 Web GUI

项目提供网页端 GUI，用于可视化当前 Agent 执行流程、状态与日志，并提供 `.env` 设置界面。界面采用黑白配色、毛玻璃卡片和网格背景风格。

启动方式：

```bash
PYTHONPATH=src ./.venv/bin/python -m spinalhdl_enhance.web.server --host 127.0.0.1 --port 8011
```

也可以使用脚本入口：

```bash
spinalhdl_enhance_web --host 127.0.0.1 --port 8011
```

启动后访问：

```text
http://127.0.0.1:8011/
```

界面总览（按页面/子界面）：

1. 主控制台页面（`/`）

- 顶部控制栏（Topbar）
  - `PROMPT` 输入框：输入本次任务描述，点击 `Run` 时作为 `prompt` 提交。
  - `Upload` 按钮：上传 PDF 或图片格式的规格文档，通过 MinerU 自动提取文本作为 prompt 输入（对齐 CLI 的 `--prompt-path` 功能）。
  - `HDL` 下拉框：选择 `spinalhdl/verilog/chisel`，提交到后端的 `hdl_target`。
  - `ITER` 下拉框：设置最大迭代轮次，提交为 `max_iterations`。
  - `Run`：调用 `POST /api/sessions` 创建新 session 并立即启动运行。
  - `Stop`：调用 `POST /api/sessions/<id>/stop` 请求停止；系统在阶段边界安全停机并更新为 `stopping/stopped`。
  - `Theme`：明暗主题切换（本地持久化）。
  - `Reset Layout`：恢复默认布局比例（列宽、上下行高度）。
  - `Settings`：打开 `.env` 设置抽屉。
  - `SESSION`：显示当前 session id。
- `Primary workspace` 横幅
  - 以紧凑入口条固定展示 `Code Assist`、`Lint Assist`、`Property Assist` 三种模式，让用户在进入 Dock 前即可一眼看到全部能力入口。
  - 点击任意模式入口会切换当前 active assist，并同步更新右侧状态卡与下方 `Assist Console`。
- `Agent Graph`（左上）
  - 可视化展示完整流程节点：`prepare -> topics -> context -> generate -> convert -> testbench -> verify -> (syntax/sim) -> analyze`。
  - 根据实时 `current_step/active_stage` 高亮当前节点，已完成节点置为 done。
  - `Syntax` 与 `Simulation` 节点按 `ENABLE_VERILATOR_SYNTAX_CHECK` / `ENABLE_VERILATOR_SIMULATION` 动态启用或置灰。
  - 读取 `stage_timeline.json` 统计每阶段耗时与最近迭代，作为图上 marker 信息。
  - 支持用户交互缩放与平移：滚轮缩放、拖拽平移，`+/-` 按钮调整倍率，`Fit` 或双击图谱恢复默认视图。
- `Run Status`（右上）
  - 显示运行状态灯、当前 step、agent、轮次、MCP 状态、stop 状态、错误摘要等实时状态。
  - 顶部以 mode-first 方式并列展示 `Code Assist`、`Lint Assist`、`Property Assist` 三种模式，显示每个模式的用途、状态与摘要。
  - 点击任意模式卡片或模式按钮会切换当前 active assist，并同步打开下方 `Assist Console`。
  - `NEXT STEP` 区域会基于当前 session / output_dir / artifact 状态提示下一步，例如先生成代码、再运行 lint、再生成/校验 property。
  - `NOW` 区域会解释当前正在发生什么：空闲、运行中、停止中、成功或失败时分别给出面向用户的观察/排查建议。
  - 显示 workflow 摘要（路径与 `topic_count/context_max_snippets/history_window`）。
  - 数据来自 session 状态流与详情接口（`/api/sessions/<id>?view=details`）。
- `Workspace Dock`（下方）
  - `Assist Console`：集中承载 Code / Lint / Property 三种模式的操作卡片。
    - `Code Assist`：复用顶部 prompt / HDL / ITER，调用代码生成并产生 RTL、Verilog、testbench 等产物。
    - `Lint Assist`：默认继承上一步 `output_dir` 与 Verilog 产物，执行 analyze / fix，并展示 issue、compile、equivalence 信号。
    - `Property Assist`：默认继承当前设计上下文，执行 property generate / validate，并展示 property 数量、syntax、formal、vacuous、failed 摘要。
  - 每张模式卡片都会显示 `NEXT STEP`，当缺少 `output_dir` 或前置产物时直接提示应先运行 Code Assist 或手动填写路径。
- `Turn Timeline`（Dock 标签页）
  - 基于 `run_session.json` 的 turn 列表渲染，展示每轮开始/结束时间、状态、失败类型、模块名、topics。
  - 每轮可展开查看 `continuation_guidance`、`feedback_preview`、`error`、`simulation_output_preview`。
  - 提供每轮 prompt 快照与 `source/verilog/testbench` 文件链接。
- `Artifacts`（Dock 标签页）
  - 展示运行目录、workflow 文件、handoff 的 `next_actions`。
  - 聚合关键产物链接：`generation_report.md`、`run_session.json`、`run_manifest.json`、`pipeline_result.json`、`handoff_summary.json`、`final.scala/final.v/final_tb.v`、`waveform.vcd` 等。
  - 当存在 VCD 波形文件时，Dock 标题栏会显示 `Waveform` 按钮，点击后后端调用 `gtkwave` 打开波形文件进行信号波形查看。
- `Execution Log`（Dock 标签页）
  - 通过 SSE（`GET /api/sessions/<id>/events`）实时接收日志与状态事件。
  - 支持 `FOLLOW ON/OFF` 控制自动滚动跟随，适合长任务观察。

2. 设置抽屉（Settings `.env`）

- 点击 `Settings` 打开右侧抽屉，读取 `GET /api/env` 并渲染为可编辑表单。
- 点击 `Save` 调用 `POST /api/env`：
  - 写回项目根目录 `.env`。
  - 同步更新当前 Web 进程环境变量（无需重启即可影响后续运行参数）。
- 页面启动时会读取 `.env` 预填 `SPINAL_PROMPT/HDL_TARGET/MAX_ITERATIONS` 等默认值。

3. 文件预览抽屉（File Preview）

- 点击 Timeline/Artifacts 中任意文件链接会优先打开内置预览抽屉（不是直接跳新页）。
- 支持类型：
  - 文本/代码：语法友好预览。
  - JSON：格式化展示。
  - Markdown：渲染展示。
  - 图片：图像预览。
  - 二进制：提示不可预览，可用 `Open Tab` 打开原始文件。
- 支持 `Esc` / 背景点击关闭，`Open Tab` 可直接访问原始文件 URL。

运行产物与后端行为：

- 每次网页运行写入 `output/web_run_<session_id>/`。
- 页面详情信息来自 `run_manifest.json`、`run_session.json`、`stage_timeline.json`、`handoff_summary.json`、`pipeline_result.json`。
- 文件下载/预览通过 `/api/sessions/<id>/file?path=...` 暴露，并限制只能访问该 session 的运行目录内文件。
- Web 端默认串行执行 session（全局 run lock），避免并发任务互相覆盖环境变量。
- 若只做本地联调或页面冒烟，可在 `.env` 中设置 `SPINALHDL_ENHANCE_SKIP_LLM=1`。

#### 4.5.3 Agent 异步 API（外部调用）

Web 服务同时提供面向外部脚本/系统集成的异步 Agent API。该接口会创建后台任务并立即返回，客户端可通过轮询状态或 SSE 订阅进度。

1. 创建异步任务：

```bash
curl -sS -X POST http://127.0.0.1:8011/api/v1/agent/runs \
  -H 'Content-Type: application/json' \
  -d '{
    "prompt": "Implement an 8-bit counter with asynchronous reset in SpinalHDL",
    "hdl_target": "spinalhdl",
    "max_iterations": 3,
    "syntax_check": true,
    "simulation": true
  }'
```

典型返回：

```json
{
  "session_id": "abc123def456",
  "run_status": "idle",
  "done": false,
  "status_url": "/api/v1/agent/runs/abc123def456",
  "events_url": "/api/v1/agent/runs/abc123def456/events",
  "stop_url": "/api/v1/agent/runs/abc123def456/stop",
  "files_url": "/api/v1/agent/runs/abc123def456/file"
}
```

2. 查询任务状态与结果：

```bash
curl -sS http://127.0.0.1:8011/api/v1/agent/runs/abc123def456
```

当 `done=true` 后，响应中的 `result` 会包含最终生成结果，如 `success`、`module_name`、`source_code`、`verilog_code`、`testbench_code`、`feedback` 等字段；`details` 会包含运行目录、timeline 和 artifact 信息。

3. 订阅实时事件：

```bash
curl -N http://127.0.0.1:8011/api/v1/agent/runs/abc123def456/events
```

事件流会发送 `snapshot`、`status`、`log`，长时间无输出时发送 keepalive。

4. 停止任务：

```bash
curl -sS -X POST http://127.0.0.1:8011/api/v1/agent/runs/abc123def456/stop
```

5. 读取运行产物：

```bash
curl -sS 'http://127.0.0.1:8011/api/v1/agent/runs/abc123def456/file?path=final.v&format=json'
```

文件接口仅允许访问该 session 的运行目录内文件，避免越权读取。

#### 4.5.4 子能力 API（Phase 1-3）

除原有 `session` API 外，当前已实现以下能力型接口：

- Code
  - `POST /api/code/generate`
- Lint
  - `POST /api/lint/analyze`
  - `POST /api/lint/fix`
- Property
  - `POST /api/property/generate`
  - `POST /api/property/validate`

典型请求示例：

```json
{
  "session_id": "optional",
  "prompt": "Implement an APB slave register block",
  "hdl_target": "verilog",
  "max_iterations": 2,
  "syntax_check": true,
  "simulation": true
}
```

Lint/Property 既可复用已有 `session_id/output_dir` 下的 artifact，也可直接传入显式 `verilog_path` 或 `property_set_path`。

Web UI 中同样遵循该顺序：先在 `Code Assist` 生成基础产物，再切换到 `Lint Assist` 分析/修复 Verilog，最后进入 `Property Assist` 生成和校验属性。页面会把当前 `session_id`、`output_dir`、`selected_verilog_path`、`selected_property_set_path` 与 `top_module` 作为共享 workflow context 同步给各模式；如果缺少前置输出，界面会在 `NEXT STEP` 中给出提示。

典型调用顺序：

1. `POST /api/code/generate`
2. `POST /api/lint/analyze`
3. `POST /api/lint/fix`
4. `POST /api/property/generate`
5. `POST /api/property/validate`

所有子能力接口都会把结果同步写入 `design_session.json` 和对应证据目录。

### 4.6 MinerU 参数（可选）

```bash
uv run run_crew \
  --prompt-path requirements/spec.pdf \
  --mineru-backend pipeline \
  --mineru-method auto \
  --mineru-lang ch \
  --prompt-max-chars 12000
```

说明：
- `--mineru-backend` 默认 `pipeline`（CPU 环境更易落地）
- `--prompt-max-chars` 用于限制长文档输入，避免提示词过长
- 若 MinerU 依赖未安装，可在 `MinerU/` 下执行 `uv pip install -e .[all]`

## 5. 多级反馈与 Memory 机制（重点）

框架实现了最多 3 轮迭代，并满足“仅在必要时重生成”：
- 仅当 **源 HDL 生成/转换失败** 或 **仿真失败** 时进入下一轮
- 成功即停止，不再浪费 token

第二、第三轮的生成提示词会自动包含：
- 上一轮/前两轮问题描述
- 当时生成的源代码（SpinalHDL / Chisel / Verilog）
- 编译报错/仿真报错输出

同时支持 CrewAI Memory：
- 复用同一批 Agent 实例（避免每轮新建导致记忆丢失）
- 默认在 `MODEL=nvidia_nim/...` 或 `OPENAI_API_BASE` 指向 `integrate.api.nvidia.com` 时自动关闭（避免 Unified Memory embedding 查询 404）
- 可通过 `SPINALHDL_ENABLE_MEMORY=1` 强制开启，或 `SPINALHDL_ENABLE_MEMORY=0` 强制关闭

这使二三轮在”显式历史反馈 + Agent 记忆”双重上下文下修复问题。

另外新增 `HDL Run Context` 工具：
- `code_generator` / `testbench_generator` / `verification_agent` 可按需读取最近几轮 turn/session 信息
- 工具返回 `run_session.json` 的受控裁剪视图，可选择附带最近 HDL / Verilog / testbench 片段预览

### 5.1 多任务处理机制

当用户输入包含多个独立 HDL 设计任务时（例如一份涵盖 ALU、寄存器堆、PC、译码器等多个模块的完整处理器设计文档），框架会自动将整个 prompt 拆分为多个独立子任务并分别执行。

**拆分策略（三级回退）：**

1. **LLM 大纲式拆分**（首选）：对结构化 Markdown 文档，提取标题大纲（table of contents）发送给 LLM 分析，由 LLM 选择可独立实现的设计章节，然后自动将对应章节的完整内容附加到每个子任务中。
2. **结构化启发式拆分**（LLM 失败时的回退）：基于文档中的 Verilog module 声明、模块关键词（ALU、FIFO、PC、寄存器堆等）和章节层级结构，启发式识别可独立执行的叶子级设计模块，跳过概述/附录/编译/仿真等非设计章节。自动去重：当父章节与子章节均为设计任务时，优先选择子章节以避免重复。
3. **单任务回退**：无法拆分时将整个文档作为单个任务处理。

**子任务上下文注入：**

每个拆分后的子任务会自动注入相关文档章节的完整内容作为参考上下文，确保：
- 通过双语 HDL 术语映射表（英文↔中文）实现跨语言章节匹配（如 “ALU” ↔ “算术逻辑”）
- 基于章节编号（如 `4.2.2`）的精确匹配，优先使用最具体的节号
- 节内容截断保护：控制注入 prompt 不超过 9000 字节，优先保留代码块

**执行方式：**

CLI 使用 `--multi-task` 和 `--max-parallel` 参数控制：

```bash
# 启用多任务处理（自动拆分并顺序执行）
uv run run_crew --multi-task --prompt-path docs/RISC-V处理器设计指南.md

# 设置并行子任务数上限
uv run run_crew --multi-task --max-parallel 4 --prompt-path docs/design_spec.md
```

子任务执行时会通过环境变量 patch 自动隔离 memory（默认 `SPINALHDL_MULTITASK_ISOLATE_MEMORY=1`），避免子任务间的上下文污染。

汇总输出（`multi_task_summary.json`）会包含：
- 每个子任务的成功/失败状态、执行耗时、错误信息
- 各子任务生成的 Verilog/源代码拼接产物
- 整体成功率与汇总报告

### 5.2 Markdown 大文档阅读工具

当用户 prompt 超过 12000 字符时，框架自动启用三种文档阅读工具，让 Agent 按需查询完整文档内容，避免将超大 prompt 全部塞入 LLM 上下文导致 token 浪费和信息丢失。

**工具一览：**

| 工具名 | 功能 | 使用场景 |
|-------|------|---------|
| `Read Markdown Outline` | 提取并返回文档的标题大纲（层级、行号） | 第一步：了解文档整体结构 |
| `Read File Section` | 按起止行号读取文档特定章节 | 第二步：根据大纲定位到目标章节后精确读取 |
| `Requirement Document Search` | 按关键词在完整文档中搜索相关章节 | 需要查找特定概念/模块时 |

**工作流程：**

1. 完整 prompt 保存为 `full_prompt.md` 文件，位于当前运行目录下
2. LLM 只会收到 prompt 的前 12000 字符 + 截断提示（告知完整文档路径和可用工具）
3. Agent 在生成代码过程中，可随时调用上述工具查询文档中的任意章节或搜索特定关键词
4. 对于子任务 prompt（已包含嵌入的参考章节），框架会智能保留任务描述部分，仅裁剪超长的参考内容部分

**与多任务处理的协作：**

在 `--multi-task` 模式下，`DocumentSearchTool` 的文件路径会指向原始完整文档路径（而非截断后的 prompt），确保每个子任务都能搜索到完整的参考文档内容。

### 5.3 DeepSeek API 兼容

当使用 DeepSeek 系列模型时，CrewAI 的 conversation memory 机制会因缺少 `reasoning_content` 字段导致 API 返回 400 错误。`DeepSeekReasoningInterceptor` 通过拦截所有发往 DeepSeek API 的 HTTP 请求，自动清理消息列表中的 `reasoning_content` 和 `<thought>` 标签，确保多轮对话兼容。

说明：
- 该拦截器通过 CrewAI 的 `BaseInterceptor` 钩子机制注册，对业务代码透明
- 自动检测 `api_base` 中的 `deepseek` 标识来决定是否激活
- 仅在内存配置启用时（`SPINALHDL_ENABLE_MEMORY=1` + 非 DeepSeek 模型）才走 CrewAI Memory 路径；DeepSeek 环境下自动禁用

## 6. 架构图

### 6.1 Crew/Task 执行架构

```mermaid
flowchart TD
    A[输入提示词<br/>inline/file/dir] --> B[parse_prompt_task]
    B --> C[MinerU-PDFHub MCP 检索]
    C --> D[generate_spinalhdl_task]
    D --> E[按 HDL_TARGET 处理: SpinalTemplateSbt / chisel-template / 直通]
    E -->|失败| F[构造语法失败反馈]
    E -->|成功| G[generate_testbench_task]
    G --> H[Verilator/iverilog 验证]
    H -->|失败| I[verify_verilog_task 失败分析]
    I --> J[历史反馈包: 问题+代码+报错]
    F --> J
    J --> D
    H -->|成功| K[输出 final.scala/final.v/final_tb.v]
```

### 6.2 Agent 架构图

```mermaid
flowchart LR
    U[用户提示词] --> P[prompt_parser]
    P --> R[MinerUPDFHubMCPTool]
    R --> G[code_generator]
    G --> C[HDL→Verilog 转换/直通]
    C --> T[testbench_generator]
    T --> V[VerilatorVerificationTool]
    V --> A[verification_agent]
    A --> G
```

## 7. 代码文件功能说明

- `src/spinalhdl_enhance/main.py`
  - 命令入口
  - 处理 `--prompt` / `--prompt-path` / 批量目录输入（含 PDF/图片）
  - 生成批量摘要 `output/batch_summary.json`
  - 当前已改为通过 `ExecutionConfig` 和 `FullPipelineService` 调用主链路

- `src/spinalhdl_enhance/prompt_entry.py`
  - 提示词入口层文档适配器
  - 通过 MinerU 将 PDF/图片抽取为文本提示词

- `src/spinalhdl_enhance/crew.py`
  - 迭代编排器 `SpinalHDLCodeGeneratorOrchestrator`
  - SpinalHDL→Verilog 转换工具 `SpinalHDLToVerilogTool`
  - Chisel→Verilog 转换工具 `ChiselToVerilogTool`
  - Verilog 验证工具 `VerilatorVerificationTool`
  - 多级失败反馈、历史上下文构造、产物落盘
  - `HDL_TARGET` 多模式分支与 Verilator 语法/仿真开关

- `src/spinalhdl_enhance/agent_runtime.py`
  - `WORKFLOW.md` 加载
  - workflow prompt 渲染
  - run/session 与 turn 快照结构

- `src/spinalhdl_enhance/tools/context7_mcp_tool.py`
  - MinerU-PDFHub MCP 检索工具（原 Context7）
  - 支持本地回退和可选远程 MCP

- `src/spinalhdl_enhance/tools/run_context_tool.py`
  - 暴露当前 run/session 的受控上下文工具
  - 供生成/验证 Agent 按需读取最近失败历史和产物预览

- `src/spinalhdl_enhance/tools/document_reading_tools.py`
  - `ReadMarkdownOutlineTool`：提取 Markdown 文档标题大纲（含层级和行号）
  - `ReadFileSectionTool`：按起止行号精确读取文件章节
  - 用于超长 prompt（>12000 字符）场景下的文档分段读取

- `src/spinalhdl_enhance/tools/document_search_tool.py`
  - `DocumentSearchTool`：在需求文档中按关键词搜索相关章节
  - 支持 Markdown 标题分割和段落分割两种模式
  - 与多任务处理协作时指向原始完整文档路径

- `src/spinalhdl_enhance/deepseek_interceptor.py`
  - `DeepSeekReasoningInterceptor`：HTTP 请求拦截器
  - 自动清理 DeepSeek API 消息中的 `reasoning_content` 字段和 `<thought>` 标签
  - 解决 CrewAI memory 与 DeepSeek 的兼容性问题

- `src/spinalhdl_enhance/services/multi_task_service.py`
  - 多任务拆分与编排服务（1044 行核心逻辑）
  - `analyze_and_split_tasks()`：三级回退策略的智能任务拆分
  - `build_subtask_prompt()`：子任务上下文注入与 prompt 构建
  - `_enrich_task_with_context()`：双语 HDL 术语驱动的文档章节匹配
  - `_structural_task_split()`：基于关键词和章节层级的启发式拆分
  - `_direct_section_lookup()`：基于章节编号/标题的精确匹配
  - `extract_expected_module_name()` / `is_explicit_passthrough_task()` 等辅助函数

- `src/spinalhdl_enhance/utils/shared.py`
  - 统一工具模块，消除跨服务的代码重复
  - `resolve_verilog_path`：从请求/上下文/标准路径解析 Verilog 文件
  - `extract_module_name`：从 Verilog 源码提取顶层模块名
  - `extract_ports`：解析端口声明（方向/位宽/名称，支持 ANSI 与非 ANSI 风格）
  - `extract_signal_names`：提取所有信号名（端口+内部 wire/reg）
  - `clip_text` / `sanitize_identifier` / `extract_marked_or_fenced_code`

- `src/spinalhdl_enhance/utils/lint_rules.py`
  - 企业级 lint 规则分级体系
  - `LINT_RULE_REGISTRY`：13 条规则注册表，每条定义 severity/priority(P0/P1/P2)/category/auto_fixable/exemption_candidate
  - `classify_issue`：将 lint issue 匹配到分级规则
  - `build_exemption_suggestion`：自动生成豁免建议（含 risk_level、审批要求、reviewer）
  - `build_fix_candidates`：构建结构化修复候选列表
  - `rule_summary_by_priority`：按 P0/P1/P2 统计 issue 分布

- `src/spinalhdl_enhance/domain/models.py`
  - 统一领域模型
  - `ExecutionConfig`：显式运行配置对象
  - `DesignSession`：统一设计会话模型
  - `ArtifactVersion`：产物版本追踪
  - `LintIssue` / `LintRun`：结构化 lint 问题与运行记录
  - `FixProposal` / `FixRun`：修复提案与执行记录
  - `PropertySpec` / `PropertyRun`：属性定义与属性集运行记录
  - `VerificationRun`：验证运行记录

- `src/spinalhdl_enhance/services/full_pipeline_service.py`
  - Phase 1 引入的显式编排层
  - 兼容现有一键运行主链路

- `src/spinalhdl_enhance/services/code_assist_service.py`
  - Code Assist 服务
  - 封装主链路生成与 quick lint

- `src/spinalhdl_enhance/services/design_session_service.py`
  - `design_session.json` 的创建、加载、更新与 artifacts 索引

- `src/spinalhdl_enhance/services/lint_assist_service.py`
  - Lint Analyze / Fix / Validate MVP
  - 结构化 lint 报告、fix plan、弱等效检查落盘
  - `LintAnalyzeResponse` 含规则分级：`priority_summary`、`fix_candidates`、`exemption_suggestions`
  - `LintFixResponse` 含 `diff_preview`，支持 `dry_run` 预览模式（不修改文件）

- `src/spinalhdl_enhance/services/property_assist_service.py`
  - Property Generate / Validate MVP
  - 结构化 property set 与 property check 落盘
  - `PropertyGenerateResponse` 含 `classification`（属性分类统计）和 `properties_by_kind`（按 assert/assume/cover 分组）
  - 7 种场景属性生成：Reset/Counter/FIFO/FSM/ALU/握手协议/Clock
  - `PropertyValidateResponse` 含 `debugs` 失败诊断与精化建议（8 种失败类型）

- `src/spinalhdl_enhance/adapters/lint_adapter.py`
  - `VerilatorLintAdapter`：基于 Verilator 的快速 lint 检查
  - `iverilog` fallback：无 Verilator 时自动降级
  - 离线 heuristic lint fallback：无外部工具时的启发式检查

- `src/spinalhdl_enhance/adapters/equivalence_adapter.py`
  - `WeakEquivalenceAdapter`：基于模块名和端口签名的弱等效校验
  - 已复用 `utils/shared.py` 的 `extract_module_name` / `extract_ports`

- `src/spinalhdl_enhance/adapters/formal_adapter.py`
  - `MockFormalAdapter`：MVP 属性验证器，检查属性名、类型、SVA 结构和信号作用域
  - 已复用 `utils/shared.py` 的 `extract_module_name` / `extract_signal_names`

- `src/spinalhdl_enhance/api/code_api.py`
  - `POST /api/code/generate`

- `src/spinalhdl_enhance/api/lint_api.py`
  - `POST /api/lint/analyze`
  - `POST /api/lint/fix`

- `src/spinalhdl_enhance/api/property_api.py`
  - `POST /api/property/generate`
  - `POST /api/property/validate`

- `WORKFLOW.md`
  - 项目级 workflow 契约文件
  - 统一约束各 stage 的共享运行策略

- `src/spinalhdl_enhance/config/agents.yaml`
  - Agent 角色、目标、背景定义

- `src/spinalhdl_enhance/config/tasks.yaml`
  - Task 描述、期望输出、Agent 绑定

- `temp_template/`
  - 基于 SpinalTemplateSbt 的转换模板项目
  - 用于执行 `sbt runMain ...Verilog`

### 7.1 Phase 1-3 新增模块

当前推荐从以下路径理解新架构：

```text
src/spinalhdl_enhance/
├── api/
│   ├── code_api.py
│   ├── lint_api.py
│   └── property_api.py
├── domain/
│   └── models.py
├── utils/
│   ├── shared.py
│   └── lint_rules.py
├── tools/
│   ├── context7_mcp_tool.py
│   ├── document_reading_tools.py    # ReadMarkdownOutlineTool + ReadFileSectionTool
│   ├── document_search_tool.py      # DocumentSearchTool
│   └── run_context_tool.py
├── services/
│   ├── design_session_service.py
│   ├── full_pipeline_service.py
│   ├── code_assist_service.py
│   ├── lint_assist_service.py
│   ├── property_assist_service.py
│   └── multi_task_service.py        # 多任务拆分与编排
├── adapters/
│   ├── lint_adapter.py
│   ├── equivalence_adapter.py
│   └── formal_adapter.py
├── crew.py
├── main.py
├── deepseek_interceptor.py          # DeepSeek API reasoning_content 兼容
└── web/
```

职责分层：

- `crew.py`
  - 兼容保留的底层 HDL 生成闭环
- `services/`
  - 面向能力的应用服务层
  - 新增 `multi_task_service.py`：多任务拆分、上下文注入、子任务编排
- `tools/`
  - Agent 可调用的工具集
  - 新增 `document_reading_tools.py`：Markdown 大纲读取与章节定位
  - 新增 `document_search_tool.py`：需求文档关键词搜索
- `domain/`
  - 统一数据模型和 JSON 结构
- `utils/`
  - 共享工具函数（端口解析、模块名提取、文本处理）和 lint 规则分级体系
- `adapters/`
  - 工具/引擎适配层，便于后续替换真实 formal/equivalence/lint 工具
- `api/`
  - Web API request/response 编排入口
- `deepseek_interceptor.py`
  - DeepSeek API 兼容层：HTTP 请求拦截器

## 8. 输出目录说明

运行后输出在 `output/` 下：
- `run_XX_xxx/`
  - `iter_01/iter_02/iter_03`：每轮中间产物
  - `iter_XX/prompts/*.md`：每个 stage 的 prompt 快照
  - `design_session.json`：统一设计会话快照
  - `final.scala` / `final.v` / `final_tb.v`
  - `pipeline_result.json`：完整结构化结果
  - `run_session.json`：Symphony 风格的 turn/session 快照
  - `generation_report.md`：报告
- `multi_task_summary.json`：多任务执行汇总（success/failure breakdown、耗时、产物拼接）
- `batch_summary.json`：批量执行摘要

当前标准目录会进一步扩展为：

```text
output/<run>/
├── design_session.json
├── artifacts/
│   ├── rtl/
│   ├── verilog/
│   ├── testbench/
│   ├── properties/
│   └── reports/
├── lint/
│   ├── lint_report.json
│   ├── fix_plan.json
│   ├── validate_report.json
│   ├── equivalence.json
│   ├── fixed.v
│   └── fixed.diff
├── property/
│   ├── property_set.json
│   └── property_check.json
├── run_manifest.json
├── run_session.json
├── stage_timeline.json
├── handoff_summary.json
└── pipeline_result.json
```

说明：

- `artifacts/` 用于统一归档最终可消费产物
- `lint/` 用于保存 lint analyze/fix 的中间证据
- `property/` 用于保存属性集和属性验证结果
- `design_session.json` 是跨 Code / Lint / Property 的统一索引入口

### 8.1 自动化测试

当前自动化测试已覆盖：

- Code Assist 单次生成到 quick lint
- Lint analyze -> fix -> validate（含规则分级字段验证、dry_run 模式）
- Property generate -> validate（含 classification 验证、FIFO 场景、failed debug 诊断）
- Web API request/response
- ExecutionConfig / DesignSession / adapters 纯逻辑
- 共享工具函数（`extract_module_name` / `extract_ports` / `extract_signal_names` / `resolve_verilog_path` 等）
- Lint 规则分级体系（`classify_issue` / `build_exemption_suggestion` / `build_fix_candidates` / `rule_summary_by_priority`）

新增测试文件：

- `tests/unit/test_shared_utils.py`：13 个测试覆盖共享工具函数
- `tests/unit/test_lint_rules.py`：9 个测试 + 13 个子测试覆盖规则分级体系
- `tests/unit/test_multi_task_service.py`：5 个测试覆盖多任务拆分（章节匹配、结构拆分、passthrough 检测等）
- `tests/unit/test_prompt_file_loading.py`：测试多种文件后缀的 prompt 加载
- `tests/unit/test_verilog_fallback.py`：测试 Verilog 模式下的 fallback/placeholder 检测
- `tests/integration/test_code_assist_service.py`：扩展覆盖多任务参数
- `tests/integration/test_web_code_api.py`：扩展覆盖多任务 Web API

运行命令：

```bash
PYTHONPATH=src .venv/bin/python -m compileall src tests
PYTHONPATH=src .venv/bin/python -m unittest discover -s tests -t . -p 'test_*.py' -v
```

## 9. 常见问题

- `crewai run` 权限报错访问 `~/.cache/uv`  
  通常是沙箱权限问题，允许命令提权后重试。

- LLM 输出 SpinalHDL 参数名不兼容  
  框架已内置常见语法修复（例如 `kind`、`resetActiveLocation`），但建议保持模型提示词约束清晰。

- testbench 与模块名不一致  
  框架会校验 testbench 顶层名并在必要时自动回退到内置 testbench 生成器。

- lint/property 接口返回 `file not found`  
  通常说明 `output_dir/session_id` 指向的运行目录下还没有对应 artifact。建议先执行 `POST /api/code/generate`，或显式传入 `verilog_path/property_set_path`。

- Property Validate 失败但不是 formal 工具报错  
  当前 Phase 3 使用的是 `MockFormalAdapter`，失败原因通常是：
  - 属性引用了 RTL 中不存在的信号
  - 属性名重复
  - 属性类型不在 `assert/assume/cover` 范围内
  - SVA 结构超出当前 MVP 支持范围

- `Memory Query Failed (Unified Memory / 404 page not found)`  
  说明当前模型网关不支持 CrewAI Memory 所需的 embedding 查询。对于 NVIDIA NIM OpenAI 兼容地址，建议设置 `SPINALHDL_ENABLE_MEMORY=0`，或切换到支持 embeddings 的提供方后再开启 memory。

- 多任务模式拆分结果不符合预期  
  框架使用三级回退策略自动拆分任务：
  1. 首选 LLM 大纲式拆分（基于 Markdown 标题结构，最智能）
  2. 回退到结构化启发式拆分（基于模块关键词和文档结构）
  3. 最终回退为单任务模式
  如果 LLM 拆分结果不理想，可检查 `SPINALHDL_TASK_SPLIT_TIMEOUT` 是否过短导致超时，或确认输入文档是否包含足够的 Markdown 标题层级（至少 3 个标题）。启发式拆分效果依赖于文档中是否存在明确的模块名称（如 ALU、FIFO、PC 等）和 Verilog module 声明。

- 多任务模式下子任务 prompt 过长导致 LLM 调用失败  
  框架已内置上下文裁剪机制：`build_subtask_prompt()` 会将注入的参考文档章节控制在 9000 字节以内，优先保留代码块。若仍超限，可考虑：
  - 缩小输入文档中单个章节的规模
  - 设置 `SPINAL_PROMPT_MAX_CHARS` 为更小的值

- DeepSeek 模型返回 400 错误提示 `reasoning_content`  
  DeepSeek API 要求多轮对话中保留 `reasoning_content` 字段，但 CrewAI 的 conversation memory 不会持久化该字段。框架已内置 `DeepSeekReasoningInterceptor` 自动清理该字段，通常无需手动干预。若仍有问题，可确认：
  - `SPINALHDL_ENABLE_MEMORY=0`（DeepSeek 环境下建议关闭）
  - 检查 API 网关或代理层是否额外修改了请求体中的 messages 结构
