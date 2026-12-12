# MiniMax Design 本地代理开发说明

> **适用范围**：当前目录中的 FastAPI 本地代理程序及 PySide6 + Qt Quick/QML 桌面管理器。
> **核对日期**：2026-12-12。
> **使用说明**：程序职责、当前路由、工作流、输入、启动和运行边界统一维护在 [README.md](README.md)，本文不重复这些内容。
> **核验记录**：公共/跨平台证据及平台索引维护在 [VERIFICATION.md](VERIFICATION.md)，Windows、macOS 专属证据和未验证项分别维护在 [VERIFICATION-WINDOWS.md](VERIFICATION-WINDOWS.md) 与 [VERIFICATION-MACOS.md](VERIFICATION-MACOS.md)；本文不保存核验明细。
> **调研与对照**：MiniMax Design 端、ComfyUI 端调研及能力—代理关系统一维护在[能力调研及代理对照](docs/minimax-design-comfyui-capability-analysis.md)。
> **系统架构**：整体组成与连接关系见[可交互架构图](docs/system-architecture.html)，另提供 [README 静态 SVG](docs/system-architecture.svg) 和 [Archify 源文件](docs/system-architecture.json)。

## 一、文件职责

| 文件 | 职责 |
| --- | --- |
| `README.md` | 使用说明及当前行为：程序职责、路由、工作流、输入、启动和运行边界 |
| `AGENTS.md` | 开发导航、模板调整规范和文档治理 |
| [DEVELOPMENT_PLAN.md](DEVELOPMENT_PLAN.md) | 双平台共同开发任务、共同验收标准、执行规则及平台计划索引 |
| [DEVELOPMENT_PLAN-WINDOWS.md](DEVELOPMENT_PLAN-WINDOWS.md) | Windows 专属开发任务和验收状态 |
| [DEVELOPMENT_PLAN-MACOS.md](DEVELOPMENT_PLAN-MACOS.md) | macOS 专属开发任务、日志流异常排查和验收状态 |
| `VERIFICATION.md` | 公共/跨平台核验证据、共同未验证项及 Windows/macOS 分册索引 |
| [VERIFICATION-WINDOWS.md](VERIFICATION-WINDOWS.md) | Windows 专属真实客户端、桌面、打包和平台测试证据及未验证项 |
| [VERIFICATION-MACOS.md](VERIFICATION-MACOS.md) | macOS 专属真实客户端、桌面、权限、打包和平台测试证据及未验证项 |
| `docs/minimax-design-comfyui-capability-analysis.md` | MiniMax Design 与 ComfyUI 两端调研、四类能力—代理对照和代表模板候选 |
| `docs/minimax-design-capability-proxy-map.svg` | 能力调研及代理对照文档引用的关系图 |
| [docs/tela-node-integration-plan.md](docs/tela-node-integration-plan.md) | Windows 本机 tela 节点接入方案评审稿：节点模型、能力过滤、配置样例、路由映射、恢复策略与测试计划；**尚未实现**，不代表当前行为 |
| `docs/system-architecture.html` | 固定源码 revision `4153497`（2026-12-10 刷新）的可交互系统架构图，展示客户端、控制台、网关、代理、ComfyUI、云端、工作流和存储关系及源码定位；未展开全部内部模块，不替代当前行为说明 |
| `docs/system-architecture.svg` | README 引用的同一 revision 静态系统架构图 |
| `docs/system-architecture.json` | Archify 可编辑源文件，固定同一 revision 的组件、连接和说明卡片 |
| [docs/code-architecture-analysis.html](docs/code-architecture-analysis.html) | Archify 代码架构诊断快照（代码基线 `dcc68c8` 及同工作树的 `_summarize_preflight` 复杂度收敛，2026-12-10 重新生成）：Python 模块依赖、复杂度热点及目标分层检查，当前 0 error、2 个文件集中度 warning；仅作该基线的静态维护参考，不替代当前行为说明 |
| `docs/h3-console-visual-design.svg` | 截至 `0d2a56c` 及 2026-12-10 工作树改动的主控制台 QML 当前界面静态设计基线，展示网关管理入口、四列状态区（运行状态与本地健康监测并列）、含参数列的最近任务及日志区域；演示数据不代表运行状态 |
| `docs/h3-console-settings-design.svg` | 截至 2026-12-12 工作树的设置窗口 QML 当前界面静态设计基线，包含多角度、重打光、故事板、重绘、擦除和扩图六个接管开关；采用 `1120×1411` 加高画布同时展示展开的档案目录和导入预览，默认窗口为 `1120×820`，较矮窗口滚动内容；演示数据不代表运行状态 |
| `src/proxy.py` | FastAPI 路由、官方云端转发（含普通 Design 与独立 Vibe 上游）、本地任务调度（含特定图像执行错误的一次同实例重试）与文件下载 |
| `src/design_vibe.py` | Multi-Shot 与 Relight Vibe DAG 请求校验、角度/zoom 和灯光参数到提示词的转换（含多角度 LoRA 的 `<sks>` 触发词）及 Vibe 响应 envelope；不负责 HTTP 路由、任务存储或 ComfyUI 调度 |
| `src/storyboard.py` | 实验性 Storyboard `2×2` DAG 请求校验/转换，以及四图尺寸归一和 FFmpeg 无间隙拼版；不负责 HTTP 路由、任务存储或 ComfyUI 调度 |
| `src/image_erase.py` | Seedream 重绘/擦除 bbox 白名单校验、归一化多框到 PNG mask 的编码，以及提示词清理和内部 `erase_mask` 准备；不负责 HTTP 路由、素材上传或 ComfyUI 调度 |
| `src/image_outpaint.py` | Nano 扩图画布与 `org_input` 的解码、非白内容几何估计、小范围位置配准及扩展区保护 mask 准备；不可靠时返回失败以回退普通 H3 Edit，不负责 HTTP 路由、素材上传或 ComfyUI 调度 |
| `src/proxy_guards.py` | 全监听模式 Host/Origin 校验、来源规范化及非回环访问令牌校验，不含路由与任务调度 |
| `src/runtime_paths.py` | 区分源码/打包运行模式，统一只读资源、用户配置覆盖、数据、日志和启动记录路径 |
| `src/proxy_logging.py` | 桌面托管代理的 stdout/stderr UTF-8 文件流、4 MiB 阈值、单份 `.1` 备份及内部启用环境变量，以及请求 path 和单行错误摘要的安全日志格式化；不负责路由决策、桌面日志读取、诊断脱敏或清除 |
| `src/workflows.py` | 读取及深度合并配置、未知固定键来源提醒、选择模板、转换输入并写入节点绑定，统一解析模板资源和相对存储路径 |
| `src/comfy.py` | 三实例负载选择与活动计数、素材 URL 校验和上传、续片末帧提取、有界错误读取、执行错误分类与异常栈日志、执行与输出下载 |
| `src/tasks.py` | SQLite 任务状态、Vibe DAG 标识与参数摘要、活动请求指纹、本地输出文件索引和待删除路径；带可信输出根校验的一键清除 JSON 清单 |
| `src/app_version.py` | 桌面、代理健康接口和打包元数据共用的唯一应用版本源 |
| `config.yaml` | ComfyUI、云端、监听地址、存储目录和工作流绑定配置 |
| `requirements.txt` | 代理核心运行依赖，供 `requirements-desktop.txt` 引用及无界面启动脚本安装 |
| `requirements-desktop.txt` | 引用核心依赖并增加 PySide6，仅桌面控制台启动和构建需要 |
| `requirements-dev.txt` | 引用桌面测试依赖并增加 Ruff，供开发质量门禁使用 |
| `requirements.lock` | 完整运行与桌面依赖的可复现锁定解析，供 CI 和发布构建核验；直接依赖范围仍以 requirements*.txt 为准 |
| `requirements-dev.lock` | 在 `requirements.lock` 基础上锁定 Ruff 的开发质量环境 |
| `requirements-build.in` / `requirements-build.txt` | PyInstaller 构建直接输入及包含运行/桌面依赖的完整锁定构建环境 |
| `ruff.toml` | Python 静态检查范围、核心/import 规则及隔离测试的有限 E402 豁免 |
| `.github/workflows/ci.yml` | Windows/macOS Python 3.12 的 Ruff 与全量单元测试 CI；实际运行状态以 GitHub Actions 为准 |
| `.github/workflows/release.yml` | 手动触发的双平台冻结包构建与冒烟 workflow，不包含签名、公证或干净机器验收 |
| `tests/` | 单元测试；`proxy_state_support.py` 提供代理与桌面测试共享的临时配置、夹具和 `ProxyStateTestCase`，测试按代理状态、桌面状态和 Design 网关分为独立模块 |
| `scripts/check_quality.py` | 跨平台依次执行 Ruff 与全量 `unittest` 的开发质量入口 |
| `scripts/smoke_frozen.py` | 对 PyInstaller 冻结包执行临时配置/数据启动、健康与资源检查、代理停止及可选 offscreen QML 冒烟；不替代真实 GUI 或净机验收 |
| `scripts/probe_h3_relight.py` | 独立的 H3 Image Edit 重打光近似效果探针：复用 `design_vibe` 的生产校验和提示词转换，读取 Design relight 请求或手动灯参数，离线渲染或提交单个 ComfyUI 实例，并归档请求、工作流、prompt id 和输出；不是生产路由本身或等价性证明 |
| `scripts/probe_storyboard_shots.py` | 独立的 Storyboard 逐镜生成与本地拼版原型：读取显式镜头清单，逐镜调用生产 H3 图片工作流，使用现有 FFmpeg 统一单元格尺寸并按顺序叠加为总图，归档工作流、原图、单元格和 manifest；不接 Storyboard DAG、自动拆镜或生产任务调度，与 `src/storyboard.py` 的实验性 DAG 适配器相互独立 |
| `_ref_官方模板/H3/API/` | 官方 H3 API Format JSON 基准；R2V 参考音频和 H3 Image 多参考编辑使用独立派生模板，不修改参考件 |
| `_ref_官方模板/Music3/API/` | 当前生产配置直接读取的官方 Music3 API Format JSON，不修改参考件 |
| `workflows/` | 代理派生生产模板：H3 R2V 参考音频版、H3 Image 1–16 图编辑版、Seedream 独立重绘版、单图多框擦除版、FLUX.1 Fill fp8 扩图版（按 mask 局部重绘并回贴原画布）、SeedVR2 单图高清放大版、BiRefNet V2 单图抠图版、Qwen-Image-Layered 单图双层拆分版和 Qwen-Image-Edit-2511 多角度版 |
| `scripts/start_console.ps1` | Windows 默认入口：创建或复用虚拟环境、安装核心与 PySide6 桌面依赖并启动 QML 控制台 |
| `scripts/start_proxy.ps1` | Windows 无界面入口：创建虚拟环境、安装依赖并启动代理 |
| `src/proxy_client.py` | QML 桌面应用薄入口：在导入 Qt 前分派内部代理/网关子进程，随后启动桌面应用 |
| `src/desktop_runtime.py` | GUI 无关的桌面会话、状态机、Worker、进程控制、Design 网关检测缓存与启动/恢复门禁、显式补丁准备/导出/替换、档案自动登记计划、导入预览/确认及本地条目移除、代理日志增量读取/清除及代理身份校验；不导入 Qt |
| `src/desktop_probes.py` | 平台进程探测、健康/最近任务 HTTP 探测、Design 启动记录匹配和有界探测线程池；不导入桌面运行时 |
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
| `generated_files/` | 源码模式默认生成结果目录；打包模式使用用户选择或平台用户数据目录下的输出目录 |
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

- 同一事实只保留一个权威位置：使用说明和当前行为写入 [README.md](README.md) 对应主题章节，官方模板清单以[官方模板基准库总览](_ref_官方模板/官方模板基准库总览.md)为准，两端调研和能力—代理对照以[能力调研及代理对照](docs/minimax-design-comfyui-capability-analysis.md)为准，公共/跨平台历史核验证据写入 [VERIFICATION.md](VERIFICATION.md)，Windows、macOS 专属证据分别写入对应平台分册。其他位置使用相对链接引用，不复制清单、默认值、大段规则或核验明细。
- 新增内容前先搜索现有文档，优先更新原章节，不另建并行说明、重复摘要或一次性变更文档；确需新增长期文档时，必须明确其独立职责和权威范围。
- 删除或替换过时内容，不让新旧规则并存。确需保留已失效的历史结论时，标注失效原因、日期及当前说明链接，不得继续将其作为当前行为引用。
- [VERIFICATION.md](VERIFICATION.md) 及其 Windows/macOS 分册是带日期的历史证据，不是当前行为说明书；公共/跨平台证据只写入索引文件，平台专属证据写入对应分册，同一事实只保留一份。新记录只写验证范围、结果和必要证据，并链接对应当前章节，不重复整套功能说明；平台分册可链接公共记录，不复制其全文。

### 3.3 完整性与关联性

- 每次变更按影响面检查关联内容：路由/API 变更核对方法、路径、provider、参数、响应、错误和透传边界；工作流/配置变更核对配置键、默认值、作用范围、模板路径、选择条件、输入绑定和限制；运行机制变更核对启动、重启恢复、日志、文件、清理、限额和指标。
- 关键行为应能追溯到实际文件，以及必要的代码符号、配置键、模板名或测试名；文档链接使用仓库相对路径，不以容易漂移的行号作为唯一定位依据。
- 新增、重命名或删除文件时，同步检查第一节“文件职责”、相关章节和所有反向引用。新增文档必须从本文或所属主题文档可达，删除文档前合并仍有效的信息并清理入口，避免孤立文档和断链。
- 示例、命令、请求片段和表格必须反映当前实现；无法验证的内容明确标注“未验证”，不得省略限制、编造结果或用旧案例替代当前结论。

### 3.4 完成前检查

1. 搜索本次变更涉及的名称、路由、配置键、模板和文件路径，确认没有遗漏的旧描述、重复定义或相互矛盾的结论。
2. 对照代码与配置复核参数、默认值、边界和示例；检查相对链接及章节引用有效，命令已实际执行或明确标为未执行。
3. 确认当前行为、生产状态、核验记录和“未验证”清单彼此一致；失效内容已删除或明确标记，新增内容均可从相关入口访问。
4. 将受影响文档与代码放在同一变更集交付。存在未同步文档、断链、无来源的重复说明或未经标注的过时结论时，不得视为完成。
