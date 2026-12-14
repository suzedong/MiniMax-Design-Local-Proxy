# MiniMax Design 本地代理开发说明

> **适用范围**：当前目录中的 FastAPI 本地代理程序及 PySide6 + Qt Quick/QML 桌面管理器。
> **项目定位**：程序按本地自用项目维护，不计划发布；不主动推进公开分发、签名、公证或发布前净机验收。现有打包配置仅作可选的本地运行与开发资产。
> **Design 实例边界**：Windows 和 macOS 上的 MiniMax Design 不会出现两个版本并存，程序不允许，也不可能多开；不得把多版本安装、多 App 共存或多开列为兼容/验收目标。多版本网关档案仅用于顺序升级、版本哈希识别和备份隔离。Design 通过自动升级更新，没有旧版安装包；真实低版本拒绝、自然跨 Build 升级和安装器并发不能主动安排，不列为待办，只能在未来自动升级时顺带观察，不得用受控修改的启动记录冒充自然升级。
> **核对日期**：2026-12-14。
> **使用说明**：程序职责、当前路由、工作流、输入、启动和运行边界统一维护在 [README.md](README.md)，本文不重复这些内容。
> **核验记录**：公共/跨平台证据及平台索引维护在 [VERIFICATION.md](VERIFICATION.md)，Windows、macOS 专属证据和未验证项分别维护在 [VERIFICATION-WINDOWS.md](VERIFICATION-WINDOWS.md) 与 [VERIFICATION-MACOS.md](VERIFICATION-MACOS.md)；本文不保存核验明细。
> **调研、对照与设计**：MiniMax Design 端、ComfyUI 端及 tela 运行时调研、能力—代理关系和 tela 接入设计统一维护在[能力分析与代理设计](docs/minimax-design-capability-analysis.md)。
> **系统架构**：整体组成与连接关系见[可交互架构图](docs/system-architecture.html)，另提供 [README 静态 SVG](docs/system-architecture.svg) 和 [Archify 源文件](docs/system-architecture.json)。

## 一、文件职责

| 文件 | 职责 |
| --- | --- |
| `README.md` | 使用说明及当前行为：程序职责、路由、工作流、输入、启动和运行边界 |
| `AGENTS.md` | 开发导航、模板调整规范和文档治理 |
| [DEVELOPMENT_PLAN.md](DEVELOPMENT_PLAN.md) | 双平台共同未完成任务、共同验收标准、执行规则及平台计划索引；已完成条目直接移除，不在计划文档中保留 |
| [DEVELOPMENT_PLAN-WINDOWS.md](DEVELOPMENT_PLAN-WINDOWS.md) | Windows 专属未完成任务和验收标准 |
| [DEVELOPMENT_PLAN-MACOS.md](DEVELOPMENT_PLAN-MACOS.md) | macOS 专属未完成任务和验收标准 |
| `VERIFICATION.md` | 公共/跨平台核验证据、共同未验证项及 Windows/macOS 分册索引 |
| [VERIFICATION-WINDOWS.md](VERIFICATION-WINDOWS.md) | Windows 专属 Design 客户端、桌面、打包、平台测试证据及未验证项 |
| [VERIFICATION-MACOS.md](VERIFICATION-MACOS.md) | macOS 专属 Design 客户端、桌面、权限、打包和平台测试证据及未验证项 |
| [docs/minimax-design-capability-analysis.md](docs/minimax-design-capability-analysis.md) | MiniMax Design、ComfyUI、tela 与其他相关运行时的调研、能力—代理对照及 tela 接入设计；当前行为以 README 为准，未完成事项见 Windows 开发计划，验收明细见 VERIFICATION 系列 |
| [docs/lan-agent-image-gateway.md](docs/lan-agent-image-gateway.md) | 尚未开发的局域网 Agent 图片生成网关需求、公共 `/v1` API、MCP/Skill 方案和实施计划；不是当前行为说明，完成后当前行为以 README 为准 |
| `docs/minimax-design-capability-proxy-map.svg` | 能力调研及代理对照文档引用的关系图 |
| [docs/project-memory.md](docs/project-memory.md) | TRAE 项目记忆的单向只读镜像，供跨机器同步；源文件由 TRAE 维护在本机记忆目录，修改须回到 TRAE 记忆后再运行 `scripts/sync_project_memory.py`；可能包含经验和行为结论，但不替代 README 当前行为说明 |
| `docs/assets/evidence/` | 从 `generated_files/` 迁出的文档引用证据，按原证据目录结构存放；只收 README、VERIFICATION 系列点名的证据图片、必要音视频样本及摘要、指标 JSON，其余运行产物仍留在 `generated_files/` |
| `docs/system-architecture.html` | 固定源码 revision `4153497`（2026-12-10 刷新）的可交互系统架构图，展示客户端、控制台、网关、代理、ComfyUI、云端、工作流和存储关系及源码定位；未展开全部内部模块，不替代当前行为说明 |
| `docs/system-architecture.svg` | README 引用的同一 revision 静态系统架构图 |
| `docs/system-architecture.json` | Archify 可编辑源文件，固定同一 revision 的组件、连接和说明卡片 |
| [docs/code-architecture-analysis.html](docs/code-architecture-analysis.html) | Archify 代码架构诊断快照（代码基线 `dcc68c8` 及同工作树的 `_summarize_preflight` 复杂度收敛，2026-12-10 重新生成）：Python 模块依赖、复杂度热点及目标分层检查，当前 0 error、2 个文件集中度 warning；仅作该基线的静态维护参考，不替代当前行为说明 |
| `docs/h3-console-visual-design.svg` | 截至 `0d2a56c` 及 2026-12-10 工作树改动的主控制台 QML 界面静态设计基线，展示网关管理入口、四列状态区（运行状态与本地健康监测并列）、含参数列的最近任务及日志区域；演示数据不代表运行状态 |
| `docs/h3-console-settings-design.svg` | 截至 2026-12-14 工作树的设置窗口 QML 静态设计基线：ComfyUI 服务地址、生成目录与启动两栏下方依次是独立的 tela 本地图片面板和独占一整行的十项接管开关（多角度、重打光、故事板、重绘、擦除、扩图、高清、去背景、全景、图层拆分），宽窗 10 列一行、窄窗 3 列分行；采用 `1120×1686` 加高画布同时展示展开的档案目录和导入预览，默认窗口为 `1120×900`；默认 900 高度下常规内容也需滚动，`1120×1200` 可容纳档案目录折叠且无导入预览的常规内容，展开档案或导入预览后继续增加滚动范围；演示数据不代表运行状态 |
| `src/proxy.py` | FastAPI 路由、本地健康与经令牌校验的回环关闭接口、官方云端转发（含普通 Design 与独立 Vibe 上游）、本地任务调度（含可选 tela `image.t2i`/`image.edit`/`image.enhance`/`video.t2v`/`video.keyframes`/`video.r2v` 分支、首末帧及 R2V 图音素材下载转 data URI、精确 Storyboard 转换图分流、tela 视频 job 轮询、下载、取消分流及按 provider job ID 恢复，特定图像执行错误与擦除框内未重绘的一次同实例重试）、全景输出下载后的左右镜像接缝混合与文件下载 |
| `src/design_vibe.py` | Multi-Shot 与 Relight Vibe DAG 请求校验、角度/zoom 和灯光参数到提示词的转换（多角度 LoRA 的 `<sks>` 触发词；重打光默认输出 2509 Relight LoRA 的描述式提示词与 `重新照明,` 触发词，显式选择 H3 引擎或存在非空灯光参考图时使用参数式 H3 提示词）及 Vibe 响应 envelope；不负责 HTTP 路由、任务存储或 ComfyUI 调度 |
| `src/storyboard.py` | 实验性 Storyboard Vibe DAG 请求校验/转换，以及单张多格提示组装（`1–5` 行列且总格数至少 2、按句分配各格、固定景别与连续性要求、按最大边长选 1K/2K/4K）；不负责 HTTP 路由、任务存储或 ComfyUI 调度，也不再做逐镜生成与 FFmpeg 拼版 |
| `src/image_erase.py` | Seedream 重绘/擦除 bbox 白名单校验、归一化多框到原图尺寸 PNG mask 与框内涂黑画布的编码、内部 `erase_mask`、`inpaint_canvas` 和区域约束提示词准备，以及框内输出是否仍为涂黑画布的自检；不负责 HTTP 路由、素材上传或 ComfyUI 调度 |
| `src/image_outpaint.py` | Nano 扩图画布与 `org_input` 的解码、非白内容几何估计、小范围位置配准、扩展方向判定及固定英文扩图提示词生成；任务提交前的下载、解码、几何估计或配准不可恢复时返回失败，由路由转发云端，任务创建后的准备失败则标记任务失败；不负责 HTTP 路由、素材上传或 ComfyUI 调度 |
| `src/image_panorama.py` | 360 全景请求的 2:1 宽高解析、全景提示词识别、参考图居中投影到纯绿 ERP 画布（已是 2:1 时铺满）、固定补全提示词构造及输出左右条带镜像余弦混合的接缝后处理；不负责 HTTP 路由、素材下载或 ComfyUI 调度 |
| `src/proxy_guards.py` | 全监听模式 Host/Origin 校验、来源规范化及非回环访问令牌校验，不含路由与任务调度 |
| `src/runtime_paths.py` | 区分源码/打包运行模式，统一只读资源、用户配置覆盖、数据、日志和启动记录路径 |
| `src/proxy_logging.py` | 桌面托管代理的 stdout/stderr UTF-8 文件流、4 MiB 阈值、单份 `.1` 备份及内部启用环境变量，以及请求 path 和单行错误摘要的安全日志格式化；不负责路由决策、桌面日志读取、诊断脱敏或清除 |
| `src/workflows.py` | 读取及深度合并配置、未知固定键来源提醒、选择模板、转换输入并写入节点绑定，统一解析模板资源和相对存储路径；另提供视频模式选择、参考图/音频来源及 tela 请求的比例/分辨率/时长/seed 与高清目标参数只读解析 |
| `src/tela.py` | 默认关闭的 tela 普通文生图、openai 无参考全景 T2I/参考图编辑（含精确 Storyboard 转换图）/单图高清/标准 H3 T2V、首末帧和普通图音 R2V 资格判断、节点 URL/API key 校验、独立活动容量与按 `image`/`upscaler`/`video`/`video_ref` 隔离的预检缓存、OpenAI 风格图片生成/编辑与独立 upscaler 请求、可选 `first_frame`/`last_frame`/`refs` 的视频 job 提交/轮询/内容下载/删除和同源输出下载、提交未知错误；不负责 HTTP 路由、素材下载、SQLite 任务存储、ComfyUI 调度或固定多帧/控制/续片模式 |
| `src/comfy.py` | 三实例负载选择与活动计数、图片/音频素材 URL 校验、安全下载及 MIME 识别和上传、续片末帧提取、有界错误读取、执行错误分类与异常栈日志、执行与输出下载 |
| `src/tasks.py` | SQLite 任务状态、Vibe DAG 标识与参数摘要、活动请求指纹、`task_executors` 执行器旁路记录、本地输出文件索引和待删除路径；带可信输出根校验的一键清除 JSON 清单 |
| `src/app_version.py` | 桌面、代理健康接口和打包元数据共用的唯一应用版本源 |
| `config.yaml` | ComfyUI、可选 tela 文生图/编辑/高清/视频执行器、云端、监听地址、存储目录和工作流绑定配置 |
| `requirements.txt` | 代理核心运行依赖，供 `requirements-desktop.txt` 引用及无界面启动脚本安装 |
| `requirements-desktop.txt` | 引用核心依赖并增加 PySide6-Essentials，仅桌面控制台启动和构建需要 |
| `requirements-dev.txt` | 引用桌面测试依赖并增加 Ruff，供开发质量门禁使用 |
| `requirements.lock` | 完整运行与桌面依赖的可复现锁定解析，供本地测试与构建核验；直接依赖范围仍以 requirements*.txt 为准 |
| `requirements-dev.lock` | 在 `requirements.lock` 基础上锁定 Ruff 的开发质量环境 |
| `requirements-build.in` / `requirements-build.txt` | PyInstaller 构建直接输入及包含运行/桌面依赖的完整锁定构建环境 |
| `ruff.toml` | Python 静态检查范围、核心/import 规则及隔离测试的有限 E402 豁免 |
| `tests/` | 单元测试；`proxy_state_support.py` 提供代理与桌面测试共享的临时配置、夹具和 `ProxyStateTestCase`，测试按代理状态、桌面状态和 Design 网关分为独立模块 |
| `scripts/check_quality.py` | 跨平台依次执行 Ruff 与全量 `unittest` 的开发质量入口 |
| `scripts/sync_project_memory.py` | 把本项目的 TRAE 项目记忆单向覆盖写入 `docs/project-memory.md`：按项目目录名自动定位记忆文件，可用 `--source` 指定；不回写记忆、不做校验或合并 |
| `scripts/smoke_frozen.py` | 对 PyInstaller 冻结包执行临时配置/数据启动、健康与资源检查、代理停止及可选 offscreen QML 冒烟 |
| `scripts/probe_h3_relight.py` | 独立的 H3 Image Edit 重打光近似效果探针：复用 `design_vibe` 的生产校验和提示词转换，读取 Design relight 请求或手动灯参数，离线渲染或提交单个 ComfyUI 实例，并归档请求、工作流、prompt id 和输出；不是生产路由本身或等价性证明 |
| `scripts/probe_storyboard_shots.py` | 独立的 Storyboard 逐镜生成与本地拼版原型：读取显式镜头清单，逐镜调用生产 H3 图片工作流，使用现有 FFmpeg 统一单元格尺寸并按顺序叠加为总图，归档工作流、原图、单元格和 manifest；不接 Storyboard DAG、自动拆镜或生产任务调度，与 `src/storyboard.py` 的实验性 DAG 适配器相互独立 |
| `_ref_官方模板/H3/API/` | 官方 H3 API Format JSON 基准；R2V 参考音频和 H3 Image 多参考编辑使用独立派生模板，不修改参考件 |
| `_ref_官方模板/Music3/API/` | 当前生产配置直接读取的官方 Music3 API Format JSON，不修改参考件 |
| `workflows/` | 代理派生生产模板：H3 R2V 参考音频版、H3 Image 1–16 图编辑版、Qwen-Image-Edit-2511 局部重绘版（重绘/擦除共用，mask 合成回原图）、Qwen-Image-Edit-2511 扩图版（整图重绘后放回画布尺寸）、Qwen-Image-2.1 全景 outpaint 版（绿色 2:1 画布补全后经 SeedVR2 放大）、SeedVR2 单图高清放大版、BiRefNet V2 单图抠图版、Qwen-Image-Layered 单图多层拆分版（层数默认 2、可由请求 `layers` 指定 1–16）、Qwen-Image-Edit-2511 多角度版和 Qwen-Image-Edit-2509 重打光版（Relight LoRA + 4-step Lightning） |
| `scripts/start_console.ps1` | Windows 默认入口：创建或复用虚拟环境、安装核心与 PySide6 桌面依赖并启动 QML 控制台 |
| `scripts/start_proxy.ps1` | Windows 无界面入口：创建虚拟环境、安装依赖并启动代理 |
| `src/proxy_client.py` | QML 桌面应用薄入口：在导入 Qt 前分派内部代理/网关子进程，随后启动桌面应用 |
| `src/desktop_runtime.py` | GUI 无关的桌面会话、状态机、Worker、进程控制、Design 网关检测缓存与启动/恢复门禁、显式补丁准备/导出/替换、档案自动登记计划、导入预览/确认及本地条目移除、代理日志增量读取/清除及代理身份校验；不导入 Qt |
| `src/desktop_probes.py` | 平台进程探测、健康/最近任务 HTTP 探测与本地关闭请求、Design 启动记录匹配和有界探测线程池；不导入桌面运行时 |
| `src/desktop_controller.py` | Qt controller/model、定时器、设置草稿、档案目录模型、补丁导出与替换确认、导入预览与确认、移除确认及忙碌/互斥状态、窗口及原生文件/目录对话框桥接 |
| `src/qml/` | 主窗口、设置窗口、HUD 组件、主题和 QML 模块声明；呈现状态并转发用户意图 |
| `scripts/start_design.ps1` | Windows 开发诊断/恢复入口：选择开发环境 Python，向 Windows Python 网关适配器转发启动或恢复参数；桌面发行包不调用此脚本 |
| `src/gateway_common.py` | Windows/macOS 网关共享实现：统一文件/备份状态与检测结果、网关哈希和代码特征校验、显式补丁候选/导出/替换前身份复核、按原始哈希隔离备份及旧平铺兼容、元数据校验、补丁/恢复流程、启动记录格式和代理健康请求，并保留既有转换标识及原子写入导入路径；不含平台安装识别、进程探测与启动方式 |
| `src/gateway_profiles.py` | 内置多版本网关档案、严格 schema v1 校验、本地合并/哈希匹配、文件摘要、导入差异计划、显式替换的仅新增/一致自动登记计划及本地条目删除计划、供网关复用的原子写入及确认后的档案原子提交；不含安装探测、备份状态解析与执行或 QML 交互 |
| `src/design_gateway.py` | macOS 标准库 Design 网关适配器：安装发现、版本支持判断、同步状态检测、进程识别、`open -n` 启动、显式补丁准备/导出/替换、操作前复核、平台健康身份校验和命令行入口；补丁、备份、恢复与启动记录复用 `gateway_common` |
| `src/windows_gateway.py` | Windows Python Design 网关适配器：版本资源读取、安装发现与支持判断、同步状态检测、进程快照识别、`Popen` 启动、显式补丁准备/导出/替换、操作前复核、平台健康身份校验和命令行入口；补丁、备份、恢复与启动记录复用 `gateway_common` |
| `src/desktop_services.py` | 桌面设置持久化、单实例通信和诊断脱敏 |
| `src/process_identity.py` | Windows/macOS 进程启动令牌核验，供代理接管、停止和客户端启动记录使用 |
| `packaging/MiniMaxDesignLocalProxy.spec` | PyInstaller `onedir` 构建：主程序、生产配置/模板、应用 QML、图标、平台 FFmpeg 和 macOS Bundle 配置 |
| `packaging/hooks/hook-PySide6.QtQml.py` | 定向收集控制台使用的 Qt QML 模块，避免引入无关 Qt/WebEngine 组件 |
| `assets/` | 应用图标：`h3_proxy.png` 源图及派生的 Windows `.ico`、macOS `.icns`，供打包 spec 和应用引用 |
| `scripts/start_proxy.command` | macOS 无界面入口：创建或复用虚拟环境、安装依赖并启动代理 |
| `scripts/start_console.command` | macOS 默认入口：创建或复用虚拟环境、安装核心与 PySide6 桌面依赖并启动 QML 控制台 |
| `scripts/start_design.command` | macOS 命令行诊断入口：选择 Python 3.10+ 并调用 Design 网关适配器，转发 `--restore`、`--inspect-gateway` 等参数 |
| `generated_files/` | 源码模式默认生成结果目录；打包模式使用用户选择或平台用户数据目录下的输出目录。开发期临时产物，开发完成后可整体清理；文档需要展示的图片不放这里，见 `docs/assets/evidence/` |
| `logs/` | 源码模式控制台/代理日志；打包模式日志位于平台用户数据目录。运行时自动创建，不纳入版本控制 |
| `data/` | 源码模式任务数据库目录，默认 `proxy_state.sqlite3`，WAL/SHM 同目录；打包模式数据库位于平台用户数据目录。运行时自动创建，不纳入版本控制 |
| `gateway-profiles.user.json` | 可选的本地网关档案；源码模式位于项目根目录，打包模式位于平台用户数据目录。包含用户导入或手工维护的精确哈希，不纳入版本控制 |

更新系统架构图时，编辑 `docs/system-architecture.json` 并重新生成同名 HTML 与 SVG；`meta.repository.revision` 必须对应实际核验的源码版本。架构图展示已核验版本的组成与连接关系，不替代 README 中的当前行为说明。

当前程序不使用 `resources/comfyui/workflows/manifest.json`，也没有 Electron 主进程工作流 loader；`config.yaml` 是工作流选择依据。

## 二、接入或调整官方模板

官方模板清单及文件链接统一维护在 [官方模板基准库总览](_ref_官方模板/官方模板基准库总览.md)。接入前先按 [README 设计原则](README.md#一程序职责)筛选；不满足本地免费条件的业务保持云端透传，不进入以下接入流程。调整当前程序时：

1. 不直接修改官方参考件；在 `config.yaml` 配置模板路径、provider、模式及真实节点绑定。
2. 核验目标 ComfyUI 的全部 `class_type`、UNet、CLIP、VAE、LoRA 和保存节点。
3. 使用代表性 payload 调用 `WorkflowManager.spec_for()` 与 `render()` 检查参数映射。
4. 先做模拟 `/prompt` 协议回归，再按需提交真实 ComfyUI 任务核验输出。
5. 新增路由或请求语义时同时修改代码与配置，不能只添加模板文件。

## 三、文档治理规则

本节适用于本目录全部文档。修改代码、配置、工作流引用、启动脚本或核验结论时，必须同时维护受影响文档，目标是保持文档与代码一致、内容无冗余和过时信息、结构完整且关联可追溯。

### 3.1 同步更新

- 行为变更与文档更新必须处于同一变更集；会影响路由、请求/响应、错误语义、配置默认值、模板选择、节点绑定、启动/恢复、存储清理、限额或指标时，对应章节未同步即视为变更未完成。
- 更新前先核对实际代码、生效配置和模板，不凭记忆或推测编写。明确区分“当前代码行为”“生产部署状态”“计划能力”和“未验证能力”，不得把静态检查、模拟测试或预检写成真实生成验收。
- 仅修改文档而不改变行为时，不改动代码；仅做重构且行为不变时，核对并修正受影响的文件职责、符号和链接即可，不虚构行为变化。
- 完成实际复核后更新受影响文档顶部的“核对日期”；禁止只更新日期而未核对相关内容。

### 3.2 单一来源与去重

- 同一事实只保留一个权威位置：使用说明和当前行为写入 [README.md](README.md) 对应主题章节，官方模板清单以[官方模板基准库总览](_ref_官方模板/官方模板基准库总览.md)为准，Design、ComfyUI、tela 等运行时调研和能力—代理对照以[能力调研及代理对照](docs/minimax-design-capability-analysis.md)为准，公共/跨平台历史核验证据写入 [VERIFICATION.md](VERIFICATION.md)，Windows、macOS 专属证据分别写入对应平台分册。其他位置使用相对链接引用，不复制清单、默认值、大段规则或核验明细。
- 新增内容前先搜索现有文档，优先更新原章节，不另建并行说明、重复摘要或一次性变更文档；确需新增长期文档时，必须明确其独立职责和权威范围。
- 删除或替换过时内容，不让新旧规则并存。确需保留已失效的历史结论时，标注失效原因、日期及当前说明链接，不得继续将其作为当前行为引用。
- [VERIFICATION.md](VERIFICATION.md) 及其 Windows/macOS 分册是带日期的历史证据，不是当前行为说明书；公共/跨平台证据只写入索引文件，平台专属证据写入对应分册，同一事实只保留一份。新记录只写验证范围、结果和必要证据，并链接对应当前章节，不重复整套功能说明；平台分册可链接公共记录，不复制其全文。
- 核验记录是持续累积的冷归档，按需检索而非整体预加载。开发和阅读时默认不整篇读取 VERIFICATION 系列，只在需要追溯某条历史结论时按能力域、日期或任务 ID 等关键词定位到相关段落后局部阅读；判断当前行为、规则和待办分别以 README、本文和 DEVELOPMENT_PLAN 为准，不从核验记录推导。写入新证据时仍遵守本节前序规则，不因检索便利而复制、摘要或拆分历史明细到热路径文档。

### 3.3 完整性与关联性

- 每次变更按影响面检查关联内容：路由/API 变更核对方法、路径、provider、参数、响应、错误和透传边界；工作流/配置变更核对配置键、默认值、作用范围、模板路径、选择条件、输入绑定和限制；运行机制变更核对启动、重启恢复、日志、文件、清理、限额和指标。
- 关键行为应能追溯到实际文件，以及必要的代码符号、配置键、模板名或测试名；文档链接使用仓库相对路径，不以容易漂移的行号作为唯一定位依据。
- 文档中的图片必须用 Markdown 图片语法内嵌显示（带替代文字的图片引用），不只给路径或纯文本链接；图片文件放在 `docs/` 下（证据图片归档到 `docs/assets/evidence/`）。`generated_files/` 是开发期临时目录，开发结束后会清理，不能作为文档图片的存放位置，否则换机器或清理后图片失效。
- 新增、重命名或删除文件时，同步检查第一节“文件职责”、相关章节和所有反向引用。新增文档必须从本文或所属主题文档可达，删除文档前合并仍有效的信息并清理入口，避免孤立文档和断链。
- 示例、命令、请求片段和表格必须反映当前实现；无法验证的内容明确标注“未验证”，不得省略限制、编造结果或用旧案例替代当前结论。

### 3.4 完成前检查

1. 搜索本次变更涉及的名称、路由、配置键、模板和文件路径，确认没有遗漏的旧描述、重复定义或相互矛盾的结论。
2. 对照代码与配置复核参数、默认值、边界和示例；检查相对链接及章节引用有效，命令已实际执行或明确标为未执行。
3. 确认当前行为、生产状态、核验记录和“未验证”清单彼此一致；失效内容已删除或明确标记，新增内容均可从相关入口访问。
4. 将受影响文档与代码放在同一变更集交付。存在未同步文档、断链、无来源的重复说明或未经标注的过时结论时，不得视为完成。

### 3.5 验收口径

- 能模拟的一律用模拟验收：单元测试、ASGI 路由回归、模拟或直连代理 HTTP 请求、生产配置渲染、Fake ComfyUI/tela 以及合成指针、截图比对等，只要能覆盖对应行为，即为该功能的验收证据；模拟通过即可记为已验收。
- 不通过 Design 客户端发起生成、代理请求或 GUI 端到端功能验收。Design 只用于获取无法从现有资料得到的必要协议信息（真实请求结构、字段、网关行为）；真实网关安装、替换、启动和恢复等平台操作不设主动验收待办，仅在相关代码变更、故障排查或用户明确要求时按需执行，也不借此发起生成测试。擦除等图片工具在 Design 中以矩形框选（bbox）为输入，没有涂抹画笔，可按模拟画框处理。
- ComfyUI 和 tela 可按需直接提交真实任务，用于验证节点、模板、输出和资源表现；这些真实服务证据须注明样本范围，不得与模拟证据混同。
- 模拟必须反映当前代码与生产配置，不得用旧模板、过期提示词或手写 payload 冒充生产行为；模拟通过只说明对应链路正确，不代表画质分布或模型泛化能力，后者仍按抽样记录描述。
- 本节口径与 3.1“不得把模拟测试写成真实生成验收”并存：模拟可以支撑验收结论，但不得把模拟结果描述成真实 GPU 生成或真实云端返回。
