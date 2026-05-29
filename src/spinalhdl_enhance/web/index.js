      const $ = (id) => document.getElementById(id);
      const state = {
        sessionId: null,
        es: null,
        status: {},
        logs: [],
        details: null,
        detailTimer: null,
        detailFetchInFlight: false,
        detailRefreshQueued: false,
        detailRenderSignature: "",
        followLog: true,
        previewSeq: 0,
        previewObjectUrl: null,
        editor: {
          panelMode: "status",
          tabs: [],
          activeTabId: null,
          nextTabSeq: 1,
          searchVisible: false,
          searchMode: "find",
          applyingHistory: false,
          syncingTextarea: false,
        },
        theme: "dark",
        lang: "en",
        layoutPrefs: null,
        activeResize: null,
        graphView: {
          scale: 1,
          offsetX: 0,
          offsetY: 0,
          isPanning: false,
          panPointerId: null,
          lastClientX: 0,
          lastClientY: 0,
        },
        stopRequestInFlight: false,
        ragMCPEnabled: true,
        ragMCPHistory: [],
        secondaryView: "assist",
        capability: {
          currentMode: "code",
          outputDir: "",
          verilogPath: "",
          propertySetPath: "",
          topModule: "",
          outputDirManual: false,
          verilogPathManual: false,
          propertySetPathManual: false,
          topModuleManual: false,
          busyAction: "",
          code: null,
          lintAnalyze: null,
          lintFix: null,
          propertyGenerate: null,
          propertyValidate: null,
        },
      };
      const CAPABILITY_MODES = [
        ["code", "Code Assist"],
        ["lint", "Lint Assist"],
        ["property", "Property Assist"],
      ];
      const DEMO_SCENARIOS = [
        {
          id: "counter",
          mode: "code",
          hdl: "spinalhdl",
          maxIterations: 3,
          labelKey: "demo.scenario.counter",
          promptKey: "demo.prompt.counter",
          topModule: "SaturatingCounter",
        },
        {
          id: "fifo",
          mode: "code",
          hdl: "spinalhdl",
          maxIterations: 3,
          labelKey: "demo.scenario.fifo",
          promptKey: "demo.prompt.fifo",
          topModule: "StreamFifo",
        },
        {
          id: "lint",
          mode: "lint",
          hdl: "verilog",
          maxIterations: 2,
          labelKey: "demo.scenario.lint",
          promptKey: "demo.prompt.lint",
          topModule: "TimerCtrl",
        },
        {
          id: "property",
          mode: "property",
          hdl: "verilog",
          maxIterations: 2,
          labelKey: "demo.scenario.property",
          promptKey: "demo.prompt.property",
          topModule: "HandshakeBridge",
        },
      ];
      const DEMO_FLOW_STEPS = [
        { id: "prompt", titleKey: "demo.progress.prompt.title", metaKey: "demo.progress.prompt.meta" },
        { id: "context", titleKey: "demo.progress.context.title", metaKey: "demo.progress.context.meta" },
        { id: "build", titleKey: "demo.progress.build.title", metaKey: "demo.progress.build.meta" },
        { id: "verify", titleKey: "demo.progress.verify.title", metaKey: "demo.progress.verify.meta" },
        { id: "handoff", titleKey: "demo.progress.handoff.title", metaKey: "demo.progress.handoff.meta" },
      ];
      const STORAGE_KEYS = {
        theme: "hdlagent:web:theme",
        layout: "hdlagent:web:layout",
        secondaryView: "hdlagent:web:secondaryView",
        language: "hdlagent:web:language",
      };
      const HIDDEN_ENV_KEYS = new Set([
        "RAG_MCP_SOURCE_PATH",
        "RAG_MCP_TOKEN",
        "RAG_MCP_API_TOKEN",
        "RAG_MCP_ENABLED",
      ]);
      const I18N = {
        en: {
          "app.title": "HDLAgent Session Console",
          "app.subtitle": "Calm execution cockpit for prompts, assists, and verification-aware runs",
          "label.prompt": "PROMPT",
          "prompt.placeholder": "Enter prompt...",
          "label.hdl": "HDL",
          "label.iter": "ITER",
          "label.session": "SESSION",
          "action.run": "Run",
          "action.stop": "Stop",
          "action.stopping": "Stopping...",
          "action.resetLayout": "Reset Layout",
          "action.settings": "Settings",
          "action.save": "Save",
          "action.apply": "Apply",
          "action.cancel": "Cancel",
          "action.close": "Close",
          "action.useSession": "USE SESSION",
          "action.clear": "CLEAR",
          "label.workspace": "WORKSPACE",
          "workspace.subtitle": "Graph + status stay foreground; deeper tools move into the dock below.",
          "workspace.primaryTitle": "Primary workspace",
          "workspace.primarySubtitle": "Keep the home cockpit simple: graph, live status, active assist, and immediate run control.",
          "graph.title": "Agent Graph",
          "graph.subtitle": "Current stage highlight + verification branch visibility",
          "graph.controls.hint": "Wheel to zoom · drag to pan",
          "graph.controls.zoomOut": "Zoom out",
          "graph.controls.zoomIn": "Zoom in",
          "graph.controls.fit": "Fit",
          "graph.header.title": "HDLAgent Orchestrator",
          "graph.lane.prompt": "PROMPT INTELLIGENCE",
          "graph.lane.build": "BUILD PIPELINE",
          "graph.lane.verify": "VERIFY + LOOP",
          "graph.badge.run": "RUN",
          "graph.badge.prompt": "PROMPT",
          "graph.meta.step": "STEP",
          "graph.meta.agent": "AGENT",
          "graph.meta.syntax": "SYNTAX",
          "graph.meta.sim": "SIM",
          "graph.node.prepare.title": "Prepare Prompt",
          "graph.node.prepare.subtitle": "workflow and constraints",
          "graph.node.topics.title": "Prompt Topics",
          "graph.node.topics.subtitle": "extract HDL intents",
          "graph.node.context.title": "Context Fetch",
          "graph.node.context.subtitle": "rag {protocol}",
          "graph.node.generate.title": "Source Generation",
          "graph.node.generate.subtitle": "draft implementation",
          "graph.node.convert.title": "HDL Convert",
          "graph.node.convert.subtitle": "lower to verilog",
          "graph.node.testbench.title": "Testbench",
          "graph.node.testbench.subtitle": "prepare verification harness",
          "graph.node.verify.title": "Verilator Loop",
          "graph.node.verify.subtitle": "compile and execute",
          "graph.node.syntax.title": "Syntax",
          "graph.node.syntax.subtitle.on": "compile / lint on",
          "graph.node.syntax.subtitle.off": "syntax check disabled",
          "graph.node.sim.title": "Simulation",
          "graph.node.sim.subtitle.on": "runtime simulation on",
          "graph.node.sim.subtitle.off": "simulation disabled",
          "graph.node.analyze.title": "Failure Analysis",
          "graph.node.analyze.subtitle": "feedback into next turn",
          "status.title": "Run Status",
          "status.subtitle": "Live session + active assist orientation",
          "status.activeAssist": "ACTIVE ASSIST",
          "status.workflow": "WORKFLOW",
          "status.state": "STATE",
          "status.moreDetails": "More run details",
          "status.label.assist": "Assist",
          "status.label.stage": "Stage",
          "status.label.turn": "Turn",
          "status.label.ragMCP": "RAG MCP",
          "status.label.agent": "Agent",
          "status.label.output": "Output",
          "status.label.verify": "Verify",
          "status.label.runId": "Run ID",
          "status.label.prompt": "Prompt",
          "status.label.step": "Step",
          "status.label.stop": "Stop",
          "status.label.error": "Error",
          "status.label.ragMCPMsg": "RAG MCP Msg",
          "ragMCP.status.title": "RAG MCP Connection",
          "ragMCP.status.connected": "Connected",
          "ragMCP.status.disconnected": "Disconnected",
          "ragMCP.status.notConfigured": "Not Configured",
          "ragMCP.toggle.label": "Enable RAG MCP",
          "ragMCP.toggle.desc": "Enable or disable the RAG MCP retrieval service.",
          "ragMCP.status.protocol": "Protocol",
          "ragMCP.status.endpoint": "Endpoint",
          "ragMCP.status.message": "Message",
          "ragMCP.testBtn": "Test Connection",
          "status.idle": "idle",
          "status.running": "running",
          "status.stopping": "stopping",
          "status.success": "success",
          "status.failed": "failed",
          "status.stopped": "stopped",
          "dock.title": "Workspace Dock",
          "dock.subtitle.assist": "Mode-first tools for Code / Lint / Property execution.",
          "dock.subtitle.timeline": "Prompt turns, notes, and per-turn artifacts in one history lane.",
          "dock.subtitle.artifacts": "Generated deliverables, manifests, and handoff outputs.",
          "dock.subtitle.logs": "Live SSE execution stream with optional follow mode.",
          "dock.assist": "Assist Console",
          "dock.timeline": "Timeline",
          "dock.artifacts": "Artifacts",
          "dock.logs": "Logs",
          "dock.logs.empty": "No execution logs yet.<br/>Start a run or open the dock during execution to watch the live stream.",
          "dock.ragmcp": "RAG MCP",
          "dock.subtitle.ragmcp": "RAG MCP retrieval history and connection logs.",
          "dock.ragmcp.empty": "No RAG MCP retrievals yet. Run a prompt or use Test Connection to see results.",
          "ragMCP.status.library": "Library",
          "dock.follow.on": "FOLLOW LOG · ON",
          "dock.follow.off": "FOLLOW LOG · OFF",
          "phase.intro": "PHASE 1-3",
          "phase.copy": "Code / Lint / Property are organized as a mode-first workspace. The current mode and shared workflow context persist together, and Lint / Property inherit outputs from the prior step by default.",
          "phase.outputDir": "OUTPUT DIR",
          "phase.topModule": "TOP MODULE",
          "phase.verilogPath": "VERILOG PATH",
          "phase.propertySetPath": "PROPERTY SET PATH",
          "phase.outputDir.placeholder": "Follow the current session run_dir, or enter one manually",
          "phase.topModule.placeholder": "Optional",
          "phase.verilogPath.placeholder": "Leave empty to infer final.v / final_fixed.v from output_dir",
          "phase.propertySetPath.placeholder": "Leave empty to use output_dir/property/property_set.json",
          "phase.timeline.title": "Turn Timeline",
          "phase.timeline.subtitle": "run_session.json with prompt snapshots and per-turn artifacts.",
          "phase.artifacts.title": "Artifacts",
          "phase.artifacts.subtitle": "Open reports, final HDL, Verilog, testbench, manifests, and phase outputs.",
          "phase.modeBadge": "Mode · {mode}",
          "phase.card.code.title": "Code Generate",
          "phase.card.code.meta": "Calls /api/code/generate directly and reuses the top prompt / hdl / iter controls.",
          "phase.card.code.empty": "No code artifacts yet.",
          "phase.card.lint.title": "Lint Analyze / Fix",
          "phase.card.lint.meta": "Analyzes Verilog issues and, when needed, generates a fixed version plus compile / equivalence checks.",
          "phase.card.lint.empty": "Need an output directory with Verilog artifacts before lint can run.",
          "phase.card.property.title": "Property Generate / Validate",
          "phase.card.property.meta": "Generates assertion sets, runs syntax / mock-formal checks, and summarizes vacuous or failed properties.",
          "phase.card.property.empty": "Generate a property set first, or point the panel to an existing one.",
          "phase.button.generate": "Generate",
          "phase.button.analyze": "Analyze",
          "phase.button.fix": "Fix",
          "phase.button.validate": "Validate",
          "phase.summary.module": "Module",
          "phase.summary.quickLint": "Quick Lint",
          "phase.summary.run": "Run",
          "phase.summary.issues": "Issues",
          "phase.summary.summary": "Summary",
          "phase.summary.fix": "Fix",
          "phase.summary.compile": "Compile",
          "phase.summary.equivalence": "Equivalence",
          "phase.summary.properties": "Properties",
          "phase.summary.syntax": "Syntax",
          "phase.summary.formal": "Formal",
          "phase.summary.vacuous": "Vacuous",
          "phase.summary.failed": "Failed",
          "phase.summary.context": "Context",
          "phase.summary.mode": "Mode",
          "phase.summary.output": "Output",
          "phase.summary.verilog": "Verilog",
          "phase.summary.property": "Property",
          "phase.summary.busy": "Busy",
          "phase.summary.lock": "Lock",
          "phase.summary.session": "session",
          "phase.summary.manual": "manual",
          "phase.summary.unset": "unset",
          "phase.summary.stale": "stale",
          "phase.summary.sessionRunning": "session running",
          "artifacts.runDirectory": "RUN DIRECTORY",
          "artifacts.workflowFile": "WORKFLOW FILE",
          "artifacts.nextActions": "NEXT ACTIONS",
          "artifacts.empty": "Artifacts will appear after a session run or phase action creates an output directory.",
          "timeline.empty": "No turn/session data yet.<br/>Start a run to populate <span class=\"mono\">run_session.json</span>.",
          "timeline.note.continuation": "Continuation guidance",
          "timeline.note.feedback": "Feedback context",
          "timeline.note.error": "Error / failure output",
          "timeline.note.simulation": "Simulation output",
          "timeline.note.empty": "No detailed notes captured for this turn.",
          "settings.title": "Settings (.env)",
          "settings.subtitle": "<strong>Apply</strong> updates the running process env; <strong>Save</strong> also writes to <span class=\"mono\">.env</span> for persistence.",
          "settings.language": "LANG",
          "settings.loading": "Loading...",
          "settings.loadFailed": "Failed: {message}",
          "settings.emptyEnv": ".env is empty or missing.",
          "preview.title": "File Preview",
          "preview.openTab": "Open Tab",
          "preview.empty": "Select a prompt or artifact to preview it here.",
          "preview.loading": "Loading preview...",
          "preview.failed": "Failed to load preview.",
          "preview.binary": "Binary file preview is not available here.<br/>Use <span class=\"mono\">Open Tab</span> to inspect or download it.",
          "preview.binaryTitle": "Binary File",
          "preview.imageTitle": "Image Preview",
          "preview.facts.loading": "Loading...",
          "preview.facts.failed": "Preview failed",
          "editor.mode.status": "Run Status",
          "editor.mode.editor": "Code Editor",
          "editor.summary.run": "RUN",
          "editor.summary.stage": "STAGE",
          "editor.summary.turn": "TURN",
          "editor.summary.path": "PATH",
          "editor.empty": "Select a text file from the workspace to open it here.",
          "editor.noFile": "No file",
          "editor.clean": "No changes",
          "editor.dirty": "Unsaved changes",
          "editor.conflict": "Conflict detected",
          "editor.save": "Save",
          "editor.reload": "Reload",
          "editor.find": "Find",
          "editor.replace": "Replace",
          "editor.undo": "Undo",
          "editor.redo": "Redo",
          "editor.search.close": "Close",
          "editor.search.next": "Next",
          "editor.search.replace": "Replace",
          "editor.search.replaceAll": "Replace All",
          "editor.search.placeholder": "Find",
          "editor.replace.placeholder": "Replace",
          "editor.status.readonly": "Read-only",
          "editor.status.saved": "Saved",
          "editor.status.saving": "Saving…",
          "editor.status.reloading": "Reloading…",
          "editor.status.saveFailed": "Save failed",
          "editor.status.conflict": "File changed on disk. Local edits are preserved.",
          "editor.status.conflictActions": "Reload the server version or force-save after review.",
          "editor.tab.untitled": "untitled",
          "editor.banner.forceSave": "Force Save",
          "editor.banner.reloadServer": "Reload Server",
          "editor.banner.dismiss": "Dismiss",
          "editor.alert.unsaved": "This file has unsaved changes.",
          "editor.alert.noActiveTab": "Open a text file first.",
          "editor.alert.searchMissing": "Enter search text first.",
          "editor.alert.notFound": "No more matches found.",
          "editor.alert.binary": "This file is not editable as text and will stay in preview mode.",
          "editor.alert.outdated": "File changed on disk. Review the conflict before saving.",
          "alert.sessionBusy": "Current session is busy. Wait for the run to finish before invoking phase actions.",
          "alert.promptEmpty": "Prompt is empty.",
          "alert.outputDirRequired": "Run a generation first, or fill OUTPUT DIR manually.",
          "common.auto": "auto",
          "common.notRun": "not run",
          "common.passed": "passed",
          "common.failed": "failed",
          "timeline.turnCount": "{count} turns",
          "theme.dark": "Theme: Dark",
          "theme.light": "Theme: Light",
          "theme.switchDark": "Switch to dark mode",
          "theme.switchLight": "Switch to light mode",
          "mode.code": "Code Assist",
          "mode.lint": "Lint Assist",
          "mode.property": "Property Assist",
          "mode.summary.code": "Code workspace is active. Start from the prompt, watch the run state, then move into deeper iteration only when needed.",
          "mode.summary.lint": "Lint workspace is active. Analyze issues, compare fixes, and keep compile/equivalence signals in easy view.",
          "mode.summary.property": "Property workspace is active. Generate or validate assertions and keep formal outcomes easy to scan.",
          "mode.intent.code": "Generate HDL from prompt",
          "mode.intent.lint": "Analyze and fix Verilog",
          "mode.intent.property": "Generate and validate properties",
          "mode.next.label": "NEXT STEP",
          "mode.next.code.ready": "Enter a prompt and run Code Assist to create fresh RTL artifacts.",
          "mode.next.code.running": "Generation is running. Watch the graph and open artifacts when the run finishes.",
          "mode.next.code.done": "Code artifacts are ready. Move to Lint Assist to analyze the generated Verilog.",
          "mode.next.lint.needsOutput": "Run Code Assist first, or fill OUTPUT DIR so lint can locate Verilog artifacts.",
          "mode.next.lint.ready": "Run Analyze to inspect issues, then Fix when errors or warnings need remediation.",
          "mode.next.lint.done": "Lint has results. Review reports or move to Property Assist for assertion work.",
          "mode.next.property.needsOutput": "Run Code Assist first, or fill OUTPUT DIR before generating properties.",
          "mode.next.property.ready": "Generate a property set, then Validate it against the current design context.",
          "mode.next.property.done": "Property results are available. Review failed or vacuous properties before handoff.",
          "feedback.label": "NOW",
          "feedback.idle": "No session is running. Choose the target assist mode, fill the prompt or inherited paths, then start the next action.",
          "feedback.running": "The session is running at {step}. Keep the graph in view; logs and artifacts update in the dock.",
          "feedback.stopping": "Stop has been requested. The agent will exit safely at a stage boundary.",
          "feedback.success": "The latest run completed successfully. Review artifacts, then continue with lint or property validation.",
          "feedback.failed": "The latest run failed. Check the error summary, timeline, and logs before retrying.",
          "failure.title": "What happened",
          "failure.verification": "Verification did not pass. Inspect the last failing turn, compare simulation output, then retry with the preserved feedback context.",
          "failure.conversion": "HDL conversion failed. Check generated source shape, module naming, and unsupported language constructs before retrying.",
          "failure.syntax": "Syntax or compile checks failed. Open the generated Verilog/testbench artifact and review the compiler message first.",
          "failure.stop": "The run was stopped by request. Existing artifacts remain available for review.",
          "failure.generic": "The agent could not complete this run. Review the latest error, timeline notes, and logs; then retry from the same prompt or a narrower scenario.",
          "demo.scenario.label": "DEMO",
          "demo.scenario.counter": "Counter",
          "demo.scenario.fifo": "FIFO",
          "demo.scenario.lint": "Lint",
          "demo.scenario.property": "Property",
          "demo.prompt.counter": "Create a SpinalHDL saturating up/down counter named SaturatingCounter with parameterized width, enable, clear, direction input, and carry/borrow flags. Include concise verification intent in comments.",
          "demo.prompt.fifo": "Create a SpinalHDL Stream FIFO named StreamFifo with ready/valid handshakes, configurable depth, overflow protection, and a simple readable structure for later lint/property review.",
          "demo.prompt.lint": "Review the current Verilog output for synthesizability, reset consistency, width mismatches, and dead code. Prefer a minimal safe fix that preserves behavior.",
          "demo.prompt.property": "Generate safety and liveness properties for a ready/valid handshake bridge. Cover no data loss, stable payload while stalled, and eventual transfer after ready.",
          "demo.progress.prompt.title": "Prompt",
          "demo.progress.prompt.meta": "scenario + constraints",
          "demo.progress.context.title": "Context",
          "demo.progress.context.meta": "topics + MCP snippets",
          "demo.progress.build.title": "Build",
          "demo.progress.build.meta": "source + Verilog",
          "demo.progress.verify.title": "Verify",
          "demo.progress.verify.meta": "syntax / sim loop",
          "demo.progress.handoff.title": "Handoff",
          "demo.progress.handoff.meta": "reports + next step",
          "evidence.title": "Evidence Summary",
          "evidence.subtitle": "Demo-ready proof points from the latest session context.",
          "evidence.outcome.ready": "ready",
          "evidence.outcome.running": "running",
          "evidence.outcome.failed": "needs review",
          "evidence.outcome.idle": "waiting",
          "evidence.card.rtl": "RTL artifact",
          "evidence.card.verify": "Verification",
          "evidence.card.lint": "Lint",
          "evidence.card.property": "Property",
          "evidence.card.next": "Next step",
          "evidence.value.available": "available",
          "evidence.value.pending": "pending",
          "evidence.value.none": "not yet",
        },
        zh: {
          "app.title": "HDLAgent 会话控制台",
          "app.subtitle": "面向提示、assist 与验证流程的简洁执行驾驶舱",
          "label.prompt": "提示词",
          "prompt.placeholder": "请输入提示词…",
          "label.hdl": "目标 HDL",
          "label.iter": "迭代",
          "label.session": "会话",
          "action.run": "开始运行",
          "action.stop": "停止运行",
          "action.stopping": "正在停止…",
          "action.resetLayout": "重置布局",
          "action.settings": "设置",
          "action.save": "保存",
          "action.apply": "应用",
          "action.cancel": "取消",
          "action.close": "关闭",
          "action.useSession": "使用会话",
          "action.clear": "清空",
          "label.workspace": "工作区",
          "workspace.subtitle": "让 Graph 与状态区保持前景，深层工具收纳到下方 dock。",
          "workspace.primaryTitle": "主工作区",
          "workspace.primarySubtitle": "让首页只保留最关键的图、状态、active assist 与运行控制。",
          "graph.title": "Agent 图谱",
          "graph.subtitle": "当前阶段高亮与验证分支可见性",
          "graph.controls.hint": "滚轮缩放 · 拖拽平移",
          "graph.controls.zoomOut": "缩小",
          "graph.controls.zoomIn": "放大",
          "graph.controls.fit": "适配",
          "graph.header.title": "HDLAgent 编排器",
          "graph.lane.prompt": "提示智能",
          "graph.lane.build": "构建流程",
          "graph.lane.verify": "验证与回路",
          "graph.badge.run": "运行",
          "graph.badge.prompt": "提示",
          "graph.meta.step": "步骤",
          "graph.meta.agent": "Agent",
          "graph.meta.syntax": "语法",
          "graph.meta.sim": "仿真",
          "graph.node.prepare.title": "准备提示",
          "graph.node.prepare.subtitle": "工作流与约束",
          "graph.node.topics.title": "提示主题",
          "graph.node.topics.subtitle": "提取 HDL 意图",
          "graph.node.context.title": "上下文获取",
          "graph.node.context.subtitle": "rag {protocol}",
          "graph.node.generate.title": "源码生成",
          "graph.node.generate.subtitle": "草拟实现",
          "graph.node.convert.title": "HDL 转换",
          "graph.node.convert.subtitle": "下沉为 Verilog",
          "graph.node.testbench.title": "测试平台",
          "graph.node.testbench.subtitle": "准备验证环境",
          "graph.node.verify.title": "Verilator 回路",
          "graph.node.verify.subtitle": "编译并执行",
          "graph.node.syntax.title": "语法检查",
          "graph.node.syntax.subtitle.on": "编译 / lint 已开启",
          "graph.node.syntax.subtitle.off": "语法检查已关闭",
          "graph.node.sim.title": "仿真",
          "graph.node.sim.subtitle.on": "运行时仿真已开启",
          "graph.node.sim.subtitle.off": "仿真已关闭",
          "graph.node.analyze.title": "失败分析",
          "graph.node.analyze.subtitle": "反馈到下一轮",
          "status.title": "运行状态",
          "status.subtitle": "实时会话与 active assist 导航",
          "status.activeAssist": "当前 ASSIST",
          "status.workflow": "工作流",
          "status.state": "状态",
          "status.moreDetails": "更多运行细节",
          "status.label.assist": "Assist",
          "status.label.stage": "阶段",
          "status.label.turn": "轮次",
          "status.label.ragMCP": "RAG MCP",
          "status.label.agent": "Agent",
          "status.label.output": "输出目录",
          "status.label.verify": "验证",
          "status.label.runId": "运行 ID",
          "status.label.prompt": "提示进度",
          "status.label.step": "步骤",
          "status.label.stop": "停止请求",
          "status.label.error": "错误",
          "status.label.ragMCPMsg": "RAG MCP 消息",
          "ragMCP.status.title": "RAG MCP 连接",
          "ragMCP.status.connected": "已连接",
          "ragMCP.status.disconnected": "已断开",
          "ragMCP.status.notConfigured": "未配置",
          "ragMCP.toggle.label": "启用 RAG MCP",
          "ragMCP.toggle.desc": "开启或关闭 RAG MCP 检索服务。",
          "ragMCP.status.protocol": "协议",
          "ragMCP.status.endpoint": "端点",
          "ragMCP.status.message": "消息",
          "ragMCP.testBtn": "测试连接",
          "status.idle": "空闲",
          "status.running": "运行中",
          "status.stopping": "停止中",
          "status.success": "成功",
          "status.failed": "失败",
          "status.stopped": "已停止",
          "dock.title": "工作区 Dock",
          "dock.subtitle.assist": "围绕 Code / Lint / Property 的模式化操作面板。",
          "dock.subtitle.timeline": "按轮次查看提示、注释与产物历史。",
          "dock.subtitle.artifacts": "查看生成结果、manifest 与交接输出。",
          "dock.subtitle.logs": "实时 SSE 执行日志，可选自动跟随。",
          "dock.assist": "Assist 控制台",
          "dock.timeline": "时间线",
          "dock.artifacts": "产物",
          "dock.logs": "日志",
          "dock.logs.empty": "当前还没有执行日志。<br/>开始一次运行，或在执行过程中打开 dock 查看实时流。",
          "dock.ragmcp": "RAG MCP 检索",
          "dock.subtitle.ragmcp": "RAG MCP 检索历史和连接日志。",
          "dock.ragmcp.empty": "暂无 RAG MCP 检索记录。运行一次 prompt 或使用连接测试查看结果。",
          "ragMCP.status.library": "库",
          "dock.follow.on": "日志跟随 · 开",
          "dock.follow.off": "日志跟随 · 关",
          "phase.intro": "阶段 1-3",
          "phase.copy": "Code / Lint / Property 现在以 mode-first workspace 组织。当前模式与共享 workflow context 会一起持久化，Lint / Property 默认继承上一步产物。",
          "phase.outputDir": "输出目录",
          "phase.topModule": "顶层模块",
          "phase.verilogPath": "Verilog 路径",
          "phase.propertySetPath": "属性集路径",
          "phase.outputDir.placeholder": "优先跟随当前 session 的 run_dir，也可手动指定",
          "phase.topModule.placeholder": "可选",
          "phase.verilogPath.placeholder": "留空时自动从 output_dir 解析 final.v / final_fixed.v",
          "phase.propertySetPath.placeholder": "留空时使用 output_dir/property/property_set.json",
          "phase.timeline.title": "轮次时间线",
          "phase.timeline.subtitle": "查看 run_session.json 中的提示快照与每轮产物。",
          "phase.artifacts.title": "产物",
          "phase.artifacts.subtitle": "打开报告、最终 HDL、Verilog、testbench、manifest 与 phase 输出。",
          "phase.modeBadge": "模式 · {mode}",
          "phase.card.code.title": "代码生成",
          "phase.card.code.meta": "直接调用 /api/code/generate，并复用顶部 prompt / hdl / iter。",
          "phase.card.code.empty": "当前还没有代码产物。",
          "phase.card.lint.title": "Lint 分析 / 修复",
          "phase.card.lint.meta": "分析 Verilog 问题，必要时生成修复版本并执行编译 / 等价性检查。",
          "phase.card.lint.empty": "需要先有输出目录和 Verilog 产物，才能运行 lint。",
          "phase.card.property.title": "属性生成 / 校验",
          "phase.card.property.meta": "生成属性集合，执行 syntax / mock formal 检查，并汇总 vacuous 与 failed 属性。",
          "phase.card.property.empty": "请先生成属性集，或指定已有属性集路径。",
          "phase.button.generate": "生成",
          "phase.button.analyze": "分析",
          "phase.button.fix": "修复",
          "phase.button.validate": "校验",
          "phase.summary.module": "模块",
          "phase.summary.quickLint": "快速 Lint",
          "phase.summary.run": "运行",
          "phase.summary.issues": "问题数",
          "phase.summary.summary": "摘要",
          "phase.summary.fix": "修复结果",
          "phase.summary.compile": "编译",
          "phase.summary.equivalence": "等价性",
          "phase.summary.properties": "属性数",
          "phase.summary.syntax": "语法",
          "phase.summary.formal": "形式验证",
          "phase.summary.vacuous": "空洞属性",
          "phase.summary.failed": "失败属性",
          "phase.summary.context": "上下文",
          "phase.summary.mode": "模式",
          "phase.summary.output": "输出",
          "phase.summary.verilog": "Verilog",
          "phase.summary.property": "属性",
          "phase.summary.busy": "忙碌中",
          "phase.summary.lock": "锁定",
          "phase.summary.session": "会话",
          "phase.summary.manual": "手动",
          "phase.summary.unset": "未设置",
          "phase.summary.stale": "已过期",
          "phase.summary.sessionRunning": "会话运行中",
          "artifacts.runDirectory": "运行目录",
          "artifacts.workflowFile": "工作流文件",
          "artifacts.nextActions": "后续动作",
          "artifacts.empty": "会在 session 运行或 phase 动作产生产出目录后显示产物。",
          "timeline.empty": "当前还没有轮次数据。<br/>先开始一次运行来填充 <span class=\"mono\">run_session.json</span>。",
          "timeline.note.continuation": "继续建议",
          "timeline.note.feedback": "反馈上下文",
          "timeline.note.error": "错误 / 失败输出",
          "timeline.note.simulation": "仿真输出",
          "timeline.note.empty": "这一轮还没有记录更详细的注释。",
          "settings.title": "设置 (.env)",
          "settings.subtitle": "<strong>Apply</strong> 仅更新当前进程环境变量；<strong>Save</strong> 同时写入 <span class=\"mono\">.env</span> 文件持久化。",
          "settings.language": "语言",
          "settings.loading": "加载中…",
          "settings.loadFailed": "加载失败：{message}",
          "settings.emptyEnv": ".env 为空或不存在。",
          "preview.title": "文件预览",
          "preview.openTab": "新标签打开",
          "preview.empty": "选择一个提示或产物，即可在这里预览。",
          "preview.loading": "正在加载预览…",
          "preview.failed": "预览加载失败。",
          "preview.binary": "这里暂不支持预览二进制文件。<br/>请使用 <span class=\"mono\">新标签打开</span> 查看或下载。",
          "preview.binaryTitle": "二进制文件",
          "preview.imageTitle": "图片预览",
          "preview.facts.loading": "加载中…",
          "preview.facts.failed": "预览失败",
          "editor.mode.status": "运行状态",
          "editor.mode.editor": "代码编辑器",
          "editor.summary.run": "运行",
          "editor.summary.stage": "阶段",
          "editor.summary.turn": "轮次",
          "editor.summary.path": "路径",
          "editor.empty": "从工作区选择一个文本文件，即可在这里打开。",
          "editor.noFile": "未打开文件",
          "editor.clean": "无未保存修改",
          "editor.dirty": "存在未保存修改",
          "editor.conflict": "检测到冲突",
          "editor.save": "保存",
          "editor.reload": "重载",
          "editor.find": "查找",
          "editor.replace": "替换",
          "editor.undo": "撤销",
          "editor.redo": "重做",
          "editor.search.close": "关闭",
          "editor.search.next": "下一个",
          "editor.search.replace": "替换",
          "editor.search.replaceAll": "全部替换",
          "editor.search.placeholder": "查找",
          "editor.replace.placeholder": "替换为",
          "editor.status.readonly": "只读",
          "editor.status.saved": "已保存",
          "editor.status.saving": "保存中…",
          "editor.status.reloading": "重载中…",
          "editor.status.saveFailed": "保存失败",
          "editor.status.conflict": "磁盘文件已变化，已保留本地修改。",
          "editor.status.conflictActions": "请先查看冲突，再选择重载服务器版本或强制保存。",
          "editor.tab.untitled": "未命名",
          "editor.banner.forceSave": "强制保存",
          "editor.banner.reloadServer": "重载服务器版本",
          "editor.banner.dismiss": "忽略",
          "editor.alert.unsaved": "当前文件有未保存修改。",
          "editor.alert.noActiveTab": "请先打开一个文本文件。",
          "editor.alert.searchMissing": "请先输入查找内容。",
          "editor.alert.notFound": "没有找到更多匹配项。",
          "editor.alert.binary": "该文件不是可编辑文本，将继续使用预览抽屉。",
          "editor.alert.outdated": "磁盘文件已变化，请先处理冲突后再保存。",
          "alert.sessionBusy": "当前会话正忙，请等待运行结束后再执行 phase 操作。",
          "alert.promptEmpty": "提示词不能为空。",
          "alert.outputDirRequired": "请先运行一次生成，或手动填写输出目录。",
          "common.auto": "自动",
          "common.notRun": "未运行",
          "common.passed": "通过",
          "common.failed": "失败",
          "timeline.turnCount": "{count} 轮",
          "theme.dark": "主题：深色",
          "theme.light": "主题：浅色",
          "theme.switchDark": "切换到深色模式",
          "theme.switchLight": "切换到浅色模式",
          "mode.code": "代码 Assist",
          "mode.lint": "Lint Assist",
          "mode.property": "属性 Assist",
          "mode.summary.code": "当前处于代码工作区。你可以从提示词开始，观察运行状态，再在下方 dock 深入处理。",
          "mode.summary.lint": "当前处于 Lint 工作区。更适合快速查看问题、修复结果与编译/等价性信号。",
          "mode.summary.property": "当前处于属性工作区。更适合生成/校验断言并快速扫读 formal 结果。",
          "mode.intent.code": "从提示词生成 HDL",
          "mode.intent.lint": "分析并修复 Verilog",
          "mode.intent.property": "生成并校验属性",
          "mode.next.label": "下一步",
          "mode.next.code.ready": "输入提示词并运行 Code Assist，先创建新的 RTL 产物。",
          "mode.next.code.running": "代码生成正在运行。可观察图谱，完成后打开产物继续处理。",
          "mode.next.code.done": "代码产物已就绪。建议切到 Lint Assist 分析生成的 Verilog。",
          "mode.next.lint.needsOutput": "请先运行 Code Assist，或填写输出目录，让 lint 找到 Verilog 产物。",
          "mode.next.lint.ready": "先运行 Analyze 查看问题，再在需要时运行 Fix 修复错误或警告。",
          "mode.next.lint.done": "Lint 已有结果。可查看报告，或进入 Property Assist 处理断言。",
          "mode.next.property.needsOutput": "请先运行 Code Assist，或填写输出目录后再生成属性。",
          "mode.next.property.ready": "先生成 property set，再基于当前设计上下文执行 Validate。",
          "mode.next.property.done": "属性结果已生成。交付前请检查 failed 或 vacuous 属性。",
          "feedback.label": "当前",
          "feedback.idle": "当前没有运行中的 session。请选择目标 Assist 模式，填写提示词或继承路径后执行下一步。",
          "feedback.running": "Session 正在执行 {step}。建议保持图谱可见，日志和产物会在 Dock 中更新。",
          "feedback.stopping": "已请求停止。Agent 会在阶段边界安全退出。",
          "feedback.success": "最近一次运行已成功完成。请检查产物，然后继续 lint 或 property 校验。",
          "feedback.failed": "最近一次运行失败。重试前请查看错误摘要、Timeline 和日志。",
          "failure.title": "发生了什么",
          "failure.verification": "验证未通过。建议先查看最后失败轮次、对比仿真输出，再用已保留的反馈上下文重试。",
          "failure.conversion": "HDL 转换失败。请先检查生成源码结构、模块命名和不支持的语言构造。",
          "failure.syntax": "语法或编译检查失败。建议先打开生成的 Verilog / testbench 产物并查看编译信息。",
          "failure.stop": "运行已按请求停止。已有产物仍可用于复盘。",
          "failure.generic": "Agent 未能完成本次运行。请查看最新错误、Timeline 注释和日志，再用同一提示词或更窄场景重试。",
          "demo.scenario.label": "演示",
          "demo.scenario.counter": "计数器",
          "demo.scenario.fifo": "FIFO",
          "demo.scenario.lint": "Lint",
          "demo.scenario.property": "属性",
          "demo.prompt.counter": "创建一个名为 SaturatingCounter 的 SpinalHDL 饱和上下计数器，支持参数化位宽、enable、clear、方向输入以及 carry/borrow 标志，并用简短注释说明验证意图。",
          "demo.prompt.fifo": "创建一个名为 StreamFifo 的 SpinalHDL Stream FIFO，支持 ready/valid 握手、可配置深度、溢出保护，并保持结构清晰便于后续 lint/property 审查。",
          "demo.prompt.lint": "审查当前 Verilog 输出的可综合性、复位一致性、位宽不匹配和死代码。优先给出保持行为的最小安全修复。",
          "demo.prompt.property": "为 ready/valid 握手桥生成安全性和活性属性，覆盖无数据丢失、stall 时 payload 保持稳定，以及 ready 后最终完成传输。",
          "demo.progress.prompt.title": "提示",
          "demo.progress.prompt.meta": "场景与约束",
          "demo.progress.context.title": "上下文",
          "demo.progress.context.meta": "主题与 MCP 片段",
          "demo.progress.build.title": "构建",
          "demo.progress.build.meta": "源码与 Verilog",
          "demo.progress.verify.title": "验证",
          "demo.progress.verify.meta": "语法 / 仿真回路",
          "demo.progress.handoff.title": "交付",
          "demo.progress.handoff.meta": "报告与下一步",
          "evidence.title": "证据摘要",
          "evidence.subtitle": "从最新 session context 提取的演示证明点。",
          "evidence.outcome.ready": "就绪",
          "evidence.outcome.running": "运行中",
          "evidence.outcome.failed": "需复盘",
          "evidence.outcome.idle": "等待中",
          "evidence.card.rtl": "RTL 产物",
          "evidence.card.verify": "验证",
          "evidence.card.lint": "Lint",
          "evidence.card.property": "属性",
          "evidence.card.next": "下一步",
          "evidence.value.available": "可用",
          "evidence.value.pending": "待生成",
          "evidence.value.none": "暂无",
        },
      };
      const DEFAULT_LAYOUT_PREFS = {
        colLeftPct: 68,
        rowTopPct: 39,
      };
      const LAYOUT_LIMITS = {
        left: 360,
        right: 300,
        top: 250,
        bottom: 220,
      };
      const GRAPH_BASE_VIEWBOX = {
        x: 0,
        y: 0,
        width: 1100,
        height: 520,
      };
      const GRAPH_VIEW_LIMITS = {
        minScale: 0.65,
        maxScale: 2.5,
      };

      function clamp(value, min, max){
        return Math.min(max, Math.max(min, value));
      }

      function safeStorageGet(key){
        try{
          return window.localStorage.getItem(key);
        }catch(e){
          return null;
        }
      }

      function safeStorageSet(key, value){
        try{
          window.localStorage.setItem(key, value);
        }catch(e){}
      }

      function t(key, vars = {}){
        const dict = I18N[state.lang] || I18N.en;
        const fallback = I18N.en[key] || key;
        const template = dict[key] || fallback;
        return String(template).replace(/\{(\w+)\}/g, (_, name) => String(vars[name] ?? ""));
      }

      function setLanguage(lang, persist = true){
        state.lang = lang === "zh" ? "zh" : "en";
        document.documentElement.lang = state.lang === "zh" ? "zh-CN" : "en";
        if(persist){
          safeStorageSet(STORAGE_KEYS.language, state.lang);
        }
      }

      function loadLanguage(){
        const saved = safeStorageGet(STORAGE_KEYS.language);
        if(saved === "zh" || saved === "en"){
          setLanguage(saved, false);
          return;
        }
        const browserLang = String(navigator.language || "").toLowerCase();
        setLanguage(browserLang.startsWith("zh") ? "zh" : "en", false);
      }

      function applyLanguage(lang, persist = true){
        setLanguage(lang, persist);
        document.title = t("app.title");
        $("pageTitle").textContent = t("app.title");
        $("brandTitle").textContent = t("app.title");
        $("brandSubtitle").textContent = t("app.subtitle");
        $("promptLabel").textContent = t("label.prompt");
        $("promptInput").placeholder = t("prompt.placeholder");
        $("hdlLabel").textContent = t("label.hdl");
        $("iterLabel").textContent = t("label.iter");
        $("sessionLabel").textContent = t("label.session");
        $("workspaceLabel").textContent = t("label.workspace");
        $("workspaceSubtitle").textContent = t("workspace.subtitle");
        $("primaryWorkspaceTitle").textContent = t("workspace.primaryTitle");
        $("primaryWorkspaceSubtitle").textContent = t("workspace.primarySubtitle");
        $("graphTitle").textContent = t("graph.title");
        $("graphSubtitle").textContent = t("graph.subtitle");
        $("graphPanHint").textContent = t("graph.controls.hint");
        $("graphZoomOutBtn").setAttribute("aria-label", t("graph.controls.zoomOut"));
        $("graphZoomInBtn").setAttribute("aria-label", t("graph.controls.zoomIn"));
        $("graphResetViewBtn").textContent = t("graph.controls.fit");
        $("runStatusTitle").textContent = t("status.title");
        $("runStatusSubtitle").textContent = t("status.subtitle");
        $("activeAssistLabel").textContent = t("status.activeAssist");
        $("dockTitle").textContent = t("dock.title");
        $("phaseIntroLabel").textContent = t("phase.intro");
        document.querySelector(".phaseCopy").textContent = t("phase.copy");
        $("outputDirLabel").textContent = t("phase.outputDir");
        $("topModuleLabel").textContent = t("phase.topModule");
        $("verilogPathLabel").textContent = t("phase.verilogPath");
        $("propertySetPathLabel").textContent = t("phase.propertySetPath");
        $("phaseOutputDir").placeholder = t("phase.outputDir.placeholder");
        $("phaseTopModule").placeholder = t("phase.topModule.placeholder");
        $("phaseVerilogPath").placeholder = t("phase.verilogPath.placeholder");
        $("phasePropertySetPath").placeholder = t("phase.propertySetPath.placeholder");
        $("timelineTitle").textContent = t("phase.timeline.title");
        $("timelineSubtitle").textContent = t("phase.timeline.subtitle");
        $("artifactsTitle").textContent = t("phase.artifacts.title");
        $("artifactsSubtitle").textContent = t("phase.artifacts.subtitle");
        $("settingsTitle").textContent = t("settings.title");
        $("settingsSubtitle").innerHTML = t("settings.subtitle");
        $("languageLabel").textContent = t("settings.language");
        $("cancelEnvBtn") && ($("cancelEnvBtn").textContent = t("action.cancel"));
        $("applyEnvBtn") && ($("applyEnvBtn").textContent = t("action.apply"));
        $("saveEnvBtn").textContent = t("action.save");
        $("previewOpenTabBtn").textContent = t("preview.openTab");
        $("closePreviewBtn").textContent = t("action.close");
        $("previewEmptyText").innerHTML = t("preview.empty");
        renderDemoScenarioBar();
        for(const btn of document.querySelectorAll("[data-status-panel='status']")){
          btn.textContent = t("editor.mode.status");
        }
        for(const btn of document.querySelectorAll("[data-status-panel='editor']")){
          btn.textContent = t("editor.mode.editor");
        }
        $("editorSaveBtn").textContent = t("editor.save");
        $("editorReloadBtn").textContent = t("editor.reload");
        $("editorFindBtn").textContent = t("editor.find");
        $("editorReplaceBtn").textContent = t("editor.replace");
        $("editorUndoBtn").textContent = t("editor.undo");
        $("editorRedoBtn").textContent = t("editor.redo");
        $("editorSearchInput").placeholder = t("editor.search.placeholder");
        $("editorReplaceInput").placeholder = t("editor.replace.placeholder");
        $("editorFindNextBtn").textContent = t("editor.search.next");
        $("editorReplaceOneBtn").textContent = t("editor.search.replace");
        $("editorReplaceAllBtn").textContent = t("editor.search.replaceAll");
        $("editorSearchCloseBtn").textContent = t("editor.search.close");
        $("editorEmptyState").textContent = t("editor.empty");
        $("languageSelect").value = state.lang;
        syncThemeButton();
        syncRunButtons();
        renderStatus();
        renderGraph();
        renderDetailPanels(true);
        renderSecondaryDock();
      }

      function normalizeSecondaryView(view){
        return ["assist", "timeline", "artifacts", "logs", "ragmcp"].includes(String(view || "")) ? String(view) : "assist";
      }

      function setSecondaryView(view, persist = true){
        state.secondaryView = normalizeSecondaryView(view);
        if(persist){
          safeStorageSet(STORAGE_KEYS.secondaryView, state.secondaryView);
        }
      }

      function loadSecondaryView(){
        setSecondaryView(safeStorageGet(STORAGE_KEYS.secondaryView), false);
      }

      function trimText(value, max = 28){
        const text = String(value || "-");
        if(text.length <= max) return text;
        return `${text.slice(0, Math.max(1, max - 1))}…`;
      }

      function normalizeCapabilityMode(mode){
        const text = String(mode || "").trim().toLowerCase();
        if(text === "lint" || text === "property") return text;
        return "code";
      }

      function labelForCapabilityMode(mode){
        const normalized = normalizeCapabilityMode(mode);
        return t(`mode.${normalized}`);
      }

      function toneForCapabilityMode(mode){
        const normalized = normalizeCapabilityMode(mode);
        if(normalized === "lint") return "lint";
        if(normalized === "property") return "property";
        return "code";
      }

      function summaryForCapabilityMode(mode){
        const normalized = normalizeCapabilityMode(mode);
        return t(`mode.summary.${normalized}`);
      }

      function intentForCapabilityMode(mode){
        const normalized = normalizeCapabilityMode(mode);
        return t(`mode.intent.${normalized}`);
      }

      function outputDirForAssist(){
        return String(state.capability.outputDir || state.details?.run_dir || "");
      }

      function modeStatusForCapability(mode, st = state.status || {}, details = state.details || {}){
        const normalized = normalizeCapabilityMode(mode);
        const designSession = details.design_session || {};
        const latestLintRun = lastItem(designSession.lint_runs);
        const latestFixRun = lastItem(designSession.fix_runs);
        const latestPropertyRun = lastItem(designSession.property_runs);
        if(normalized === "lint"){
          if(["lint_analyze", "lint_fix"].includes(state.capability.busyAction)) return "running";
          return state.capability.lintFix?.status || state.capability.lintAnalyze?.status || latestFixRun?.status || latestLintRun?.status || "idle";
        }
        if(normalized === "property"){
          if(["property_generate", "property_validate"].includes(state.capability.busyAction)) return "running";
          return state.capability.propertyValidate?.status || state.capability.propertyGenerate?.status || latestPropertyRun?.formal_status || latestPropertyRun?.status || "idle";
        }
        if(state.capability.busyAction === "code_generate") return "running";
        return state.capability.code?.status || st.run_status || designSession.status || "idle";
      }

      function modeFactForCapability(mode, st = state.status || {}, details = state.details || {}){
        const normalized = normalizeCapabilityMode(mode);
        const designSession = details.design_session || {};
        if(normalized === "lint"){
          const latestLintRun = lastItem(designSession.lint_runs);
          const latestFixRun = lastItem(designSession.fix_runs);
          const summary = state.capability.lintAnalyze?.summary || latestLintRun?.summary || {};
          const issueCount = state.capability.lintAnalyze?.issue_count ?? (Array.isArray(latestLintRun?.issues) ? latestLintRun.issues.length : 0);
          const compilePassed = state.capability.lintFix?.compile_passed ?? latestFixRun?.compile_passed;
          return issueCount ? `${issueCount} ${t("phase.summary.issues")} · E${Number(summary.error || 0)}/W${Number(summary.warning || 0)}` : (compilePassed === undefined ? t("common.notRun") : (compilePassed ? t("common.passed") : t("common.failed")));
        }
        if(normalized === "property"){
          const latestPropertyRun = lastItem(designSession.property_runs);
          const propertyCount = state.capability.propertyValidate?.property_count ?? state.capability.propertyGenerate?.property_count ?? (Array.isArray(latestPropertyRun?.properties) ? latestPropertyRun.properties.length : 0);
          const failedCount = Array.isArray(state.capability.propertyValidate?.failed_properties)
            ? state.capability.propertyValidate.failed_properties.length
            : (Array.isArray(latestPropertyRun?.failed_properties) ? latestPropertyRun.failed_properties.length : 0);
          return propertyCount ? `${propertyCount} ${t("phase.summary.properties")} · ${failedCount} ${t("phase.summary.failed")}` : t("common.notRun");
        }
        const latestTurn = latestTimelineTurn();
        const moduleName = state.capability.code?.result?.module_name || latestTurn?.module_name || state.capability.topModule || "";
        const turn = `${st.current_iteration || 0}/${st.max_iterations || 0}`;
        return moduleName ? `${trimText(moduleName, 18)} · ${t("status.label.turn")} ${turn}` : `${t("status.label.turn")} ${turn}`;
      }

      function nextActionForCapabilityMode(mode, st = state.status || {}, details = state.details || {}){
        const normalized = normalizeCapabilityMode(mode);
        const runStatus = String(st.run_status || "idle");
        const outputDir = outputDirForAssist();
        const designSession = details.design_session || {};
        if(normalized === "code"){
          if(["running", "stopping"].includes(runStatus) || state.capability.busyAction === "code_generate") return t("mode.next.code.running");
          if(state.capability.code || details.run_dir || lastItem(details.timeline)) return t("mode.next.code.done");
          return t("mode.next.code.ready");
        }
        if(normalized === "lint"){
          if(!outputDir) return t("mode.next.lint.needsOutput");
          if(state.capability.lintAnalyze || state.capability.lintFix || lastItem(designSession.lint_runs) || lastItem(designSession.fix_runs)) return t("mode.next.lint.done");
          return t("mode.next.lint.ready");
        }
        if(!outputDir) return t("mode.next.property.needsOutput");
        if(state.capability.propertyGenerate || state.capability.propertyValidate || lastItem(designSession.property_runs)) return t("mode.next.property.done");
        return t("mode.next.property.ready");
      }

      function runFeedbackText(st = state.status || {}){
        const runStatus = String(st.run_status || "idle");
        const step = st.current_step || st.active_stage || t("status.idle");
        if(runStatus === "running") return t("feedback.running", { step });
        if(runStatus === "stopping" || st.stop_requested) return t("feedback.stopping");
        if(runStatus === "success") return t("feedback.success");
        if(runStatus === "failed" || runStatus === "verification_failed" || runStatus === "conversion_failed") return friendlyFailureMessage(st, state.details || {});
        return t("feedback.idle");
      }

      function latestFailureContext(st = state.status || {}, details = state.details || {}){
        const turn = lastItem(details.timeline || []);
        const pieces = [
          st.run_status,
          st.current_step,
          st.active_stage,
          st.last_error,
          turn?.failure_type,
          turn?.status,
          turn?.error,
          turn?.simulation_output_preview,
        ].filter(Boolean).join(" ").toLowerCase();
        return {
          turn,
          raw: String(st.last_error || turn?.error || ""),
          text: pieces,
        };
      }

      function friendlyFailureMessage(st = state.status || {}, details = state.details || {}){
        const runStatus = String(st.run_status || "");
        const ctx = latestFailureContext(st, details);
        if(runStatus === "stopped" || st.stop_requested) return t("failure.stop");
        if(runStatus === "conversion_failed" || ctx.text.includes("conversion") || ctx.text.includes("convert")) return t("failure.conversion");
        if(ctx.text.includes("syntax") || ctx.text.includes("compile") || ctx.text.includes("verilator")) return t("failure.syntax");
        if(runStatus === "verification_failed" || ctx.text.includes("verification") || ctx.text.includes("simulation") || ctx.text.includes("assert")) return t("failure.verification");
        return t("failure.generic");
      }

      function renderRunFeedbackHtml(st = state.status || {}, details = state.details || {}){
        const runStatus = String(st.run_status || "idle");
        const failureStates = ["failed", "verification_failed", "conversion_failed"];
        if(failureStates.includes(runStatus)){
          const ctx = latestFailureContext(st, details);
          return `
            <span class="muted mono">${escapeHtml(t("failure.title"))}</span>
            <strong>${escapeHtml(friendlyFailureMessage(st, details))}</strong>
            ${ctx.raw ? `<small class="mono">${escapeHtml(trimText(ctx.raw, 140))}</small>` : ""}
          `;
        }
        return `<span class="muted mono">${escapeHtml(t("feedback.label"))}</span><strong>${escapeHtml(runFeedbackText(st))}</strong>`;
      }

      function renderDemoScenarioBar(){
        const box = $("demoScenarioBar");
        if(!box) return;
        box.innerHTML = `
          <span class="demoScenarioLabel">${escapeHtml(t("demo.scenario.label"))}</span>
          ${DEMO_SCENARIOS.map((scenario) => `
            <button type="button" class="demoScenarioBtn" data-demo-scenario="${escapeHtml(scenario.id)}">${escapeHtml(t(scenario.labelKey))}</button>
          `).join("")}
        `;
      }

      function applyDemoScenario(id){
        const scenario = DEMO_SCENARIOS.find((item) => item.id === id);
        if(!scenario) return;
        $("promptInput").value = t(scenario.promptKey);
        $("hdlTarget").value = scenario.hdl;
        $("maxIter").value = String(scenario.maxIterations);
        state.capability.currentMode = normalizeCapabilityMode(scenario.mode);
        state.capability.topModule = scenario.topModule || "";
        state.capability.topModuleManual = !!scenario.topModule;
        syncCapabilityFields();
        setSecondaryView("assist", false);
        renderStatus();
        renderDetailPanels(true);
      }

      function demoProgressIndex(st = state.status || {}, details = state.details || {}){
        const runStatus = String(st.run_status || "idle");
        if(runStatus === "success") return DEMO_FLOW_STEPS.length - 1;
        if(details.handoff_summary || details.pipeline_result) return 4;
        const stage = resolveGraphStage(st);
        if(["verify", "syntax", "sim", "analyze"].includes(stage)) return 3;
        if(["generate", "convert", "testbench"].includes(stage) || lastItem(details.timeline || [])) return 2;
        if(["topics", "context"].includes(stage)) return 1;
        if($("promptInput")?.value?.trim() || stage === "prepare" || runStatus === "running") return 0;
        return -1;
      }

      function renderDemoProgressRail(st = state.status || {}, details = state.details || {}){
        const activeIndex = demoProgressIndex(st, details);
        return DEMO_FLOW_STEPS.map((step, idx) => {
          const cls = idx < activeIndex ? "done" : (idx === activeIndex ? "active" : "");
          return `
            <div class="demoFlowStep ${escapeHtml(cls)}">
              <span class="demoFlowIndex">${String(idx + 1).padStart(2, "0")}</span>
              <strong class="demoFlowTitle">${escapeHtml(t(step.titleKey))}</strong>
              <span class="demoFlowMeta">${escapeHtml(t(step.metaKey))}</span>
            </div>
          `;
        }).join("");
      }

      function evidenceTone(value){
        const text = String(value || "").toLowerCase();
        if(["success", "passed", "available", "ready"].includes(text)) return "ok";
        if(["failed", "verification_failed", "conversion_failed"].includes(text)) return "bad";
        if(["running", "stopping", "pending"].includes(text)) return "warn";
        return "";
      }

      function latestArtifactLabel(matchers){
        const artifacts = Array.isArray(state.details?.artifacts) ? state.details.artifacts : [];
        const checks = Array.isArray(matchers) ? matchers : [matchers];
        for(let idx = artifacts.length - 1; idx >= 0; idx -= 1){
          const item = artifacts[idx] || {};
          const haystack = `${item.label || ""} ${item.name || ""} ${item.relative_path || ""}`.toLowerCase();
          if(checks.some((matcher) => matcher(haystack, item))){
            return item.relative_path || item.name || item.label || t("evidence.value.available");
          }
        }
        return "";
      }

      function renderEvidenceSummary(st = state.status || {}, details = state.details || {}, activeMode = "code"){
        const designSession = details.design_session || {};
        const latestLintRun = lastItem(designSession.lint_runs);
        const latestFixRun = lastItem(designSession.fix_runs);
        const latestPropertyRun = lastItem(designSession.property_runs);
        const rtlArtifact = latestArtifactLabel([
          (text) => text.includes("final_v") || text.endsWith("final.v") || text.includes("final_fixed"),
          (text) => text.includes("verilog"),
        ]);
        const verifyValue = st.run_status === "success"
          ? t("common.passed")
          : (st.run_status === "running" ? t("evidence.outcome.running") : (st.run_status ? displayStatusLabel(st.run_status) : t("evidence.value.pending")));
        const lintIssues = state.capability.lintAnalyze?.issue_count ?? (Array.isArray(latestLintRun?.issues) ? latestLintRun.issues.length : null);
        const lintValue = lintIssues !== null
          ? `${lintIssues} ${t("phase.summary.issues")}`
          : (latestFixRun?.compile_passed === undefined ? t("evidence.value.pending") : (latestFixRun.compile_passed ? t("common.passed") : t("common.failed")));
        const propertyCount = state.capability.propertyValidate?.property_count ?? state.capability.propertyGenerate?.property_count ?? (Array.isArray(latestPropertyRun?.properties) ? latestPropertyRun.properties.length : null);
        const failedProperties = Array.isArray(state.capability.propertyValidate?.failed_properties)
          ? state.capability.propertyValidate.failed_properties.length
          : (Array.isArray(latestPropertyRun?.failed_properties) ? latestPropertyRun.failed_properties.length : 0);
        const propertyValue = propertyCount !== null
          ? `${propertyCount} ${t("phase.summary.properties")} · ${failedProperties} ${t("phase.summary.failed")}`
          : t("evidence.value.pending");
        const nextAction = nextActionForCapabilityMode(activeMode, st, details);
        const cards = [
          [t("evidence.card.rtl"), rtlArtifact || t("evidence.value.pending"), rtlArtifact ? t("evidence.value.available") : t("evidence.value.none"), rtlArtifact ? "ok" : ""],
          [t("evidence.card.verify"), verifyValue, st.active_stage || st.current_step || "-", evidenceTone(st.run_status)],
          [t("evidence.card.lint"), lintValue, latestFixRun?.compile_passed ? t("phase.summary.compile") : t("mode.lint"), lintIssues === 0 || latestFixRun?.compile_passed ? "ok" : (lintIssues ? "warn" : "")],
          [t("evidence.card.property"), propertyValue, latestPropertyRun?.formal_status || t("mode.property"), failedProperties ? "bad" : (propertyCount ? "ok" : "")],
          [t("evidence.card.next"), nextAction, labelForCapabilityMode(activeMode), ""],
        ];
        const outcomeTone = evidenceTone(st.run_status || (rtlArtifact ? "ready" : "idle"));
        const outcomeKey = st.run_status === "running"
          ? "evidence.outcome.running"
          : (["failed", "verification_failed", "conversion_failed"].includes(String(st.run_status || "")) ? "evidence.outcome.failed" : (rtlArtifact ? "evidence.outcome.ready" : "evidence.outcome.idle"));
        return `
          <div class="evidenceSummaryHead">
            <div class="evidenceSummaryTitle">
              <span class="muted mono">${escapeHtml(t("evidence.title"))}</span>
              <strong>${escapeHtml(t("evidence.subtitle"))}</strong>
            </div>
            <span class="evidenceOutcome ${escapeHtml(outcomeTone)}">${escapeHtml(t(outcomeKey))}</span>
          </div>
          <div class="evidenceGrid">
            ${cards.map(([label, value, meta, tone]) => `
              <div class="evidenceCard ${escapeHtml(tone || "")}">
                <span>${escapeHtml(label)}</span>
                <strong title="${escapeHtml(value)}">${escapeHtml(value)}</strong>
                <small title="${escapeHtml(meta)}">${escapeHtml(meta)}</small>
              </div>
            `).join("")}
          </div>
        `;
      }

      function renderModeOverview(activeMode, st = state.status || {}, details = state.details || {}){
        return CAPABILITY_MODES.map(([mode]) => {
          const normalized = normalizeCapabilityMode(mode);
          const status = modeStatusForCapability(normalized, st, details);
          const tone = toneForCapabilityMode(normalized);
          const active = normalized === activeMode;
          return `
            <button type="button" class="modeOverviewCard ${active ? "active" : ""}" data-mode-nav="${escapeHtml(normalized)}" data-tone="${escapeHtml(tone)}">
              <span class="modeOverviewTop">
                <strong>${escapeHtml(labelForCapabilityMode(normalized))}</strong>
                <span class="tag ${escapeHtml(statusTone(status))}">${escapeHtml(displayStatusLabel(status))}</span>
              </span>
              <span class="modeOverviewIntent">${escapeHtml(intentForCapabilityMode(normalized))}</span>
              <span class="modeOverviewFact">${escapeHtml(modeFactForCapability(normalized, st, details))}</span>
            </button>
          `;
        }).join("");
      }

      function renderWorkspaceModeRail(activeMode){
        return CAPABILITY_MODES.map(([mode]) => {
          const normalized = normalizeCapabilityMode(mode);
          return `
            <button type="button" class="workspaceModeRailBtn ${normalized === activeMode ? "active" : ""}" data-mode-nav="${escapeHtml(normalized)}" data-tone="${escapeHtml(toneForCapabilityMode(normalized))}">
              <span>${escapeHtml(labelForCapabilityMode(normalized))}</span>
              <small>${escapeHtml(intentForCapabilityMode(normalized))}</small>
            </button>
          `;
        }).join("");
      }

      function modeForAction(action){
        if(String(action || "").startsWith("lint_")) return "lint";
        if(String(action || "").startsWith("property_")) return "property";
        return "code";
      }

      function formatDurationMs(ms){
        const value = Number(ms || 0);
        if(!value) return "";
        if(value < 1000) return `${value}ms`;
        if(value < 60000) return `${(value / 1000).toFixed(value >= 10000 ? 0 : 1)}s`;
        const minutes = Math.floor(value / 60000);
        const seconds = Math.round((value % 60000) / 1000);
        return `${minutes}m${String(seconds).padStart(2, "0")}s`;
      }

      function graphTransformValue(){
        const view = state.graphView;
        return `matrix(${view.scale} 0 0 ${view.scale} ${view.offsetX} ${view.offsetY})`;
      }

      function constrainGraphView(){
        const view = state.graphView;
        view.scale = clamp(Number(view.scale) || 1, GRAPH_VIEW_LIMITS.minScale, GRAPH_VIEW_LIMITS.maxScale);
        const contentW = GRAPH_BASE_VIEWBOX.width * view.scale;
        const contentH = GRAPH_BASE_VIEWBOX.height * view.scale;
        const padX = GRAPH_BASE_VIEWBOX.width * 0.45;
        const padY = GRAPH_BASE_VIEWBOX.height * 0.45;
        view.offsetX = clamp(Number(view.offsetX) || 0, GRAPH_BASE_VIEWBOX.width - contentW - padX, padX);
        view.offsetY = clamp(Number(view.offsetY) || 0, GRAPH_BASE_VIEWBOX.height - contentH - padY, padY);
      }

      function syncGraphControls(){
        constrainGraphView();
        const level = $("graphZoomLevel");
        if(level){
          level.textContent = `${Math.round(state.graphView.scale * 100)}%`;
        }
        const out = $("graphZoomOutBtn");
        const inc = $("graphZoomInBtn");
        if(out) out.disabled = state.graphView.scale <= GRAPH_VIEW_LIMITS.minScale + 0.001;
        if(inc) inc.disabled = state.graphView.scale >= GRAPH_VIEW_LIMITS.maxScale - 0.001;
      }

      function graphClientToSvgPoint(ev){
        const svg = $("diagramSvg");
        const rect = svg.getBoundingClientRect();
        if(!rect.width || !rect.height){
          return {
            x: GRAPH_BASE_VIEWBOX.width / 2,
            y: GRAPH_BASE_VIEWBOX.height / 2,
          };
        }
        return {
          x: ((ev.clientX - rect.left) / rect.width) * GRAPH_BASE_VIEWBOX.width,
          y: ((ev.clientY - rect.top) / rect.height) * GRAPH_BASE_VIEWBOX.height,
        };
      }

      function zoomGraphTo(nextScale, anchor = null){
        const view = state.graphView;
        const oldScale = view.scale;
        const scale = clamp(nextScale, GRAPH_VIEW_LIMITS.minScale, GRAPH_VIEW_LIMITS.maxScale);
        const point = anchor || {
          x: GRAPH_BASE_VIEWBOX.width / 2,
          y: GRAPH_BASE_VIEWBOX.height / 2,
        };
        if(Math.abs(scale - oldScale) < 0.001) return;
        const ratio = scale / oldScale;
        view.offsetX = point.x - ratio * (point.x - view.offsetX);
        view.offsetY = point.y - ratio * (point.y - view.offsetY);
        view.scale = scale;
        constrainGraphView();
        renderGraph();
      }

      function zoomGraphBy(factor, anchor = null){
        zoomGraphTo(state.graphView.scale * factor, anchor);
      }

      function resetGraphView(){
        state.graphView.scale = 1;
        state.graphView.offsetX = 0;
        state.graphView.offsetY = 0;
        renderGraph();
      }

      function startGraphPan(ev){
        if(ev.button !== 0) return;
        const wrap = $("diagramWrap");
        state.graphView.isPanning = true;
        state.graphView.panPointerId = ev.pointerId;
        state.graphView.lastClientX = ev.clientX;
        state.graphView.lastClientY = ev.clientY;
        wrap.classList.add("is-panning");
        try{ wrap.setPointerCapture(ev.pointerId); }catch(e){}
        ev.preventDefault();
      }

      function handleGraphPointerMove(ev){
        const view = state.graphView;
        if(!view.isPanning || view.panPointerId !== ev.pointerId) return;
        const svg = $("diagramSvg");
        const rect = svg.getBoundingClientRect();
        if(!rect.width || !rect.height) return;
        const dx = ev.clientX - view.lastClientX;
        const dy = ev.clientY - view.lastClientY;
        view.offsetX += dx * (GRAPH_BASE_VIEWBOX.width / rect.width);
        view.offsetY += dy * (GRAPH_BASE_VIEWBOX.height / rect.height);
        view.lastClientX = ev.clientX;
        view.lastClientY = ev.clientY;
        constrainGraphView();
        renderGraph();
      }

      function finishGraphPan(ev = null){
        const view = state.graphView;
        if(!view.isPanning) return;
        const pointerId = view.panPointerId;
        view.isPanning = false;
        view.panPointerId = null;
        const wrap = $("diagramWrap");
        wrap.classList.remove("is-panning");
        if(ev && pointerId !== null){
          try{ wrap.releasePointerCapture(pointerId); }catch(e){}
        }
      }

      function isDesktopLayout(){
        return window.innerWidth > 1180;
      }

      function syncThemeButton(){
        const btn = $("themeBtn");
        if(!btn) return;
        const label = state.theme === "light" ? t("theme.light") : t("theme.dark");
        btn.textContent = label;
        btn.title = state.theme === "light" ? t("theme.switchDark") : t("theme.switchLight");
      }

      function syncRunButtons(){
        const runStatus = String(state.status?.run_status || "idle");
        const stopRequested = !!state.status?.stop_requested;
        const busy = ["running", "stopping"].includes(runStatus);
        $("runBtn").textContent = t("action.run");
        $("runBtn").disabled = busy;
        $("uploadBtn").disabled = busy;
        $("stopBtn").disabled = !state.sessionId || runStatus === "success" || runStatus === "failed" || runStatus === "stopped" || state.stopRequestInFlight || (!busy && !stopRequested);
        $("stopBtn").textContent = (state.stopRequestInFlight || stopRequested || runStatus === "stopping") ? t("action.stopping") : t("action.stop");
        $("resetLayoutBtn").textContent = t("action.resetLayout");
        $("settingsBtn").textContent = t("action.settings");
      }

      function applyTheme(theme, persist = true){
        state.theme = theme === "light" ? "light" : "dark";
        document.body.dataset.theme = state.theme;
        syncThemeButton();
        if(persist){
          safeStorageSet(STORAGE_KEYS.theme, state.theme);
        }
      }

      function loadTheme(){
        const saved = safeStorageGet(STORAGE_KEYS.theme);
        if(saved === "light" || saved === "dark"){
          applyTheme(saved, false);
          return;
        }
        const prefersLight = window.matchMedia && window.matchMedia("(prefers-color-scheme: light)").matches;
        applyTheme(prefersLight ? "light" : "dark", false);
      }

      function sanitizeLayoutPrefs(rawPrefs, rect = null){
        const next = {
          ...DEFAULT_LAYOUT_PREFS,
          ...(rawPrefs || {}),
        };
        next.colLeftPct = Number(next.colLeftPct) || DEFAULT_LAYOUT_PREFS.colLeftPct;
        next.rowTopPct = Number(next.rowTopPct) || DEFAULT_LAYOUT_PREFS.rowTopPct;
        if(!rect){
          return next;
        }

        const layout = document.querySelector(".layout");
        const gutter = layout ? (parseFloat(getComputedStyle(layout).getPropertyValue("--gutter-size")) || 12) : 12;
        const minCol = (LAYOUT_LIMITS.left / rect.width) * 100;
        const maxCol = ((rect.width - gutter - LAYOUT_LIMITS.right) / rect.width) * 100;
        next.colLeftPct = clamp(next.colLeftPct, minCol, maxCol);

        const minTop = (LAYOUT_LIMITS.top / rect.height) * 100;
        const maxTop = ((rect.height - gutter - LAYOUT_LIMITS.bottom) / rect.height) * 100;
        next.rowTopPct = clamp(next.rowTopPct, minTop, maxTop);
        return next;
      }

      function applyLayoutPrefs(rawPrefs, persist = true){
        const layout = document.querySelector(".layout");
        if(!layout) return;
        const rect = isDesktopLayout() ? layout.getBoundingClientRect() : null;
        const next = sanitizeLayoutPrefs(rawPrefs, rect);
        state.layoutPrefs = next;
        layout.style.setProperty("--layout-col-left", `${next.colLeftPct}%`);
        layout.style.setProperty("--layout-row-top", `${next.rowTopPct}%`);
        if(persist){
          safeStorageSet(STORAGE_KEYS.layout, JSON.stringify(next));
        }
      }

      function loadLayoutPrefs(){
        const saved = safeStorageGet(STORAGE_KEYS.layout);
        if(!saved){
          applyLayoutPrefs(DEFAULT_LAYOUT_PREFS, false);
          return;
        }
        try{
          applyLayoutPrefs(JSON.parse(saved), false);
        }catch(e){
          applyLayoutPrefs(DEFAULT_LAYOUT_PREFS, false);
        }
      }

      function finishResize(persist = true){
        if(!state.activeResize) return;
        const gutter = document.querySelector(`[data-resize="${state.activeResize.type}"]`);
        if(gutter) gutter.classList.remove("dragging");
        state.activeResize = null;
        document.body.classList.remove("resizing");
        if(persist && state.layoutPrefs){
          safeStorageSet(STORAGE_KEYS.layout, JSON.stringify(state.layoutPrefs));
        }
      }

      function startResize(type, ev){
        if(!isDesktopLayout()) return;
        const layout = document.querySelector(".layout");
        if(!layout) return;
        const rect = layout.getBoundingClientRect();
        const gutter = parseFloat(getComputedStyle(layout).getPropertyValue("--gutter-size")) || 12;
        state.activeResize = { type, rect, gutter };
        document.body.classList.add("resizing");
        ev.currentTarget.classList.add("dragging");
        ev.preventDefault();
      }

      function handleResizePointerMove(ev){
        if(!state.activeResize) return;
        const { type, rect, gutter } = state.activeResize;
        const next = {
          ...(state.layoutPrefs || DEFAULT_LAYOUT_PREFS),
        };
        if(type === "col"){
          const leftPx = clamp(ev.clientX - rect.left, LAYOUT_LIMITS.left, rect.width - gutter - LAYOUT_LIMITS.right);
          next.colLeftPct = (leftPx / rect.width) * 100;
        }else if(type === "row-top"){
          const topPx = clamp(ev.clientY - rect.top, LAYOUT_LIMITS.top, rect.height - gutter - LAYOUT_LIMITS.bottom);
          next.rowTopPct = (topPx / rect.height) * 100;
        }
        applyLayoutPrefs(next, false);
      }

      function escapeHtml(value){
        return String(value ?? "")
          .replaceAll("&", "&amp;")
          .replaceAll("<", "&lt;")
          .replaceAll(">", "&gt;")
          .replaceAll('"', "&quot;");
      }

      function formatBytes(n){
        const value = Number(n || 0);
        if(!value) return "0 B";
        const units = ["B","KB","MB","GB"];
        let idx = 0;
        let cur = value;
        while(cur >= 1024 && idx < units.length - 1){
          cur /= 1024;
          idx += 1;
        }
        return `${cur.toFixed(cur >= 10 || idx === 0 ? 0 : 1)} ${units[idx]}`;
      }

      function formatIso(ts){
        if(!ts) return "-";
        return String(ts).replace("T", " ").replace("+00:00", "Z");
      }

      function statusTone(s){
        if(s === "success" || s === "passed") return "ok";
        if(s === "stopped" || s === "stopping" || s === "running") return "warn";
        if(s === "failed" || s === "verification_failed" || s === "conversion_failed") return "bad";
        return "";
      }

      function displayStatusLabel(status){
        const text = String(status || "idle");
        const key = `status.${text}`;
        const value = t(key);
        if(value !== key) return value;
        if(text === "not_run") return t("common.notRun");
        if(text === "passed") return t("common.passed");
        if(text === "failed") return t("common.failed");
        return text;
      }

      function normalizeFsPath(path){
        return String(path || "").replace(/\\/g, "/");
      }

      function dirnameOfPath(path){
        const clean = normalizeFsPath(path).replace(/\/+$/, "");
        const idx = clean.lastIndexOf("/");
        return idx > 0 ? clean.slice(0, idx) : "";
      }

      function lastItem(items){
        return Array.isArray(items) && items.length ? items[items.length - 1] : null;
      }

      function designArtifacts(){
        const artifacts = state.details?.design_session?.artifacts;
        return Array.isArray(artifacts) ? artifacts : [];
      }

      function latestTimelineTurn(){
        const timeline = Array.isArray(state.details?.timeline) ? state.details.timeline.slice() : [];
        if(!timeline.length) return null;
        timeline.sort((a, b) => (a.iteration || 0) - (b.iteration || 0));
        return lastItem(timeline);
      }

      function findLatestArtifactPath(predicates){
        const artifacts = designArtifacts();
        const checks = Array.isArray(predicates) ? predicates : [predicates];
        for(const predicate of checks){
          for(let idx = artifacts.length - 1; idx >= 0; idx -= 1){
            const item = artifacts[idx];
            if(item && item.path && predicate(item)){
              return String(item.path || "");
            }
          }
        }
        return "";
      }

      function deriveCapabilityContextFromDetails(){
        const latestTurn = latestTimelineTurn();
        const latestCode = state.capability.code;
        const workflowContext = state.details?.workflow_context || {};
        return {
          outputDir: String(workflowContext.output_dir || state.details?.run_dir || ""),
          verilogPath:
            (!workflowContext.verilog_path_stale ? String(workflowContext.selected_verilog_path || "") : "") ||
            findLatestArtifactPath([
              (item) => String(item.artifact_id || "") === "fixed_verilog_v2",
              (item) => normalizeFsPath(item.path || "").endsWith("/final_fixed.v"),
              (item) => String(item.kind || "") === "verilog",
              (item) => String(item.kind || "") === "rtl" && String(item.language || "") === "verilog",
            ]) || String(latestTurn?.verilog_file?.path || latestCode?.verilog_path || ""),
          propertySetPath:
            (!workflowContext.property_set_path_stale ? String(workflowContext.selected_property_set_path || "") : "") ||
            findLatestArtifactPath([
              (item) => String(item.artifact_id || "").startsWith("property_set"),
              (item) => String(item.kind || "") === "property",
            ]) || "",
          topModule: String(workflowContext.top_module || latestTurn?.module_name || latestCode?.result?.module_name || ""),
          currentMode: normalizeCapabilityMode(workflowContext.current_mode || state.capability.currentMode),
        };
      }

      function applyCapabilityContext(context, force = false){
        const cap = state.capability;
        const next = context || {};
        const mappings = [
          ["outputDir", "outputDirManual"],
          ["verilogPath", "verilogPathManual"],
          ["propertySetPath", "propertySetPathManual"],
          ["topModule", "topModuleManual"],
        ];
        for(const [field, manualFlag] of mappings){
          const value = String(next[field] || "");
          if(!value && !force) continue;
          if(force || !cap[manualFlag] || !cap[field]){
            cap[field] = value;
          }
        }
      }

      function syncCapabilityContextFromDetails(force = false){
        const derived = deriveCapabilityContextFromDetails();
        state.capability.currentMode = normalizeCapabilityMode(derived.currentMode || state.capability.currentMode);
        applyCapabilityContext(derived, force);
        syncCapabilityFields();
      }

      function syncCapabilityFields(){
        const fields = {
          phaseOutputDir: state.capability.outputDir || "",
          phaseVerilogPath: state.capability.verilogPath || "",
          phasePropertySetPath: state.capability.propertySetPath || "",
          phaseTopModule: state.capability.topModule || "",
        };
        for(const [id, value] of Object.entries(fields)){
          const el = $(id);
          if(!el) continue;
          if(document.activeElement !== el && el.value !== value){
            el.value = value;
          }
        }
      }

      function captureCapabilityField(id, field, manualFlag){
        const el = $(id);
        if(!el) return;
        state.capability[field] = el.value.trim();
        state.capability[manualFlag] = true;
        renderPhaseConsole();
        renderArtifacts();
      }

      function phaseBusyLabel(){
        const action = String(state.capability.busyAction || "");
        const labels = {
          code_generate: "code.generate",
          lint_analyze: "lint.analyze",
          lint_fix: "lint.fix",
          property_generate: "property.generate",
          property_validate: "property.validate",
        };
        return labels[action] || action || "";
      }

      function phaseActionsLocked(){
        const runStatus = String(state.status?.run_status || "idle");
        return !!state.capability.busyAction || ["running", "stopping"].includes(runStatus);
      }

      function previewMetaForPath(path, title){
        const runDir = normalizeFsPath(state.details?.run_dir || "");
        const absPath = normalizeFsPath(path);
        if(!state.sessionId || !runDir || !absPath) return null;
        const base = runDir.replace(/\/+$/, "");
        if(!absPath.startsWith(`${base}/`)) return null;
        const relativePath = absPath.slice(base.length + 1);
        const url = `/api/sessions/${state.sessionId}/file?path=${encodeURIComponent(relativePath)}`;
        return {
          url,
          title: title || relativePath,
          relativePath,
        };
      }

      function pathEntryHtml(label, path){
        const title = String(label || "artifact");
        const cleanPath = String(path || "");
        if(!cleanPath) return "";
        const preview = previewMetaForPath(cleanPath, title);
        if(preview){
          return `
            <a class="pathEntry is-link previewLink" href="${escapeHtml(preview.url)}" data-preview-url="${escapeHtml(preview.url)}" data-preview-title="${escapeHtml(preview.title)}" data-preview-path="${escapeHtml(preview.relativePath)}" target="_blank" rel="noreferrer">
              <span class="labelSmall">${escapeHtml(title)}</span>
              <span class="pathText">${escapeHtml(cleanPath)}</span>
            </a>
          `;
        }
        return `
          <div class="pathEntry">
            <span class="labelSmall">${escapeHtml(title)}</span>
            <span class="pathText">${escapeHtml(cleanPath)}</span>
          </div>
        `;
      }

      function summaryLineHtml(label, value, tone = ""){
        return `
          <div class="summaryLine">
            <span class="muted mono">${escapeHtml(label)}</span>
            <strong class="summaryValue ${escapeHtml(tone)}">${escapeHtml(value || "-")}</strong>
          </div>
        `;
      }

      function topStateClass(s){
        if(s === "running" || s === "stopping") return "state-running";
        if(s === "success") return "state-success";
        if(s === "stopped") return "state-stopped";
        if(s === "failed") return "state-failed";
        return "state-idle";
      }

      function apiPathForDetails(sessionId){
        return `/api/sessions/${sessionId}?view=details`;
      }

      function apiPathForStop(sessionId){
        return `/api/sessions/${sessionId}/stop`;
      }

      function fileExt(path){
        const clean = String(path || "").split("?")[0];
        const idx = clean.lastIndexOf(".");
        return idx >= 0 ? clean.slice(idx + 1).toLowerCase() : "";
      }

      function previewKind(path, contentType){
        const type = String(contentType || "").toLowerCase();
        const ext = fileExt(path);
        if(type.startsWith("image/")) return "image";
        if(type.includes("json") || ext === "json") return "json";
        if(type.includes("markdown") || ["md","markdown","mdx"].includes(ext)) return "markdown";
        if(type.startsWith("text/")) return "code";
        if(["scala","sc","v","sv","vh","txt","log","py","sh","yaml","yml","toml","cfg","conf","ini","csv","xml","html","js","ts","tsx","jsx","css"].includes(ext)) return "code";
        return "binary";
      }

      function normalizeEditorPanelMode(mode){
        return mode === "editor" ? "editor" : "status";
      }

      function activeEditorTab(){
        return state.editor.tabs.find((tab) => tab.id === state.editor.activeTabId) || null;
      }

      function editorStructuredUrl(url){
        const text = String(url || "");
        if(!text) return "";
        return text.includes("?") ? `${text}&format=json` : `${text}?format=json`;
      }

      function normalizeRevision(revision){
        if(!revision || typeof revision !== "object") return { mtime_ns: 0, sha256: "" };
        return {
          mtime_ns: Number(revision.mtime_ns || 0) || 0,
          sha256: String(revision.sha256 || ""),
        };
      }

      function revisionsEqual(a, b){
        const ra = normalizeRevision(a);
        const rb = normalizeRevision(b);
        return ra.mtime_ns === rb.mtime_ns && ra.sha256 === rb.sha256;
      }

      function revisionText(revision){
        const rev = normalizeRevision(revision);
        if(!rev.mtime_ns && !rev.sha256) return "-";
        const hash = rev.sha256 ? rev.sha256.slice(0, 8) : "nohash";
        return `${rev.mtime_ns}:${hash}`;
      }

      function editorTabTitle(path, fallback = ""){
        const clean = String(path || fallback || t("editor.tab.untitled"));
        const parts = clean.split("/");
        return parts[parts.length - 1] || clean;
      }

      function isTabDirty(tab){
        return !!tab && String(tab.content || "") !== String(tab.savedContent || "");
      }

      function markTabDirty(tab){
        if(!tab) return;
        tab.dirty = isTabDirty(tab);
      }

      function hasDirtyTabs(){
        return (state.editor.tabs || []).some((tab) => isTabDirty(tab));
      }

      function pushHistoryState(tab, value){
        if(!tab || state.editor.applyingHistory) return;
        const text = String(value ?? "");
        const history = Array.isArray(tab.history) ? tab.history.slice(0, (tab.historyIndex || 0) + 1) : [];
        if(history.length && history[history.length - 1] === text) return;
        history.push(text);
        if(history.length > 200){
          history.shift();
        }
        tab.history = history;
        tab.historyIndex = history.length - 1;
      }

      function createEditorTab(meta, payload){
        const content = String(payload.content || "");
        return {
          id: `tab-${state.editor.nextTabSeq++}`,
          path: String(payload.path || meta.relativePath || meta.path || ""),
          title: editorTabTitle(payload.path || meta.relativePath || meta.path, meta.title),
          url: String(meta.url || ""),
          rawUrl: String(meta.rawUrl || meta.url || ""),
          content,
          savedContent: content,
          contentType: String(payload.content_type || "text/plain; charset=utf-8"),
          isText: !!payload.is_text,
          revision: normalizeRevision(payload.revision),
          serverRevision: normalizeRevision(payload.revision),
          serverContent: content,
          dirty: false,
          conflict: false,
          saveState: "idle",
          history: [content],
          historyIndex: 0,
          conflictMeta: null,
          lastSearchIndex: 0,
        };
      }

      function updateStatusPanelToggle(){
        const panelMode = normalizeEditorPanelMode(state.editor.panelMode);
        for(const btn of document.querySelectorAll(".statusPanelToggleBtn[data-status-panel]")){
          const active = (btn.dataset.statusPanel || "status") === panelMode;
          btn.classList.toggle("active", active);
          btn.setAttribute("aria-selected", active ? "true" : "false");
        }
        $("statusModePanel").classList.toggle("active", panelMode === "status");
        $("statusModePanel").setAttribute("aria-hidden", panelMode === "status" ? "false" : "true");
        $("editorModePanel").classList.toggle("active", panelMode === "editor");
        $("editorModePanel").setAttribute("aria-hidden", panelMode === "editor" ? "false" : "true");
      }

      function confirmDirtyLeave(){
        const tab = activeEditorTab();
        if(!tab || !isTabDirty(tab)) return true;
        return window.confirm(t("editor.alert.unsaved"));
      }

      function setEditorPanelMode(mode, { force = false } = {}){
        const next = normalizeEditorPanelMode(mode);
        if(next === state.editor.panelMode) return true;
        if(!force && next === "status" && hasDirtyTabs() && !window.confirm(t("editor.alert.unsaved"))){
          return false;
        }
        state.editor.panelMode = next;
        updateStatusPanelToggle();
        renderEditorPanel();
        return true;
      }

      function closeEditorTab(tabId){
        const tabs = state.editor.tabs || [];
        const tab = tabs.find((item) => item.id === tabId);
        if(!tab) return;
        if(isTabDirty(tab) && !window.confirm(t("editor.alert.unsaved"))){
          return;
        }
        state.editor.tabs = tabs.filter((item) => item.id !== tabId);
        if(state.editor.activeTabId === tabId){
          state.editor.activeTabId = state.editor.tabs[0]?.id || null;
        }
        renderEditorPanel();
      }

      function activateEditorTab(tabId, { force = false } = {}){
        if(tabId === state.editor.activeTabId) return true;
        if(!force && !confirmDirtyLeave()){
          return false;
        }
        state.editor.activeTabId = tabId;
        renderEditorPanel();
        return true;
      }

      function editorSummaryPills(){
        const st = state.status || {};
        const tab = activeEditorTab();
        return [
          [t("editor.summary.run"), t(`status.${st.run_status || "idle"}`)],
          [t("editor.summary.stage"), st.active_stage || t("status.idle")],
          [t("editor.summary.turn"), `${st.current_iteration || 0}/${st.max_iterations || 0}`],
          [t("editor.summary.path"), tab ? trimText(tab.path, 36) : "-"],
        ].map(([label, value]) => `<div class="editorStat"><span class="muted mono">${escapeHtml(label)}</span><strong>${escapeHtml(value)}</strong></div>`).join("");
      }

      function editorConflictHtml(tab){
        if(!tab || !tab.conflict) return "";
        const serverRevision = revisionText(tab.serverRevision);
        return `
          <div><strong>${escapeHtml(t("editor.status.conflict"))}</strong><br/>${escapeHtml(t("editor.status.conflictActions"))}</div>
          <div class="editorActions" style="margin-top:8px;">
            <button type="button" class="tinyBtn" data-editor-action="reload-server">${escapeHtml(t("editor.banner.reloadServer"))}</button>
            <button type="button" class="tinyBtn active" data-editor-action="force-save">${escapeHtml(t("editor.banner.forceSave"))}</button>
            <button type="button" class="tinyBtn" data-editor-action="dismiss-conflict">${escapeHtml(t("editor.banner.dismiss"))}</button>
          </div>
          <div class="muted mono" style="margin-top:8px;">server=${escapeHtml(serverRevision)}</div>
        `;
      }

      function escapeRegExp(text){
        return String(text || "").replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
      }

      function highlightedEditorHtml(text, path){
        const source = String(text || "");
        const ext = fileExt(path);
        if(["v", "sv", "vh"].includes(ext)){
          return escapeHtml(source)
            .replace(/(\/\/.*)$/gm, '<span class="editorToken-comment">$1</span>')
            .replace(/("([^"\\\\]|\\\\.)*")/g, '<span class="editorToken-string">$1</span>')
            .replace(/\b(module|endmodule|input|output|wire|reg|logic|assign|always|begin|end|if|else|case|endcase|for|generate|endgenerate|parameter|localparam)\b/g, '<span class="editorToken-keyword">$1</span>')
            .replace(/\b([0-9]+(?:\'[bhd][0-9a-fA-F_xzXZ]+)?)\b/g, '<span class="editorToken-number">$1</span>');
        }
        if(["scala", "sc"].includes(ext)){
          return escapeHtml(source)
            .replace(/(\/\/.*)$/gm, '<span class="editorToken-comment">$1</span>')
            .replace(/("([^"\\\\]|\\\\.)*")/g, '<span class="editorToken-string">$1</span>')
            .replace(/\b(class|object|trait|def|val|var|if|else|match|case|for|yield|import|package|extends|with|new|override|implicit|sealed|final)\b/g, '<span class="editorToken-keyword">$1</span>')
            .replace(/\b(Int|Long|Boolean|String|Unit|Seq|Option|Either)\b/g, '<span class="editorToken-type">$1</span>')
            .replace(/\b\d+\b/g, '<span class="editorToken-number">$1</span>');
        }
        return escapeHtml(source);
      }

      function renderEditorPanel(){
        updateStatusPanelToggle();
        $("editorRunSummary").innerHTML = editorSummaryPills();
        const tab = activeEditorTab();
        const tabStrip = $("editorTabStrip");
        tabStrip.innerHTML = (state.editor.tabs || []).map((item) => `
          <button type="button" class="editorTab ${item.id === state.editor.activeTabId ? "active" : ""}" data-editor-tab="${escapeHtml(item.id)}">
            <span class="editorTabName">${escapeHtml(item.title)}</span>
            <span class="editorTabMeta">${escapeHtml(item.conflict ? t("editor.conflict") : (isTabDirty(item) ? t("editor.dirty") : revisionText(item.revision)))}</span>
            <span class="editorTabClose" data-editor-close="${escapeHtml(item.id)}">×</span>
          </button>
        `).join("");

        const hasTab = !!tab;
        $("editorEmptyState").hidden = hasTab;
        $("editorWorkbench").hidden = !hasTab;
        $("editorConflictBanner").hidden = !(tab && tab.conflict);
        $("editorConflictBanner").innerHTML = tab && tab.conflict ? editorConflictHtml(tab) : "";
        $("editorMetaBar").style.display = hasTab ? "flex" : "none";
        $("editorFileMeta").textContent = hasTab ? `${tab.path} · ${revisionText(tab.revision)}` : t("editor.noFile");
        $("editorDirtyState").textContent = !hasTab ? t("editor.clean") : (tab.conflict ? t("editor.conflict") : (isTabDirty(tab) ? t("editor.dirty") : t("editor.clean")));
        $("editorDirtyState").className = `editorDirtyState${tab && tab.conflict ? " is-conflict" : (hasTab && isTabDirty(tab) ? " is-dirty" : "")}`;
        $("editorSaveBtn").disabled = !hasTab;
        $("editorReloadBtn").disabled = !hasTab;
        $("editorFindBtn").disabled = !hasTab;
        $("editorReplaceBtn").disabled = !hasTab;
        $("editorUndoBtn").disabled = !(hasTab && tab.historyIndex > 0);
        $("editorRedoBtn").disabled = !(hasTab && tab.historyIndex < (tab.history?.length || 0) - 1);

        if(!hasTab) return;
        const textarea = $("editorTextarea");
        const highlight = $("editorHighlight");
        if(state.editor.syncingTextarea || document.activeElement !== textarea){
          textarea.value = tab.content;
        }
        state.editor.syncingTextarea = false;
        highlight.innerHTML = highlightedEditorHtml(tab.content, tab.path) + "\n";
      }

      async function fetchEditorPayload(rawUrl){
        const res = await fetch(editorStructuredUrl(rawUrl), { cache: "no-store" });
        const text = await res.text();
        let payload = {};
        try{
          payload = text ? JSON.parse(text) : {};
        }catch(e){
          payload = { error: text || `HTTP ${res.status}` };
        }
        if(!res.ok){
          const err = new Error(payload.error || `HTTP ${res.status}`);
          err.payload = payload;
          err.status = res.status;
          throw err;
        }
        return payload;
      }

      async function openWorkspaceFile(rawUrl, title, path){
        const guessedKind = previewKind(path, "");
        if(guessedKind === "image"){
          return openPreview(rawUrl, title, path);
        }
        try{
          const payload = await fetchEditorPayload(rawUrl);
          if(!payload.is_text){
            if(guessedKind === "binary" || guessedKind === "image"){
              return openPreview(rawUrl, title, path);
            }
            alert(t("editor.alert.binary"));
            return openPreview(rawUrl, title, path);
          }
          const normalizedPath = String(payload.path || path || title || "");
          let tab = (state.editor.tabs || []).find((item) => item.path === normalizedPath);
          if(!tab){
            tab = createEditorTab({ rawUrl, url: editorStructuredUrl(rawUrl), relativePath: normalizedPath, title }, payload);
            state.editor.tabs.push(tab);
          }else if(!isTabDirty(tab)){
            tab.content = String(payload.content || "");
            tab.savedContent = tab.content;
            tab.serverContent = tab.content;
            tab.revision = normalizeRevision(payload.revision);
            tab.serverRevision = normalizeRevision(payload.revision);
            tab.conflict = false;
          }
          if(tab.id !== state.editor.activeTabId && !confirmDirtyLeave()){
            return;
          }
          state.editor.activeTabId = tab.id;
          setEditorPanelMode("editor", { force: true });
          renderEditorPanel();
        }catch(e){
          return openPreview(rawUrl, title, path);
        }
      }

      async function saveEditorTab(tab, { force = false } = {}){
        if(!tab) throw new Error(t("editor.alert.noActiveTab"));
        const body = {
          path: tab.path,
          content: tab.content,
          expected_revision: tab.revision,
          force,
        };
        tab.saveState = "saving";
        renderEditorPanel();
        try{
          const data = await apiJson("PUT", `/api/sessions/${state.sessionId}/file`, body);
          tab.revision = normalizeRevision(data.revision);
          tab.serverRevision = normalizeRevision(data.revision);
          tab.savedContent = tab.content;
          tab.serverContent = tab.content;
          tab.conflict = false;
          tab.conflictMeta = null;
          tab.saveState = "saved";
          markTabDirty(tab);
          renderEditorPanel();
          return data;
        }catch(err){
          tab.saveState = "error";
          if(err && /stale_revision/.test(String(err.message || ""))){
            tab.conflict = true;
            tab.conflictMeta = err.payload || null;
            if(err.payload){
              tab.serverRevision = normalizeRevision(err.payload.revision);
              tab.serverContent = String(err.payload.server_content || tab.serverContent || "");
            }
            renderEditorPanel();
            throw new Error(t("editor.alert.outdated"));
          }
          renderEditorPanel();
          throw err;
        }
      }

      async function refreshEditorTabFromServer(tab, { allowDirty = false } = {}){
        if(!tab) return null;
        const payload = await fetchEditorPayload(tab.rawUrl || tab.url || "");
        const nextRevision = normalizeRevision(payload.revision);
        if(revisionsEqual(tab.serverRevision, nextRevision)){
          return payload;
        }
        if(isTabDirty(tab) && !allowDirty){
          tab.conflict = true;
          tab.conflictMeta = payload;
          tab.serverRevision = nextRevision;
          tab.serverContent = String(payload.content || "");
          renderEditorPanel();
          return payload;
        }
        tab.content = String(payload.content || "");
        tab.savedContent = tab.content;
        tab.serverContent = tab.content;
        tab.revision = nextRevision;
        tab.serverRevision = nextRevision;
        tab.conflict = false;
        tab.conflictMeta = null;
        tab.history = [tab.content];
        tab.historyIndex = 0;
        markTabDirty(tab);
        state.editor.syncingTextarea = true;
        renderEditorPanel();
        return payload;
      }

      async function checkEditorTabsForExternalChanges(){
        const tabs = state.editor.tabs || [];
        for(const tab of tabs){
          try{
            await refreshEditorTabFromServer(tab);
          }catch(e){
          }
        }
      }

      function syncActiveTabFromTextarea(){
        const tab = activeEditorTab();
        const textarea = $("editorTextarea");
        if(!tab || !textarea) return;
        tab.content = textarea.value;
        markTabDirty(tab);
        pushHistoryState(tab, tab.content);
        $("editorHighlight").innerHTML = highlightedEditorHtml(tab.content, tab.path) + "\n";
        renderEditorPanel();
      }

      function setActiveTabContent(content, { fromHistory = false } = {}){
        const tab = activeEditorTab();
        const textarea = $("editorTextarea");
        if(!tab || !textarea) return;
        state.editor.syncingTextarea = true;
        state.editor.applyingHistory = fromHistory;
        tab.content = String(content ?? "");
        markTabDirty(tab);
        textarea.value = tab.content;
        $("editorHighlight").innerHTML = highlightedEditorHtml(tab.content, tab.path) + "\n";
        if(!fromHistory){
          pushHistoryState(tab, tab.content);
        }
        state.editor.applyingHistory = false;
        state.editor.syncingTextarea = false;
        renderEditorPanel();
      }

      function editorUndo(){
        const tab = activeEditorTab();
        if(!tab || !Array.isArray(tab.history) || tab.historyIndex <= 0) return;
        tab.historyIndex -= 1;
        setActiveTabContent(tab.history[tab.historyIndex], { fromHistory: true });
      }

      function editorRedo(){
        const tab = activeEditorTab();
        if(!tab || !Array.isArray(tab.history) || tab.historyIndex >= tab.history.length - 1) return;
        tab.historyIndex += 1;
        setActiveTabContent(tab.history[tab.historyIndex], { fromHistory: true });
      }

      function openEditorSearch(mode = "find"){
        state.editor.searchVisible = true;
        state.editor.searchMode = mode;
        $("editorSearchBar").hidden = false;
        $("editorReplaceInput").style.display = mode === "replace" ? "" : "none";
        $("editorReplaceOneBtn").style.display = mode === "replace" ? "" : "none";
        $("editorReplaceAllBtn").style.display = mode === "replace" ? "" : "none";
        $("editorSearchInput").focus();
      }

      function closeEditorSearch(){
        state.editor.searchVisible = false;
        $("editorSearchBar").hidden = true;
      }

      function findInActiveTab({ replace = false, replaceAll = false } = {}){
        const tab = activeEditorTab();
        const textarea = $("editorTextarea");
        if(!tab || !textarea) return;
        const query = $("editorSearchInput").value;
        const replacement = $("editorReplaceInput").value;
        if(!query){
          alert(t("editor.alert.searchMissing"));
          return;
        }
        if(replaceAll){
          const regex = new RegExp(escapeRegExp(query), "g");
          setActiveTabContent(tab.content.replace(regex, replacement));
          return;
        }
        const start = textarea.selectionEnd || tab.lastSearchIndex || 0;
        const idx = tab.content.indexOf(query, start);
        const nextIndex = idx >= 0 ? idx : tab.content.indexOf(query, 0);
        if(nextIndex < 0){
          alert(t("editor.alert.notFound"));
          return;
        }
        textarea.focus();
        textarea.setSelectionRange(nextIndex, nextIndex + query.length);
        tab.lastSearchIndex = nextIndex + query.length;
        if(replace){
          textarea.setRangeText(replacement, nextIndex, nextIndex + query.length, "end");
          syncActiveTabFromTextarea();
          textarea.setSelectionRange(nextIndex, nextIndex + replacement.length);
        }
      }

      function formatInlineMarkdown(text){
        let html = escapeHtml(text);
        html = html.replace(/`([^`]+)`/g, "<code>$1</code>");
        html = html.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
        html = html.replace(/\*([^*]+)\*/g, "<em>$1</em>");
        return html;
      }

      function markdownToHtml(text){
        const lines = String(text || "").replace(/\r\n/g, "\n").split("\n");
        const out = [];
        let paragraph = [];
        let listType = "";
        let listItems = [];
        let inCode = false;
        let codeLines = [];

        function flushParagraph(){
          if(!paragraph.length) return;
          out.push(`<p>${formatInlineMarkdown(paragraph.join(" "))}</p>`);
          paragraph = [];
        }

        function flushList(){
          if(!listType || !listItems.length) return;
          out.push(`<${listType}>${listItems.map((item) => `<li>${formatInlineMarkdown(item)}</li>`).join("")}</${listType}>`);
          listType = "";
          listItems = [];
        }

        function flushCode(){
          if(!inCode) return;
          out.push(`<pre><code>${escapeHtml(codeLines.join("\n"))}</code></pre>`);
          inCode = false;
          codeLines = [];
        }

        for(const line of lines){
          const codeFence = line.match(/^```/);
          if(codeFence){
            flushParagraph();
            flushList();
            if(inCode){
              flushCode();
            }else{
              inCode = true;
              codeLines = [];
            }
            continue;
          }

          if(inCode){
            codeLines.push(line);
            continue;
          }

          if(!line.trim()){
            flushParagraph();
            flushList();
            continue;
          }

          const heading = line.match(/^(#{1,4})\s+(.+)$/);
          if(heading){
            flushParagraph();
            flushList();
            out.push(`<h${heading[1].length}>${formatInlineMarkdown(heading[2])}</h${heading[1].length}>`);
            continue;
          }

          const bullet = line.match(/^[-*]\s+(.+)$/);
          if(bullet){
            flushParagraph();
            if(listType && listType !== "ul") flushList();
            listType = "ul";
            listItems.push(bullet[1]);
            continue;
          }

          const ordered = line.match(/^\d+\.\s+(.+)$/);
          if(ordered){
            flushParagraph();
            if(listType && listType !== "ol") flushList();
            listType = "ol";
            listItems.push(ordered[1]);
            continue;
          }

          const quote = line.match(/^>\s+(.+)$/);
          if(quote){
            flushParagraph();
            flushList();
            out.push(`<blockquote>${formatInlineMarkdown(quote[1])}</blockquote>`);
            continue;
          }

          paragraph.push(line.trim());
        }

        flushParagraph();
        flushList();
        flushCode();
        if(!out.length){
          return `<pre class="plainDoc">${escapeHtml(text || "")}</pre>`;
        }
        return `<div class="mdDoc">${out.join("")}</div>`;
      }

      function previewContentHtml(kind, text){
        if(kind === "json"){
          try{
            const pretty = JSON.stringify(JSON.parse(text), null, 2);
            return `<pre class="jsonDoc">${escapeHtml(pretty)}</pre>`;
          }catch(e){
            return `<pre class="jsonDoc">${escapeHtml(text)}</pre>`;
          }
        }
        if(kind === "markdown"){
          return markdownToHtml(text);
        }
        return `<pre class="codeDoc">${escapeHtml(text)}</pre>`;
      }

      function releasePreviewObjectUrl(){
        if(state.previewObjectUrl){
          URL.revokeObjectURL(state.previewObjectUrl);
          state.previewObjectUrl = null;
        }
      }

      function setPreviewOpen(open){
        $("previewBackdrop").classList.toggle("open", open);
        $("previewBackdrop").setAttribute("aria-hidden", open ? "false" : "true");
        $("previewDrawer").classList.toggle("open", open);
        $("previewDrawer").setAttribute("aria-hidden", open ? "false" : "true");
      }

      function setPreviewHeader({title, path, facts, url}){
        $("previewTitle").textContent = title || t("preview.title");
        $("previewTitle").title = title || t("preview.title");
        $("previewPath").textContent = path || "-";
        $("previewPath").title = path || "-";
        $("previewFacts").textContent = facts || "-";
        $("previewOpenTabBtn").href = url || "#";
      }

      function setPreviewBodyHtml(inner){
        $("previewBody").innerHTML = `<div class="previewDoc"><div class="previewDocInner">${inner}</div></div>`;
      }

      function closePreview(){
        state.previewSeq += 1;
        releasePreviewObjectUrl();
        setPreviewOpen(false);
      }

      async function openPreview(url, title, path){
        if(!url) return;
        closeDrawer();
        releasePreviewObjectUrl();
        const seq = ++state.previewSeq;
        setPreviewHeader({
          title: title || t("preview.title"),
          path: path || "-",
          facts: t("preview.facts.loading"),
          url,
        });
        $("previewBody").innerHTML = `<div class="previewEmpty">${t("preview.loading")}</div>`;
        setPreviewOpen(true);

        try{
          const res = await fetch(url, { cache: "no-store" });
          if(!res.ok){
            throw new Error(`HTTP ${res.status}`);
          }
          if(seq !== state.previewSeq) return;
          const contentType = res.headers.get("content-type") || "application/octet-stream";
          const kind = previewKind(path, contentType);

          if(kind === "image"){
            const blob = await res.blob();
            if(seq !== state.previewSeq) return;
            state.previewObjectUrl = URL.createObjectURL(blob);
            setPreviewHeader({
              title: title || t("preview.imageTitle"),
              path: path || "-",
              facts: `${contentType} · ${formatBytes(blob.size)}`,
              url,
            });
            setPreviewBodyHtml(`
              <div class="previewImageWrap">
                <img class="previewImage" src="${escapeHtml(state.previewObjectUrl)}" alt="${escapeHtml(path || title || "preview")}" />
              </div>
            `);
            return;
          }

          if(kind === "binary"){
            const blob = await res.blob();
            if(seq !== state.previewSeq) return;
            setPreviewHeader({
              title: title || t("preview.binaryTitle"),
              path: path || "-",
              facts: `${contentType} · ${formatBytes(blob.size)}`,
              url,
            });
            $("previewBody").innerHTML = `<div class="previewEmpty">${t("preview.binary")}</div>`;
            return;
          }

          const text = await res.text();
          if(seq !== state.previewSeq) return;
          const size = formatBytes(new Blob([text]).size);
          setPreviewHeader({
            title: title || t("preview.title"),
            path: path || "-",
            facts: `${contentType} · ${size}`,
            url,
          });
          setPreviewBodyHtml(previewContentHtml(kind, text));
        }catch(e){
          if(seq !== state.previewSeq) return;
          setPreviewHeader({
            title: title || t("preview.title"),
            path: path || "-",
            facts: t("preview.facts.failed"),
            url,
          });
          $("previewBody").innerHTML = `<div class="previewEmpty">${t("preview.failed")}<br/><span class="mono">${escapeHtml(e.message || "unknown error")}</span></div>`;
        }
      }

      function detailsSignature(details){
        return JSON.stringify({
          run_dir: details?.run_dir || "",
          design_session: details?.design_session || null,
          timeline: details?.timeline || [],
          artifacts: details?.artifacts || [],
          handoff_summary: details?.handoff_summary || null,
          run_manifest: details?.run_manifest || null,
        });
      }

      function isNearBottom(el, threshold = 28){
        if(!el) return true;
        return (el.scrollHeight - el.scrollTop - el.clientHeight) <= threshold;
      }

      function preservePaneScroll(el, renderFn){
        if(!el){
          renderFn();
          return;
        }
        const pinnedBottom = isNearBottom(el);
        const top = el.scrollTop;
        renderFn();
        if(pinnedBottom){
          el.scrollTop = el.scrollHeight;
          return;
        }
        el.scrollTop = Math.min(top, Math.max(0, el.scrollHeight - el.clientHeight));
      }

      function syncFollowLogButton(){
        const btn = $("followLogBtn");
        if(!btn) return;
        btn.hidden = state.secondaryView !== "logs";
        btn.textContent = state.followLog ? t("dock.follow.on") : t("dock.follow.off");
        btn.classList.toggle("active", state.followLog);
      }

      function dockCounts(){
        const details = state.details || {};
        return {
          assist: labelForCapabilityMode(state.capability.currentMode || details.workflow_context?.current_mode),
          timeline: String(Array.isArray(details.timeline) ? details.timeline.length : 0),
          artifacts: String(Array.isArray(details.artifacts) ? details.artifacts.length : 0),
          logs: String(Array.isArray(state.logs) ? state.logs.length : 0),
          raqmcp: String(Array.isArray(state.ragMCPHistory) ? state.ragMCPHistory.length : 0),
        };
      }

      function renderSecondaryDock(){
        const view = normalizeSecondaryView(state.secondaryView);
        state.secondaryView = view;
        const counts = dockCounts();
        const labels = {
          assist: t("dock.assist"),
          timeline: t("dock.timeline"),
          artifacts: t("dock.artifacts"),
          logs: t("dock.logs"),
          raqmcp: t("dock.ragmcp"),
        };
        for(const btn of document.querySelectorAll(".dockTab[data-dock-view]")){
          const dockView = btn.dataset.dockView || "assist";
          const baseLabel = labels[dockView] || btn.dataset.label || btn.textContent.trim();
          btn.dataset.label = baseLabel;
          btn.classList.toggle("active", dockView === view);
          btn.setAttribute("aria-selected", dockView === view ? "true" : "false");
          btn.innerHTML = `${escapeHtml(baseLabel)}<span class="dockTabCount">${escapeHtml(counts[dockView] || "0")}</span>`;
        }
        for(const panel of document.querySelectorAll(".dockPanel[data-dock-panel]")){
          const active = panel.dataset.dockPanel === view;
          panel.classList.toggle("active", active);
          panel.setAttribute("aria-hidden", active ? "false" : "true");
        }
        const subtitle = {
          assist: t("dock.subtitle.assist"),
          timeline: t("dock.subtitle.timeline"),
          artifacts: t("dock.subtitle.artifacts"),
          logs: t("dock.subtitle.logs"),
          raqmcp: t("dock.subtitle.ragmcp"),
        };
        $("dockSubtitle").textContent = subtitle[view] || subtitle.assist;
        syncFollowLogButton();
      }

      function pushRAGMCPRetrieval(entry){
        if(!Array.isArray(state.ragMCPHistory)) state.ragMCPHistory = [];
        state.ragMCPHistory.push({
          ts: Date.now(),
          topic: String(entry.topic || ""),
          library: String(entry.library || ""),
          ok: !!entry.ok,
          protocol: String(entry.protocol || ""),
          endpoint: String(entry.endpoint || ""),
          message: String(entry.message || ""),
          hasSnippets: !!entry.hasSnippets,
        });
        if(state.ragMCPHistory.length > 200) state.ragMCPHistory = state.ragMCPHistory.slice(-150);
      }

      function renderRAGMCPLog(){
        const box = $("ragMCPLogBox");
        if(!box) return;
        const history = state.ragMCPHistory || [];
        if(!history.length){
          box.innerHTML = `<div class="emptyState" id="ragMCPEmpty">${t("dock.ragmcp.empty")}</div>`;
          return;
        }
        const items = history.slice().reverse();
        box.innerHTML = items.map((entry) => {
          const time = new Date(entry.ts).toLocaleTimeString();
          const statusIcon = entry.ok ? "✓" : "✕";
          const statusColor = entry.ok ? "var(--ok)" : "var(--bad)";
          return `<div class="ragMCPRetrievalEntry">
            <div class="retrievalHead">
              <span class="retrievalTopic">${escapeHtml(entry.topic)}</span>
              <span class="retrievalMeta">${escapeHtml(time)} · <span style="color:${statusColor}">${statusIcon}</span> ${escapeHtml(entry.protocol)}</span>
            </div>
            <div class="retrievalMeta">${t("ragMCP.status.library") || "Library"}: ${escapeHtml(entry.library)} · Endpoint: ${escapeHtml(entry.endpoint || "-")}</div>
            <div class="retrievalPreview">${escapeHtml(entry.message || "")}</div>
          </div>`;
        }).join("");
      }

      function renderLogs(){
        const logBox = $("logBox");
        if(!logBox) return;
        if(!state.logs.length){
          logBox.innerHTML = `<div class="emptyState">${t("dock.logs.empty")}</div>`;
          return;
        }
        logBox.innerHTML = state.logs.map((line) => `<div class="logLine">${escapeHtml(line)}</div>`).join("");
        if(state.followLog){
          logBox.scrollTop = logBox.scrollHeight;
        }
      }

      function iconForRunStatus(s){
        if(s === "running") return "⟳";
        if(s === "stopping") return "◴";
        if(s === "success") return "✓";
        if(s === "stopped") return "■";
        if(s === "failed") return "✕";
        return "…";
      }

      function rowsFromStatus(st){
        return [
          [t("status.label.runId"), `${st.run_id||"-"}`],
          [t("status.label.agent"), st.current_agent||"-"],
          [t("status.label.prompt"), `${st.current_prompt||0}/${st.prompt_count||1}`],
          [t("status.label.output"), st.output_dir||"-"],
          [t("status.label.step"), st.current_step||t("status.idle")],
        ];
      }

      function statusHighlights(st){
        const syntax = st.verilator_syntax ? "ON" : "OFF";
        const sim = st.verilator_simulation ? "ON" : "OFF";
        return [
          [t("status.label.agent"), st.current_agent || "-", ""],
          [t("status.label.output"), trimText(st.output_dir || "-", 32), ""],
          [t("status.label.verify"), `S ${syntax} · V ${sim}`, (st.verilator_syntax || st.verilator_simulation) ? "ok" : ""],
        ];
      }

      function statusMetaDetails(st){
        const mcp = (st.mcp_ok === null || st.mcp_ok === undefined) ? "…" : (st.mcp_ok ? "✓" : "✕");
        return [
          [t("status.label.ragMCP"), `${mcp} ${st.mcp_protocol||"-"}`],
          [t("status.label.stop"), st.stop_requested ? (st.stop_message || "Requested") : "-"],
          [t("status.label.error"), st.last_error || "-"],
          [t("status.label.ragMCPMsg"), st.mcp_message || "-"],
        ];
      }

      function renderRAGMCPStatus(){
        const st = state.status || {};
        const card = $("ragMCPCard");
        if(!card) return;

        const ok = st.mcp_ok;
        const protocol = st.mcp_protocol || "local";
        const endpoint = st.mcp_endpoint || "-";
        const message = st.mcp_message || "-";

        const envVars = state._allEnvVars || {};
        const libraryName = envVars["RAG_MCP_LIBRARY"] || "spinalhdl";

        let stateClass, stateLabel;
        if(protocol === "local" && (!endpoint || endpoint === "-")){
          stateClass = "state-idle";
          stateLabel = t("ragMCP.status.notConfigured");
        } else if(ok === true){
          stateClass = "state-ok";
          stateLabel = t("ragMCP.status.connected");
        } else if(ok === false){
          stateClass = "state-bad";
          stateLabel = t("ragMCP.status.disconnected");
        } else {
          stateClass = "state-idle";
          stateLabel = "…";
        }

        const light = $("ragMCPStatusLight");
        if(light){
          light.className = `ragMCPStatusLight ${stateClass}`;
          light.title = stateLabel;
        }
        const cardTitle = $("ragMCPCardTitle");
        if(cardTitle) cardTitle.textContent = t("ragMCP.status.title");
        const cardSubtitle = $("ragMCPCardSubtitle");
        if(cardSubtitle) cardSubtitle.textContent = (t("ragMCP.status.library") || "Library") + ": " + libraryName;
        const protocolLabel = $("ragMCPProtocolLabel");
        if(protocolLabel) protocolLabel.textContent = t("ragMCP.status.protocol");
        const endpointLabel = $("ragMCPEndpointLabel");
        if(endpointLabel) endpointLabel.textContent = t("ragMCP.status.endpoint");
        const messageLabel = $("ragMCPMessageLabel");
        if(messageLabel) messageLabel.textContent = t("ragMCP.status.message");
        const protocolEl = $("ragMCPProtocol");
        if(protocolEl) protocolEl.textContent = protocol;
        const endpointEl = $("ragMCPEndpoint");
        if(endpointEl) endpointEl.textContent = endpoint;
        const messageEl = $("ragMCPMessage");
        if(messageEl) messageEl.textContent = message;
        card.hidden = !state.ragMCPEnabled;
      }

      function renderStatus(){
        const st = state.status || {};
        const details = state.details || {};
        const workflow = details.run_manifest?.workflow || details.run_session?.workflow || {};
        const workflowSettings = workflow.settings || {};
        const panelMode = normalizeEditorPanelMode(state.editor.panelMode);
        const activeMode = normalizeCapabilityMode(state.capability.currentMode || details.workflow_context?.current_mode);
        const activeModeLabel = labelForCapabilityMode(activeMode);
        const activeModeTone = toneForCapabilityMode(activeMode);
        const displayRunStatus = t(`status.${st.run_status || "idle"}`);
        document.body.dataset.activeMode = activeMode;
        if(st.run_status === "stopped" || !st.stop_requested){
          state.stopRequestInFlight = false;
        }
        $("runState").textContent = displayRunStatus;
        $("runStateTop").textContent = displayRunStatus;
        $("runStateLight").className = `statusLight ${topStateClass(st.run_status || "idle")}`;
        $("runStatusTitle").textContent = panelMode === "editor" ? t("editor.mode.editor") : t("status.title");
        $("runStatusSubtitle").textContent = panelMode === "editor"
          ? t("status.subtitle")
          : t("status.subtitle");
        $("stepText").textContent = st.current_step || t("status.idle");
        $("stepText").title = st.current_step || t("status.idle");
        $("stepText").className = "mono muted" + ((st.run_status === "running") ? " stepPulse" : "");
        $("workspaceModeTitle").textContent = activeModeLabel;
        $("workspaceModeSummary").textContent = summaryForCapabilityMode(activeMode);
        $("modeOverviewGrid").innerHTML = renderModeOverview(activeMode, st, details);
        $("workspaceNextAction").innerHTML = `<span class="muted mono">${escapeHtml(t("mode.next.label"))}</span><strong>${escapeHtml(nextActionForCapabilityMode(activeMode, st, details))}</strong>`;
        $("runFeedbackCard").className = `runFeedbackCard ${escapeHtml(statusTone(st.run_status || "idle"))}`;
        $("runFeedbackCard").innerHTML = renderRunFeedbackHtml(st, details);
        $("demoProgressRail").innerHTML = renderDemoProgressRail(st, details);
        $("evidenceSummary").innerHTML = renderEvidenceSummary(st, details, activeMode);
        $("workspaceModeChip").textContent = activeModeLabel;
        $("workspaceModeChip").dataset.tone = activeModeTone;
        $("workspaceModeRail").innerHTML = renderWorkspaceModeRail(activeMode);
        $("workspaceModeState").className = `pill ${statusTone(st.run_status || "idle")}`;
        $("workspaceModeState").innerHTML = `<span class="muted mono">${escapeHtml(t("status.state"))}</span><strong>${escapeHtml(displayRunStatus)}</strong>`;

        $("statusPills").innerHTML = [
          { label:t("status.label.assist"), value:activeModeLabel, tone:activeModeTone === "property" ? "ok" : (activeModeTone === "lint" ? "warn" : "") },
          { label:t("label.hdl"), value:st.hdl_target || "-", tone:"" },
          { label:t("status.label.stage"), value:st.active_stage || t("status.idle"), tone:statusTone(st.run_status || "idle") },
          { label:t("status.label.turn"), value:`${st.current_iteration||0}/${st.max_iterations||0}`, tone:"" },
          { label:t("status.label.ragMCP"), value:st.mcp_protocol || "local", tone:"" },
          ...(st.stop_requested ? [{ label:t("status.label.stop"), value:"requested", tone:"warn" }] : []),
        ].map(({label, value, tone}) => `<div class="pill ${escapeHtml(tone || "")}"><span class="muted mono">${escapeHtml(label)}</span><strong>${escapeHtml(value)}</strong></div>`).join("");

        renderRAGMCPStatus();

        $("workflowBlock").innerHTML = `
          <div style="display:flex; justify-content:space-between; gap:12px; align-items:flex-start;">
            <div>
              <div class="muted mono">${escapeHtml(t("status.workflow"))}</div>
              <div class="mono" style="margin-top:6px; word-break:break-word;">${escapeHtml(workflow.path || "-")}</div>
            </div>
            <div class="pill ${statusTone(st.run_status || "idle")}">
              <span class="muted mono">${escapeHtml(t("status.state"))}</span>
              <strong>${escapeHtml(displayRunStatus)}</strong>
            </div>
          </div>
          <div class="muted" style="margin-top:10px; line-height:1.6;">
            topics=${escapeHtml(workflowSettings.topic_count ?? "-")},
            snippets=${escapeHtml(workflowSettings.context_max_snippets ?? "-")},
            history=${escapeHtml(workflowSettings.history_window ?? "-")}
          </div>
          <div class="statusHighlightGrid">
            ${statusHighlights(st).map(([label, value, tone]) => `
              <div class="statusHighlightCard ${escapeHtml(tone || "")}">
                <span class="muted mono">${escapeHtml(label)}</span>
                <strong>${escapeHtml(value)}</strong>
              </div>
            `).join("")}
          </div>
          <details class="statusMetaDetails">
            <summary>${escapeHtml(t("status.moreDetails"))}</summary>
            <div class="statusMetaList">
              ${statusMetaDetails(st).map(([label, value]) => `
                <div class="statusMetaRow">
                  <span class="muted mono">${escapeHtml(label)}</span>
                  <strong>${escapeHtml(value)}</strong>
                </div>
              `).join("")}
            </div>
          </details>
        `;

        const tbl = $("statusTable");
        tbl.innerHTML = "";
        for(const [k,v] of rowsFromStatus(st)){
          const tr = document.createElement("tr");
          tr.innerHTML = `<td class="k">${escapeHtml(k)}</td><td class="v">${escapeHtml(v)}</td>`;
          tbl.appendChild(tr);
        }
        updateStatusPanelToggle();
        renderEditorPanel();
        syncRunButtons();
      }

      function pushLog(line){
        state.logs.push(line);
        if(state.logs.length > 2000) state.logs.shift();
        renderLogs();
        renderSecondaryDock();
      }

      function resolveGraphStage(st){
        const step = String(st.current_step || "").toLowerCase();
        if(step.includes("preparing prompt")) return "prepare";
        if(step.includes("extracting prompt topics")) return "topics";
        if(step.includes("retrieving rag mcp") || step.includes("context snippets")) return "context";
        if(step.includes("generating") && step.includes("source")) return "generate";
        if(step.includes("converting source to verilog") || step.includes("conversion")) return "convert";
        if(step.includes("generating verilog testbench") || step.includes("testbench")) return "testbench";
        if(step.includes("syntax")) return "syntax";
        if(step.includes("simulation")) return "sim";
        if(step.includes("running verilator verification") || step.includes("verilator verification")) return "verify";
        if(step.includes("analyzing verification failure")) return "analyze";
        return String(st.active_stage || "idle").toLowerCase() || "idle";
      }

      function buildGraphNodes(st, details){
        const syntaxOn = !!st.verilator_syntax;
        const simOn = !!st.verilator_simulation;
        const active = resolveGraphStage(st);
        const currentAgent = trimText(st.current_agent || "system", 26);
        const graphStats = details?.graph_stats || {};
        const nodes = [
          {id:"prepare", title:t("graph.node.prepare.title"), subtitle:t("graph.node.prepare.subtitle"), badge:"WORKFLOW", x:84, y:184, w:238, h:62, lane:"prompt", enabled:true},
          {id:"topics", title:t("graph.node.topics.title"), subtitle:t("graph.node.topics.subtitle"), badge:"TOPICS", x:84, y:270, w:238, h:62, lane:"prompt", enabled:true},
          {id:"context", title:t("graph.node.context.title"), subtitle:trimText(t("graph.node.context.subtitle", { protocol: st.mcp_protocol || "local" }), 28), badge:"RAG", x:84, y:356, w:238, h:62, lane:"prompt", enabled:true},
          {id:"generate", title:t("graph.node.generate.title"), subtitle:t("graph.node.generate.subtitle"), badge:trimText(st.hdl_target || "hdl", 10).toUpperCase(), x:406, y:184, w:250, h:62, lane:"build", enabled:true},
          {id:"convert", title:t("graph.node.convert.title"), subtitle:t("graph.node.convert.subtitle"), badge:"CONVERT", x:406, y:270, w:250, h:62, lane:"build", enabled:true},
          {id:"testbench", title:t("graph.node.testbench.title"), subtitle:t("graph.node.testbench.subtitle"), badge:"TB", x:406, y:356, w:250, h:62, lane:"build", enabled:true},
          {id:"verify", title:t("graph.node.verify.title"), subtitle:t("graph.node.verify.subtitle"), badge:"VERILATOR", x:738, y:184, w:274, h:74, lane:"verify", enabled:true},
          {id:"syntax", title:t("graph.node.syntax.title"), subtitle:syntaxOn ? t("graph.node.syntax.subtitle.on") : t("graph.node.syntax.subtitle.off"), badge:syntaxOn ? "ON" : "OFF", x:738, y:288, w:128, h:56, lane:"verify", enabled:syntaxOn},
          {id:"sim", title:t("graph.node.sim.title"), subtitle:simOn ? t("graph.node.sim.subtitle.on") : t("graph.node.sim.subtitle.off"), badge:simOn ? "ON" : "OFF", x:884, y:288, w:128, h:56, lane:"verify", enabled:simOn},
          {id:"analyze", title:t("graph.node.analyze.title"), subtitle:t("graph.node.analyze.subtitle"), badge:"RETRY", x:738, y:374, w:274, h:56, lane:"verify", enabled:true},
        ];
        const lanes = [
          {id:"prompt", title:t("graph.lane.prompt"), x:58, y:152, w:290, h:302},
          {id:"build", title:t("graph.lane.build"), x:380, y:152, w:302, h:302},
          {id:"verify", title:t("graph.lane.verify"), x:712, y:152, w:326, h:302},
        ];
        const order = ["prepare", "topics", "context", "generate", "convert", "testbench", "verify", "syntax", "sim", "analyze"];
        const activeIdx = order.indexOf(active);
        const runStatus = String(st.run_status || "idle").toLowerCase();
        const successComplete = runStatus === "success";

        for(const node of nodes){
          let nodeState = "pending";
          if(!node.enabled){
            nodeState = "disabled";
          }else if(node.id === active){
            nodeState = "active";
          }else if(successComplete && node.id !== "analyze"){
            nodeState = "done";
          }else if(active === "verify" && (node.id === "syntax" || node.id === "sim")){
            nodeState = node.enabled ? "pending" : "disabled";
          }else if(activeIdx >= 0 && order.indexOf(node.id) >= 0 && order.indexOf(node.id) < activeIdx){
            nodeState = "done";
          }else if(active === "analyze" && (node.id === "syntax" || node.id === "sim") && node.enabled){
            nodeState = "done";
          }
          node.state = nodeState;
          if(node.id === active){
            node.subtitle = trimText(`agent ${currentAgent}`, 30);
          }
          const stat = graphStats[node.id] || null;
          const markerParts = [];
          if(stat?.last_iteration){
            markerParts.push(`T${stat.last_iteration}`);
          }else if(node.id === active && st.current_iteration){
            markerParts.push(`T${st.current_iteration}`);
          }
          if(stat?.last_duration_ms){
            markerParts.push(formatDurationMs(stat.last_duration_ms));
          }
          node.marker = markerParts.join(" · ");
        }

        for(const lane of lanes){
          lane.active = nodes.some((node) => node.lane === lane.id && node.state === "active");
        }

        return {
          active,
          lanes,
          nodes,
          edges: [
            ["prepare", "topics"],
            ["topics", "context"],
            ["context", "generate"],
            ["generate", "convert"],
            ["convert", "testbench"],
            ["testbench", "verify"],
            ["verify", "syntax"],
            ["verify", "sim"],
            ["syntax", "sim"],
            ["sim", "analyze"],
          ],
        };
      }

      function renderGraph(){
        const st = state.status || {};
        const details = state.details || {};
        const svg = $("diagramSvg");
        const graph = buildGraphNodes(st, details);
        const { nodes, lanes, edges, active } = graph;
        svg.innerHTML = "";
        svg.setAttribute("viewBox", `${GRAPH_BASE_VIEWBOX.x} ${GRAPH_BASE_VIEWBOX.y} ${GRAPH_BASE_VIEWBOX.width} ${GRAPH_BASE_VIEWBOX.height}`);
        syncGraphControls();

        function el(name, attrs){
          const e = document.createElementNS("http://www.w3.org/2000/svg", name);
          for(const k in attrs) e.setAttribute(k, attrs[k]);
          return e;
        }

        const canvas = el("g", { class:"graphCanvas", transform:graphTransformValue() });
        svg.appendChild(canvas);

        function drawBadge(x, y, w, label, value){
          const g = el("g", {});
          g.appendChild(el("rect", { x, y, width:w, height:44, rx:14, ry:14, class:"nodeBadge" }));
          const l = el("text", { x:x + 12, y:y + 16, class:"nodeBadgeText" });
          l.textContent = label;
          g.appendChild(l);
          const v = el("text", { x:x + 12, y:y + 33, class:"graphHeaderMetaStrong" });
          v.textContent = trimText(value, 18);
          g.appendChild(v);
          return g;
        }

        for(const lane of lanes){
          canvas.appendChild(el("rect", {
            x:lane.x,
            y:lane.y,
            width:lane.w,
            height:lane.h,
            rx:22,
            ry:22,
            class:`lanePanel${lane.active ? " active" : ""}`,
          }));
          const laneTitle = el("text", { x:lane.x + 18, y:lane.y + 24, class:"laneTitle" });
          laneTitle.textContent = lane.title;
          canvas.appendChild(laneTitle);
        }

        canvas.appendChild(el("rect", { x:58, y:48, width:980, height:84, rx:24, ry:24, class:"graphHeaderBox" }));
        const title = el("text", { x:82, y:83, class:"graphHeaderTitle" });
        title.textContent = t("graph.header.title");
        canvas.appendChild(title);
        const metaA = el("text", { x:82, y:106, class:"graphHeaderMeta" });
        metaA.textContent = `${t("graph.meta.step")}  ${trimText(st.current_step || t("status.idle"), 42)}   ·   ${t("graph.meta.agent")}  ${trimText(st.current_agent || "-", 20)}`;
        canvas.appendChild(metaA);
        const metaB = el("text", { x:82, y:125, class:"graphHeaderMeta" });
        metaB.textContent = `${t("status.label.turn")}  ${st.current_iteration||0}/${st.max_iterations||0}   ·   ${t("label.hdl")}  ${trimText(st.hdl_target || "-", 12)}   ·   ${t("graph.meta.syntax")}  ${st.verilator_syntax ? "ON" : "OFF"}   ·   ${t("graph.meta.sim")}  ${st.verilator_simulation ? "ON" : "OFF"}`;
        canvas.appendChild(metaB);
        canvas.appendChild(drawBadge(706, 69, 112, t("graph.badge.run"), t(`status.${st.run_status || "idle"}`)));
        canvas.appendChild(drawBadge(832, 69, 96, t("status.label.stage"), active || t("status.idle")));
        canvas.appendChild(drawBadge(942, 69, 80, t("graph.badge.prompt"), `${st.current_prompt||0}/${st.prompt_count||1}`));

        const byId = Object.fromEntries(nodes.map((node) => [node.id, node]));
        function edgeState(sourceId, targetId){
          const source = byId[sourceId];
          const target = byId[targetId];
          if(!source || !target || !source.enabled || !target.enabled){
            return "pending";
          }
          if(source.state === "active" || target.state === "active"){
            return "active";
          }
          if((source.state === "done" || source.state === "active") && (target.state === "done" || target.state === "active")){
            return "done";
          }
          return "pending";
        }

        for(const [sourceId, targetId] of edges){
          const source = byId[sourceId];
          const target = byId[targetId];
          if(!source || !target) continue;
          const sx = source.x + source.w;
          const sy = source.y + source.h / 2;
          const tx = target.x;
          const ty = target.y + target.h / 2;
          let path = `M ${sx} ${sy} C ${sx + 28} ${sy}, ${tx - 28} ${ty}, ${tx} ${ty}`;
          if(sourceId === "verify" && (targetId === "syntax" || targetId === "sim")){
            const startX = source.x + source.w / 2;
            const startY = source.y + source.h;
            const endX = target.x + target.w / 2;
            const endY = target.y;
            path = `M ${startX} ${startY} C ${startX} ${startY + 24}, ${endX} ${endY - 24}, ${endX} ${endY}`;
          }
          if(sourceId === "syntax" && targetId === "sim"){
            path = `M ${source.x + source.w} ${source.y + source.h/2} C ${source.x + source.w + 18} ${source.y + source.h/2}, ${target.x - 18} ${target.y + target.h/2}, ${target.x} ${target.y + target.h/2}`;
          }
          if(sourceId === "sim" && targetId === "analyze"){
            const startX = source.x + source.w / 2;
            const startY = source.y + source.h;
            const endX = target.x + target.w / 2;
            const endY = target.y;
            path = `M ${startX} ${startY} C ${startX} ${startY + 22}, ${endX} ${endY - 18}, ${endX} ${endY}`;
          }
          canvas.appendChild(el("path", { d:path, class:`edge ${edgeState(sourceId, targetId)}` }));
        }

        for(const node of nodes){
          const group = el("g", { class:"nodeGroup", "data-state":node.state });
          group.appendChild(el("rect", { x:node.x - 6, y:node.y - 6, width:node.w + 12, height:node.h + 12, rx:24, ry:24, class:"nodeHalo" }));
          group.appendChild(el("rect", { x:node.x, y:node.y, width:node.w, height:node.h, rx:18, ry:18, class:"nodeBox" }));
          group.appendChild(el("rect", { x:node.x + 14, y:node.y + 12, width:70, height:22, rx:11, ry:11, class:"nodeBadge" }));
          const badgeText = el("text", { x:node.x + 24, y:node.y + 27, class:"nodeBadgeText" });
          badgeText.textContent = trimText(node.badge, 10);
          group.appendChild(badgeText);
          if(node.marker){
            const markerText = trimText(node.marker, 16);
            if(node.w >= 180){
              const markerWidth = Math.max(62, Math.min(node.w - 104, 18 + (markerText.length * 6)));
              group.appendChild(el("rect", { x:node.x + node.w - markerWidth - 12, y:node.y + 12, width:markerWidth, height:22, rx:11, ry:11, class:"nodeMetaBadge" }));
              const markerNode = el("text", { x:node.x + node.w - markerWidth, y:node.y + 27, class:"nodeMetaText" });
              markerNode.textContent = markerText;
              group.appendChild(markerNode);
            }else{
              const markerNode = el("text", { x:node.x + 16, y:node.y + node.h - 8, class:"nodeMetaText" });
              markerNode.textContent = markerText;
              group.appendChild(markerNode);
            }
          }
          const titleText = el("text", { x:node.x + 16, y:node.y + (node.h > 60 ? 44 : 38), class:"nodeTitle" });
          titleText.textContent = node.title;
          group.appendChild(titleText);
          const subtitleText = el("text", { x:node.x + 16, y:node.y + (node.h > 60 ? 61 : 53), class:"nodeSub" });
          subtitleText.textContent = trimText(node.subtitle, node.w > 200 ? 30 : 18);
          group.appendChild(subtitleText);
          canvas.appendChild(group);
        }
      }

      function renderTimeline(){
        const box = $("timelineBox");
        const timeline = state.details?.timeline || [];
        $("turnCount").textContent = `${timeline.length} turns`;
        if(!timeline.length){
          box.innerHTML = `<div class="emptyState">${t("timeline.empty")}</div>`;
          return;
        }

        box.innerHTML = timeline
          .slice()
          .sort((a,b) => (a.iteration || 0) - (b.iteration || 0))
          .map((turn) => {
            const promptLinks = Object.entries(turn.prompt_links || {}).map(([name, meta]) => `
              <a class="fileLink previewLink" href="${escapeHtml(meta.url)}" data-preview-url="${escapeHtml(meta.url)}" data-preview-title="${escapeHtml(`prompt / ${name}`)}" data-preview-path="${escapeHtml(meta.relative_path || meta.name || "")}" target="_blank" rel="noreferrer">
                <span class="labelSmall">prompt / ${escapeHtml(name)}</span>
                <span class="name">${escapeHtml(meta.relative_path || meta.name)}</span>
              </a>
            `).join("");

            const artifactLinks = [turn.source_file, turn.verilog_file, turn.testbench_file]
              .filter(Boolean)
              .map((meta) => `
                <a class="fileLink previewLink" href="${escapeHtml(meta.url)}" data-preview-url="${escapeHtml(meta.url)}" data-preview-title="${escapeHtml(meta.label || "artifact")}" data-preview-path="${escapeHtml(meta.relative_path || meta.name || "")}" target="_blank" rel="noreferrer">
                  <span class="labelSmall">${escapeHtml(meta.label)}</span>
                  <span class="name">${escapeHtml(meta.relative_path || meta.name)}</span>
                </a>
              `).join("");

            const topics = Array.isArray(turn.topics) ? turn.topics : [];
            const statusClass = escapeHtml(turn.status || "unknown");
            const failureTag = turn.failure_type ? `<span class="tag bad">${escapeHtml(turn.failure_type)}</span>` : "";
            const moduleTag = turn.module_name ? `<span class="tag">${escapeHtml(turn.module_name)}</span>` : "";

            const notes = [
              turn.continuation_guidance ? `
                <details class="turnNote">
                  <summary>${escapeHtml(t("timeline.note.continuation"))}</summary>
                  <div class="noteText">${escapeHtml(turn.continuation_guidance)}</div>
                </details>` : "",
              turn.feedback_preview ? `
                <details class="turnNote">
                  <summary>${escapeHtml(t("timeline.note.feedback"))}</summary>
                  <div class="noteText">${escapeHtml(turn.feedback_preview)}</div>
                </details>` : "",
              turn.error ? `
                <details class="turnNote" open>
                  <summary>${escapeHtml(t("timeline.note.error"))}</summary>
                  <div class="noteText">${escapeHtml(turn.error)}</div>
                </details>` : "",
              turn.simulation_output_preview ? `
                <details class="turnNote">
                  <summary>${escapeHtml(t("timeline.note.simulation"))}</summary>
                  <div class="noteText">${escapeHtml(turn.simulation_output_preview)}</div>
                </details>` : "",
            ].filter(Boolean).join("");

            return `
              <article class="turnCard ${statusClass}">
                <div class="turnHead">
                  <div>
                    <div class="turnTitle">Turn ${String(turn.iteration || 0).padStart(2, "0")}</div>
                    <div class="turnMeta">
                      <span>Started: ${escapeHtml(formatIso(turn.started_at))}</span>
                      <span>Ended: ${escapeHtml(formatIso(turn.ended_at))}</span>
                    </div>
                  </div>
                  <div class="turnBadges">
                    <span class="tag ${statusTone(turn.status || "")}">${escapeHtml(turn.status || "unknown")}</span>
                    ${failureTag}
                    ${moduleTag}
                  </div>
                </div>
                ${topics.length ? `<div class="topicRow">${topics.map((item) => `<span class="topic">${escapeHtml(item)}</span>`).join("")}</div>` : ""}
                ${(promptLinks || artifactLinks) ? `<div class="linkGrid">${promptLinks}${artifactLinks}</div>` : ""}
                ${notes || `<div class="muted">${escapeHtml(t("timeline.note.empty"))}</div>`}
              </article>
            `;
          }).join("");
      }

      function renderPhaseConsole(){
        const cap = state.capability;
        const details = state.details || {};
        const workflowContext = details.workflow_context || {};
        const designSession = details.design_session || {};
        const latestTurn = latestTimelineTurn();
        const latestLintRun = lastItem(designSession.lint_runs);
        const latestFixRun = lastItem(designSession.fix_runs);
        const latestPropertyRun = lastItem(designSession.property_runs);
        const runStatus = String(state.status?.run_status || "idle");
        const busyLabel = phaseBusyLabel();
        const outputDir = cap.outputDir || details.run_dir || "";
        const currentMode = normalizeCapabilityMode(cap.currentMode || workflowContext.current_mode);
        const codeBusy = cap.busyAction === "code_generate";
        const lintBusy = ["lint_analyze", "lint_fix"].includes(cap.busyAction);
        const propertyBusy = ["property_generate", "property_validate"].includes(cap.busyAction);
        const locked = phaseActionsLocked();
        const codeNextAction = nextActionForCapabilityMode("code", state.status || {}, details);
        const lintNextAction = nextActionForCapabilityMode("lint", state.status || {}, details);
        const propertyNextAction = nextActionForCapabilityMode("property", state.status || {}, details);

        syncCapabilityFields();

        $("phaseCurrentModeBadge").textContent = t("phase.modeBadge", { mode: labelForCapabilityMode(currentMode) });
        $("phaseCurrentModeBadge").dataset.tone = toneForCapabilityMode(currentMode);
        $("phaseWorkflowBreadcrumb").innerHTML = CAPABILITY_MODES.map(([mode], idx) => `
          ${idx ? '<span class="workflowArrow">→</span>' : ""}
          <span class="workflowStep ${mode === currentMode ? "active" : ""}">${escapeHtml(labelForCapabilityMode(mode))}</span>
        `).join("");
        const modeNavHtml = CAPABILITY_MODES.map(([mode]) => `
          <button
            type="button"
            class="modeNavBtn ${mode === currentMode ? "active" : ""}"
            data-mode-nav="${escapeHtml(mode)}"
            data-tone="${escapeHtml(toneForCapabilityMode(mode))}"
          >${escapeHtml(labelForCapabilityMode(mode))}</button>
        `).join("");
        $("phaseModeNav").innerHTML = modeNavHtml;
        $("workspaceModeNav").innerHTML = modeNavHtml;

        $("phaseContextPills").innerHTML = [
          [t("phase.summary.mode"), labelForCapabilityMode(currentMode)],
          [t("phase.summary.context"), details.run_dir ? t("phase.summary.session") : (outputDir ? t("phase.summary.manual") : t("phase.summary.unset"))],
          [t("phase.summary.output"), trimText(outputDir || "-", 30)],
          [t("phase.summary.verilog"), trimText(cap.verilogPath || "auto", 26)],
          [t("phase.summary.property"), trimText(cap.propertySetPath || "auto", 26)],
          ...(workflowContext.verilog_path_stale ? [[t("phase.summary.verilog"), t("phase.summary.stale")]] : []),
          ...(workflowContext.property_set_path_stale ? [[t("phase.summary.property"), t("phase.summary.stale")]] : []),
          ...(busyLabel ? [[t("phase.summary.busy"), busyLabel]] : []),
          ...(["running", "stopping"].includes(runStatus) ? [[t("phase.summary.lock"), t("phase.summary.sessionRunning")]] : []),
        ].map(([k, v]) => `<div class="pill"><span class="muted mono">${escapeHtml(k)}</span><strong>${escapeHtml(v)}</strong></div>`).join("");

        const codeStatus = String(cap.code?.status || state.status?.run_status || designSession.status || "idle");
        const codeQuickLint = cap.code?.quick_lint || null;
        const codeModule = String(cap.code?.result?.module_name || latestTurn?.module_name || cap.topModule || "");
        const codePaths = [
          pathEntryHtml("RTL", cap.code?.rtl_path || findLatestArtifactPath((item) => String(item.kind || "") === "rtl" && String(item.language || "") === "scala")),
          pathEntryHtml("Verilog", cap.code?.verilog_path || cap.verilogPath || findLatestArtifactPath([
            (item) => String(item.artifact_id || "") === "fixed_verilog_v2",
            (item) => String(item.kind || "") === "verilog",
          ])),
          pathEntryHtml("Testbench", cap.code?.testbench_path || latestTurn?.testbench_file?.path || findLatestArtifactPath((item) => String(item.kind || "") === "testbench")),
        ].filter(Boolean).join("");

        const lintSummary = cap.lintAnalyze?.summary || latestLintRun?.summary || {};
        const lintErrors = Number(lintSummary.error || 0);
        const lintWarnings = Number(lintSummary.warning || 0);
        const lintInfo = Number(lintSummary.info || 0);
        const lintIssueCount = cap.lintAnalyze?.issue_count ?? (Array.isArray(latestLintRun?.issues) ? latestLintRun.issues.length : 0);
        const lintFixBefore = cap.lintFix?.issue_count_before ?? null;
        const lintFixAfter = cap.lintFix?.issue_count_after ?? null;
        const lintCompilePassed = cap.lintFix?.compile_passed ?? latestFixRun?.compile_passed;
        const lintEquivalencePassed = cap.lintFix?.equivalence_passed ?? latestFixRun?.equivalence_passed;
        const lintPaths = [
          pathEntryHtml("Lint Report", cap.lintAnalyze?.lint_report_path || cap.lintFix?.lint_report_path || findLatestArtifactPath((item) => String(item.artifact_id || "") === "lint_report_v1")),
          pathEntryHtml("Fixed Verilog", cap.lintFix?.fixed_verilog_path || findLatestArtifactPath((item) => String(item.artifact_id || "") === "fixed_verilog_v2")),
          pathEntryHtml("Equivalence", cap.lintFix?.equivalence_path || findLatestArtifactPath((item) => String(item.artifact_id || "") === "equivalence_v1")),
        ].filter(Boolean).join("");

        const propertyCount = cap.propertyValidate?.property_count ?? cap.propertyGenerate?.property_count ?? (Array.isArray(latestPropertyRun?.properties) ? latestPropertyRun.properties.length : 0);
        const propertyFormal = String(cap.propertyValidate?.formal_status || latestPropertyRun?.formal_status || "not_run");
        const propertySyntaxPassed = cap.propertyValidate?.syntax_passed ?? latestPropertyRun?.syntax_passed;
        const propertyVacuousCount = cap.propertyValidate?.vacuous_count ?? latestPropertyRun?.vacuous_count ?? 0;
        const propertyFailedCount = Array.isArray(cap.propertyValidate?.failed_properties)
          ? cap.propertyValidate.failed_properties.length
          : (Array.isArray(latestPropertyRun?.failed_properties) ? latestPropertyRun.failed_properties.length : 0);
        const propertyPaths = [
          pathEntryHtml("Property Set", cap.propertyValidate?.property_set_path || cap.propertyGenerate?.property_set_path || cap.propertySetPath || findLatestArtifactPath((item) => String(item.artifact_id || "").startsWith("property_set"))),
          pathEntryHtml("Property Check", cap.propertyValidate?.property_check_path || findLatestArtifactPath((item) => String(item.artifact_id || "") === "property_check_v1")),
        ].filter(Boolean).join("");

        const codeCard = `
          <section class="phaseCard ${currentMode === "code" ? "active" : "inactive"}" data-phase-card="code">
            <div class="phaseHead">
              <div>
                <strong>${escapeHtml(t("phase.card.code.title"))}</strong>
                <div class="phaseMeta">${escapeHtml(t("phase.card.code.meta"))}</div>
              </div>
              <span class="tag ${statusTone(codeStatus)}">${escapeHtml(displayStatusLabel(codeBusy ? "running" : codeStatus))}</span>
            </div>
            <div class="phaseActions">
              <button id="phaseCodeGenerateBtn" class="btn primary" ${locked ? "disabled" : ""}>${escapeHtml(t("phase.button.generate"))}</button>
            </div>
            <div class="phaseNextLine"><span class="muted mono">${escapeHtml(t("mode.next.label"))}</span><strong>${escapeHtml(codeNextAction)}</strong></div>
            <div class="summaryList">
              ${summaryLineHtml(t("phase.summary.module"), codeModule || "-", "")}
              ${summaryLineHtml(t("phase.summary.quickLint"), codeQuickLint ? `${codeQuickLint.passed ? "passed" : "failed"} · ${codeQuickLint.issue_count || 0}` : "not run", codeQuickLint ? (codeQuickLint.passed ? "ok" : "bad") : "")}
              ${summaryLineHtml(t("phase.summary.run"), cap.code?.run_id || designSession.run_id || "-", "")}
            </div>
            ${codePaths ? `<div class="pathStack">${codePaths}</div>` : `<div class="phaseMeta">${escapeHtml(t("phase.card.code.empty"))}</div>`}
          </section>
        `;

        const lintCard = `
          <section class="phaseCard ${currentMode === "lint" ? "active" : "inactive"}" data-phase-card="lint">
            <div class="phaseHead">
              <div>
                <strong>${escapeHtml(t("phase.card.lint.title"))}</strong>
                <div class="phaseMeta">${escapeHtml(t("phase.card.lint.meta"))}</div>
              </div>
              <span class="tag ${lintBusy ? "warn" : ((lintCompilePassed === false || lintErrors > 0) ? "bad" : (lintIssueCount ? "warn" : "ok"))}">${escapeHtml(displayStatusLabel(lintBusy ? "running" : (cap.lintFix?.status || cap.lintAnalyze?.status || latestLintRun?.status || "idle")))}</span>
            </div>
            <div class="phaseActions">
              <button id="phaseLintAnalyzeBtn" class="btn" ${(locked || !outputDir) ? "disabled" : ""}>${escapeHtml(t("phase.button.analyze"))}</button>
              <button id="phaseLintFixBtn" class="btn primary" ${(locked || !outputDir) ? "disabled" : ""}>${escapeHtml(t("phase.button.fix"))}</button>
            </div>
            <div class="phaseNextLine ${!outputDir ? "warn" : ""}"><span class="muted mono">${escapeHtml(t("mode.next.label"))}</span><strong>${escapeHtml(lintNextAction)}</strong></div>
            <div class="summaryList">
              ${summaryLineHtml(t("phase.summary.issues"), String(lintIssueCount || 0), lintIssueCount ? "warn" : "ok")}
              ${summaryLineHtml(t("phase.summary.summary"), `E${lintErrors} / W${lintWarnings} / I${lintInfo}`, lintErrors ? "bad" : (lintWarnings ? "warn" : "ok"))}
              ${summaryLineHtml(t("phase.summary.fix"), (lintFixBefore !== null && lintFixAfter !== null) ? `${lintFixBefore} -> ${lintFixAfter}` : "not run", (lintFixAfter === 0 && lintFixBefore !== null) ? "ok" : "")}
              ${summaryLineHtml(t("phase.summary.compile"), lintCompilePassed === undefined ? "-" : (lintCompilePassed ? "passed" : "failed"), lintCompilePassed === undefined ? "" : (lintCompilePassed ? "ok" : "bad"))}
              ${summaryLineHtml(t("phase.summary.equivalence"), lintEquivalencePassed === undefined || lintEquivalencePassed === null ? "-" : (lintEquivalencePassed ? "passed" : "failed"), lintEquivalencePassed === undefined || lintEquivalencePassed === null ? "" : (lintEquivalencePassed ? "ok" : "bad"))}
            </div>
            ${lintPaths ? `<div class="pathStack">${lintPaths}</div>` : `<div class="phaseMeta">${escapeHtml(t("phase.card.lint.empty"))}</div>`}
          </section>
        `;

        const propertyCard = `
          <section class="phaseCard ${currentMode === "property" ? "active" : "inactive"}" data-phase-card="property">
            <div class="phaseHead">
              <div>
                <strong>${escapeHtml(t("phase.card.property.title"))}</strong>
                <div class="phaseMeta">${escapeHtml(t("phase.card.property.meta"))}</div>
              </div>
              <span class="tag ${propertyBusy ? "warn" : ((propertyFormal === "failed" || propertyFailedCount > 0) ? "bad" : (propertyCount ? "ok" : ""))}">${escapeHtml(displayStatusLabel(propertyBusy ? "running" : (cap.propertyValidate?.status || cap.propertyGenerate?.status || propertyFormal || "idle")))}</span>
            </div>
            <div class="phaseActions">
              <button id="phasePropertyGenerateBtn" class="btn" ${(locked || !outputDir) ? "disabled" : ""}>${escapeHtml(t("phase.button.generate"))}</button>
              <button id="phasePropertyValidateBtn" class="btn primary" ${(locked || !outputDir) ? "disabled" : ""}>${escapeHtml(t("phase.button.validate"))}</button>
            </div>
            <div class="phaseNextLine ${!outputDir ? "warn" : ""}"><span class="muted mono">${escapeHtml(t("mode.next.label"))}</span><strong>${escapeHtml(propertyNextAction)}</strong></div>
            <div class="summaryList">
              ${summaryLineHtml(t("phase.summary.properties"), String(propertyCount || 0), propertyCount ? "ok" : "")}
              ${summaryLineHtml(t("phase.summary.syntax"), propertySyntaxPassed === undefined ? "-" : (propertySyntaxPassed ? "passed" : "failed"), propertySyntaxPassed === undefined ? "" : (propertySyntaxPassed ? "ok" : "bad"))}
              ${summaryLineHtml(t("phase.summary.formal"), propertyFormal || "-", propertyFormal === "passed" ? "ok" : (propertyFormal === "failed" ? "bad" : ""))}
              ${summaryLineHtml(t("phase.summary.vacuous"), String(propertyVacuousCount || 0), propertyVacuousCount ? "warn" : "ok")}
              ${summaryLineHtml(t("phase.summary.failed"), String(propertyFailedCount || 0), propertyFailedCount ? "bad" : "ok")}
            </div>
            ${propertyPaths ? `<div class="pathStack">${propertyPaths}</div>` : `<div class="phaseMeta">${escapeHtml(t("phase.card.property.empty"))}</div>`}
          </section>
        `;
        const orderedCards = {
          code: [codeCard, lintCard, propertyCard],
          lint: [lintCard, codeCard, propertyCard],
          property: [propertyCard, codeCard, lintCard],
        };
        $("phaseSummaryGrid").innerHTML = (orderedCards[currentMode] || orderedCards.code).join("");
      }

      function renderArtifacts(){
        const box = $("artifactBox");
        const metaBox = $("artifactMetaBox");
        const details = state.details || {};
        const artifacts = details.artifacts || [];
        const handoff = details.handoff_summary || {};
        const manifest = details.run_manifest || {};
        const workflow = manifest.workflow || {};
        const nextActions = Array.isArray(handoff.next_actions) ? handoff.next_actions : [];
        const hint = details.run_dir || state.capability.outputDir || "-";
        $("artifactMeta").textContent = trimText(hint, 32);
        $("artifactMeta").title = hint;

        metaBox.innerHTML = `
          <div class="infoBlock">
            <div class="muted mono">${escapeHtml(t("artifacts.runDirectory"))}</div>
            <div class="mono" style="margin-top:6px; word-break:break-word;">${escapeHtml(details.run_dir || state.capability.outputDir || "-")}</div>
          </div>
          <div class="infoBlock">
            <div class="muted mono">${escapeHtml(t("artifacts.workflowFile"))}</div>
            <div class="mono" style="margin-top:6px; word-break:break-word;">${escapeHtml(workflow.path || "-")}</div>
          </div>
          ${nextActions.length ? `
            <div class="infoBlock">
              <div class="muted mono">${escapeHtml(t("artifacts.nextActions"))}</div>
              <ul class="bulletList">${nextActions.map((item) => `<li>${escapeHtml(item)}</li>`).join("")}</ul>
            </div>` : ""}
        `;

        if(!artifacts.length && !details.run_dir && !state.capability.outputDir){
          box.innerHTML = `<div class="muted">${escapeHtml(t("artifacts.empty"))}</div>`;
          return;
        }

        box.innerHTML = artifacts.map((meta) => `
          <a class="artifactRow previewLink" href="${escapeHtml(meta.url)}" data-preview-url="${escapeHtml(meta.url)}" data-preview-title="${escapeHtml(meta.label || meta.name || "artifact")}" data-preview-path="${escapeHtml(meta.relative_path || meta.name || "")}" target="_blank" rel="noreferrer">
            <strong>${escapeHtml(meta.label)}</strong>
            <span class="path">${escapeHtml(meta.relative_path || meta.name)} · ${escapeHtml(formatBytes(meta.size))}</span>
          </a>
        `).join("") || '<div class="muted">No files detected yet for the current context.</div>';

        var hasVcd = false;
        for (var i = 0; i < artifacts.length; i++) {
          var a = artifacts[i];
          var rel = a.relative_path || a.name || "";
          if (typeof rel === "string" && rel.match(/\.vcd$/i)) { hasVcd = true; break; }
          if (a.label === "waveform_vcd") { hasVcd = true; break; }
        }
        $("openWaveformBtn").hidden = !hasVcd;
      }

      function renderDetailPanels(force = false){
        const sig = detailsSignature(state.details || {});
        if(!force && sig === state.detailRenderSignature){
          return;
        }
        state.detailRenderSignature = sig;
        syncCapabilityContextFromDetails(false);
        renderPhaseConsole();
        preservePaneScroll(document.querySelector("#dockTimelinePanel .dockScroll"), renderTimeline);
        preservePaneScroll(document.querySelector("#dockArtifactsPanel .dockScroll"), renderArtifacts);
        preservePaneScroll(document.querySelector("#dockLogsPanel .dockScroll"), renderLogs);
        preservePaneScroll(document.querySelector("#dockRAGMCPPanel .dockScroll"), renderRAGMCPLog);
        renderSecondaryDock();
      }

      function connectEvents(sessionId){
        if(state.es) { try { state.es.close(); } catch(e){} }
        const url = `/api/sessions/${sessionId}/events`;
        const es = new EventSource(url);
        state.es = es;
        es.addEventListener("status", (ev) => {
          const msg = JSON.parse(ev.data);
          const prev = state.status || {};
          state.status = msg.data || {};
          if(state.status.mcp_protocol && (state.status.mcp_protocol !== prev.mcp_protocol || state.status.mcp_ok !== prev.mcp_ok || state.status.mcp_message !== prev.mcp_message)){
            pushRAGMCPRetrieval({
              topic: (state.details?.workflow_context?.current_step) || "crew_retrieval",
              library: (state._allEnvVars || {})["RAG_MCP_LIBRARY"] || "spinalhdl",
              ok: state.status.mcp_ok,
              protocol: state.status.mcp_protocol || "",
              endpoint: state.status.mcp_endpoint || "",
              message: state.status.mcp_message || "",
              hasSnippets: true,
            });
            renderRAGMCPLog();
            renderSecondaryDock();
          }
          renderStatus();
          renderGraph();
          scheduleDetailsFetch();
        });
        es.addEventListener("log", (ev) => {
          const msg = JSON.parse(ev.data);
          pushLog(msg.line || "");
        });
        es.addEventListener("snapshot", (ev) => {
          const msg = JSON.parse(ev.data);
          state.status = (msg.status || msg.data || {});
          state.details = msg.details || null;
          renderStatus();
          renderGraph();
          renderDetailPanels(true);
          void checkEditorTabsForExternalChanges();
          if(Array.isArray(msg.logs)){
            $("logBox").innerHTML = "";
            state.logs = [];
            for(const l of msg.logs) pushLog(l);
          }
        });
        es.onerror = () => {};
      }

      function scheduleDetailsFetch(){
        if(!state.sessionId) return;
        if(state.detailTimer) window.clearTimeout(state.detailTimer);
        state.detailTimer = window.setTimeout(fetchSessionDetails, 320);
      }

      async function fetchSessionDetails(){
        if(!state.sessionId) return;
        if(state.detailFetchInFlight){
          state.detailRefreshQueued = true;
          return;
        }
        state.detailFetchInFlight = true;
        try{
          const data = await apiJson("GET", apiPathForDetails(state.sessionId));
          if(data.status) state.status = data.status;
          state.details = data.details || null;
          renderStatus();
          renderGraph();
          renderDetailPanels();
          await checkEditorTabsForExternalChanges();
        }catch(e){
        }finally{
          state.detailFetchInFlight = false;
          if(state.detailRefreshQueued){
            state.detailRefreshQueued = false;
            scheduleDetailsFetch();
          }
        }
      }

      async function apiJson(method, path, body){
        const res = await fetch(path, {
          method,
          headers: { "Content-Type": "application/json" },
          body: body ? JSON.stringify(body) : undefined
        });
        const txt = await res.text();
        let data = null;
        try { data = JSON.parse(txt); } catch(e) { data = { raw: txt }; }
        if(!res.ok){
          const err = new Error(data && data.error ? data.error : `HTTP ${res.status}`);
          err.payload = data;
          err.status = res.status;
          throw err;
        }
        return data;
      }

      function phasePayloadBase(){
        const outputDir = String(state.capability.outputDir || state.details?.run_dir || "").trim();
        const payload = {
          hdl_target: $("hdlTarget").value,
          max_iterations: parseInt($("maxIter").value, 10) || 3,
        };
        if(state.sessionId) payload.session_id = state.sessionId;
        if(outputDir) payload.output_dir = outputDir;
        if(state.capability.topModule) payload.top_module = state.capability.topModule;
        if(state.capability.verilogPath) payload.verilog_path = state.capability.verilogPath;
        return payload;
      }

      function updateCapabilityFromResponse(action, data){
        const cap = state.capability;
        cap.currentMode = modeForAction(action);
        if(action === "code_generate"){
          cap.code = data;
        }else if(action === "lint_analyze"){
          cap.lintAnalyze = data;
        }else if(action === "lint_fix"){
          cap.lintFix = data;
        }else if(action === "property_generate"){
          cap.propertyGenerate = data;
        }else if(action === "property_validate"){
          cap.propertyValidate = data;
        }

        applyCapabilityContext(
          {
            outputDir: dirnameOfPath(data.design_session_path || ""),
            verilogPath: data.fixed_verilog_path || data.verilog_path || cap.verilogPath,
            propertySetPath: data.property_set_path || cap.propertySetPath,
            topModule: data.top_module || data.result?.module_name || cap.topModule,
          },
          true,
        );
        syncCapabilityFields();
      }

      function clearCapabilityResults(){
        state.capability.code = null;
        state.capability.lintAnalyze = null;
        state.capability.lintFix = null;
        state.capability.propertyGenerate = null;
        state.capability.propertyValidate = null;
      }

      function resetCapabilityState(){
        clearCapabilityResults();
        state.capability.currentMode = "code";
        state.capability.busyAction = "";
        state.capability.outputDir = "";
        state.capability.verilogPath = "";
        state.capability.propertySetPath = "";
        state.capability.topModule = "";
        state.capability.outputDirManual = false;
        state.capability.verilogPathManual = false;
        state.capability.propertySetPathManual = false;
        state.capability.topModuleManual = false;
        syncCapabilityFields();
      }

      async function runPhaseAction(action){
        if(phaseActionsLocked()){
          alert(t("alert.sessionBusy"));
          return;
        }

        state.capability.currentMode = modeForAction(action);

        const base = phasePayloadBase();
        let apiPath = "";
        let payload = { ...base };

        if(action === "code_generate"){
          const prompt = $("promptInput").value.trim();
          if(!prompt){
            alert(t("alert.promptEmpty"));
            return;
          }
          apiPath = "/api/code/generate";
          payload = {
            ...payload,
            prompt,
          };
        }else if(action === "lint_analyze"){
          if(!payload.output_dir){
            alert(t("alert.outputDirRequired"));
            return;
          }
          apiPath = "/api/lint/analyze";
        }else if(action === "lint_fix"){
          if(!payload.output_dir){
            alert(t("alert.outputDirRequired"));
            return;
          }
          apiPath = "/api/lint/fix";
        }else if(action === "property_generate"){
          if(!payload.output_dir){
            alert(t("alert.outputDirRequired"));
            return;
          }
          apiPath = "/api/property/generate";
          payload = {
            ...payload,
            prompt: $("promptInput").value.trim(),
          };
        }else if(action === "property_validate"){
          if(!payload.output_dir){
            alert(t("alert.outputDirRequired"));
            return;
          }
          apiPath = "/api/property/validate";
          if(state.capability.propertySetPath){
            payload.property_set_path = state.capability.propertySetPath;
          }
        }else{
          return;
        }

        state.capability.busyAction = action;
        renderPhaseConsole();
        try{
          const data = await apiJson("POST", apiPath, payload);
          updateCapabilityFromResponse(action, data);
          renderDetailPanels(true);
          if(state.sessionId){
            scheduleDetailsFetch();
          }
        }catch(e){
          alert(e.message);
        }finally{
          state.capability.busyAction = "";
          renderDetailPanels(true);
        }
      }

      async function loadEnv(){
        const data = await apiJson("GET", "/api/env");
        const kv = data.values || {};
        state._allEnvVars = kv;
        const keys = Object.keys(kv).sort().filter(k => !HIDDEN_ENV_KEYS.has(k));
        const body = $("envBody");
        body.innerHTML = "";
        for(const k of keys){
          const row = document.createElement("div");
          row.className = "envRow";
          row.innerHTML = `
            <div class="key">${escapeHtml(k)}</div>
            <input value="${escapeHtml(kv[k])}" data-key="${escapeHtml(k)}" />
          `;
          body.appendChild(row);
        }
        if(keys.length === 0){
          body.innerHTML = `<div class="muted">${escapeHtml(t("settings.emptyEnv"))}</div>`;
        }
        return kv;
      }

      function collectFormUpdates(){
        const inputs = $("envBody").querySelectorAll("input[data-key]");
        const updates = {};
        for(const inp of inputs){
          updates[inp.dataset.key] = inp.value;
        }
        if(state._allEnvVars){
          for(const [k, v] of Object.entries(state._allEnvVars)){
            if(HIDDEN_ENV_KEYS.has(k) && !(k in updates)){
              updates[k] = v;
            }
          }
        }
        updates["RAG_MCP_ENABLED"] = state.ragMCPEnabled ? "true" : "false";
        return updates;
      }

      async function pushEnvUpdates(updates, persist){
        await apiJson("POST", "/api/env", { values: updates, persist: persist !== false });
        for(const [k, v] of Object.entries(updates)){
          if(state._allEnvVars) state._allEnvVars[k] = v;
        }
        renderRAGMCPStatus();
      }

      async function saveEnv(){
        const updates = collectFormUpdates();
        await pushEnvUpdates(updates, true);
      }

      async function applyEnv(){
        const updates = collectFormUpdates();
        await pushEnvUpdates(updates, false);
      }

      async function cancelEnv(){
        if(state.originalEnvValues){
          for(const [k, v] of Object.entries(state.originalEnvValues)){
            if(state._allEnvVars) state._allEnvVars[k] = v;
            const inp = document.querySelector(`#envBody input[data-key="${k.replace(/\\/g, '\\\\').replace(/"/g, '\\"')}"]`);
            if(inp) inp.value = v;
          }
          state.ragMCPEnabled = !(["0","false","no","off"].includes(
            String(state.originalEnvValues["RAG_MCP_ENABLED"] || "true").toLowerCase()
          ));
          const toggle = $("ragMCPToggle");
          if(toggle) toggle.checked = state.ragMCPEnabled;
        }
        renderRAGMCPStatus();
        closeDrawer();
      }

      function openDrawer(){
        $("drawer").classList.add("open");
        $("drawer").setAttribute("aria-hidden","false");
      }

      function closeDrawer(){
        $("drawer").classList.remove("open");
        $("drawer").setAttribute("aria-hidden","true");
      }

      $("settingsBtn").onclick = async () => {
        openDrawer();
        const toggle = $("ragMCPToggle");
        if(toggle){
          const enabledRaw = (state._allEnvVars && state._allEnvVars["RAG_MCP_ENABLED"] || "true").trim().toLowerCase();
          toggle.checked = !(enabledRaw in {0:"", false:"", no:"", off:""});
          state.ragMCPEnabled = toggle.checked;
        }
        try { await loadEnv(); state.originalEnvValues = Object.assign({}, state._allEnvVars); renderRAGMCPStatus(); } catch(e){ $("envBody").innerHTML = `<div class="muted">${escapeHtml(t("settings.loadFailed", { message: e.message }))}</div>`; }
      };
      $("ragMCPToggle") && ($("ragMCPToggle").onchange = (ev) => {
        state.ragMCPEnabled = ev.target.checked;
        renderRAGMCPStatus();
      });
      $("ragMCPTestBtn") && ($("ragMCPTestBtn").onclick = async () => {
        const btn = $("ragMCPTestBtn");
        const result = $("ragMCPTestResult");
        btn.disabled = true;
        btn.textContent = "Testing...";
        if(result) result.textContent = "";
        try {
          await applyEnv();
          const data = await apiJson("POST", "/api/rag-mcp/test");
          state.status = state.status || {};
          state.status.mcp_ok = data.ok;
          state.status.mcp_protocol = data.protocol || "local";
          state.status.mcp_endpoint = data.endpoint || "";
          state.status.mcp_message = data.message || "";
          pushRAGMCPRetrieval({
            topic: "test_connection",
            library: (state._allEnvVars || {})["RAG_MCP_LIBRARY"] || "spinalhdl",
            ok: data.ok,
            protocol: data.protocol || "local",
            endpoint: data.endpoint || "",
            message: data.message || "",
            hasSnippets: data.has_snippets || false,
          });
          renderRAGMCPStatus();
          renderSecondaryDock();
          if(data.ok){
            if(result) result.textContent = "OK — " + (data.protocol || "?");
            if(result) result.style.color = "var(--ok)";
          } else {
            if(result) result.textContent = "FAIL — " + (data.message || "connection error");
            if(result) result.style.color = "var(--bad)";
          }
        } catch(e) {
          if(result) result.textContent = "Error: " + e.message;
          if(result) result.style.color = "var(--bad)";
        } finally {
          btn.disabled = false;
          btn.textContent = t("ragMCP.testBtn") || "Test Connection";
        }
      });
      $("themeBtn").onclick = () => {
        applyTheme(state.theme === "light" ? "dark" : "light");
      };
      $("resetLayoutBtn").onclick = () => {
        applyLayoutPrefs(DEFAULT_LAYOUT_PREFS);
      };
      $("demoScenarioBar").addEventListener("click", (ev) => {
        const btn = ev.target.closest("[data-demo-scenario]");
        if(!btn) return;
        applyDemoScenario(btn.dataset.demoScenario || "");
      });
      $("cancelEnvBtn") && ($("cancelEnvBtn").onclick = async () => {
        try { await cancelEnv(); } catch(e){ alert(e.message); }
      });
      $("applyEnvBtn") && ($("applyEnvBtn").onclick = async () => {
        try { await applyEnv(); } catch(e){ alert(e.message); }
      });
      $("saveEnvBtn").onclick = async () => {
        try { await saveEnv(); closeDrawer(); } catch(e){ alert(e.message); }
      };
      $("languageSelect").onchange = (ev) => {
        applyLanguage(ev.target.value);
      };
      $("stopBtn").onclick = async () => {
        if(!state.sessionId) return;
        state.stopRequestInFlight = true;
        syncRunButtons();
        try{
          const data = await apiJson("POST", apiPathForStop(state.sessionId));
          if(data.message){
            state.status = {
              ...(state.status || {}),
              run_status: "stopping",
              stop_requested: true,
              stop_message: data.message,
            };
            renderStatus();
          }
        }catch(e){
          alert(e.message);
        }finally{
          state.stopRequestInFlight = false;
          syncRunButtons();
        }
      };

      $("followLogBtn").onclick = () => {
        state.followLog = !state.followLog;
        syncFollowLogButton();
        if(state.followLog){
          const logBox = $("logBox");
          logBox.scrollTop = logBox.scrollHeight;
        }
      };

      $("logBox").addEventListener("scroll", () => {
        state.followLog = isNearBottom($("logBox"));
        syncFollowLogButton();
      });

      $("diagramWrap").addEventListener("wheel", (ev) => {
        ev.preventDefault();
        const factor = ev.deltaY < 0 ? 1.12 : 0.89;
        zoomGraphBy(factor, graphClientToSvgPoint(ev));
      }, { passive:false });
      $("diagramWrap").addEventListener("pointerdown", startGraphPan);
      $("diagramWrap").addEventListener("pointermove", handleGraphPointerMove);
      $("diagramWrap").addEventListener("pointerup", finishGraphPan);
      $("diagramWrap").addEventListener("pointercancel", finishGraphPan);
      $("diagramWrap").addEventListener("dblclick", resetGraphView);
      $("graphZoomOutBtn").onclick = () => zoomGraphBy(0.86);
      $("graphZoomInBtn").onclick = () => zoomGraphBy(1.16);
      $("graphResetViewBtn").onclick = () => resetGraphView();

      $("phaseOutputDir").addEventListener("input", () => captureCapabilityField("phaseOutputDir", "outputDir", "outputDirManual"));
      $("phaseVerilogPath").addEventListener("input", () => captureCapabilityField("phaseVerilogPath", "verilogPath", "verilogPathManual"));
      $("phasePropertySetPath").addEventListener("input", () => captureCapabilityField("phasePropertySetPath", "propertySetPath", "propertySetPathManual"));
      $("phaseTopModule").addEventListener("input", () => captureCapabilityField("phaseTopModule", "topModule", "topModuleManual"));

      $("phaseSyncBtn").onclick = () => {
        state.capability.outputDirManual = false;
        state.capability.verilogPathManual = false;
        state.capability.propertySetPathManual = false;
        state.capability.topModuleManual = false;
        syncCapabilityContextFromDetails(true);
        renderDetailPanels(true);
      };

      $("phaseClearBtn").onclick = () => {
        clearCapabilityResults();
        renderDetailPanels(true);
      };

      $("phaseModeNav").addEventListener("click", (ev) => {
        const btn = ev.target.closest("[data-mode-nav]");
        if(!btn) return;
        state.capability.currentMode = normalizeCapabilityMode(btn.dataset.modeNav || "code");
        renderStatus();
        renderDetailPanels(true);
      });
      $("workspaceModeNav").addEventListener("click", (ev) => {
        const btn = ev.target.closest("[data-mode-nav]");
        if(!btn) return;
        state.capability.currentMode = normalizeCapabilityMode(btn.dataset.modeNav || "code");
        setSecondaryView("assist", false);
        renderStatus();
        renderDetailPanels(true);
      });
      $("modeOverviewGrid").addEventListener("click", (ev) => {
        const btn = ev.target.closest("[data-mode-nav]");
        if(!btn) return;
        state.capability.currentMode = normalizeCapabilityMode(btn.dataset.modeNav || "code");
        setSecondaryView("assist", false);
        renderStatus();
        renderDetailPanels(true);
      });
      $("workspaceModeRail").addEventListener("click", (ev) => {
        const btn = ev.target.closest("[data-mode-nav]");
        if(!btn) return;
        state.capability.currentMode = normalizeCapabilityMode(btn.dataset.modeNav || "code");
        setSecondaryView("assist", false);
        renderStatus();
        renderDetailPanels(true);
      });
      $("secondaryTabs").addEventListener("click", (ev) => {
        const btn = ev.target.closest("[data-dock-view]");
        if(!btn) return;
        setSecondaryView(btn.dataset.dockView || "assist");
        renderSecondaryDock();
      });
      $("statusPanelToggle").addEventListener("click", (ev) => {
        const btn = ev.target.closest("[data-status-panel]");
        if(!btn) return;
        setEditorPanelMode(btn.dataset.statusPanel || "status");
      });
      $("editorTabStrip").addEventListener("click", (ev) => {
        const closeBtn = ev.target.closest("[data-editor-close]");
        if(closeBtn){
          ev.stopPropagation();
          closeEditorTab(closeBtn.dataset.editorClose || "");
          return;
        }
        const tabBtn = ev.target.closest("[data-editor-tab]");
        if(tabBtn){
          activateEditorTab(tabBtn.dataset.editorTab || "");
        }
      });
      $("editorTextarea").addEventListener("input", () => {
        syncActiveTabFromTextarea();
      });
      $("editorTextarea").addEventListener("scroll", () => {
        const textarea = $("editorTextarea");
        const highlight = $("editorHighlight");
        highlight.scrollTop = textarea.scrollTop;
        highlight.scrollLeft = textarea.scrollLeft;
      });
      $("editorSaveBtn").onclick = async () => {
        const tab = activeEditorTab();
        if(!tab){ alert(t("editor.alert.noActiveTab")); return; }
        try{
          await saveEditorTab(tab);
        }catch(e){
          alert(e.message || t("editor.status.saveFailed"));
        }
      };
      $("editorReloadBtn").onclick = async () => {
        const tab = activeEditorTab();
        if(!tab){ alert(t("editor.alert.noActiveTab")); return; }
        if(isTabDirty(tab) && !window.confirm(t("editor.alert.unsaved"))){
          return;
        }
        await refreshEditorTabFromServer(tab, { allowDirty: true });
      };
      $("editorFindBtn").onclick = () => openEditorSearch("find");
      $("editorReplaceBtn").onclick = () => openEditorSearch("replace");
      $("editorUndoBtn").onclick = () => editorUndo();
      $("editorRedoBtn").onclick = () => editorRedo();
      $("editorSearchCloseBtn").onclick = () => closeEditorSearch();
      $("editorFindNextBtn").onclick = () => findInActiveTab();
      $("editorReplaceOneBtn").onclick = () => findInActiveTab({ replace: true });
      $("editorReplaceAllBtn").onclick = () => findInActiveTab({ replaceAll: true });
      $("editorConflictBanner").addEventListener("click", async (ev) => {
        const action = ev.target.closest("[data-editor-action]")?.dataset.editorAction;
        const tab = activeEditorTab();
        if(!action || !tab) return;
        if(action === "dismiss-conflict"){
          tab.conflict = false;
          renderEditorPanel();
          return;
        }
        if(action === "reload-server"){
          if(isTabDirty(tab) && !window.confirm(t("editor.alert.unsaved"))){
            return;
          }
          await refreshEditorTabFromServer(tab, { allowDirty: true });
          return;
        }
        if(action === "force-save"){
          try{
            if(tab.serverRevision?.mtime_ns){
              tab.revision = normalizeRevision(tab.serverRevision);
            }
            await saveEditorTab(tab, { force: true });
          }catch(e){
            alert(e.message || t("editor.status.saveFailed"));
          }
        }
      });

      $("phaseSummaryGrid").addEventListener("click", (ev) => {
        const btn = ev.target.closest("button[id]");
        if(!btn) return;
        if(btn.id === "phaseCodeGenerateBtn") runPhaseAction("code_generate");
        if(btn.id === "phaseLintAnalyzeBtn") runPhaseAction("lint_analyze");
        if(btn.id === "phaseLintFixBtn") runPhaseAction("lint_fix");
        if(btn.id === "phasePropertyGenerateBtn") runPhaseAction("property_generate");
        if(btn.id === "phasePropertyValidateBtn") runPhaseAction("property_validate");
      });

      $("previewBackdrop").onclick = () => closePreview();
      $("closePreviewBtn").onclick = () => closePreview();

      document.addEventListener("keydown", (ev) => {
        if(ev.key === "Escape"){
          closePreview();
          if(state.editor.searchVisible){
            closeEditorSearch();
          }
        }
        if((ev.ctrlKey || ev.metaKey) && ev.key.toLowerCase() === "s"){
          if(state.editor.panelMode === "editor" && activeEditorTab()){
            ev.preventDefault();
            $("editorSaveBtn").click();
          }
        }
        if((ev.ctrlKey || ev.metaKey) && ev.key.toLowerCase() === "f"){
          if(state.editor.panelMode === "editor"){
            ev.preventDefault();
            openEditorSearch("find");
          }
        }
      });

      document.addEventListener("pointermove", (ev) => {
        handleResizePointerMove(ev);
      });
      document.addEventListener("pointerup", () => finishResize(true));
      document.addEventListener("pointercancel", () => finishResize(false));

      for(const gutter of document.querySelectorAll(".gutter[data-resize]")){
        gutter.addEventListener("pointerdown", (ev) => startResize(gutter.dataset.resize || "", ev));
        gutter.addEventListener("dblclick", () => applyLayoutPrefs(DEFAULT_LAYOUT_PREFS));
      }

      window.addEventListener("resize", () => {
        if(state.layoutPrefs){
          applyLayoutPrefs(state.layoutPrefs, false);
        }
      });

      document.addEventListener("click", (ev) => {
        const link = ev.target.closest("a[data-preview-url]");
        if(!link) return;
        if(ev.defaultPrevented) return;
        if(ev.button !== 0) return;
        if(ev.metaKey || ev.ctrlKey || ev.shiftKey || ev.altKey) return;
        ev.preventDefault();
        openWorkspaceFile(
          link.dataset.previewUrl || link.getAttribute("href") || "",
          link.dataset.previewTitle || link.textContent.trim(),
          link.dataset.previewPath || ""
        );
      });
      window.addEventListener("focus", () => {
        void checkEditorTabsForExternalChanges();
      });
      window.addEventListener("beforeunload", (ev) => {
        if(hasDirtyTabs()){
          ev.preventDefault();
          ev.returnValue = "";
        }
      });

      $("runBtn").onclick = async () => {
        const prompt = $("promptInput").value.trim();
        if(!prompt){ alert(t("alert.promptEmpty")); return; }
        const payload = {
          prompt,
          max_iterations: parseInt($("maxIter").value, 10),
          hdl_target: $("hdlTarget").value,
        };
        try{
          const data = await apiJson("POST", "/api/v1/agent/runs", payload);
          state.sessionId = data.session_id;
          $("sessionId").textContent = data.session_id;
          $("sessionId").title = data.session_id;
          if(state.detailTimer) window.clearTimeout(state.detailTimer);
          state.logs = [];
          state.details = null;
          state.detailFetchInFlight = false;
          state.detailRefreshQueued = false;
          state.detailRenderSignature = "";
          state.followLog = true;
          state.stopRequestInFlight = false;
          resetCapabilityState();
          closePreview();
          renderLogs();
          syncFollowLogButton();
          syncRunButtons();
          renderDetailPanels(true);
          connectEvents(data.session_id);
          scheduleDetailsFetch();
        }catch(e){
          alert(e.message);
        }
      };

      $("uploadBtn").onclick = () => $("fileInput").click();

      $("fileInput").onchange = async () => {
        const file = $("fileInput").files[0];
        if (!file) return;
        const originalPrompt = $("promptInput").value;
        $("promptInput").value = "[Uploading " + file.name + "...]";
        $("uploadBtn").disabled = true;
        try {
          const buffer = await file.arrayBuffer();
          const resp = await fetch("/api/upload-prompt", {
            method: "POST",
            headers: { "Content-Type": file.type || "application/octet-stream" },
            body: buffer,
          });
          if (!resp.ok) {
            const err = await resp.json().catch(function(){ return {error: resp.statusText}; });
            throw new Error(err.error || "Upload failed");
          }
          const data = await resp.json();
          $("promptInput").value = data.text;
        } catch (e) {
          alert("Upload failed: " + e.message);
          $("promptInput").value = originalPrompt;
        } finally {
          $("uploadBtn").disabled = false;
          $("fileInput").value = "";
        }
      };

      $("openWaveformBtn").onclick = async () => {
        if (!state.sessionId) { alert("No active session."); return; }
        var artifacts = (state.details && state.details.artifacts) || [];
        var vcdArtifact = null;
        for (var i = 0; i < artifacts.length; i++) {
          var a = artifacts[i];
          var rel = a.relative_path || a.name || "";
          if (rel.endsWith && rel.endsWith(".vcd")) { vcdArtifact = a; break; }
          if (a.label === "waveform_vcd" || a.label === "final_vcd") { vcdArtifact = a; break; }
        }
        if (!vcdArtifact) { alert("No waveform file found for this session."); return; }
        try {
          var path = vcdArtifact.relative_path || vcdArtifact.name || "waveform.vcd";
          var resp = await apiJson("POST", "/api/v1/agent/runs/" + state.sessionId + "/open-waveform", { path: path });
          if (!resp.ok) {
            alert(resp.error || "Failed to launch GTKWave");
            return;
          }
        } catch (e) {
          alert("Failed to open waveform: " + e.message);
        }
      };

      async function boot(){
        loadTheme();
        loadLanguage();
        loadLayoutPrefs();
        loadSecondaryView();
        try{
          const kv = await loadEnv();
          const syntax = !["0","false","no","off"].includes(String(kv.ENABLE_VERILATOR_SYNTAX_CHECK || "1").toLowerCase());
          const sim = !["0","false","no","off"].includes(String(kv.ENABLE_VERILATOR_SIMULATION || "1").toLowerCase());
          state.status = {
            ...state.status,
            hdl_target: kv.HDL_TARGET || "spinalhdl",
            verilator_syntax: syntax,
            verilator_simulation: sim,
            max_iterations: parseInt(kv.MAX_ITERATIONS || "3", 10) || 3,
          };
          $("hdlTarget").value = state.status.hdl_target;
          $("maxIter").value = String(state.status.max_iterations);
          $("promptInput").value = kv.SPINAL_PROMPT || "";
        }catch(e){}
        renderStatus();
        renderGraph();
        renderRAGMCPStatus();
        renderSecondaryDock();
        applyLanguage(state.lang, false);
        renderLogs();
        syncFollowLogButton();
        $("sessionId").title = $("sessionId").textContent || "-";
      }

      boot();
