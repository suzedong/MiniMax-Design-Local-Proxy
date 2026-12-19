# 文件职责索引

> **定位**：这是从 [AGENTS.md](../AGENTS.md) 拆出的逐文件职责清单，供需要定位"某个职责在哪个文件"时按需查阅。AGENTS.md 只保留入口指针，不在每次对话中加载本表；新增、重命名或删除文件时仍须同步本表与所有反向引用。
> **文档边界**：本表只描述文件职责，不写当前行为、规则或历史证据。程序职责、路由、工作流、输入、启动和运行边界以 [README.md](../README.md) 为准；开发导航、模板调整和文档治理以 [AGENTS.md](../AGENTS.md) 为准；未完成任务见 [DEVELOPMENT_PLAN.md](../DEVELOPMENT_PLAN.md) 及平台分册；核验证据见 [VERIFICATION.md](../VERIFICATION.md) 及平台分册（含 Windows tela 分册）。
> **核对日期**：2026-12-19。

## 一、逐文件职责

| 文件 | 职责 |
| --- | --- |
| `README.md` | 使用说明及当前行为：程序职责、路由、工作流、输入、启动和运行边界 |
| `AGENTS.md` | 开发导航、模板调整规范和文档治理 |
| [DEVELOPMENT_PLAN.md](../DEVELOPMENT_PLAN.md) | 双平台共同未完成任务、共同验收标准、执行规则及平台计划索引；待办条目完成后移除，第一节网关与档案共同验收约束为常驻准入规则、不适用移除 |
| [DEVELOPMENT_PLAN-WINDOWS.md](../DEVELOPMENT_PLAN-WINDOWS.md) | Windows 专属未完成任务和验收标准 |
| [DEVELOPMENT_PLAN-MACOS.md](../DEVELOPMENT_PLAN-MACOS.md) | macOS 专属未完成任务和验收标准 |
| `VERIFICATION.md` | 公共/跨平台核验证据、共同未验证项及 Windows/macOS 分册索引 |
| [VERIFICATION-WINDOWS.md](../VERIFICATION-WINDOWS.md) | Windows 专属 Design 客户端、网关、桌面、打包、平台测试与代理协议证据及未验证项；tela 证据见 tela 分册 |
| [VERIFICATION-WINDOWS-TELA.md](../VERIFICATION-WINDOWS-TELA.md) | Windows 平台 tela 后端的真实服务托管、图片/视频生成与编辑、调度、边界和协议样本及未验证项；从 Windows 分册按能力域拆出 |
| [VERIFICATION-MACOS.md](../VERIFICATION-MACOS.md) | macOS 专属 Design 客户端、桌面、权限、打包和平台测试证据及未验证项 |
| [docs/topic-minimax-design-capability.md](topic-minimax-design-capability.md) | MiniMax Design、ComfyUI、tela 与其他相关运行时的调研、能力—代理对照及 tela 接入设计；当前行为以 README 为准，未完成事项见 Windows 开发计划，验收明细见 VERIFICATION 系列 |
| [docs/topic-lan-agent-media-gateway.md](topic-lan-agent-media-gateway.md) | 尚未开发的局域网 Agent 媒体网关需求、公共 `/v1` API、MCP/Skill 方案和实施计划；首期聚焦图片，视频、音频、音乐等媒体能力按同一公共契约后续扩展；不是当前行为说明，完成后当前行为以 README 为准 |
| `docs/topic-minimax-design-capability-map.svg` | 能力调研及代理对照文档引用的关系图 |
| [docs/project-memory.md](project-memory.md) | TRAE 项目记忆的单向只读镜像，供跨机器同步；源文件由 TRAE 维护在本机记忆目录，修改须回到 TRAE 记忆后再运行 `scripts/sync_project_memory.py`；可能包含经验和行为结论，但不替代 README 当前行为说明 |
| `docs/assets/evidence/` | 从 `generated_files/` 迁出的文档引用证据，按原证据目录结构存放；只收 README、VERIFICATION 系列点名的证据图片、必要音视频样本及摘要、指标 JSON，其余运行产物仍留在 `generated_files/` |
| `docs/system-architecture.html` | 固定源码 revision `3cbba98`（2026-12-15 刷新）的可交互系统架构图，展示客户端、控制台、网关、代理、ComfyUI、可选 tela、云端、工作流和存储关系及源码定位；未展开全部内部模块，不替代当前行为说明 |
| `docs/system-architecture.svg` | README 引用的同一 revision 静态系统架构图 |
| `docs/system-architecture.json` | Archify 可编辑源文件，固定同一 revision 的组件、连接和说明卡片 |
| `docs/doc-architecture.svg` | 文档体系架构图：四类主文档（当前行为、后端主题、新服务对象主题、状态类）的职责与关系，服务对象与执行后端两个正交维度的说明，以及四类之外辅助资料（索引与流程、镜像与快照、专题图）的定位；表达的是文档治理结构，与系统运行架构图无关 |
| [docs/doc-system-spec.html](doc-system-spec.html) | 文档体系规范（单文件 HTML 方法论，2026-12-15 成文）：分层模型、归位规则、单一来源与冷归档、写作与同步规则、链接图片索引约定、check_docs 门禁与新项目落地模板；以本仓库为参考实现，供其他项目复用，不描述本项目当前行为 |
| [docs/code-architecture-analysis.html](code-architecture-analysis.html) | Archify 代码架构诊断快照（代码基线 `3cbba98`，2026-12-15 重新生成）：`src` 下 24 个 Python 文件、24 个模块、51 条模块依赖，含复杂度热点及目标分层检查，当前 0 error、12 warning（3 项文件集中度 + 9 项函数复杂度）与 47 info；仅作该基线的静态维护参考，不替代当前行为说明 |
| `docs/executor-routing-design.svg` | 生成任务执行器调度规则（2026-12-15）：A 非工具类 H3、B 工具类（非 H3 专用工作流优先，仅形态不支持、模板不适用或空闲实例预检失败才改出 H3 版本；非 H3 分支不进入 tela）与 C 高清均 ComfyUI 优先，全部 ComfyUI 实例忙或不可用才走 tela（按固定能力白名单）；tela 也不能接或 D 类仅 ComfyUI 全忙/不可用时，任务受理后立即标 failed，不排队、不转云端、不自动重试；入口判定“不属于接管范围”才转云端；十项工具级接管开关覆盖 B/C/D 的工具形态。图中标记 A/B/C/D 已实现，视频与 Music-3.0 规则后续单独分析 |
| `docs/h3-console-visual-design.svg` | 截至 `0d2a56c` 及 2026-12-10 工作树改动的主控制台 QML 界面静态设计基线，展示网关管理入口、四列状态区（运行状态与本地健康监测并列）、含参数列的最近任务及日志区域；演示数据不代表运行状态 |
| `docs/h3-console-settings-design.svg` | 截至 2026-12-15 工作树的设置窗口 QML 静态设计基线（四标签页，默认打开 ComfyUI）：自上而下四幅 1120 宽画面分别展示 ComfyUI、tela、本代理、Design 网关四个标签页；前三页为草稿模式（底部固定取消/保存设置，未保存时显示提示与标签圆点），Design 网关为即时生效（不参与保存，操作按钮位于页内）；前三幅高 900，Design 网关采用 `1120×1080` 加高画布同时展示展开的档案目录与导入预览，默认 900 高度下该页内容在标签页内部滚动；tela 页展示总开关、Tela-H3-Studio 根目录、按需/常驻模式（常驻风险确认）、托管服务状态与启停/检查按钮及 Studio 互斥说明；本代理页展示宽窗 10 列一行的十项本地接管开关；演示数据不代表运行状态 |
| `src/proxy.py` | FastAPI 路由、本地健康与经令牌校验的回环管理接口（关闭代理、tela 服务启停/检查）、官方云端转发（含普通 Design 与独立 Vibe 上游）、本地任务调度（含可选 tela `image.t2i`/`image.edit`/`image.enhance`/`video.t2v`/`video.keyframes`/`video.r2v` 分支、托管 tela 按需就绪等待与生命周期循环/Studio 互斥让出、B 类非 H3 专用工作流在模板不适用或空闲实例预检失败时改出 H3 版本的降级链、首末帧及 R2V 图音素材下载转 data URI、精确 Storyboard 转换图分流、tela 视频 job 轮询、下载、取消分流及按 provider job ID 恢复，特定图像执行错误与擦除框内未重绘的一次同实例重试）、全景输出下载后的左右镜像接缝混合与文件下载 |
| `src/design_vibe.py` | Multi-Shot 与 Relight Vibe DAG 请求校验、角度/zoom 和灯光参数到提示词的转换（多角度 LoRA 的 `<sks>` 触发词；重打光 `engine="qwen2509"` 输出 2509 Relight LoRA 的描述式提示词与 `重新照明,` 触发词，`engine="h3"` 用于带灯光参考图直接使用或单图 H3 兜底转换时输出参数式 H3 提示词）及 Vibe 响应 envelope；不负责 HTTP 路由、任务存储或 ComfyUI 调度 |
| `src/storyboard.py` | 实验性 Storyboard Vibe DAG 请求校验/转换，以及单张多格提示词组装；不负责 HTTP 路由、任务存储或 ComfyUI 调度，也不再做逐镜生成与 FFmpeg 拼版 |
| `src/image_erase.py` | Seedream 重绘/擦除 bbox 白名单校验、归一化多框到原图尺寸 PNG mask 与框内涂黑画布的编码、内部 `erase_mask`、`inpaint_canvas` 和区域约束提示词准备，以及框内输出是否仍为涂黑画布的自检；不负责 HTTP 路由、素材上传或 ComfyUI 调度 |
| `src/image_outpaint.py` | Nano 扩图画布与 `org_input` 的解码、非白内容几何估计、小范围位置配准、扩展方向判定及固定英文扩图提示词生成；任务提交前的下载、解码、几何估计或配准不可恢复时返回失败，由路由改走 H3 版本（不转发云端），任务创建后的准备失败则标记任务失败；不负责 HTTP 路由、素材上传或 ComfyUI 调度 |
| `src/image_panorama.py` | 360 全景请求的 2:1 宽高解析、全景提示词识别、参考图居中投影到纯绿 ERP 画布（已是 2:1 时铺满）、固定补全提示词构造及输出左右条带镜像余弦混合的接缝后处理；不负责 HTTP 路由、素材下载或 ComfyUI 调度 |
| `src/proxy_guards.py` | 全监听模式 Host/Origin 校验、来源规范化及非回环访问令牌校验，不含路由与任务调度 |
| `src/runtime_paths.py` | 区分源码/打包运行模式，统一只读资源、用户配置覆盖、数据、日志和启动记录路径 |
| `src/proxy_logging.py` | 桌面托管代理的 stdout/stderr UTF-8 文件流、4 MiB 阈值、单份 `.1` 备份及内部启用环境变量，以及请求 path 和单行错误摘要的安全日志格式化；不负责路由决策、桌面日志读取、诊断脱敏或清除 |
| `src/workflows.py` | 读取及深度合并配置、未知固定键来源提醒、选择模板、转换输入并写入节点绑定，统一解析模板资源和相对存储路径；另提供视频模式选择（首末帧、参考视频按数量分流与 `reference_mode` 覆盖、各业务容量校验）、参考图/音频/视频来源及 tela 请求的比例/分辨率/时长/seed 与高清目标参数只读解析 |
| `src/tela_service.py` | 解析 Tela-H3-Studio 根目录（`auto` 探测或显式路径）及 `studio_config.json` 的模型目录/GPU 设备，生成固定回环端点的 `tela serve` 命令；托管进程生命周期（按需/常驻、空闲超时停止、Studio 端口互斥让出、pid/日志与启动清理）及健康快照；不负责 HTTP 路由、素材下载或 ComfyUI 调度 |
| `src/tela.py` | tela 普通文生图、openai 无参考全景 T2I/参考图编辑（含精确 Storyboard 转换图）/单图高清/标准 H3 T2V、首末帧和普通图音 R2V 资格判断、节点 URL/API key 校验（兼容旧 `base_urls`，缺省回环端点）、内置模型 ID 缺省、独立活动容量与按 `image`/`upscaler`/`video`/`video_ref` 隔离的预检缓存、OpenAI 风格图片生成/编辑与独立 upscaler 请求、可选 `first_frame`/`last_frame`/`refs` 的视频 job 提交/轮询/内容下载/删除和同源输出下载、提交未知错误；不负责 HTTP 路由、素材下载、SQLite 任务存储、ComfyUI 调度或固定多帧/控制/续片模式 |
| `src/comfy.py` | 三实例负载选择与活动计数、空闲实例预检失败与实例全忙的错误区分（`ComfyUIPreflightError`，用于非 H3 专用工作流改出 H3 版本）、图片/音频素材 URL 校验、安全下载及 MIME 识别和上传、续片末帧提取、有界错误读取、执行错误分类与异常栈日志、执行与输出下载 |
| `src/tasks.py` | SQLite 任务状态、Vibe DAG 标识与参数摘要、活动请求指纹、`task_executors` 执行器旁路记录、本地输出文件索引和待删除路径；带可信输出根校验的一键清除 JSON 清单 |
| `src/app_version.py` | 桌面、代理健康接口和打包元数据共用的唯一应用版本源 |
| `config.yaml` | ComfyUI、本地托管 tela（根目录与按需/常驻模式）、云端、监听地址、存储目录和工作流绑定配置 |
| `requirements.txt` | 代理核心运行依赖，供 `requirements-desktop.txt` 引用及无界面启动脚本安装 |
| `requirements-desktop.txt` | 引用核心依赖并增加 PySide6-Essentials，仅桌面控制台启动和构建需要 |
| `requirements-dev.txt` | 引用桌面测试依赖并增加 Ruff，供开发质量门禁使用 |
| `requirements.lock` | 完整运行与桌面依赖的可复现锁定解析，供本地测试与构建核验；直接依赖范围仍以 requirements*.txt 为准 |
| `requirements-dev.lock` | 在 `requirements.lock` 基础上锁定 Ruff 的开发质量环境 |
| `requirements-build.in` / `requirements-build.txt` | PyInstaller 构建直接输入及包含运行/桌面依赖的完整锁定构建环境 |
| `ruff.toml` | Python 静态检查范围、核心/import 规则及隔离测试的有限 E402 豁免 |
| `tests/` | 单元测试；`proxy_state_support.py` 提供代理与桌面测试共享的临时配置、夹具和 `ProxyStateTestCase`，测试按代理状态、桌面状态和 Design 网关分为独立模块 |
| `scripts/check_quality.py` | 跨平台依次执行 Ruff、文档自检与全量 `unittest` 的开发质量入口 |
| `scripts/check_docs.py` | 文档结构自检：核对文档相对链接与锚点、Markdown 内嵌图片是否位于 `docs/` 且带替代文字、`docs/file-map.md` 对仓库文件的覆盖、除 TRAE 记忆镜像外各文档顶部核对日期元数据及旧名清单；只做机械检查，不判断内容正确性、不访问网络 |
| `scripts/diagnose_proxy.py` | 本机只读诊断工具：聚合配置摘要（凭据脱敏）、任务库状态分布与最近失败原因、代理日志尾部错误行、ComfyUI/tela 节点只读可达性；SQLite 以 `mode=ro` 打开，不启动代理、不改状态、不发生成请求，支持 `--json` 与 `--no-probe`；不是质量门禁或健康检查接口的替代 |
| `scripts/sync_project_memory.py` | 把本项目的 TRAE 项目记忆单向覆盖写入 `docs/project-memory.md`：按项目目录名自动定位记忆文件，可用 `--source` 指定；不回写记忆、不做校验或合并 |
| `scripts/smoke_frozen.py` | 对 PyInstaller 冻结包执行临时配置/数据启动、健康与资源检查、代理停止及可选 offscreen QML 冒烟 |
| `scripts/probe_h3_relight.py` | 独立的 H3 Image Edit 重打光近似效果探针：复用 `design_vibe` 的生产校验和提示词转换，读取 Design relight 请求或手动灯参数，离线渲染或提交单个 ComfyUI 实例，并归档请求、工作流、prompt id 和输出；不是生产路由本身或等价性证明 |
| `scripts/probe_storyboard_shots.py` | 独立的 Storyboard 逐镜生成与本地拼版原型：读取显式镜头清单，逐镜调用生产 H3 图片工作流，使用现有 FFmpeg 统一单元格尺寸并按顺序叠加为总图，归档工作流、原图、单元格和 manifest；不接 Storyboard DAG、自动拆镜或生产任务调度，与 `src/storyboard.py` 的实验性 DAG 适配器相互独立 |
| `_ref_官方模板/H3/API/` | 官方 H3 API Format JSON 基准；R2V 参考音频和 H3 Image 多参考编辑使用独立派生模板，不修改参考件 |
| `_ref_官方模板/Music3/API/` | 当前生产配置直接读取的官方 Music3 API Format JSON，不修改参考件 |
| `_ref_官方模板/H3/UI/`、`_ref_官方模板/Music3/UI/` | 官方 UI Format 模板基准（H3 10 份、Music3 1 份），供界面查看与格式对照，不直接作为生产执行模板 |
| [_ref_官方模板/官方模板基准库总览.md](../_ref_官方模板/官方模板基准库总览.md) | 官方模板清单与格式说明、模板接入/调整流程及参考件维护约束；是模板核对的权威入口，不记录代理路由、启动或调度实现 |
| `workflows/` | 代理派生生产模板，一种业务一个模板：H3 R2V 参考音频版、H3 首末帧 I2V 版（官方 I2V 复制后加末帧 `LoadImage` 并绑定 `last_frame`）、H3 参考视频生视频版（3 组 `LoadVideo → GetVideoComponents` 分别写 `ref_videos` 与 `ref_video_audios`，未用尾部组静态裁剪）、H3 Image 1–16 图编辑版、Qwen-Image-Edit-2511 局部重绘版（重绘/擦除共用，mask 合成回原图）、Qwen-Image-Edit-2511 扩图版（整图重绘后放回画布尺寸）、Qwen-Image-2.1 全景 outpaint 版（绿色 2:1 画布补全后经 SeedVR2 放大）、SeedVR2 单图高清放大版、BiRefNet V2 单图抠图版、Qwen-Image-Layered 单图多层拆分版（层数默认 2、可由请求 `layers` 指定 1–16）、Qwen-Image-Edit-2511 多角度版和 Qwen-Image-Edit-2509 重打光版（Relight LoRA + 4-step Lightning） |
| `scripts/start_console.ps1` | Windows 默认入口：创建或复用虚拟环境、安装核心与 PySide6 桌面依赖并启动 QML 控制台 |
| `scripts/start_proxy.ps1` | Windows 无界面入口：创建虚拟环境、安装依赖并启动代理 |
| `src/proxy_client.py` | QML 桌面应用薄入口：在导入 Qt 前分派内部代理/网关子进程，随后启动桌面应用 |
| `src/desktop_runtime.py` | GUI 无关的桌面会话、状态机、Worker、进程控制、Design 网关检测缓存与启动/恢复门禁、显式补丁准备/导出/替换、档案自动登记计划、导入预览/确认及本地条目移除、tela 托管服务动作转发与状态文本、代理日志增量读取/清除及代理身份校验；不导入 Qt |
| `src/desktop_probes.py` | 平台进程探测、健康/最近任务 HTTP 探测、带启动令牌的本地关闭与 tela 服务动作请求、Design 启动记录匹配和有界探测线程池；不导入桌面运行时 |
| `src/desktop_controller.py` | Qt controller/model、定时器、设置草稿（含 tela 根目录/启动模式与常驻风险确认）、tela 服务状态属性与启停检查槽位、档案目录模型、补丁导出与替换确认、导入预览与确认、移除确认及忙碌/互斥状态、窗口及原生文件/目录对话框桥接 |
| `src/qml/` | 主窗口、设置窗口、HUD 组件、主题和 QML 模块声明；呈现状态并转发用户意图 |
| `scripts/start_design.ps1` | Windows 开发诊断/恢复入口：选择开发环境 Python，向 Windows Python 网关适配器转发启动或恢复参数；桌面发行包不调用此脚本 |
| `src/gateway_common.py` | Windows/macOS 网关共享实现：统一文件/备份状态与检测结果、网关哈希和代码特征校验、显式补丁候选/导出/替换前身份复核、按原始哈希隔离备份及旧平铺兼容、元数据校验、补丁/恢复流程、启动记录格式和代理健康请求，并保留既有转换标识及原子写入导入路径；不含平台安装识别、进程探测与启动方式 |
| `src/gateway_profiles.py` | 内置多版本网关档案、严格 schema v1 校验、本地合并/哈希匹配、文件摘要、导入差异计划、显式替换的仅新增/一致自动登记计划及本地条目删除计划、供网关复用的原子写入及确认后的档案原子提交；不含安装探测、备份状态解析与执行或 QML 交互 |
| `src/design_gateway.py` | macOS 标准库 Design 网关适配器：安装发现、版本支持判断、同步状态检测、进程识别、`open -n` 启动、显式补丁准备/导出/替换、操作前复核、平台健康身份校验和命令行入口；补丁、备份、恢复与启动记录复用 `gateway_common` |
| `src/windows_gateway.py` | Windows Python Design 网关适配器：版本资源读取、安装发现与支持判断、同步状态检测、进程快照识别、`Popen` 启动、显式补丁准备/导出/替换、操作前复核、平台健康身份校验和命令行入口；补丁、备份、恢复与启动记录复用 `gateway_common` |
| `src/desktop_services.py` | 桌面设置持久化（含 tela 根目录/启动模式校验与旧键清理）、单实例通信和诊断脱敏 |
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

## 二、维护约定

更新系统架构图时，编辑 `docs/system-architecture.json` 并重新生成同名 HTML 与 SVG；`meta.repository.revision` 必须对应实际核验的源码版本。架构图展示已核验版本的组成与连接关系，不替代 README 中的当前行为说明。

当前程序不使用 `resources/comfyui/workflows/manifest.json`，也没有 Electron 主进程工作流 loader；`config.yaml` 是工作流选择依据。
