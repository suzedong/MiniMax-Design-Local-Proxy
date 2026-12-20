# MiniMax 本地生成代理

> **文档定位**：本文是使用手册和当前行为契约，说明如何启动、哪些请求由本地接管、输入如何映射，以及运行边界；不是架构设计、调研或验收记录。
> **适用范围**：当前目录中的 FastAPI 本地生成代理与任务调度服务，以及 PySide6 + Qt Quick/QML 桌面管理器。
> **项目定位**：按本地自用项目维护，不计划发布；下文打包与运行目录说明是可选的本地运行方式，不是公开发布流程。
> **核对日期**：2026-12-20。

| 我想…… | 直接查看 |
| --- | --- |
| 第一次启动 | [快速开始](#快速开始) |
| 判断请求走本地还是云端 | [二、请求接管规则](#二请求接管规则) |
| 查模板、模式选择或输入参数 | [三、当前工作流](#三当前工作流)、[四、输入与节点绑定](#四输入与节点绑定) |
| 试验 Storyboard 多宫格本地接管或逐镜拼版 | [DAG 实验流程](#storyboard-vibe-dag实验性) · [逐镜原型](#storyboard-逐镜生成与本地拼版原型) |
| 启动桌面版、无界面代理或构建包 | [5.1 桌面应用与源码入口](#51-桌面应用与源码入口) |
| 查任务恢复、文件清理、日志或指标 | [5.2 任务与产物](#52-任务与产物) |
| 查请求体、素材和输出限额 | [5.3 请求体与输入资产限制](#53-请求体与输入资产限制) |
| 查配置覆盖和运行目录 | [5.4 运行路径与配置覆盖](#54-运行路径与配置覆盖) |

相关资料：[AGENTS.md](AGENTS.md)（开发导航与文档治理）、[能力调研及代理对照](docs/topic-minimax-design-capability.md)、[官方模板基准库总览](_ref_官方模板/官方模板基准库总览.md)、[公共核验记录](VERIFICATION.md)、[Windows 核验记录](VERIFICATION-WINDOWS.md)、[Windows tela 核验记录](VERIFICATION-WINDOWS-TELA.md)、[macOS 核验记录](VERIFICATION-MACOS.md)。

## 快速开始

1. 准备可访问的 ComfyUI，并在 `config.yaml` 的 `comfyui.base_urls` 中配置实例地址；默认使用 `8000`、`8001`、`8002` 三个负载实例。
2. 确认 ComfyUI 地址和输出目录：源码模式检查 `config.yaml`，打包应用可在首次设置页修改。然后启动桌面控制台；启动器会创建或复用 `.venv`、检查 Python 3.10+ 并安装依赖。

   ```powershell
   # Windows
   .\scripts\start_console.ps1
   ```

   ```zsh
   # macOS
   ./scripts/start_console.command
   ```

3. 如代理未自动启动，在控制台点击“启动代理”，等待健康检查和模板预检完成。
4. **完全退出 MiniMax Design（Windows 包含托盘进程）**，再点击控制台的“启动 MiniMax Design”。客户端适配需要按版本和哈希匹配；macOS 还可能需要“App 管理”权限，见 [Design 客户端启动与网关适配](#design-客户端启动与网关适配)。
5. 本地生成结果写入输出目录，任务状态和错误显示在控制台“最近任务”中。

源码模式默认不自动启动代理；也可以使用[无界面运行与命令行诊断](#无界面运行与命令行诊断)。启动器不会修改系统代理或 hosts，普通使用无需配置全局代理。云端登录、额度及未接管功能仍依赖官方服务；代理仅将计费报价（`POST /api/v1/credit/calculate-cost`）在本地归零，使额度为 0 时仍可使用本地接管能力，余额查询仍返回真实云端数据。

## 一、程序职责

本程序默认监听 `127.0.0.1:8787`，是一个本地生成代理与任务调度服务：对 MiniMax Design 客户端是夹在官方云端与局域网生成后端之间的反向代理；对局域网通用 Agent 则规划以媒体网关形态通过公共 HTTP API 与 MCP/Skill 提供生成能力，首期限于图片，该服务对象尚未开发，需求、设计与计划见[局域网 Agent 媒体网关](docs/topic-lan-agent-media-gateway.md)及 [DEVELOPMENT_PLAN.md](DEVELOPMENT_PLAN.md)。两类服务对象共用同一套任务调度与执行后端（ComfyUI，以及可选的 tela），未命中本地接管规则的请求按各自上游透传云端。

**设计原则：仅接管本地免费能力，官方云端兜底。** 只有能够由局域网 ComfyUI 工作流（包括基于这些工作流派生的变体）实现、且不依赖付费外部服务的业务，才由本代理接管，以避免云端模型调用费用；其他业务继续透传 MiniMax Design 官方云端服务。工作流模板存在不代表业务已可本地接管，仍须完成路由、输入输出绑定与核验。

![MiniMax 本地生成代理系统架构](docs/system-architecture.svg)

[交互式架构图](docs/system-architecture.html) · [Archify 源文件](docs/system-architecture.json)

架构图展示桌面控制台、Design 网关、FastAPI 代理、ComfyUI、可选 tela、官方云端、工作流渲染和持久化之间的关系。图中源码固定为 `3cbba98`（2026-12-15 刷新），不会随工作区改动自动更新；内部模块也未全部展开，当前路由与行为以本文为准。本地生成请求的主链路为：

```text
MiniMax Design
  │
  ├─ 命中已接管的图像 / 视频 / Music-3.0 音乐生成路由
  │    → FastAPI 创建本地任务
  │    → 合格的 minimax 文生图/参考图编辑、Multi-shot / Relight 的 H3 版本、Nano 扩图 H3 形态、无参考全景 T2I、本地高清，以及标准 H3 T2V、首末帧和普通图音 R2V 具备独立 tela 分支候选资格（统一受 tela 总开关控制）；图片与图片工具默认由 ComfyUI 空闲实例执行，全部实例忙或不可用时才由 tela 兜底，视频暂保持原执行顺序
  │    → 工具请求优先尝试 ComfyUI 非 H3 专用工作流（Qwen 多角度 / Qwen-2509 重打光 / Qwen 扩图 / 360 全景；Storyboard 无专用工作流）；仅形态不支持、模板不适用或空闲实例预检失败时改出 H3 版本，非 H3 分支实例全忙直接失败
  │    → 其余任务按 config.yaml 选择官方或代理派生的 API Format 工作流
  │    → 写入 prompt、比例、时长、歌词、seed 等绑定值
  │    → 按实例活动任务数选择 ComfyUI 实例（平局轮询），同一任务固定实例
  │    → 通过 /object_info 预检所选模板的节点和模型
  │    → 续片提取末帧并上传所需首帧 / 参考图片 / 控制视频 / 参考音频
  │    → POST ComfyUI /prompt
  │    → 轮询 /history/{prompt_id}
  │    → 将 /view 输出流式下载到 generated_files/
  │
  └─ 其他请求
       → 按路由转发 Design 或 Vibe 官方云端
```

未命中上述接管规则的其他请求仍会透传云端。

## 二、请求接管规则

| 请求 | 当前处理 |
| --- | --- |
| `POST /api/v1/video/minimax-v3/generate` | 本地接管，按请求内容选择 H3 T2V、I2V、R2V、多帧或控制视频模板 |
| `POST /api/v1/video/minimax-v3/continuation/generate` | 本地接管；先从 `video_url` 提取末帧，再使用官方续片模板 |
| `GET /api/v1/video/minimax-v3/tasks/{task_id}` | 本地存在该任务时返回本地状态；否则转发云端 |
| `GET /api/v1/video/minimax/files/{file_id}` | 本地存在该文件时返回本代理下载地址；否则转发云端 |
| `POST /api/v1/files/upload` | 不在本地保存通用资产，继续透传官方云端；返回的音频 URL 可供本地 H3 R2V 消费 |
| `POST /api/v2/audio/music/minimax` | 仅接管普通 Music-3.0 音乐生成；其他模型及不支持的参考音频、人声无歌词请求透传云端 |
| `GET /api/v2/audio/music/minimax/tasks/{task_id}` | 本地存在对应 `audio/minimax` 任务时返回本地状态；否则转发云端 |
| `POST /api/v2/image/{provider}/generate` | `minimax` 创建 H3 Image 任务；`seedream` 仅已知重绘或擦除 payload 创建本地 Qwen-Image-Edit-2511 局部重绘任务，其余转发云端；`enhance` 见下行；`remove-background` 仅接受单数 `image_path` 并由 BiRefNet 本地抠图，关闭 `desktop.remove_background_local` 后转发云端；`openai` 仅在 `desktop.panorama_local` 开启且为已知 2:1 全景 payload 时创建本地任务，其余 `openai` 和 `qwen` 等其他 provider 直接转发云端 |
| `POST /api/v2/image/enhance/generate` | 携带有效目标宽高或正数 `multiple` 时本地接管：默认由 ComfyUI SeedVR2 放大；所有 ComfyUI 实例忙或不可用时，符合 tela 高清资格则改由 tela 独立 upscaler 执行，tela 不能接或执行失败则任务失败（不回落、不转云端）；关闭 `desktop.enhance_local`、缺少或传入无效缩放参数时透传云端。查询仍走下面的普通图片任务路径 |
| `POST /api/v1/image/nano_banana/generate` | 仅已知 Nano Banana 2 V1 扩图 payload 且 `desktop.outpaint_local` 开启时创建本地任务并同步等待结果；恰好 1 张 `image_paths` 且提供非空 `org_input` 时优先尝试 Qwen-Image-Edit-2511 扩图工作流：提交前几何恢复不可靠（或扩图模板不适用）时直接改走 H3 Image 默认图片工作流，空闲实例预检不通过时也改走该 H3 版本；非 H3 分支实例全忙或不可用直接失败，不进入 tela。不满足上述图片数量或 `org_input` 条件的已放行请求直接使用 H3 Image 默认图片工作流：ComfyUI 有空闲健康实例时由 ComfyUI 执行，全部实例忙或不可用时符合 tela 普通编辑资格则交给 tela，tela 不能接或失败则任务失败。非已知 payload 及开关关闭时转发云端 |
| `POST /api/v1/image/seedream/layer-decompose` | 仅已知参数形态的单图请求由 Qwen-Image-Layered 拆分，同步等待并返回 `base_image_url` 与图层列表（层数默认 2，可由 `layers` 指定 1–16）；开关 `desktop.layer_local` 默认开启，关闭后转发云端；其他请求转发云端 |
| `POST /api/v2/image/openai/generate` | `desktop.panorama_local` 开启时，仅已知 2:1 全景 payload 创建本地任务：带 1 张 data URL 参考图优先走 Qwen-Image-2.1 + 360 outpaint LoRA 与 SeedVR2 放大，参考图非 data URL 或预处理失败时直接改走 H3 Image Edit，空闲实例预检不通过时也改走同一 H3 版本。带参考图的全景任务只由 ComfyUI 执行（非 H3 分支与 H3 版本均不进入 tela），实例全忙或不可用直接失败。无参考图走 H3 Image T2I，默认由 ComfyUI 空闲实例执行，全部 ComfyUI 实例忙或不可用时由符合资格的 tela 执行同一 T2I，tela 不能接或失败则任务失败；本地输出下载后对左右边缘条带做镜像余弦混合；关闭开关、其他模型/尺寸/多图透传云端 |
| `GET /api/v2/image/{provider}/tasks/{task_id}` | 任务存在且 kind、provider 均匹配时返回本地状态；否则转发云端 |
| `POST /vibe/dag/522773312714575872/run` | `desktop.multi_shot_local` 开启时将 Design Multi-Shot 输入转换为本地图片任务：自动优先使用 Qwen-Image-Edit-2511 多角度模板（`image.multi_shot_qwen`）；仅模板不适用或空闲 ComfyUI 实例预检不通过时改出 H3 Image Edit 版本（`workflow_provider=None`）。改出的 H3 版本默认由 ComfyUI 空闲实例执行，全部 ComfyUI 实例忙或不可用时符合 tela 普通参考图编辑资格才由 tela `image.edit` 执行，tela 不能接或失败则任务失败；Qwen 分支不进入 tela，实例全忙或不可用直接失败。关闭时保留原始请求并转发 Vibe 官方云端。 |
| `POST /vibe/dag/510954878823452675/run` | `desktop.relight_local` 开启时将 Design Relight 输入转换为本地图片任务：自动优先使用 Qwen-Image-2509 + Relight LoRA（仅单张参考图形态）；带 `reference_img` 的两图请求直接使用 H3 Image Edit 版本，单图形态仅模板不适用或空闲 ComfyUI 实例预检不通过时改出 H3 版本。H3 版本默认由 ComfyUI 空闲实例执行，全部 ComfyUI 实例忙或不可用时符合 tela 普通参考图编辑资格才由 tela `image.edit` 执行，tela 不能接或失败则任务失败；Qwen-2509 分支不进入 tela，实例全忙或不可用直接失败。关闭时保留原始请求并转发 Vibe 官方云端。 |
| `POST /vibe/dag/508770976364388360/run` | `desktop.storyboard_local` 开启时仅将合法的 `1–5` 行、`1–5` 列且总格数至少 2 的 Storyboard 请求转换为一次多格图片任务，整图直接作为 `storyboard_image` 返回；默认由 ComfyUI 空闲实例执行 H3 多格工作流，全部 ComfyUI 实例忙或不可用时符合 tela 编辑资格才交给 tela，tela 不能接或失败则任务失败。关闭时转发 Vibe 官方云端，开启后的不合法请求返回 Vibe 参数错误而不回退云端。 |
| `GET /vibe/dag/run/{run_id}` | 本地已知任务映射为 Vibe `finished` 状态和 `asset_outputs`：Multi-Shot 使用 `image_1`，Relight 使用 `relight_image_v4`，Storyboard 使用 `storyboard_image`；未知 run 始终转发 Vibe 官方云端。 |
| `GET /__proxy/files/{file_id}` | 返回本地文件；文件或持久化文件记录不存在时返回 404 |
| `GET /__proxy/health` | 返回配置地址、版本、代理进程信息、持久化/活动任务数、worker 与 HTTP 在途/排空状态、指标计数、固定阶段耗时聚合及预检缓存摘要；不主动访问 ComfyUI |
| `POST /__proxy/shutdown` | 内部正常关闭入口，仅允许回环客户端并校验进程启动令牌；停止与回退边界见[代理关闭排空](#设置退出与诊断) |
| `GET /__proxy/tasks?limit=N` | 只读返回最近任务摘要（含比例、分辨率等参数摘要、实际执行方 `executor` 与具体服务 `service`），默认 10 条、上限 50 条；不触发 ComfyUI 请求 |
| `POST /api/v1/credit/calculate-cost` | 本地直接返回 HTTP 200 JSON `{"estimated_credits": 0}`，不转发云端；使云端额度为 0 时，Design 客户端仍能通过余额前置校验并提交命中本地接管规则的生成请求。其他方法或其他路径的报价请求仍透传；`GET /api/v1/credit/balance` 等余额接口保持真实云端透传。 |
| 其他路径 | 普通 Design 请求通过兜底路由转发 `cloud.base_url`；其他 `/vibe/` 请求转发 `cloud.vibe_base_url`。均保留方法、查询参数、请求头和请求体，流式响应按块透传。 |

当前 `minimax` 图片生成默认进入 H3 Image，默认由空闲健康的 ComfyUI 实例执行；仅当全部 ComfyUI 实例忙或不可用时，符合[可选 tela 资格](#可选-tela-图片与-h3-视频执行器仅总开关控制)的普通文生图或参考图编辑才由 tela 兜底，tela 也不能接或执行失败则任务失败（不排队、不转云端）；`seedream` 只有已知重绘和擦除白名单进入本地 Qwen-Image-Edit-2511 局部重绘工作流；Nano Banana 只有已知 V1 扩图白名单且开关开启时进入本地任务，其中恰好 1 张 `image_paths` 且 `org_input` 非空的任务优先尝试 Qwen-Image-Edit-2511 扩图工作流（几何不可恢复或预检失败时改出 H3 版本，非 H3 分支实例全忙直接失败），其余已放行任务直接使用 H3 Image，按同样“ComfyUI 空闲优先、全忙或不可用才走 tela”规则执行；去背景和图层拆分分别使用 BiRefNet、Qwen-Image-Layered 专用工作流。未识别的 `seedream`、`nano_banana`、`qwen` 等请求继续转发云端，不创建本地任务；`openai` 仅在开启 `desktop.panorama_local` 后，对 2:1 全景白名单创建本地任务，其余仍透传云端。图片模板只按 `provider` 和请求内容（有无参考图、是否命中重绘/擦除/扩图白名单、请求形态）选择，**不读取请求里的 `model` 字段**：界面上的 H3 Image、H3 Image Highspeed、Design Image 2.5/2.6 只要到达 `/api/v2/image/minimax/generate`，都会落到同一套 H3 Image T2I/Edit 模板，没有独立工作流，也没有步数或分辨率差异；`qwen` 等其他模型仍透传云端。

工具请求（多角度、重打光、扩图、带参考图全景）不设引擎配置，自动按请求形态选择工作流：优先使用 ComfyUI 非 H3 专用工作流（`multi_shot_qwen`、`relight_qwen2509`、`nano_outpaint`、`panorama`）；只有非 H3 工作流形态不适用或无法可靠准备输入时（重打光带 `reference_img` 直接使用 H3 版本、扩图几何不可恢复、全景参考图非 data URL 或预处理失败），或 `spec_for` 选模板失败、空闲 ComfyUI 实例的兼容性预检不通过时，才为同一任务改出 H3 版本（`image.default.edit` / `image.default.t2i`，`workflow_provider=None`），随后按 H3 路径调度（ComfyUI 空闲实例 → 符合 tela 资格的 H3 形态再走 tela → 任务失败；带参考图全景改出的 H3 编辑不具备 tela 资格，只在 ComfyUI 上执行）。非 H3 分支本身不进入 tela：若没有空闲 ComfyUI 实例（全部实例忙或不可用），或已选定非 H3 工作流后提交/执行失败，任务直接失败，不改走 H3、不进入 tela、不转云端。Storyboard 没有非 H3 专用工作流，属于 H3 原生工具任务，可直接按 H3 路径调度。Design 自带 Qwen 本地模型入口不经过上述 FastAPI 路由，其模型下载和生成不属于本代理职责。

视频旧版 H3 endpoint 同样不读取 `model`：没有 H3 Max 的专用分支，请求一旦到达就按内容在标准 H3 模板中选择。本地只代理标准 H3，H3 Max、Wan 3.0、Kling 3.0 Omni 等其他视频模型没有对应的本地工作流，参数差异（480p/768p、5–15 秒、`prompt_expansion_mode` 等）不映射、输出与官方同名模型的语义不同；本地只按请求内容选标准 H3 模板，其他模型不新增本地工作流。统一能力注册表、H3 首末帧/参考视频契约及 Design 独立本地运行时边界见[能力调研及代理对照](docs/topic-minimax-design-capability.md)。

### 2.1 MiniMax Design 图片工具路由

下表列出当前已知请求形态、本地处理边界和开关行为；未命中专门白名单的请求按第二节规则转发云端。统一能力目录中的工具参数不代表本代理已实现其专用语义，实际接管结果以本表规则和请求日志为准。

| 工具 | 当前 V3 主链 | 本地代理结果 |
| --- | --- | --- |
| 重绘 | `POST /api/v2/image/seedream/generate`，携带原图 `image_paths`、用户提示词和 `<bbox>` 区域标记 | 已知 Seedream 5.0 Pro、1–2 图、有效 bbox 且非固定擦除提示词的请求进入 `seedream_redraw`；代理下载首图，把 bbox 转为原图尺寸 mask 和框内涂黑的画布，保留其余重绘指令并追加区域约束，由 Qwen-Image-Edit-2511（4-step Lightning）整图重绘，最后只把框选区域合成回原图。关闭 `desktop.redraw_local` 时直接转发云端；其他请求透传云端。重绘只有这一条路径，任务失败直接返回错误，不切换其他模板或引擎。 |
| 擦除 | 同一 Seedream 生成路径，使用固定擦除提示词和 `<bbox>` 区域标记 | 已知 Seedream 5.0 Pro、恰好 1 张原图、1–100 个有效 bbox 且使用固定擦除前缀的请求进入 `seedream_erase`；代理下载原图，把 bbox 转为原图尺寸 mask 和框内涂黑的画布，用固定擦除指令替换客户端提示词并追加区域约束，Qwen-Image-Edit-2511 整图重绘后只把框选区域合成回原图。关闭 `desktop.erase_local` 时直接转发云端；其他擦除形态透传云端。擦除只有这一条路径，tela 不承接重绘或擦除；任务失败直接返回错误，不切换其他模板或引擎。多框按并集一次生成，不逐框分别处理；下载输出后若检测到框内仍近似涂黑，代理在同一实例换 seed 重试一次，二次仍一致则任务失败并返回“擦除未生效”。 |
| 图层拆分 | 当前接管路径为 `POST /api/v1/image/seedream/layer-decompose`，body 使用单数 `image`；旧版生成路径仍可能存在 | 已知单图、`size=auto`、`output_format=png`、`optimize_mode=standard`、`watermark=false` 请求由 Qwen-Image-Layered 本地处理，同步返回一张完整图和 `layers` 图层列表；默认 2 层，`layers` 可指定 1–16 层，`base_image_url` 不计入 `layers`。开关 `desktop.layer_local` 默认开启，关闭后转发云端；其他参数形态及旧版路径透传云端。 |
| 全景图 | `POST /api/v2/image/openai/generate`，随后轮询 `/api/v2/image/openai/tasks/{task_id}` | `desktop.panorama_local` 默认开启，仅 `model=gpt-image-2`、2:1 视口、`n=1` 且提示词含全景标记的请求进入本地任务；关闭开关后按 `openai` provider 透传云端。带 1 张 data URL 参考图时，代理把参考图投影到纯绿 2:1 画布（2048×1024），优先使用 Qwen-Image-2.1 + 360 outpaint LoRA 补全绿区，再由 SeedVR2 放大到请求宽高；参考图非 data URL 或预处理失败时直接改走 H3 Image Edit，空闲实例预检不通过时也改出 H3 版本；带参考图的全景任务（Qwen 分支或 H3 版本）只由 ComfyUI 执行，不进入 tela，实例全忙或不可用直接失败。无参考图时使用 H3 Image T2I 直接按 2:1 生成，符合 tela 资格时也可按下文负载策略由 tela 执行。各分支及 tela 输出都在下载后做左右接缝镜像余弦混合。多参考图、非 2:1 视口及其他模型透传云端；已创建的本地任务执行失败不自动改用云端或 H3。接缝混合只能减轻边缘差异，不保证消除生成内容中的纹理或结构错位。 |
| 高清 | `POST /api/v2/image/enhance/generate` | 满足第四节缩放参数时本地接管：默认由 ComfyUI SeedVR2 执行；全部 ComfyUI 实例忙或不可用时，符合 tela 高清资格则交给独立 upscaler，tela 不能接或失败则任务失败；缺失或无效参数透传云端 |
| 扩图 | 已知主链为 `POST /api/v1/image/nano_banana/generate`，使用 `model_name=nano_banana_2`、`image_paths` 和固定扩图提示词，同步读取顶层 `image_url` | 已知 V1 扩图 payload 在 `desktop.outpaint_local` 开启时进入本地任务。恰好 1 张 `image_paths` 且有非空 `org_input` 时优先尝试 Qwen-Image-Edit-2511：先恢复原图在画布中的位置和尺寸，按扩展方向生成固定英文扩图指令，整图重绘后放回画布尺寸；提交前下载、解码、几何估计或配准不可靠时直接改走 H3 Image 默认工作流，空闲实例预检不通过时也改出 H3 版本；非 H3 分支实例全忙或不可用直接失败，不进入 tela。不满足上述图片数量或 `org_input` 条件的已放行请求直接使用 H3 Image 默认工作流：ComfyUI 有空闲健康实例时由 ComfyUI 执行，全部实例忙或不可用时符合 tela 普通参考图编辑资格才交给 tela `image.edit`，tela 不能接或失败则任务失败。非已知 payload、未识别版本及开关关闭时透传云端。`org_input` 只用于几何恢复和方向判定，不作为第二张参考图。任务创建后的素材下载或几何准备失败会令任务失败，不切换引擎；Qwen 路径会整图重绘，不提供原图像素级保持。 |
| 去背景 | `POST /api/v2/image/remove-background/generate`，已知请求使用单数 `image_path` | 非空 `image_path` 由 BiRefNet V2 本地抠图，沿用 V2 异步任务查询；缺失字段或无效 JSON 透传云端。 |
| 多角度 | 本地 `POST /api/v3/execute` 后，由网关请求 `POST /vibe/dag/522773312714575872/run`，并轮询 `/vibe/dag/run/{run_id}` | 自动优先由 Qwen-Image-Edit-2511 多角度 LoRA 接管（`image.multi_shot_qwen`）；仅模板不适用或空闲 ComfyUI 实例预检不通过时改出 H3 Image Edit 提示词近似版本，该 H3 形态默认由 ComfyUI 空闲实例执行，全部 ComfyUI 实例忙或不可用且符合 tela 普通参考图编辑资格时由 tela `image.edit` 执行，tela 不能接或失败则任务失败；Qwen 分支不进入 tela，实例全忙或不可用直接失败。关闭“多角度”开关后新提交转发官方 Vibe。启动环境同时覆盖独立 Vibe base URL；所需权重见 [3.1](#31-实际模板)。 |
| 重打光 | 网关请求 `POST /vibe/dag/510954878823452675/run`，并轮询 `/vibe/dag/run/{run_id}` | 单张参考图时自动优先由 Qwen-Image-Edit-2509 + Relight LoRA 接管；带 `reference_img` 的两图请求直接使用 H3 参数式提示词版本。单图形态仅模板不适用或空闲 ComfyUI 实例预检不通过时改出 H3 版本。H3 版本默认由 ComfyUI 空闲实例执行，全部 ComfyUI 实例忙或不可用且符合 tela 普通参考图编辑资格时由 tela `image.edit` 执行，tela 不能接或失败则任务失败；Qwen-2509 分支不进入 tela，实例全忙或不可用直接失败。可独立关闭，关闭后新提交转发官方 Vibe。 |
| 多宫格／Storyboard | `POST /vibe/dag/508770976364388360/run`，轮询 `/vibe/dag/run/{run_id}`；完成输出键为 `storyboard_image` | 默认接管行数、列数均为 `1–5` 且总格数至少 2 的请求，按最大边长选择 1K／2K／4K，一次生成整张多格分镜并直接返回；默认由 ComfyUI 空闲实例执行 H3 多格工作流，全部 ComfyUI 实例忙或不可用时符合 tela 编辑资格才交给 tela，tela 不能接或失败则任务失败。关闭 `desktop.storyboard_local` 后转发官方 Vibe。当前行为见[实验流程](#storyboard-vibe-dag实验性)。 |
| 裁剪、水印、调色、旋转、标注、编辑工具栏 | 本地画布或图片处理 | 不提交生成任务 |
| 宫格切分 | 普通切分为本地处理；可选“生成高清图片”走 `enhance` | 普通切分不生成；高清子动作与普通高清入口使用相同的本地接管及云端兜底规则 |

接管开关：设置窗口提供“多角度”“重打光”“故事板”“重绘”“擦除”“扩图”“高清”“去背景”“图层拆分”“全景”十项，分别对应 `desktop.multi_shot_local`、`relight_local`、`storyboard_local`、`redraw_local`、`erase_local`、`outpaint_local`、`enhance_local`、`remove_background_local`、`layer_local`、`panorama_local`，默认均为 `true`。代理在每次新提交时重新读取用户配置覆盖，因此通过桌面保存的开关会作用于后续新提交，无需重启；直接修改 `config.yaml` 仍需重启代理。已提交任务的后台执行和状态查询不受后续设置变化影响。关闭开关后，对应类型的新提交走官方云端；重绘、擦除、扩图的未识别格式仍按原有白名单规则透传，高清、去背景和图层拆分关闭后不再校验本地参数、直接透传。这十项是工具级开关：同一工具同时有 H3 形态与专用工作流形态时由同一开关控制（例如关闭“多角度”后 Qwen 与 H3 形态都转云端），开关在入口判定，对 ComfyUI 与 tela 一视同仁；A 类基础生成以及无独立开关的 D 项（视频特殊模式、Music-3.0）按路由白名单判定。

接管边界：

- 重绘白名单要求最终 JSON 使用 `model=doubao-seedream-5-0-pro-260628`、1–2 个非空 `image_paths`、至少一个有效且归一化坐标合法的 `<bbox>`，并排除以固定擦除前缀开头的提示词。擦除要求同一模型、恰好 1 张原图、以 `请编辑图1，仅擦除` 开头，并有 1–100 个完整有效的 bbox；坐标为 `0..1000`，且必须满足 `x1 < x2`、`y1 < y2`。未命中重绘或擦除白名单时按 `seedream_unsupported_edit` 等原因云端兜底；命中后仍走 V2 异步任务查询，任务提供方和状态查询身份保持 `seedream`。
- 重绘与擦除分别选择 `seedream_redraw`、`seedream_erase`，共用 `workflows/api_image_qwen_edit_2511_inpaint.json`。代理下载首图并按 EXIF 方向解码（像素上限 8000 万），把多个 bbox 取并集转为原图尺寸灰度 mask，同时生成同尺寸“框内涂黑”的画布。Qwen 以该画布为图1；重绘提示词为“只修改画面中黑色方块区域：<清理 bbox 后的指令>。区域外的其他画面内容保持不变。”，擦除使用固定指令，要求移除框内物体并延续周围纹理、交界线、透视和光照。生成后按 mask 只把框选区域合成回原图；补全内容仍由模型生成，不保证特定物体移除或背景重建效果。重绘可带 1–2 张图，第二张作为 Qwen 的第二参考图；擦除固定 1 张图。多框并集、第二张参考图及节点细节见 [4.1 素材来源、顺序与容量](#41-素材来源顺序与容量)。两条路径各有独立开关，只使用 Qwen-Image-Edit-2511；任务失败不切换其他模板或引擎。
- Nano V1 扩图请求在代理内每秒轮询一次，最多等待 840 秒；成功后返回顶层 `image_url`、`image_urls` 和 `task_id`，任务失败返回 502，等待超时返回 504 且不取消后台任务。任务 provider 仍为 `nano_banana`，`nano_outpaint` 只用于选择模板 spec，不改变任务查询身份。客户端首图已按目标画布烘焙原图位置与白色扩展区，并可另传 `org_input`。仅当 `image_paths` 恰好 1 张且 `org_input` 为非空字符串时优先尝试 `nano_outpaint`：代理分别读取两图，按白色背景、EXIF 方向和透明通道规范化，利用非白内容边界估计缩放与位置，再在初始位置附近做小范围配准；恢复成功后按扩展方向生成英文扩图指令，Qwen-Image-Edit-2511 对整张画布重绘，`FluxKontextImageScale` 将输入归一到约 1 MP 采样，`ImageScale` 再按画布宽高放回，输出尺寸等于客户端画布。客户端提示词不进入工作流，任务记录仍保留原始请求。Qwen 分支在提交前遇到纯白或近纯白原图、内容过小、宽高比或缩放不一致、配准误差过大、原图覆盖整幅画布、分析图下载或解码失败等不可恢复情况时记录原因并改走 H3 Image 默认图片工作流（不再转发云端）；扩图模板不适用或空闲 ComfyUI 实例兼容性预检不通过时也改出同一 H3 版本。不满足图片数量或 `org_input` 条件的已知扩图请求直接创建本地任务并使用 H3 Image 默认图片工作流（`workflow_provider=None`）；H3 版本默认由 ComfyUI 空闲实例执行，全部实例忙或不可用时按普通参考图编辑资格由 tela `image.edit` 兜底，tela 不能接或失败则任务失败；Qwen 分支始终不进入 tela，若全部 ComfyUI 实例忙或不可用则任务直接失败，不改走 H3、不转云端。任务创建后的素材下载或几何准备失败会令任务失败，不再改用云端、H3 或其他引擎。Qwen 路径整图重绘，不提供原图像素级保持；`org_input` 不会追加到参考图列表，也不进入请求指纹或参数摘要。未识别的 V2 Nano 或其他版本请求继续云端。
- 去背景接收非空字符串 `image_path`（可为 data URL），代理将其转换为单图 `image_paths` 后交给 BiRefNet V2，并按 `remove-background` provider 创建 V2 异步任务；成功结果为一张带透明通道的 PNG。缺失或无效 `image_path`、非 JSON 对象及无法解析的请求体继续云端兜底，任务查询也要求 provider 匹配。其他去背景模型、多图输入及官方全部可选参数不在本地映射范围内。
- 图层拆分仅接管非空 `image`、字符串 `prompt`（缺省为空）、可选整数 `layers`（缺省 2，允许 1–16），且 `size=auto`、`output_format=png`、`optimize_mode=standard`、`watermark=false` 的请求；关闭 `desktop.layer_local` 时已识别的请求同样转发云端；其他参数形态和无效 JSON 云端兜底。代理把单数 `image` 转为单图输入，把 `layers` 绑定到模板层数节点，最多等待 840 秒、每秒查询一次；失败返回 502，超时返回 504 且不取消后台任务，缺少完整图或一个图层都没有时返回 502。成功响应顶层包含 `base_image_url`、`layers` 和 `base_resp`，每个图层提供 `image_url`、从 0 开始的顺序 `z_index` 以及空的 `size`、`bounding_box`；base 不重复加入 layers。云端的层数由模型按图片内容决定，本地以请求的层数为准，因此层数选择方式与云端不同；官方尺寸框、语义名称和描述仍未恢复，它们不影响桌面端画布定位（客户端只按顺序 `z_index` 放置），但字段本身仍为空。
- 全景图只在 `desktop.panorama_local` 开启且请求为已知 2:1 形态时接管：`model=gpt-image-2`、`size` 为 2:1（宽高比误差不超过 2%）、`n=1`、提示词含 `equirectangular` 或 `360-degree`/`360 degree panorama`，且 `image_paths` 缺省或恰好 1 个字符串。带参考图时代理解码首图，把非 2:1 的参考图按画布半宽居中投影到纯绿 2048×1024 画布（参考图本身已 2:1 时铺满、不留绿边），提示词替换为固定“补全绿区”英文指令，`reference_images` 只含该画布；优先使用 Qwen-Image-2.1（25 steps、CFG 1、LoRA 强度 0.8）出图后由 SeedVR2 放大到请求宽高。参考图不是 data URL 或解码、投影失败时，不生成绿色画布，直接按原始请求改走 H3 Image Edit；绿色画布已准备但空闲 ComfyUI 实例兼容性预检不通过时，也用该画布与补全提示词改出 H3 版本；带参考图的全景任务（Qwen 分支及其 H3 版本）只由 ComfyUI 空闲实例执行，不进入 tela，实例全忙或不可用直接失败。无参考图时不加画布，默认选择 H3 Image T2I 并按 `size` 写入 2:1 宽高，由空闲健康的 ComfyUI 实例执行；只有全部 ComfyUI 实例都有活动任务或均不可用且 tela 能干且空闲时，才改由 tela 执行同一 T2I，tela 也不能接或失败则任务失败。本地输出下载完成后，代理对左右各约 4% 宽（8–160 px）的条带做镜像余弦混合，使环绕接缝两侧趋同；该步骤只改边缘条带，输出尺寸和其余像素不变，处理失败时保留原输出且不影响任务结果。其他模型/尺寸/多图形态和无效 JSON 继续云端兜底；已创建的本地任务执行失败不会自动改用云端或 H3。所需权重见 [3.1](#31-实际模板)；缺少权重时兼容性预检会报告缺失模型。
- 多宫格的 `grid_setting` 包含 `rows`、`cols`、`cell_ratio`，但 H3 Image Edit 没有确定性的网格布局输入；只能靠提示词里的“精确行列、绝不合并画格”约束，不保证任意模型或种子都稳定。当前默认开启的 DAG 接管支持 `1–5` 行、`1–5` 列且总格数至少 2：按最大边长选 1K／2K／4K，一次 H3 生成整张多格分镜（格子提示按句分配 + 固定景别），直接作为 `storyboard_image` 返回，不做剧情级拆镜；完整边界见[下文](#storyboard-vibe-dag实验性)。独立的[逐镜生成＋本地拼版命令行原型](#storyboard-逐镜生成与本地拼版原型)仍保留。
- 多角度只接收一张参考图，DAG 输入为 `image_url`、`horizontal_angle`、`vertical_angle`、`zoom`；没有自由提示词或预设 ID。H3 转换、开关和状态映射见下文。
- 重打光使用 `input_img` 和可选 `reference_img`；单张参考图时优先使用 Qwen-Image-2509 的描述式光照措辞提示词，带 `reference_img` 的两图请求直接使用 H3 参数式提示词并按“源图、灯光参考图”顺序交给 H3；两者都不是精确几何灯光或真正的 3D 灯光控制。
- `/api/edit/*-banana` 不属于上述 V3 专门白名单；未命中其他本地规则时按普通兜底转发。
- 代理的 T2I/Edit API 均接受不区分大小写的 `1K`、`2K`、`4K`，具体节点映射见第四节；Design 客户端是否在某个工具界面提供这些档位取决于客户端版本。

#### 可选 tela 图片与 H3 视频执行器（仅总开关控制）

图片与图片工具任务的执行器优先级为：**ComfyUI 空闲健康实例 → tela（固定能力白名单，仅当全部 ComfyUI 实例忙或不可用）→ 任务失败（本地无可用执行器）**；不设本地等待队列，不回落另一执行器，也不因执行器不可用而转云端。视频暂保持原执行顺序。`tela.enabled` 未配置时按平台取缺省：Windows 默认开启，macOS 等其他平台默认关闭；显式配置时以配置为准。tela 不设单项能力开关，总开关开启（`tela.enabled=true`）后，所有已接入能力按资格统一分流：符合条件的无参考图普通文生图、1–16 张参考图的普通 minimax 图片编辑、精确 Storyboard DAG 转换任务、Nano Banana 扩图的 H3 形态（未进入 Qwen 分支，或 Qwen 分支因几何不可恢复或预检失败改出 H3 版本；同样按 1–16 张参考图的普通编辑资格）、Multi-shot DAG 的 H3 版本（`vibe_dag_id=522773312714575872`、`workflow_provider=None` 且带非空 `camera_prompt` 标记，同样按普通编辑资格；仅由 Qwen 模板不适用或预检失败时改出）、Relight DAG 的 H3 版本（`vibe_dag_id=510954878823452675`、`workflow_provider=None` 且带整数 `relight_light_count` 与合法 `relight_background` 标记，同样按普通编辑资格，可为单图或带灯光参考图的两图；带灯光参考图时直接使用，单图仅由 Qwen-2509 模板不适用或预检失败时改出）、`provider=openai`、`workflow_provider=panorama` 的无参考全景 T2I、`desktop.enhance_local` 开启并创建 `enhance` 任务后的独立 upscaler 高清，以及符合下述条件的标准 H3 T2V、首末帧和普通图音 R2V 均可进入 tela。这些分支都不读取或渲染 ComfyUI 模板，但视频参数会只读复用对应 spec 的转换规则；不代理 Redraw（重绘）、Erase（擦除）、带参考画布的 360° 全景（`workflow_provider=panorama`）、Nano Banana 扩图的 Qwen 分支（`workflow_provider=nano_outpaint`）、Multi-shot 的 Qwen 分支（`workflow_provider=multi_shot_qwen`）、Relight 的 Qwen-2509 分支（`workflow_provider=relight_qwen2509`）、Remove background（去背景）、Layer decompose（图层拆分），以及其他 Vibe、固定多帧、控制/参考视频、续片等未开放的视频模式、音乐或除上述全景与三类回退例外外的其他 provider 请求。非 H3 专用工作流本身不进入 tela，且仅当入口形态不支持、`spec_for` 选模板失败或空闲 ComfyUI 实例预检失败时才改出 H3 版本；实例全忙或不可用时任务直接失败，不会改出 H3 版本。改出后的 H3 版本按各自的 H3 资格单独判定，不受原专用分支影响，路由键在每个计划上单独计算。`seed=0` 原样保留，缺失时只生成一次随机种子，不修改原 payload。只有新建任务计算路由资格；复用活动任务或重启恢复时不重新选择执行器。

![生成任务执行器调度：图片与图片工具 ComfyUI 优先，全部实例忙或不可用才由 tela 兜底，都不行则任务失败](docs/executor-routing-design.svg)

文生图要求 `n` 缺省/为 `null`/`1`、prompt 为非空白字符串、无参考图和专用内部标记，且能复用第四节规则可靠解析宽高；`ratio` 优先于 `aspect_ratio`，缺少比例和有效显式宽高时使用默认 `16:9`、`4MP`（生产配置为 `2560×1440`）。非 minimax 例外仅两类：上述无参考全景 T2I，以及 Nano Banana 扩图的 H3 形态（`provider=nano_banana`、`workflow_provider=None`，只参与普通编辑资格，不进入 tela 文生图）；其他 openai 请求、其他 workflow、非 T2I、`n!=1` 或带 `panorama_reference` 的有参考画布仍不进入 tela。普通编辑要求 `n` 和 prompt 合法、无 `workflow_provider`、无 `vibe_dag_id`，并排除 `_storyboard`、`camera_prompt`、`relight_light_count`、`relight_background`、`erase_mask`、`inpaint_canvas`、`panorama_reference`、`mask`、`mask_image` 等专用标记；`org_input` 仅对 `nano_banana` 扩图 H3 形态放行，`camera_prompt` 仅对下一段所述精确 Multi-shot DAG 的 H3 版本放行，`relight_light_count` 和 `relight_background` 仅对下段所述精确 Relight DAG 的 H3 版本放行，其他请求带这些键仍不进入 tela。

精确 Storyboard DAG `508770976364388360` 且 `_storyboard` 为对象时，仅豁免其自身 `vibe_dag_id`、`workflow_provider=storyboard` 和 `_storyboard` 标记，其他专用排除条件仍然有效；它不会放行 Multi-shot、Relight 或其他 Vibe。当前 `storyboard.image_request()` 要求至少 1 张、最多 4 张参考图，因此生产 ASGI 的 Storyboard 在本地分支中，仅当全部 ComfyUI 实例忙或不可用且 tela 总开关开启、通过预检时进入 tela `image.edit`；否则由空闲 ComfyUI 执行，两边都不能接则任务失败。

精确 Multi-shot DAG `522773312714575872` 且 `camera_prompt` 为非空字符串时，仅豁免其自身 `vibe_dag_id` 和 `camera_prompt` 标记；参数解析、参考图数量（单张 `image_url`）、prompt 与排除标记等其他资格仍照常检查。`workflow_provider=multi_shot_qwen` 的 Qwen 多角度分支由通用 `workflow_provider` 检查排除，tela 只为 `workflow_provider=None` 的 H3 版本服务（该版本仅在 Qwen 模板不适用或空闲 ComfyUI 实例预检失败时改出），且不进入 tela 文生图；它不会放行 Relight 或其他 Vibe。该 H3 版本沿用 H3 默认图片编辑语义：向 tela 发送不带 `<sks>` 的视角短语 `prompt` 和单张 `image_url`，没有比例、显式宽高或分辨率要求时省略 `size`，seed 按转换规则随机生成；ComfyUI 有空闲健康实例时优先由 ComfyUI H3 执行，仅在全部 ComfyUI 实例忙或不可用时才尝试 tela，tela 不能接或失败即任务失败（不回落、不透传云端）。

精确 Relight DAG `510954878823452675` 且带 H3 转换产物标记（`relight_light_count` 为整数、`relight_background` 为 `default`、`black` 或 `white`）时，仅豁免其自身 `vibe_dag_id` 和这两个标记；参数解析、参考图数量（1–2 张）、prompt 与排除标记等其他资格仍照常检查。`workflow_provider=relight_qwen2509` 的 Qwen-2509 分支由通用 `workflow_provider` 检查排除；带 `reference_img` 的请求在入口直接使用 H3 版本（`workflow_provider=None`），单图形态在 Qwen-2509 模板不适用或空闲 ComfyUI 实例预检失败时改出 H3 版本，均按该形态进入 tela，且不进入 tela 文生图；它不会放行 Multi-shot 或其他 Vibe。该 H3 版本沿用 H3 默认图片编辑语义：向 tela 发送转换后的参数式提示词与 1–2 张参考图（源图在前，有灯光参考图时追加在后），没有比例、显式宽高或分辨率要求时省略 `size`，seed 按转换规则随机生成；ComfyUI 有空闲健康实例时优先由 ComfyUI H3 执行，仅在全部 ComfyUI 实例忙或不可用时才尝试 tela，tela 不能接或失败即任务失败（不回落、不透传云端）。

高清只考虑 `kind=image`、`provider=enhance`、无 `workflow_provider`、恰好 1 张参考图且 `n` 缺省/为 `1` 的任务。目标宽高同时存在时必须为正整数，并优先于 `multiple`；否则接受有限正数 `multiple`。缺少或无效缩放参数的 Design 请求已在入口转发云端，不进入本地 ComfyUI 或 tela。

视频仅接管 `kind=video`、`provider=minimax_v3` 且没有显式 `workflow_provider` 的标准 H3 请求：`model` 缺省、空或规范化为 `minimax-h3`，`prompt` 为非空白字符串，`None`、空字符串、空数组和空对象视为空媒体。具体分为三类：

- **文生视频（`video.t2v`）**：没有参考图、参考音频和首末帧，也没有参考视频、源视频或续片路径。
- **首末帧视频（`video.keyframes`）**：没有普通参考图和参考音频，可提供 `first_frame_image`、`last_frame_image` 之一或两者；只有末帧的请求也进入该分支。
- **普通参考生视频（`video.r2v`）**：`reference_to_video` 模式下至少有 1 张参考图且没有首末帧；自动选择时，恰好 4 张图且无音频会进入固定四关键帧 `multiframe_reference`；其他图数、4 图带音频等 `reference_to_video` 请求进入该分支。图片按 `reference_sources()` 顺序、音频按 `reference_audios` 顺序排列，发送时图片在前、音频在后。

非空 `reference_videos`、`video_url` 或 `videoContinuationPath`，显式或自动选中的 `multiframe_reference`、控制视频、没有参考图的独立参考音频，以及 `reference_images` 与首帧等非法组合均不进入 tela，继续使用原有 ComfyUI 路径。续片使用 `provider=continuation`，即使提取末帧也不进入 tela；其他型号和无法确认的媒体组合同样不进入。固定四关键帧、控制视频和完整续片上下文没有已证实的等价 tela 字段，不能把任意多图、视频参考或源视频简单映射成首末帧/普通 `refs`。

视频转换复用当前视频 spec 的比例、分辨率、时长、fps、seed 绑定和尺寸取整规则；缺少 `ratio`/`aspect_ratio` 时补 `16:9`，tela 分支仅把 `ratio_dimensions.default_megapixels` 缺省设为 `1`，`frames` 由 `duration` 和 spec fps（生产为 24）计算且必须大于 1。请求不发送 fps、quant 或 LoRA。无法确定有效宽高/帧数、比例为 `adaptive`、seed 等参数无法可靠转换，或音频参数非法时，在提交前回退 ComfyUI，不静默丢弃 Design 参数；其中 `adaptive` 回退 ComfyUI 后由代理按参考素材推导最接近的预设比例（见[输入与节点绑定](#四输入与节点绑定)），不再原样发送给 ComfyUI 节点。音频优先读取 `generate_audio`，其次 `audio`，缺省生成；布尔值及 `true`/`generate`/`on`/`yes` 映射为 `generate`，`false`/`none`/`off`/`no` 映射为 `none`。

首末帧和 R2V 素材由代理下载后编码为 data URI，下载复用 ComfyUI 的来源校验、单文件及累计素材预算，但不向 ComfyUI 上传。图片只接受 PNG/JPEG/WebP/BMP，音频只接受 WAV/MP3/FLAC/OGG 及等价 MIME；`audio/mp4`/m4a 等未证实格式或无法识别的 MIME 会在提交前回退 ComfyUI。普通 `refs` 保持图片在前、音频在后及各自原始顺序，代理不重写提示词中的 `<Picture N>`、`<Audio N>` 编号；首末帧走独立字段，不占普通参考素材编号。首末帧请求在 tela 提交前失败并回退 ComfyUI 时，改由 `image_to_video_first_last` 继续执行（该模板同时绑定首帧与末帧）。

```yaml
tela:
  # 总开关；省略时 Windows 默认 true，macOS 等其他平台默认 false
  enabled: false
  # Tela-H3-Studio 根目录；auto 或留空时自动探测本机安装目录
  root_dir: "auto"
  # on_demand（默认，启动时自动拉起并等待就绪，空闲超时或 Studio 运行时停止）或 resident（常驻，启用前需确认显存风险）
  mode: "on_demand"
```

`tela` 默认由代理按本机 Tela-H3-Studio 安装目录托管：`root_dir` 指向 Tela-H3-Studio 根目录（`auto` 时先读取 `H3_TELA_STUDIO_ROOT`，再探测 `D:/`、`C:/` 与用户主目录下的 `Tela-H3-Studio*`）；代理只读该目录的 `bin/tela(.exe)` 与 `studio_config.json`（`models_dir`、可选 `gpu_device`），固定监听 `127.0.0.1:8765`，启动命令为 `tela serve --models <models_dir> --checkpoint <checkpoint> --listen 127.0.0.1:8765`（`gpu_device > 0` 时追加 `--device`）。pid 与日志写入数据目录下的 `tela/tela-serve.pid`、`tela/tela-serve.log`。默认模型 ID 由代理内置：图片 `minimax-h3-image-int4.safetensors`、T2V/首末帧 `video_model` 与普通 R2V `video_ref_model`、`upscaler` 常量；如需覆盖可直接修改配置文件，但桌面设置不再编辑这些键。旧配置中的 `image_edit_enabled`、`enhance_enabled`、`video_enabled` 已移除，桌面保存时还会清理 `base_urls`、`api_key`、`model`、`video_model`、`video_ref_model`、`upscaler`、`quant`、`preflight_cache_seconds` 等已由目录推导或内置缺省取代的残留键；`root_dir` 留空保存时删除用户覆盖，使 `config.yaml` 的 `auto` 生效。`enabled` 未显式配置时按平台取缺省：Windows 默认开启，macOS 等其他平台默认关闭；代理进程、桌面设置缺省与只读诊断使用同一平台缺省。当前 `config.yaml` 未显式写 `enabled`，因此 Windows 部署默认启用 tela，macOS 工作树默认关闭。

- **桌面设置的 tela 标签页**：只维护总开关“允许本代理在兜底时使用 tela”、Tela-H3-Studio 根目录与启动模式（按需启动 / 常驻服务），并提供服务状态、检查、启动、停止、重启按钮；服务操作仅在代理在线且无其它桌面动作时可用，“启动服务”在服务状态为 `starting` 或 `ready` 时禁用。选择常驻模式或在常驻模式下启动/重启服务前会弹出显存风险确认；按需模式不提示。tela 开关、根目录或模式变更保存后需重启代理后生效。
- **服务生命周期**：总开关开启时，代理启动（含由控制台“启动代理”拉起）后会自动执行一次 `tela serve` 启动并等待 `GET /health` 就绪，启动失败只记录日志、不阻断代理，等待加载权重期间即使 `/health` 返回 200 与 `ok=true`，只要 `ready=false` 或 `status=loading` 也不算就绪，旧版响应没有 `ready`/`status` 字段时才按 `ok=true` 或 `status=ok/ready` 判断；启动不会因任务尚未触发而跳过，也不区分 `on_demand` 与 `resident`。按需模式在空闲 300 秒且无活动 tela 任务时自动停止并释放显存（`tela.idle_stop_seconds` 可覆盖），空闲停止后仅在任务需要兜底或手动启动时再次拉起；常驻模式在代理启动后保持就绪。代理不提供对外部 `base_urls` 的桌面配置，但 `TelaPool` 仍兼容配置文件中的旧 `base_urls`、`api_key` 等可选键。代理退出（含正常关闭）时停止托管 `tela serve`；异常残留进程在下次代理启动时按 `tela-serve.pid` 核对进程映像后清理。
- **与 Tela-H3-Studio 互斥**：本机 17860–17889 任一端口监听即视为 Tela-H3-Studio 运行中；代理不拉起、不接单，已运行的托管服务在无活动任务时立即停止让出显存，有活动任务时等待完成再停止并拒绝新接单，Studio 退出后常驻模式自动恢复。Studio 运行期间 tela 对任务视为不可用，按既有规则失败，不排队、不等待 Studio 退出。
- **管理端点**：`POST /__proxy/tela/action` 仅接受本机回环并校验 `X-Proxy-Process-Token`，body 为 `{"action":"start|stop|restart|check"}`；`check` 依次探测 `/health` 与 `/v1/models` 并返回结果；未配置根目录时返回 409。`GET /__proxy/health` 的 `tela.service` 返回托管服务快照（`state`、`mode`、`studio_active`、`pid`、`endpoint`、`root_dir`、`last_error` 等）。
- 代理侧 tela 客户端（`src/tela.py` 的 `TelaClient`）使用 `trust_env=False` 的 `httpx.AsyncClient`，对 `127.0.0.1` 托管端点及任意 tela 地址都不继承系统代理或 `HTTP_PROXY`/`HTTPS_PROXY` 环境变量；系统代理开启时回环 `/health`、`/v1/models` 预检不会被转发到代理而返回 502。非回环 tela 节点如需出网代理须直接配置网络层，不由该客户端继承。
- 代理侧 tela 客户端的预检仍按 `(base_url, capability)` 隔离并缓存 30 秒；图片与图片工具（含高清、无参考全景 T2I、Storyboard、Multi-shot / Relight 的 H3 版本及 Nano 扩图 H3 形态）统一采用 ComfyUI 优先：只有全部 ComfyUI 实例都有活动任务或均未通过预检时，空闲且通过预检的 tela 才成为候选（未配置 ComfyUI 实例时允许 tela）；不设等待队列，也不把任务塞进已有活动的实例。tela 不能接单（服务未就绪、Studio 占用、节点忙、不可用、模型不匹配、URL/API key 校验失败、参数无法可靠构造、参考图准备失败或请求体超限）时图片任务直接失败并写明“本地无可用执行器”，不再回落 ComfyUI；视频在托管服务启动失败时仍回退 ComfyUI。仅 ComfyUI 的专用工作流在全部 ComfyUI 实例忙或不可用时同样直接失败，不进入 tela。提交前依次请求 `GET /health` 和 `GET /v1/models`（`/health` 明确返回 `ready=false`、`ok=false` 或非 `ok`/`ready` 状态时视为尚未就绪并拒绝预检），成功与失败结果按 `(base_url, capability)` 隔离并缓存；`image`、`upscaler`、`video` 与 `video_ref` 四类预检互不污染。非回环 URL 仍必须配置 `api_key`，回环地址可豁免。
- 文生图请求为 `POST /v1/images/generations`，发送 `model`、`prompt`、`size="<width>x<height>"`、`seed`、`response_format="url"`、`output_format="png"`，`quant` 仅在非 `null` 时发送，不发送图片、mask、frames 或 workflow。
- 普通编辑、Storyboard、Multi-shot 与 Relight 的 H3 版本请求均为 `POST /v1/images/edits`，以 JSON `images` 数组按 `reference_sources()` 的既有顺序发送各参考图的 data URI，不使用 multipart、`ref`、`refs` 或 mask。参考图通过现有 ComfyUI 素材下载实现获取，复用 URL、重定向、私网和大小校验，但不计入 ComfyUI 上传累计字节。普通编辑复用 H3 Image Edit 的比例、尺寸和 seed 规则：能确定有效宽高时发送 `size="<width>x<height>"`；没有比例、显式宽高或分辨率要求时省略 `size`；只有 `resolution`/`megapixels` 而没有比例或有效尺寸，以及比例、单边尺寸或显式尺寸非法时，tela 无法接单，任务直接失败（不静默忽略分辨率要求，也不回落 ComfyUI）。Storyboard 复用其转换后 payload 的对应参数；Multi-shot 的 H3 版本发送不带 `<sks>` 的视角短语 `prompt` 与单张 `image_url`，Relight 的 H3 版本发送参数式提示词与 1–2 张参考图（源图在前、灯光参考图在后），同样在无尺寸要求时省略 `size`。
- 高清请求同样为 `POST /v1/images/edits`，但只发送单张 data URI、`response_format="url"`、`output_format="png"` 和独立 `upscaler`，不发送 `model`、`prompt`、`seed` 或 `quant`。目标宽高存在时发送 `size="<width>x<height>"` 及配置的 upscaler，忽略 `multiple`；否则发送 `upscaler="<配置模型>:x<multiple>"`，不发送 `size`。
- 编辑（含 Storyboard）原始参考图累计超过 48 MiB 时停止准备，高清输入使用同一素材下载和总大小保护；紧凑 JSON 请求体序列化后超过 64 MiB 时 tela 无法接单、图片任务直接失败（不回落 ComfyUI）。64 MiB 只是代理首版限制，不是所有 tela 部署的统一服务端上限；节点自身 `--max-body-mb` 更小时仍可能在收到请求后拒绝。参考图下载、参数转换和请求体构造均在 `mark_tela_submitting()` 前完成；图片任务在这些阶段失败即任务失败（写明“本地无可用执行器”），不回落 ComfyUI。
- 图片响应 URL 必须与配置的 base URL 同源，也接受可由图片 ID 构造内容地址的响应；HTTP 重定向不跟随。任务写入 tela submitting 和执行器记录后才调用生成、编辑或高清接口。此后的请求失败、HTTP 错误、超时、断连、取消和输出下载失败均直接结束该 tela 任务，不回退 ComfyUI、不跨 tela 节点重试；tela 在提交前不能接单同样直接失败，不回落。生成、编辑、高清与下载共用 `comfyui.image_max_wait_seconds`；未配置该覆盖项时回落 `comfyui.max_wait_seconds`（代码缺省 1800 秒，当前配置显式设为 3600 秒，图片覆盖为 900 秒）；下载流式写入同一输出目录，单文件和任务累计大小分别复用 `comfyui.max_output_bytes` 与 `comfyui.max_total_output_bytes`，临时 `.part` 文件在失败或取消时清理。
- 视频提交为 `POST /v1/videos`，基础字段为 `model`、`prompt`、`size="<width>x<height>"`、`frames`、`seed` 和 `audio`；首末帧分支附加非空 `first_frame`/`last_frame`，R2V 分支附加 `refs` 数组。紧凑 JSON 整体超过 256 MiB 或无法序列化时在提交前回退；构造前检查的序列化参数与实际发送一致（`ensure_ascii=False`、无空格分隔、禁止 NaN），恰好等于 256 MiB 时允许提交。tela 不按 `Content-Length` 提前拒绝，而是读完请求体后才返回 413，因此以代理提交前检查为主要保护（实测见 [边界记录](VERIFICATION-WINDOWS-TELA.md#tela-与代理-256-mib-请求体边界实测2026-12-15)）。取得 job ID 后持久化到任务记录，并每 2 秒请求 `GET /v1/videos/{id}`：`queued`/`pending`/`in_progress`/`running` 继续等待，`completed`/`succeeded`/`success` 完成，`failed`/`cancelled`/`canceled` 失败；404 和其他 4xx 终止，5xx 与网络错误重试。完成后从 `GET /v1/videos/{id}/content` 下载 `video/mp4`，成功保存任务结果后尽力 `DELETE /v1/videos/{id}`。等待和下载使用 `comfyui.video_max_wait_seconds`，输出大小限制与图片相同；取得 ID 后的等待超时或连接中断进入 unknown/恢复，取得 ID 前的提交中断不自动重提。
- tela 任务的本地 ID 仍为 `comfy_<uuid>`；普通 minimax 与 Storyboard 转换任务的 `provider` 仍为 `minimax`，无参考全景仍为 `openai`，高清任务仍为 `enhance`，请求指纹和去重规则不变。`instance_url` 保存 tela 端点（托管模式固定为 `http://127.0.0.1:8765`，旧配置为对应 base URL），`provider_task_id` 保存图片 ID 或视频 job ID。`route_key` 只作为后台 worker 的内存参数，不写入任务 payload、params、指纹或主任务表；重启恢复和取消只依据执行器记录分流。图片是同步请求，没有远端 job ID；重启后与既有 tela 图片一样按未完成任务直接失败，取消不查询或改投 ComfyUI，视频 job 轮询机制不适用于普通图片或高清。成功后的任务查询、文件索引、`/__proxy/files/{file_id}` 下载、保留清理和一键清除沿用原机制。
- 真实样本范围与未验证项统一维护在 [Windows 核验记录](VERIFICATION-WINDOWS.md)，当前未覆盖的维度见[未验证项](VERIFICATION-WINDOWS.md#未验证)；其中 tela 后端的真实服务、图片/视频生成、调度与边界样本及未验证项单独维护在 [Windows tela 核验记录](VERIFICATION-WINDOWS-TELA.md)。本文件只写当前路由与行为，不记录抽样流水。
- 真实样本仍有限的已实施分支：Storyboard、图片高清、无参考全景、Relight H3 带灯光参考图、Nano Banana 扩图 H3 形态（单图无 `org_input`、白名单提示词）与 Multi-shot H3 版本（Qwen 预检失败改出）均已取得经代理真实 tela GPU 样本（见 [Windows tela 核验记录](VERIFICATION-WINDOWS-TELA.md#tela-未验证项批量真实抽样2026-12-16) 与 [A 类补充抽样](VERIFICATION-WINDOWS-TELA.md#tela-a-类未验证项补充抽样2026-12-16)）；模板不适用或几何不可恢复等其他改出 H3 触发路径、Relight 单图改出形态、更大素材与参考组合及更多工具的 Design 端到端验收尚无真实证据（2026-12-17 已取得 H3 文生图 4K 经冻结包代理到 tela 的 Design 客户端单样本，见 [冻结包真实 tela 图片与 Design 端到端验收](VERIFICATION-WINDOWS.md#冻结包真实-tela-图片与-design-端到端验收2026-12-17)），经生产代理的真实样本范围以核验记录为准。

#### 多角度 Vibe DAG

- 固定 DAG `522773312714575872` 由本地工作流接管。桌面设置项“多角度”对应 `desktop.multi_shot_local`，默认 `true`；保存后对新提交立即生效，无需重启代理。用户覆盖配置会在每次 DAG 提交时重新读取。
- 本地工作流自动选择：优先使用 Qwen-Image-Edit-2511 int8、多角度 LoRA 和 4-step Lightning 的 `image.multi_shot_qwen` 模板；仅模板不适用或空闲 ComfyUI 实例预检不通过时改出 `image.default.edit` 的 H3 Image Edit 提示词近似版本（`workflow_provider=None`）。两种形态都只在 `multi_shot_local` 开启时生效，关闭后新提交转发官方 Vibe；权重准备见[3.1 实际模板](#31-实际模板)。
- H3 版本带 `workflow_provider=None` 与 `camera_prompt` 标记，默认由 ComfyUI 空闲健康实例执行 H3；仅当全部 ComfyUI 实例忙或不可用时，才按普通参考图编辑资格交给 tela `image.edit`：只发送视角短语 `prompt`（不带 Qwen LoRA 的 `<sks>` 触发词）和单张 `image_url` 参考图，无显式尺寸要求时不发送 `size`，seed 同样随机生成；tela 不能接（含参数、参考图或请求体构造失败）或提交后失败即任务失败，不回落 ComfyUI、不转云端。Qwen 多角度分支（`workflow_provider=multi_shot_qwen`）只由 ComfyUI 执行；全部 ComfyUI 实例忙或不可用时直接失败，不进入 tela、不改走 H3、不转云端。关闭多角度开关时整条 DAG 仍转发官方 Vibe，与 tela 无关。
- 水平角必须为整数，代理接受 `-180..360`；垂直角必须为整数，范围 `-30..60`；`zoom` 必须为 `0..10` 的有限数值。Design UI 实际提交前通常已把水平角规范化为 `0..359`，且只提供 zoom `0 / 5 / 10`。缺失图片 URL、非数值、非有限值或越界值返回 HTTP 400 和非零 `base_resp`，不创建任务；调度失败时保留对应 HTTP 状态并包装为 Vibe 错误响应。
- 三个数值转换为英文视角短语：水平按以正前方为中心的 45° 八扇区；垂直 `< -15` 为 low-angle、`< 15` 为 eye-level、`< 45` 为 elevated，其余为 high-angle；zoom `<2` 为 wide、`<6` 为 medium，其余为 close-up。例如 `(0,60,0)` 为 `front view high-angle shot wide shot`。Qwen 模板在其前加 LoRA 要求的 `<sks>` 触发词写入节点 `13`，H3 版本写入节点 `43`；两者都是粗粒度提示词条件，不是精确相机矩阵或几何位姿控制。
- 原始角度和 zoom 保留在转换后的本地请求、任务参数摘要和完整请求指纹中；同一提示词桶内的不同数值不会被错误去重，最近任务显示 `H水平° / V垂直° / Z缩放`。不额外设置比例或分辨率：Qwen 模板由 `FluxKontextImageScale` 决定输出尺寸，H3 版本沿用输入图和 H3 模板默认值；成功时只把第一张输出映射为 `image_1`。
- 输入始终是单个 `image_url`，代理不检测、不拆分四格或其他宫格，也不假设房间、家具等画面内容；在现有图片格式、大小和数量限制内，非拼图、人物、产品、风景等任意内容都走同一输入路径。视角提示只由角度和 zoom 生成，不包含针对特定图片的房间保持、防重复或物体数量约束，因此不保证视角、身份、物体数量或结构保持。
- 多角度转换不指定 seed，实际按[输入与节点绑定的通用规则](#四输入与节点绑定)生成随机 seed；Qwen 模板的 `seed` 绑定到节点 `15`，H3 模板按其原有 seed 节点。普通图片生成 API 的显式 seed 仍照常生效，实验 seed 不会固化到多角度流程。
- 本地提交返回 `run_id`，查询复用现有图片任务状态、SQLite、输出下载和 `/__proxy/files/` 文件 URL。只有生成成功且已有输出 URL 时才返回 `finished`；失败返回 `failed` 和错误信息，其余状态继续映射为 `running`。关闭开关只影响新提交，已知本地 run 即使开关关闭仍查询本地；其他 DAG、未知 run 和其他 `/vibe/` 请求始终透传。
- Vibe 透传上游由 `cloud.vibe_base_url` 配置，默认 `https://hailuoai.com`，与普通 Design 上游 `cloud.base_url=https://design.minimax.cn` 分开。通过 Windows/macOS 网关适配器启动 Design 时会设置 `HILO_VIBE_BASE_URL=http://127.0.0.1:8787`；接入前已经启动的 Design 需完全退出后重新由适配器启动。

#### 重打光 Vibe DAG

- 固定 DAG `510954878823452675` 默认由本地 **Qwen-Image-2509 + Relight LoRA** 接管（仅单张参考图形态）；带 `reference_img` 的两图请求直接使用 H3 Image Edit 的参数式提示词版本。单图形态仅 Qwen-2509 模板不适用或空闲 ComfyUI 实例预检不通过时改出 H3 版本（`workflow_provider=None`）。桌面设置项“重打光”对应 `desktop.relight_local`，默认 `true`，与 `desktop.multi_shot_local` 相互独立；保存后对新提交立即生效，无需重启代理，用户覆盖配置会在每次提交时重新读取。关闭开关只让新提交转发官方 Vibe 云端，已知本地 run 仍查询本地。
- `inputs.input_img` 必须是非空字符串（图片地址）；`reference_img` 可为空，存在时作为第二张参考图。`light1/2/3` 缺省、`null` 或空白字符串视为未设置，非空值必须是 JSON 对象；`lightType` 仅支持 `spotlight`、`rectAreaLight`、`directionalLight`，且 `lightness`、`azimuth`、`elevation` 必须是字符串。代理不把角度强制转换为数字，因此 `"45°"` 等官方网关可接受的字符串会原样进入提示词；`kelvin`、`color` 仅在真值时写入提示词。结构、JSON、灯型或必需字段类型错误返回 HTTP 400 和非零 `base_resp`，不创建任务。
- `background` 仅接受 `default`、`black`、`white`，缺失或 `null` 归一为 `default`，其他空白或非法值返回 400；`effect` 必须为字符串，缺失、`null` 或空白归一为 `default`。用户意图依次读取 `params.user_intent`、`inputs.user_intent`、顶层 `prompt`、`inputs.prompt`、`params.prompt`，缺失或空白使用 `Relight`。
- 提示词要求只改变照明与阴影、保留主体和构图并禁止增删物体或分屏；有第二张图时仅把它称为 3D 灯光参考，没有时明确只能依据粗粒度灯参数。Qwen-2509 模板把这些参数翻译成**描述式英文光照措辞**（色温→暖/冷、灯型→点光/面光/平行光、方位→八个方向、仰角→高度、灯型→阴影软硬）并前置官方触发词 `重新照明,`；H3 版本（带灯光参考图时直接使用，或单图形态模板不适用 / 预检失败时改出）逐条写入 `type/intensity/azimuth/elevation/kelvin` 的参数式提示。两种形态都使用 `reference_images=[源图]`，有灯光参考图时再追加该图。它不执行法线、深度、遮光、灯光矩阵或重新打光渲染，因此不保证方向精确、原阴影完全消除、材质/细节保持或第二张图的 3D 语义。
- 本地任务复用现有图片调度、SQLite、输出下载和文件 URL；Qwen-2509 模板（`relight_qwen2509`，单图输入）只有一个图片输入槽，因此带灯光参考图的请求（两张参考图）直接使用 H3 `image.default.edit`。最近任务显示“重打光 · N 灯”，非默认背景追加到摘要。查询成功时映射为 Vibe `finished`，第一张输出写入 `asset_outputs` 的 `relight_image_v4`；任务记录持久化 `vibe_dag_id`，旧数据库启动时自动增加该列，服务重启后仍能选择正确输出键。
- 请求为 H3 版本（带 `reference_img` 直接使用，或单图形态由 Qwen-2509 模板不适用 / 预检失败改出）时，转换后的任务带 `workflow_provider=None`、整数 `relight_light_count` 和合法 `relight_background` 标记，默认由 ComfyUI 空闲健康实例执行 H3；仅当全部 ComfyUI 实例忙或不可用时，才按普通参考图编辑资格交给 tela `image.edit`：发送参数式提示词与 1–2 张参考图（源图在前，有灯光参考图时追加在后），无显式尺寸要求时不发送 `size`，seed 同样随机生成；tela 不能接（含参数、参考图或请求体构造失败）或提交后失败即任务失败，不回落 ComfyUI、不转云端。Qwen-2509 分支（`workflow_provider=relight_qwen2509`）只由 ComfyUI 执行；全部 ComfyUI 实例忙或不可用时直接失败，不进入 tela、不改走 H3、不转云端。关闭重打光开关时整条 DAG 仍转发官方 Vibe，与 tela 无关。

#### Storyboard Vibe DAG（实验性）

- 固定 DAG `508770976364388360` 的本地接管默认开启。桌面设置项“故事板”对应 `desktop.storyboard_local`，也可手工设置该键；保存后对新提交立即生效，代理每次提交时重新读取用户覆盖配置。关闭时该 DAG 继续转发官方 Vibe 云端；开启后只接受下列行数、列数均为 `1–5` 且总格数至少 2 的请求，参数错误返回非零 Vibe `base_resp`，不创建本地任务，也不自动回退云端。
- `inputs.user_prompt` 去除首尾空白后必须非空且不超过 5000 字符；`reference_image_1..4` 中的空字符串跳过，其余必须是非空字符串，最终至少 1 张、最多 4 张。`grid_setting` 必须是 JSON 字符串，解析后 `rows`、`cols` 必须都是 `1–5` 的整数（布尔值不接受）且乘积不小于 2；`cell_ratio` 仅接受 `16:9`、`9:16`、`4:3`、`3:4`、`1:1`。`aspect_ratio` 不参与转换。
- 分辨率按最大边长选择：`≤2` 用 `1K`（1 MP），`3` 用 `2K`（4 MP），`4–5` 用 `4K`（16 MP）；每格因此约为 0.25–1 MP。整图比例等于列数乘单元格比例比行数乘单元格比例并约分，方格（`n×n`）时与 `cell_ratio` 相同；ComfyUI H3 分支由模板的尺寸裁剪路径写入宽高，tela 分支复用同一参数转换得到 `size`。
- 多格提示由代理组装：始终写入“一张 `rows×cols` 分镜排版图、精确行数与列数、共 `rows×cols` 个等大画格、格间是清晰细窄白色分隔线、绝不合并画格、按从左到右从上到下讲述连续故事”的排版要求，并把 `user_prompt` 按 `。！？；` 和换行拆句依次分配到各格，超出的句子并入最后一格；句子少于格数时，剩余格子只给景别（首格远景建立、末格收尾细节、中间中景与特写交替），此时尾部格子可能出现相似构图，建议按句子数接近格数撰写故事。提示还要求同一角色、服装、场景、光线与画风、各格构图有变化、禁止文字与序号与水印，上限 2000 字符，超出时从末尾格子开始截断。
- 单次生成：一个 DAG run 只创建一个图片父任务和一个图片执行名额，生成的整张多格图直接作为 `storyboard.png` 输出，不逐镜生成、不做首镜锚定，也不调用 FFmpeg 拼版。tela 执行时占用 tela 地址容量而不是 ComfyUI 活动名额；当前合法请求必须带参考图，但仅在全部 ComfyUI 实例忙或不可用且 tela 总开关开启、通过预检时才会进入 tela 执行，否则优先由空闲 ComfyUI 执行。
- 失败语义：渲染、提交或下载失败即父任务失败，不回退云端，也没有“只重跑某一格”的能力，需重新提交整张。全部 ComfyUI 实例忙或不可用时才尝试 tela，tela 提交前的参数、素材和预检失败与写入 tela submitting 后的失败都直接令任务失败，不回落 ComfyUI；ComfyUI 运行期间的提交未知只读对账、特定 `Fault failed: 2` 一次重试和阶段耗时日志与普通图片任务一致，额外重试仍针对整张图。
- 成功查询沿用本地图片任务状态，并按持久化的 `vibe_dag_id` 将唯一总图映射为 Vibe `storyboard_image`；关闭开关只影响新提交，已知本地 run 仍可查询。服务重启后不支持续跑：启动恢复会将未完成的 Storyboard 任务终止或标记失败，需要重新提交。

### 2.2 Music-3.0 音乐生成

- 提交字段为 `prompt`、`model`、`is_instrumental`，人声请求可带非空字符串 `lyrics`。`model` 经过去空白、小写及下划线转连字符后仅 `music-3.0` 进入本地；无效 JSON、其他模型及含 `audio_url` / `reference_audios` 的请求透传云端，不创建本地任务。
- `is_instrumental=true` 时本地强制使用空歌词；非器乐请求只有已提供非空 `lyrics` 才本地接管，否则透传云端。`/api/v1/audio/lyrics/generate` 不接管。
- Design 当前未提交时长或 seed。本地保留官方模板的 `max_duration=60`、`cfg_scale=1.7`、`top_k=50` 和 MP3/V0 保存设置，seed 按第四节规则生成。
- 本地任务创建后，后续任何失败均不回云重试。查询中的 `pending/submitting/running` 返回任务状态与 `provider_task_id`；失败返回 `status="failed"`、`error` 及兼容的 `base_resp` / `base`；成功返回完整 `audio_url={server.public_base_url}/__proxy/files/{file_id}`，未配置公开地址时使用 `http://127.0.0.1:8787`。成功但尚无文件时音乐查询仍返回 `running`。

## 三、当前工作流

### 3.1 实际模板

| 配置项 | 执行文件 | 用途 |
| --- | --- | --- |
| `video.default.text_to_video` | `api_video_minimax_h3_t2v.json` | 文生视频 |
| `video.default.image_to_video` | `api_video_minimax_h3_i2v.json` | 首帧图生视频 |
| `video.default.image_to_video_first_last` | `workflows/api_video_minimax_h3_i2v_first_last.json` | 首末帧图生视频（首帧、末帧可单独或同时提供；缺失一侧连同 `LoadImage` 节点裁剪） |
| `video.default.reference_to_video` | `workflows/api_video_minimax_h3_r2v_audio.json` | 1–9 张参考图及 0–3 个参考音频生视频；移除未使用的尾部图片/音频节点与输入 |
| `video.default.multiframe_reference` | `api_video_minimax_h3_multiframe_reference.json` | 官方多时间点模板，固定 4 张参考图 |
| `video.default.control_video` | `api_video_minimax_h3_fun_controlnet_union.json` | 单个控制视频 |
| `video.default.reference_video_to_video` | `workflows/api_video_minimax_h3_r2v_video.json` | 1–3 个参考视频生视频；每个视频经 `LoadVideo → GetVideoComponents` 解帧并取音频，分别写入 `ref_videos` 与 `ref_video_audios`，未使用的尾部视频组连同节点裁剪 |
| `video.continuation` | `api_video_minimax_h3_i2v_continuation.json` | 提取源视频末帧后续片 |
| `image.default.t2i` | `api_image_minimax_h3_image_t2i.json` | H3 Image 文生图 |
| `image.default.edit` | `workflows/api_image_minimax_h3_image_edit_16.json` | H3 Image 1–16 张参考图编辑；移除未使用的尾部图片链与输入 |
| `image.seedream_redraw` | `workflows/api_image_qwen_edit_2511_inpaint.json` | 1–2 图重绘：首图生成原图尺寸 mask 和框内涂黑的画布，Qwen-Image-Edit-2511 整图重绘，最终只把框选区域合成回原图；第 2 张图仅作参考图 |
| `image.seedream_erase` | `workflows/api_image_qwen_edit_2511_inpaint.json` | 单图多框擦除：共用同一模板，固定擦除指令加区域约束，最终只把框选区域合成回原图 |
| `image.nano_outpaint` | `workflows/api_image_qwen_edit_2511_outpaint.json` | Nano 单图画布扩图：`org_input` 仅用于恢复几何和判定扩展方向，固定英文扩图指令经 Qwen-Image-Edit-2511 整图重绘，再按原画布宽高放回 |
| `image.panorama.edit` | `workflows/api_image_qwen_2_1_panorama_outpaint.json` | 带参考图的全景：绿色 2:1 画布经 Qwen-Image-2.1 + 360 outpaint LoRA（25 steps、CFG 1、LoRA 0.8）补全，再经 SeedVR2 放大到请求宽高 |
| `image.panorama.t2i` | `_ref_官方模板/H3/API/api_image_minimax_h3_image_t2i.json` | 无参考图的全景：复用 H3 Image T2I，按 `size` 写入 2:1 宽高并移除 ResolutionSelector |
| `image.multi_shot_qwen` | `workflows/api_image_qwen_edit_2511_multiangle.json` | 多角度首选工作流：Qwen-Image-Edit-2511 int8 + 多角度 LoRA + 4-step Lightning，`camera_prompt` 直接写入正向提示词；仅模板不适用或空闲实例预检失败时改出 H3 版本 |
| `image.relight_qwen2509` | `workflows/api_image_qwen_edit_2509_relight.json` | 重打光首选工作流（单图形态）：Qwen-Image-2509 fp8 + Relight LoRA + 4-step Lightning，描述式提示词写入正向节点；带灯光参考图的请求直接使用 `image.default.edit`；单图形态仅模板不适用或预检失败时改出 H3 版本，H3 版本默认由 ComfyUI 执行，全部 ComfyUI 实例忙或不可用时才由合格的 tela `image.edit` 兜底 |
| `image.enhance` | `workflows/api_image_seedvr2_upscale.json` | 单图 SeedVR2 高清放大；目标宽高优先，也支持按倍数缩放 |
| `image.remove-background` | `workflows/api_image_birefnet_remove_background.json` | 单图 BiRefNet V2 抠图，反转 mask 后与原图合成 RGBA |
| `image.layer-decompose` | `workflows/api_image_qwen_image_layered.json` | 单图 Qwen-Image-Layered 拆分；层数默认 2、由 `layers` 绑定，分别保存完整图和图层输出 |
| `audio.default.music` | `api_audio_minimax_music_3.json` | Music-3.0 普通音乐生成；绑定提示词、歌词和共享 SeedNode |

其余 H3 文件位于 `_ref_官方模板/H3/API/`，Music3 文件位于 `_ref_官方模板/Music3/API/`。R2V、H3 Image Edit、Seedream 重绘/擦除、Qwen 扩图、SeedVR2、BiRefNet、Qwen-Image-Layered 与多角度 Qwen 使用 `workflows/` 下的代理派生模板，官方参考件不修改。多角度模板从官方 `template_qwen_multiangle.app` 的 Qwen-Image-Edit-2511 子图展开为 API Format，并固定 Lightning 4-step 分支。重绘与擦除共用同一 Qwen 局部重绘模板，要求在线实例提供 `ImageToMask`、`VAEEncode`、`TextEncodeQwenImageEditPlus`、`FluxKontextMultiReferenceLatentMethod`、`CFGNorm`、`ModelSamplingAuraFlow`、`ImageScale`、`GetImageSize` 和 `ImageCompositeMasked`；扩图模板同样复用 Qwen-Image-Edit-2511 管线，另用 `FluxKontextImageScale` 归一约 1 MP。H3 Image Edit 与 SeedVR2 仍要求 `ResizeImageMaskNode`。节点存在不保证输出质量或每次执行成功。打包 spec 会从生效配置收集全部 `template` 路径，因此新增生产模板无需另加资源清单。全景模板使用 Qwen-Image-2.1 的 `UNETLoader`/`CLIPLoader`/`VAELoader`、`LoraLoaderModelOnly`、`TextEncodeQwenImageEditPlus`、`ResizeImageMaskNode` 和 SeedVR2 节点链；无参考图分支复用 H3 T2I。

`image.nano_outpaint`、`seedream_redraw`、`seedream_erase` 与多角度共用 Qwen-Image-Edit-2511 权重；重绘/擦除不使用多角度 LoRA，重绘/擦除/扩图均使用同一 4-step Lightning LoRA。重打光使用独立的 Qwen-Image-Edit-2509 三件套。代理不自动下载或分发模型：

- `qwen_image_edit_2511_int8_convrot.safetensors`（约 19.09 GB）放入 `models/diffusion_models`。
- `qwen_2.5_vl_7b_fp8_scaled.safetensors` 放入 `models/text_encoders`，`qwen_image_vae.safetensors` 放入 `models/vae`。
- `Qwen-Image-Edit-2511-Lightning-4steps-V1.0-bf16.safetensors` 放入 `models/loras`。
- 重打光首选工作流另需 `qwen_image_edit_2509_fp8_e4m3fn.safetensors`（约 19.03 GB）放入 `models/diffusion_models`，`Qwen-Image-Edit-2509-Lightning-4steps-V1.0-bf16.safetensors`（约 810 MB）与 `Qwen-Image-Edit-2509-Relight.safetensors`（约 225 MB）放入 `models/loras`；CLIP 与 VAE 与 2511 共用。缺少这三项时空闲实例预检失败，单图形态改出 H3 版本；带 `reference_img` 的请求直接使用 H3，不依赖这三项。

`image.panorama.edit` 另需 Qwen-Image-2.1 与 360 全景 LoRA，代理同样不自动下载或分发；许可与用途限制以模型仓库为准，使用前需自行确认。以上文件可从 ModelScope 的 `Comfy-Org/Qwen-Image-2.1` 与 `nomadoor/qwen-image-2.1-360-panorama-outpaint-lora` 获取：

- `qwen_image_2.1_int8_convrot.safetensors`（约 7.26 GB，`Comfy-Org/Qwen-Image-2.1`）放入 `models/diffusion_models`。
- `qwen3vl_8b_int8_convrot.safetensors`（约 9.35 GB，同一仓库）放入 `models/text_encoders`；`qwen_image_2.1_vae_bf16.safetensors`（约 0.68 GB）放入 `models/vae`。
- `qwen_image_2_1_360_panorama_outpaint_lora_v0_1.safetensors`（约 159 MB、rank 32，`nomadoor/qwen-image-2.1-360-panorama-outpaint-lora`）放入 `models/loras`。
- 官方模板另用 `qwen3.5_9b_qwen_image_2.1_pe_i2i.int8_convrot.safetensors` 做提示词增强；本代理自行组合固定指令，不使用该分支，因此不要求安装。

全景模板用 `TextEncodeQwenImageEditPlus` 读取画布的视觉 token，并直接 `VAEEncode` 画布得到 2:1 latent；固定 25 steps、CFG 1、`euler`/`simple`、LoRA 强度 0.8，生成 2048×1024 后由 SeedVR2 单步放大到请求宽高。`TextEncodeQwenImage21` 的 autogrow 图片输入在当前 API 格式下没有被识别，参考图不会实际参与生成，因此不使用。输出下载后调用 `image_panorama.blend_panorama_seam()`：按输出宽度 4%（钳制 8–160 px）取左右条带，各自与对侧镜像按余弦权重向均值混合，接缝列权重为 1、带宽内侧衰减到 0。该处理只修改边缘条带，带宽外像素不变；接缝带内可能出现镜像重影，也不保证消除生成内容中的纹理、结构错位或保留参考图布局。

Qwen 扩图模板固定 4 steps、CFG 1、`euler`/`simple`、`ModelSamplingAuraFlow` shift 3.1；`FluxKontextImageScale` 把画布归一到约 1 MP 采样，`ImageScale` 再按 `GetImageSize` 回到画布宽高，细节取决于 1 MP 采样结果。原图区会被整图重绘，不做像素级原图保护。

`image.enhance` 还要求 ComfyUI 已安装 SeedVR2 及 `ResizeImageMaskNode` 对应节点，并在 ComfyUI 模型目录准备以下两个权重；代理不自动下载或分发模型：

- [`seedvr2_3b_int8_convrot.safetensors`](https://huggingface.co/Comfy-Org/SeedVR2/resolve/main/diffusion_models/seedvr2_3b_int8_convrot.safetensors)（约 3.22 GB）放入 `models/diffusion_models`。
- [`seedvr2_ema_vae_fp16.safetensors`](https://huggingface.co/Comfy-Org/SeedVR2/resolve/main/vae/seedvr2_ema_vae_fp16.safetensors)（约 478 MB）放入 `models/vae`。

两项合计约 3.7 GB。预检只确认节点和字面量模型名可被 `/object_info` 识别，不代表每次生成成功或显存足够；4K/8K 和 `multiple` 模式的最终执行仍取决于 ComfyUI 节点、模型与运行环境。

`image.remove-background` 要求实例提供 `LoadBackgroundRemovalModel`、`RemoveBackground`、`InvertMask` 和 `JoinImageWithAlpha`，并在 `models/background_removal` 准备 BiRefNet V2 DIS5K 权重。当前配置中的 loader 文件名为 `dd1b2aa11350f0294100c9cac371b2f6f9c7026ad2b40a445c1a19febdc25a1c.safetensors`，对应已校验的 `birefnet_v2_dis5k_bf16.safetensors`；`RemoveBackground.resolution=1024`。

`image.layer-decompose` 要求实例提供 Qwen Image Layered、`ReferenceLatent`、`LatentCut`、`LatentCutToBatch`、`GetImageSize` 等节点及以下模型；当前配置使用共享模型目录中的哈希文件名，代理不自动下载或分发模型：

- UNet：`042891f27e1dd9f6e496f4568c34b859e2c05396b818b703a6fdb8aff25716a1.safetensors`，对应 `qwen_image_layered_fp8mixed.safetensors`，放入 `models/diffusion_models`。
- VAE：`da11b935e19ef9fceb8a59e4bb5956ea78198bd21921041b4eb7e3ecf99261f2.safetensors`，对应 `qwen_image_layered_vae.safetensors`，放入 `models/vae`。
- 文本编码器：`qwen_2.5_vl_7b_fp8_scaled.safetensors`，复用现有 Qwen 文本编码器。

模板先把输入缩至最长边 640，层数默认 2（由请求 `layers` 覆盖为 1–16）、20 steps、CFG 2.5、`euler`/`simple` 和 denoise 1；完整图与各图层均由同一任务下载并持久化。预检通过不代表模型加载或每次生成成功。

`image.multi_shot_qwen` 要求实例提供 `FluxKontextImageScale`、`TextEncodeQwenImageEditPlus`、`FluxKontextMultiReferenceLatentMethod`、`CFGNorm` 等节点，并准备以下约 20.4 GB 权重；代理不自动下载或分发模型：

- UNet：[`qwen_image_edit_2511_int8_convrot.safetensors`](https://huggingface.co/Comfy-Org/Qwen-Image-Edit_ComfyUI/resolve/main/split_files/diffusion_models/qwen_image_edit_2511_int8_convrot.safetensors)（约 19.09 GB）放入 `models/diffusion_models`。
- VAE：[`qwen_image_vae.safetensors`](https://huggingface.co/Comfy-Org/Qwen-Image_ComfyUI/resolve/main/split_files/vae/qwen_image_vae.safetensors)（约 0.24 GB）放入 `models/vae`。
- 多角度 LoRA：[`qwen-image-edit-2511-multiple-angles-lora.safetensors`](https://huggingface.co/fal/Qwen-Image-Edit-2511-Multiple-Angles-LoRA/resolve/main/qwen-image-edit-2511-multiple-angles-lora.safetensors)（约 0.27 GB）放入 `models/loras`；提示词必须带 `<sks>` 触发词。
- 4-step Lightning LoRA：[`Qwen-Image-Edit-2511-Lightning-4steps-V1.0-bf16.safetensors`](https://huggingface.co/lightx2v/Qwen-Image-Edit-2511-Lightning/resolve/main/Qwen-Image-Edit-2511-Lightning-4steps-V1.0-bf16.safetensors)（约 0.79 GB）放入 `models/loras`。
- 文本编码器复用现有 `qwen_2.5_vl_7b_fp8_scaled.safetensors`。

模板固定 4 steps、CFG 1、`euler`/`simple`、denoise 1，多角度 LoRA 强度为 0.85，`FluxKontextImageScale` 决定输出尺寸。预检只确认节点与模型名，不代表权重加载或每次生成成功。

实例选择、预检、提交和故障转移规则见 [ComfyUI 调度、预检与执行预算](#comfyui-调度预检与执行预算)。核心约束是：上传、提交、轮询和结果下载固定使用同一实例；预检失败可在上传和提交前尝试其他实例，提交后不跨实例转移，特定图像执行错误的一次同实例重试见下文；恢复任务不重新预检或重新 POST。

### 3.2 选择规则

```text
kind=video，provider=minimax_v3
  ├─ 含 reference_videos
  │    ├─ reference_mode 非空且不在 auto / control_video / reference_video_to_video 内 → 报错
  │    ├─ reference_mode=control_video 或 auto 且仅 1 个视频 → control_video（容量 1）
  │    ├─ reference_mode=reference_video_to_video 或 auto 且 2–3 个视频 → reference_video_to_video（容量 3）
  │    └─ 同时提供首帧或参考图片 → 报错
  ├─ 含参考图
  │    ├─ reference_mode=multiframe_reference，或 auto 下 4 图且无独立音频
  │    │    → multiframe_reference（恰好 4 图，不支持独立音频）
  │    └─ 其他（含显式 reference_mode=reference_to_video）
  │         → reference_to_video（1–9 图、0–3 个参考音频；不支持 first_frame_image）
  ├─ 含 first_frame_image 且含 last_frame_image
  │    → image_to_video_first_last（首帧、末帧同时绑定）
  ├─ 含 last_frame_image
  │    → image_to_video_first_last（仅末帧，裁剪首帧节点）
  ├─ 含 first_frame_image
  │    → image_to_video
  └─ 其他
       → text_to_video

kind=video，provider=continuation
  → continuation

kind=image，provider=seedream 且命中重绘白名单
  → seedream_redraw（1–2 张原图；内部生成 erase_mask 与 inpaint_canvas，首图为最终合成底图）

kind=image，provider=seedream 且命中擦除白名单
  → seedream_erase（恰好 1 张原图；内部生成 erase_mask、inpaint_canvas 与固定擦除指令）
      └─ 下载输出后自检框内区域：若仍与涂黑画布几乎一致，换 seed 在同一实例重试一次，
         仍一致则任务失败并返回“擦除未生效：框内仍为涂黑画布”

kind=image，provider=nano_banana，恰好 1 张 image_paths 且 org_input 为非空字符串
  → 调度前预检画布几何；可恢复时优先 nano_outpaint（Qwen 扩图），不可恢复时直接使用 H3 默认编辑
      ├─ nano_outpaint 模板不适用或空闲实例预检失败 → 改出 H3 Image 默认编辑版本，进入下方 H3 调度
      └─ 提交后素材下载或几何准备失败：任务标记失败并给出扩图几何错误，不再换用其他引擎

kind=image，B 类非 H3 专用工作流（multi_shot_qwen / relight_qwen2509 / panorama）
  ├─ 形态不支持或输入不可靠准备（重打光带 reference_img、扩图几何不可恢复、全景参考图非 data URL / 预处理失败）
  │    → 直接改出 H3 版本，进入下方 H3 调度
  ├─ 有空闲 ComfyUI 实例但预检不通过 → 同一任务改出 H3 版本，进入下方 H3 调度
  ├─ 有空闲且通过预检的 ComfyUI 实例 → 只用非 H3 专用工作流（不进入 tela）
  └─ 实例全忙或不可用，或已选定后提交/执行失败 → 任务标 failed（不改走 H3、不进入 tela、不转云端）

kind=image，provider=minimax（含 Storyboard 与 Multi-shot / Relight 的 H3 版本）、H3 形态的 nano_banana、以及 B 类改出的 H3 版本
  ├─ 有空闲且通过预检的 ComfyUI 实例 → ComfyUI：
  │   ├─ 含参考图 → edit（普通编辑 1–16 张；Storyboard 1–4 张；Relight H3 1–2 张）
  │   └─ 无参考图 → t2i
  ├─ 全部 ComfyUI 实例忙或不可用，且符合 tela 资格（minimax 普通文生图/编辑、Storyboard、Multi-shot H3、Relight H3；nano_banana 仅普通编辑）
  │   → image.t2i / image.edit（不渲染 ComfyUI 模板）
  └─ 两边都不能接或执行失败 → 任务标 failed（不排队、不转云端、不回落）

kind=image，provider=openai（全景）
  ├─ 带参考图：Qwen-360 编辑（workflow_provider=panorama）优先；参考图异常或预检失败时改出 H3 Image Edit 版本
  │   → 只由 ComfyUI 空闲实例执行，不进入 tela；全忙/不可用或执行失败 → 标 failed
  └─ 无参考图：H3 Image T2I → ComfyUI 空闲实例 → tela → 标 failed

kind=image，provider=enhance
  ├─ 空闲健康的 ComfyUI 实例 → enhance ComfyUI
  └─ 全部忙或不可用且符合 tela 资格 → image.enhance（tela upscaler）
      （1 张参考图；缩放参数须符合第四节，否则已在提交前透传云端）

kind=image，provider=remove-background
  → remove-background（路由先把单数 image_path 转为 image_paths；固定 1 图）

kind=image，provider=layer-decompose
  → layer-decompose（路由先把单数 image 转为 image_paths；固定 1 图，层数默认 2、可由 layers 指定）

kind=audio，provider=minimax
  → music（仅第 2.2 节允许的普通 Music-3.0 请求）
```

## 四、输入与节点绑定

| 输入 | 当前行为 |
| --- | --- |
| `prompt` | 按当前模板的 `bindings` 写入文本节点；未提供时保留模板原值 |
| `size` | 支持 `{ "width": ..., "height": ... }`、`1024x1024`、`1024*1024`；也可直接传 `width` / `height`；用于推导比例和 `megapixels`，与可识别的 `resolution` 同传时，后者覆盖 `megapixels`，但保留尺寸推导的比例 |
| `resolution` | H3 视频的 `768P`、`2K` 均映射为 `1 MP`（16:9 对应 1344×768）；H3 Image T2I 与 Image Edit 映射为 `1K=1 MP`、`2K=4 MP`、`4K=16 MP`，不区分大小写。Seedream 重绘/擦除与 `nano_outpaint` Qwen 模板不读取该字段：重绘/擦除输出保持首图原图尺寸，Qwen 扩图输出等于客户端烘焙画布；未进入 Qwen 分支的已放行 Nano 请求使用 H3 默认图片工作流，按 H3 T2I/Edit 规则处理该字段。Edit 未传可识别分辨率且没有显式像素尺寸时，保留模板默认 `4 MP` |
| `target_width`、`target_height`、`multiple` | 仅 enhance 使用。ComfyUI 分支在目标宽高均为非空且可转换为正整数时优先使用 `scale dimensions`，同时携带的 `multiple` 不写入模板；未形成完整目标宽高时，可使用正数 `multiple` 进入 `scale by multiplier`，并移除宽高字段。tela 分支按[可选 tela 执行器](#可选-tela-图片与-h3-视频执行器仅总开关控制)映射为 `size` 或 upscaler 倍数。目标宽高同时存在但无效、`multiple` 无效或缺少可用缩放参数时，请求在创建本地任务前透传云端。代理不按面板的 1K/2K/4K/8K 或倍数另设上限，最终尺寸、显存和执行结果由所选执行器与节点决定；目标宽高还用于最近任务的比例、分辨率和 MP 摘要 |
| `duration`、`fps` | H3 视频时长直接按秒写入时长节点，默认 `fps=24`，不再使用 Wan 示例的 `4n+1` 帧数换算 |
| `seed` | 请求未给值时生成 `0` 至 `2^31-1` 的随机整数 |
| `aspect_ratio` / `ratio` | `1:1`、`4:3`、`3:4`、`3:2`、`2:3`、`16:9`、`9:16`、`21:9` 映射到当前 `ResolutionSelector` 的对应预设（如 `4:3 (Standard)`）。Design 的 `adaptive`（不区分大小写、忽略首尾空白）在 ComfyUI 渲染前按素材比例解析为最接近的上述预设：优先取请求中的显式像素尺寸（`size`、`width`/`height`、`target_width`/`target_height`），其次依次探测首张参考图、`first_frame_image`、`last_frame_image`、首个参考视频末帧的宽高（图片按 EXIF 方向解码，探测不计入素材累计总量；续片在代理侧已将 `video_url` 末帧写入 `first_frame_image`）；无参考素材或探测/解码失败时回落 `16:9`。`config.yaml` 的 `value_maps.ratio` 同时保留 `adaptive: 16:9 (Widescreen)` 兜底，确保任何漏网值也不下发到节点 `115`。H3 Image T2I 对未配置预设映射且可解析的 `N:M` 比例（含 `3:1`、`1:3`）按 `megapixels` 计算 32 倍数宽高，缺省为 1 MP，直接写入节点 `23:5` 并移除不再使用的节点 `14`；Image Edit 的比例缩放见 4.1 |
| `first_frame_image` | 上传后写入首帧节点；续片请求由代理自动生成该值 |
| `last_frame_image` | 写入 `image_to_video_first_last` 模板的末帧 `LoadImage` 节点 `140`；仅末帧请求也进入该业务，首帧未提供时连同节点 `114` 与 `first_frame` 连线一起裁剪 |
| `erase_mask` | `seedream_redraw`、`seedream_erase` 共用的内部字段名，由代理根据已接受的 bbox 生成并覆盖，不从客户端请求读取；上传后写入 Qwen 局部重绘模板的 mask 节点 `9`，不计入参考图数量、请求指纹或任务参数摘要。扩图已不再使用该字段 |
| `inpaint_canvas` | 重绘/擦除的内部字段名，代理生成“框内涂黑”的同尺寸画布并写入模板节点 `8`，作为 Qwen 图1 和采样底稿；不读取客户端值，不计入参考图数量、请求指纹或任务参数摘要 |
| `reference_images` | 支持 `image_paths`、`image_urls`、`images`、`reference_image_urls`、`image_url`、`image` 别名；R2V 支持 1–9 张，多时间点固定 4 张，H3 Image Edit 支持 1–16 张，Seedream 重绘支持 1–2 张，擦除、`nano_outpaint` Qwen 模板、enhance、remove-background 和 layer-decompose 固定 1 张；未进入 Qwen 分支的已放行 Nano 请求按 H3 T2I/Edit 容量处理。Nano 的 `org_input` 仅用于几何分析，不进入参考图列表；`image_path` 只在去背景路由专有规范化后计入，不是所有图片路由的通用别名 |
| `reference_mode` | 参考图场景可选 `auto`（默认）、`reference_to_video`、`multiframe_reference`；`auto` 下 4 图且无独立音频走多时间点，其余参考图请求走 R2V，4 图带独立音频也走 R2V。参考视频场景可选 `auto`（默认）、`control_video`、`reference_video_to_video`；`auto` 下 1 个视频走控制视频、2–3 个走参考视频业务，显式值可覆盖自动分流 |
| `reference_videos` | 上传到选中实例；`auto` 按数量分流，1 个写入控制视频单槽（容量 1），2–3 个写入 `ref_videos.ref_video_N` 与 `ref_video_audios.ref_video_audio_N`（容量 3，模板中 3 组 `LoadVideo → GetVideoComponents`，未使用的尾部组裁剪）；超过所选业务容量时在素材上传前失败，不能与首帧或参考图片同时提供 |
| `lyrics` | Music3 写入 `37:13.inputs.lyrics`；器乐强制为空，人声必须为非空字符串才本地接管 |
| `is_instrumental` | 仅布尔值 `true` 视为器乐；其他取值按人声规则处理 |
| `reference_audios` | H3 R2V 在 1–9 张参考图基础上支持 0–3 个；仅音频或其他本地工作流携带音频会明确失败；Music3 的 `audio_url` / `reference_audios` 继续透传云端 |

### 4.1 素材来源、顺序与容量

- **来源格式**：图片、控制视频和参考音频支持 HTTP(S) URL、data URL，或包含 `url` / `download_url` 的对象；`reference_audios` 也接受单个字符串或对象并按一项处理。不支持直接填写本机文件路径或 `asset://`。
- **H3 R2V**：参考图片和音频按请求顺序上传，第 N 项分别绑定 `ref_images.ref_image_N-1`、`ref_audios.ref_audio_N-1`。调用方需按相同顺序在提示词中使用 `<Picture N>`、`<Audio N>`，代理不改写提示词语义。未使用的尾部连接和 `LoadImage` / `LoadAudio` 节点会移除，不上传空图片、空音频或静音占位。第 10 张图片、第 4 段音频或绑定容量不足时，会在任何资产上传前失败。参考音频对输出音色和说话行为的影响取决于模型，代理不额外校验音频内容；TTS 与音频生成仍由云端提供，代理不自动串联。
- **H3 Image Edit**：每张参考图使用独立的 `LoadImage → 缩放 → 缩放` 链，连接节点 `32` 的 `images.image_N`，不能合并为单个 IMAGE batch；节点 `34` 的 Qwen 文本扩写另接固定 `1 MP` 的缩放节点 `200`–`215`，不随输出分辨率升高，H3 图片条件链则使用请求对应的 `megapixels`。图片顺序由调用方与 `<Picture N>` 保持一致；渲染保留前 N 路并删除其余尾部连接和节点，首图继续连接 `50 GetImageSize` 和 `62.image_a`。请求带可识别比例（`aspect_ratio` / `ratio`，或可推导比例的像素 `size`）时，首图链路的首个缩放节点改为按 32 倍数目标尺寸处理，使输出比例与请求一致；处理方式由配置 `ratio_mode` 控制：`pad_edge`（默认）等比缩放后延展边缘并由模型补齐，保留完整参考内容；`center` 中心裁剪；`pad`、`pillarbox_blur` 分别填充纯色和模糊边，纯色由 `ratio_pad_color` 指定（仅 `white` / `black`）。未带比例时保持首图比例。超过 16 张时，在任务创建和上传前返回 503，不截断、不只取首图，也不回退 T2I。
- **Seedream 重绘与擦除**：重绘接受 1–2 张图，擦除只接受 1 张原图；两类 bbox 均使用 0–1000 归一化坐标，矩形右、下边界为排他边界，擦除最多 100 个框，重绘未设置独立框数上限。代理先下载首图并按 EXIF 方向解码（像素上限 8000 万，内部下载不计入素材累计总量），把多个框取并集，生成原图尺寸灰度 mask（白色为重绘区）和“框内涂黑”的画布 `inpaint_canvas`，两者先于参考图上传。提示词改为“只修改画面中黑色方块区域：<清理 bbox 后的指令>。区域外的其他画面内容保持不变。”，擦除使用固定指令，要求完整移除框内物体，并按四周地面、墙面或家具的纹理、材质和颜色延续，让地面与墙面的交界线、透视线、光照和阴影与画面其他部分对齐，禁止纯色/模糊/渐变色块与轮廓残影。模板节点 `8` 接收黑块画布、`9` 接收 mask、`7` 接收原图；`12`/`14` 分别编码正向和空负向提示，重绘第 2 张图经 `20` 作为 `image2` 附加参考；`16` 固定 4 steps、CFG 1、`euler`/`simple`，`22` 按 `21 GetImageSize` 还原到原图宽高，`18 ImageCompositeMasked` 以原图为底、按 mask 只合成框选区域。该模板不读取 `size`/`resolution`，输出保持首图原图尺寸，也不应用通用 Edit 的 `ratio_crop`、pad 或纯色填充。多个框共用同一段全局指令，不等价于官方逐框指令绑定。固定擦除指令不含具体被擦对象名称，只能依靠背景纹理、交界线、透视线和光照延续来补全，不保证目标物体一定被移除。mask 与画布注入发生在任务指纹和参数摘要计算之后，因此 PNG data URL 不会进入 SQLite 摘要；执行重试复用同一已准备 payload。
- **Nano outpaint 几何恢复与整图重绘**：`nano_outpaint` Qwen 模板只使用 1 张烘焙画布作为节点 `7` 的输入；`org_input` 是可选的内部分析输入，不会上传到参考图条件链。只有 `image_paths` 恰好 1 张且 `org_input` 非空时才进入该 Qwen 选择与几何判断；其他已放行的已知扩图请求直接使用 H3 默认图片工作流。H3 版本（含 Qwen 分支因几何不可恢复、模板不适用或空闲实例预检失败改出的版本）默认由空闲 ComfyUI 执行，全部 ComfyUI 实例忙或不可用时才按普通编辑资格交给 tela，tela 不能接或失败即任务失败；Qwen 分支只由 ComfyUI Qwen-Image-Edit-2511 执行，实例全忙或不可用直接失败，不进入 tela、不改走 H3。Qwen 分支的两张分析图均按白色背景扁平化并应用 EXIF 方向，解码像素上限为 8000 万；代理先以 RGB 最大通道差大于 24 的非白内容边界估计缩放和平移，再在初值附近 `±2` 像素、以 `96×96` 缩略图平均色差细化位置。内容最小边、宽高比、缩放范围和配准误差不满足阈值时，在任务创建前放弃 Qwen 链路并改走 H3 默认图片工作流（不再转发云端）；任务创建后发生的下载、解码或几何准备失败则令任务失败，不切换 H3 或云端。恢复成功后按上下左右扩展情况生成英文指令并覆盖客户端 `prompt`；模板 `FluxKontextImageScale` 把画布归一到约 1 MP，`11` 采样 4 steps、CFG 1，`13 ImageScale` 按 `14 GetImageSize` 还原到画布宽高，最终输出尺寸等于烘焙画布。原图区域会被整图重绘，不提供像素级保护，也没有 mask、羽化或原画布回贴。内部分析下载执行单文件大小等安全限制，但不计入任务素材累计总量；之后正常上传的画布仍按原规则计数，临时文件读取后删除，提示词覆盖也不进入任务指纹或参数摘要。
- **参考视频与参考音轨**：`reference_video_to_video` 按请求顺序把第 N 个视频经模板节点 `LoadVideo → GetVideoComponents` 解帧并取音轨，分别绑定 `ref_videos.ref_video_N-1` 与 `ref_video_audios.ref_video_audio_N-1`，目前容量 3；未使用的尾部视频组连同节点一起裁剪。`control_video` 仍只接受 1 个视频写入控制视频单槽。
- **首末帧**：`image_to_video_first_last` 同时绑定首帧节点 `114` 与末帧节点 `140`，首帧和末帧可单独或同时提供，未提供的一侧连同连线一起裁剪；仅首帧请求仍走 `image_to_video`。依据见[能力调研及代理对照](docs/topic-minimax-design-capability.md)。

### 4.2 模板绑定规则

- 绑定路径格式为 `节点ID.inputs.字段`。字段名本身可以包含点号，例如 `136.inputs.ref_images.ref_image_0` 对应字面量输入键 `ref_images.ref_image_0`。
- 节点不存在时在渲染阶段报错；未配置绑定的请求字段不会自动写入节点。
- 绑定目标为列表时，列表值按位置逐项写入，标量值广播到全部目标；值数量超过目标容量会报错。
- `optional_inputs` 和 `optional_nodes` 的每一项可以是单个路径/节点 ID，也可以是同组路径/节点 ID 列表；存在 `reference_images` 等列表上下文时保留前 N 组并删除其余组。
- 执行模板必须为 ComfyUI **API Format**：节点 ID 位于顶层，节点包含 `class_type` 与 `inputs`。UI Format 不能直接作为执行模板。

## 五、启动与运行边界

### 5.1 桌面应用与源码入口

**本节导航**：[启动方式](#启动与运行方式) · [设置与诊断](#设置退出与诊断) · [窗口布局](#窗口布局) · [无界面脚本](#无界面运行与命令行诊断) · [状态与日志](#状态任务与日志显示) · [日志与轮转](#日志文件轮转与进程身份) · [Design 启动与补丁](#design-客户端启动与网关适配) · [本地档案](#本地网关档案) · [检测与备份](#网关检测状态与缓存) · [构建](#构建桌面包可选本机或开发机) · [质量检查](#开发质量检查)

#### 启动与运行方式

- 源码控制台入口为 Windows `.\scripts\start_console.ps1`、macOS `./scripts/start_console.command`。启动器创建或复用项目 `.venv`，检查 Python 3.10+，安装 `requirements-desktop.txt` 并核验 QtQml、QtQuick、QtQuickControls2，然后打开 `src/proxy_client.py`。Windows 使用 `pythonw.exe`；源码模式默认不自动启动代理，也不修改 Design 客户端。
- GUI 统一使用 PySide6 + Qt Quick/QML，不提供 `--tk` 或 QML 失败后的隐式 Tk 回退。`--proxy-child`、`--design-gateway` 在导入 Qt 前分派，是内部子进程入口，不是普通用户入口。
- 打包应用不依赖系统 Python、项目 `.venv`、pip、PowerShell 或源码脚本。Windows 通过内部 `--proxy-child` 启动 FastAPI 子进程并直接调用 `windows_gateway`；macOS 通过内部 `--design-gateway` 子进程调用适配器。
- 打包应用首次启动进入设置页，保存 ComfyUI 地址、生成目录、“自动启动”及十项本地接管选项后，再按选项启动或安全接管代理。重复启动会激活已有实例并退出新实例；源码控制台默认手动启动。
- Windows `onedir` 入口为 `dist\MiniMaxDesignLocalProxy\MiniMaxDesignLocalProxy.exe`，必须保留整个目录，不能只复制 EXE，也不使用 `onefile`。macOS 目标为 `dist/MiniMax Design Local Proxy.app`。两者均为不附带安装程序的候选包。
- 默认配置、生产模板、QML、图标和 FFmpeg 位于只读资源目录；可写数据位置及配置覆盖规则见 [5.4](#54-运行路径与配置覆盖)。首轮不迁移源码模式的配置、数据库、任务或产物。

##### 来源校验与远程监听

Host/Origin 校验在回环和非回环监听下始终启用：

- 每个请求必须有唯一且合法的 `Host`。默认允许当前端口的 `127.0.0.1`、`localhost`、`[::1]` 和 `server.public_base_url` 的主机端口；非法 Host 返回 400。远程监听使用实际 IP 或域名访问时，需把对应主机端口加入 `server.public_base_url` 或 `server.allowed_hosts`。
- 存在 `Origin` 时，仅允许本机同源、`public_base_url`、`cloud.base_url` 及 `server.allowed_origins` 精确列出的完整来源，其他来源返回 403。无 `Origin` 的网关、桌面和原生请求不因此被拦截。
- `server.allowed_hosts` 按 `主机:端口` 追加 Host；`server.allowed_origins` 按 `scheme://主机[:端口]` 追加来源。

`server.host` 不是 `127.0.0.1`、`localhost` 或 `::1` 时，还必须显式设置 `server.allow_remote: true`，并通过 `PROXY_ACCESS_TOKEN`（优先）或 `server.access_token` 提供独立访问令牌；缺少任一项时代码拒绝启动。请求需且只能提供一个 `Authorization: Bearer <token>` 或 `x-proxy-access-token: <token>`，缺失、错误或同时提供多个凭据头返回 401。令牌少于 32 个字符只记录警告，建议使用长随机值。桌面控制台和 Design 适配器当前不填写该令牌，因此需要它们自动检测、接管和停止代理时仍应使用回环监听；远程模式适用于自行携带令牌的 API 客户端。

这些检查用于降低 DNS rebinding、恶意网页跨站请求和未授权远程访问风险，不替代云端鉴权、TLS 或网络边界防护，也不能覆盖所有浏览器攻击链。

#### 设置、退出与诊断

- **无效覆盖配置**：`config.user.yaml` 无法解析、编码非法、顶层不是映射或桌面字段无效时，设置页载入可编辑的默认草稿并显示错误，非首次启动也自动打开设置；普通读取或权限错误只报错，不提供覆盖草稿。
- **修复与保留**：保存前先验证新设置。若原覆盖层无效且无法保留高级值，桌面会再次明确提示重建范围；确认后才先备份为同目录 `<原文件名>.invalid-<time_ns>`，备份失败则拒绝覆盖，再原子写入，取消则不修改原文件。可解析配置中的高级值会保留；无法解析的原文备份后，新覆盖层只保留本次桌面设置。保存成功后清除错误，并按“自动启动”选项启动或接管代理。取消非首次修复不会恢复自动启动；首次设置取消仍可进入主界面。
- **重启与停止**：修改 ComfyUI 地址、生成目录或 tela 开关、根目录、启动模式后，若代理在线会询问是否安全重启；“自动启动”和十个本地接管开关通过桌面保存后，对后续新提交即时生效，不要求重启代理。各开关相互独立，影响范围和默认值见[图片工具路由](#21-minimax-design-图片工具路由)。活动任务阻止桌面发起停止。退出时可选择保留代理，或在无活动任务时停止本实例代理，不会静默中断任务。
- **代理关闭排空**：进程收到可处理的退出信号，或 Windows 桌面调用仅回环、校验进程启动令牌的 `POST /__proxy/shutdown` 并进入 ASGI 正常关闭后，先标记 `draining` 并拒绝新的本地生成请求（HTTP 503），同时等待已进入的 HTTP 请求完成；`GET /__proxy/health` 不进入在途计数，`draining` 期间仍可访问。其他请求的计数在最终响应 body 发送后结束，不把响应后的后台生成 worker 算作 HTTP 在途。等待上限为 `server.shutdown_grace_seconds`（默认 10 秒），超时后取消 worker。尚未提交的 `pending` 任务安全失败；`submitting/running/unknown` 或已有 prompt id 的任务保留为 `unknown` 及实例/prompt 信息，供下次启动或后台对账，不会盲目重新提交。Windows 桌面在旧代理没有可用关闭入口时回退到原有终止方式；其他关闭拒绝不会强制结束，无法核验身份的自有子进程及超时后的强制 kill 不保证经过该排空。
- **恢复客户端**：要求 Design 已退出、当前为已补丁文件且原始备份可用，并在确认对话框及正式恢复前再次检查（门禁见[Design 客户端启动与网关适配](#design-客户端启动与网关适配)）。恢复后若网关仍为修改状态，客户端可能无法联网。
- **导出诊断**：递归脱敏运行时数据、用户配置和日志根目录、当前及常见用户目录（含 JSON 转义路径）、内网主机、URL 凭据与查询参数、令牌字段；损坏 URL 也不会中断导出，任务错误详情不包含在报告中。
- **一键清除**：需二次确认。代理运行中必须先在无活动任务时安全停止，清理后重启；原已停止则保持停止。精确删除范围和部分失败语义见 [5.2](#保留清理与一键清除)。
- 桌面窗口只管理本机代理和客户端适配；登录、额度及云端功能仍取决于 Design 和官方服务。

#### 窗口布局

- 主控制台默认 `1440×900`，最小 `900×560`。高度低于 650 时最近任务压缩为一行，宽度低于 1040 时隐藏路由说明；管理操作、状态、双日志和任务表仍保留。
- 设置窗口默认 `1120×900`，最小 `860×600`，品牌栏固定。主面板分为四个标签页，默认打开 `ComfyUI`：`ComfyUI` 含服务地址与连接检查；`tela` 含“允许本代理在兜底时使用 tela”总开关、Tela-H3-Studio 根目录、按需/常驻启动模式、托管服务状态与启动/停止/重启/检查按钮、互斥说明及边界说明；`本代理` 含生成目录与启动、十项本地接管开关和只读路径信息；`Design 网关` 含即时操作提示、档案目录、导入预览和补丁操作。前三个标签页为草稿模式：切换标签时保留未保存草稿，底部固定“取消 / 保存设置”，有未保存更改时显示提示及各标签圆点；`Design 网关` 为即时生效、不参与保存，操作按钮位于页内，底部不显示保存与取消。十项接管开关在宽窗口 10 列一行，较窄窗口 3 列分行。默认 900 高度下前三个标签页无需纵向滚动，`Design 网关` 页在展开档案目录或显示导入预览时于标签页内部滚动。
- 字体族按平台选择，控件字号由 QML 主题集中定义。

主控制台界面静态设计基线（演示数据不代表运行状态）：

![主控制台界面设计基线：网关管理入口、四列状态区、最近任务与日志](docs/h3-console-visual-design.svg)

设置窗口界面静态设计基线（演示数据不代表运行状态；四幅画面自上而下依次为 ComfyUI、tela、本代理、Design 网关标签页，第三幅为宽窗十项接管开关一行，第四幅加高展示展开的档案目录与导入预览）：

![设置窗口界面设计基线：ComfyUI、tela、本代理、Design 网关四个标签页及展开的档案目录与导入预览](docs/h3-console-settings-design.svg)

#### 构建桌面包（可选，本机或开发机）

冻结包只是可选的本机运行方式，不代表存在公开发布计划，也不设置净机、签名、公证或分发验收目标。构建机仍需 Python 3.10+ 和项目依赖，运行冻结包时不需要这些构建工具。可直接安装锁定的完整构建依赖，再执行同一 spec：

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-build.txt
.\.venv\Scripts\python.exe -m PyInstaller --noconfirm --clean packaging/MiniMaxDesignLocalProxy.spec
.\.venv\Scripts\python.exe scripts\smoke_frozen.py
```

macOS 使用 `.venv/bin/python` 执行等价的 `python -m` 和 `scripts/smoke_frozen.py` 命令。`requirements-dev.lock` 用于 Ruff 与全量测试，`requirements-build.txt` 用于可复现构建；修改直接依赖或 `requirements-build.in` 后必须同步更新对应锁文件。冻结包冒烟使用隔离配置和数据目录，核验代理子进程、资源、健康身份及离屏 QML 启动。

spec 收集 `config.yaml`、生产配置实际引用的模板、`src/qml/`、应用图标及当前平台的 `imageio-ffmpeg` 可执行文件，并通过 `packaging/hooks/hook-PySide6.QtQml.py` 限定 Qt QML 模块范围；不收集 `.venv`、SQLite、日志、生成结果、客户端备份或未被生产引用的早期示例。Windows 输出上述 `onedir` 目录；macOS 目标为 `dist/MiniMax Design Local Proxy.app`，Bundle ID 为 `com.minimax.design.localproxy`。

#### 无界面运行与命令行诊断

无界面运行或命令行诊断时，可绕过控制台使用 `scripts/` 中的开发脚本。`start_proxy.ps1` / `start_proxy.command` 只安装 `requirements.txt` 并启动无界面 FastAPI，不修改 Design。

```powershell
# Windows：分别在不同终端运行
.\scripts\start_proxy.ps1
.\scripts\start_design.ps1

# 仅恢复原始网关，不启动客户端；此操作不依赖本地代理
.\scripts\start_design.ps1 -Restore

# 只读检测并输出统一 JSON，不修改网关或备份
.\scripts\start_design.ps1 -InspectGateway
```

##### 代理状态只读诊断

`scripts/diagnose_proxy.py` 汇总配置摘要（含 tela 启用、根目录、启动模式与固定端点）、任务库状态分布与最近失败原因、代理日志尾部错误行，以及 ComfyUI/tela 节点的只读可达性，用于本机排障。它只读取配置、SQLite（`mode=ro`，不建表、不写库）和日志，不启动代理、不改任务状态、不发生成请求；后端探测仅做短超时 GET，可用 `--no-probe` 关闭：ComfyUI 探测根路径，tela 探测 `GET /health`（tela 不在根路径注册 handler，直接探测会误报 404；默认探测固定回环端点 `http://127.0.0.1:8765`，旧配置显式提供 `base_urls` 时按其逐项探测）。配置中的 `api_key`、`access_token` 等凭据及日志里的内联 `token=...` 均被脱敏，输出不会出现明文。

```bash
# 文本摘要（含后端探测，默认每 URL 超时 2 秒）
python scripts/diagnose_proxy.py

# 结构化 JSON，便于脚本消费或归档
python scripts/diagnose_proxy.py --json

# 不探测后端，只读取本地配置/任务库/日志
python scripts/diagnose_proxy.py --no-probe

# 显式指定路径（源码或打包环境、迁移过的数据目录）
python scripts/diagnose_proxy.py --config path/to/config.yaml --data-dir path/to/data --state-db path/to/proxy_state.sqlite3
```

路径默认按 [5.4 运行路径与配置覆盖](#54-运行路径与配置覆盖) 解析，源码模式任务库为 `data/proxy_state.sqlite3`；`--tail` / `--error-limit` 控制日志扫描与展示行数。任务库缺失、配置损坏或节点不可达只会在报告中标记，不会中断诊断。该脚本不是质量门禁的一部分，也不替代 `GET /__proxy/health` 健康检查接口或核验记录。

Windows 适配器 `src/windows_gateway.py` 直接读取 EXE 版本资源并核验网关哈希，不再由控制台调用 PowerShell 适配器；支持范围由下述 Windows 内置及本地档案共同决定。诊断脚本优先使用项目 `.venv`，否则使用 `py.exe -3`，两者都会先检查 Python 3.10+；`-Restore` 与 `-InspectGateway` 互斥。

```zsh
# macOS：分别在不同终端运行
./scripts/start_proxy.command
./scripts/start_design.command

# 仅恢复原始网关，不启动客户端；此操作不依赖本地代理
./scripts/start_design.command --restore

# 只读输出统一检测 JSON，不修改网关或备份
./scripts/start_design.command --inspect-gateway
```

##### macOS 适配器、启动时限与权限

- `scripts/start_design.command` 只使用 Python 标准库，可复用项目 `.venv` 或选择系统 Python 3.10+。适配器要求 Design bundle 为 `com.minimax.hub`，按平台、版本/Build 和当前网关 SHA-256 选择档案；修改前校验主程序、网关哈希和唯一代码特征，不匹配即拒绝。
- 首次修改前，将原始网关及版本、哈希元数据备份到 App Bundle 外的用户数据目录。补丁和恢复均原子写入并回读校验；补丁失败时按实际修改回滚，重复执行保持幂等。
- `launch()` 使用 30 秒共享启动预算，健康检查、进程检查、`open` 和主进程轮询共用剩余时间；失败后另有 5 秒清理宽限。控制台外层超时为 35 秒，超时或非零退出会保留并合并 stdout/stderr。仅当确认未出现客户端主进程时才自动恢复原始网关；无法确认进程状态时明确报错，不擅自恢复。
- 补丁会使 App 原始代码签名校验预期失效。适配器不重签，不使用 `sudo`，也不关闭或绕过 Gatekeeper；权限不足时停止并保留原文件。
- 若 App 目录可写，但创建同目录临时文件时出现 `Operation not permitted`，需在“系统设置 → 隐私与安全性 → App 管理”中允许实际启动控制台的宿主应用。该权限不随终端继承；授权并重启宿主后，源码运行需从已授权终端重新执行 `./scripts/start_console.command`，打包应用需重新打开，再重试操作。不要通过 `sudo`、重签或关闭 Gatekeeper 绕过。

##### H3 重打光近似探针

`scripts/probe_h3_relight.py` 是独立的效果验证和单实例提交工具，不是生产路由本身。它复用 `design_vibe.relight_image_request()` / `parse_relight_lights()` / `relight_prompt()`，把 Design `relight` 请求中的原图、可选灯光参考图、最多三路灯参数、背景、效果和用户意图转换为 H3 Image Edit 提示词；灯光数值只作为粗粒度文本条件，不具备专用几何灯光控制，也不保证第二张图被理解为 3D 灯光设置。

在仓库根目录执行，可直接读取 Design `/vibe/dag/.../run` 的请求 JSON（顶层含 `inputs`，或直接为 `inputs`）：

```bash
# 只校验参数并用生产模板离线渲染；不上传、不提交
python scripts/probe_h3_relight.py --request relight-request.json --dry-run

# 实际上传并提交到 config.yaml 的第一个 ComfyUI 实例
python scripts/probe_h3_relight.py --request relight-request.json
```

也可用 `--source`、可选 `--reference`、重复 `--light`、`--background`、`--effect`、`--intent` 和 `--seed` 手动构造输入；`--light` 必须是 JSON 字符串，重复时覆盖请求中的三路配置。本地图片会转为 data URL，HTTP(S) 素材沿用代理的来源与大小校验；`--base-url` 可指定其他 ComfyUI 地址。真实任务把请求摘要、渲染后的工作流、prompt id、结果 JSON 和下载图片保存到 `generated_files/relight-probe/`（可用 `--output-dir` 修改）。`--dry-run` 只校验参数并渲染工作流，不上传、不提交，也不检查节点模型、GPU 执行或重打光质量；脚本不会向官方云端提交任务。

##### Storyboard 逐镜生成与本地拼版原型

`scripts/probe_storyboard_shots.py` 是独立的最小效果与排版验证工具，不是 Storyboard 生产适配器。它只读取显式 `shots` 列表，每镜提交一次 H3 T2I/Edit，再用项目现有 FFmpeg 统一为相同单元格并按镜头顺序拼版；不会自动拆分剧本或网格，不会把上一镜输出自动作为下一镜参考，也不提供 Design run 的一对多状态映射。

镜头清单示例：

```json
{
  "reference_images": ["reference.jpg"],
  "prompt_prefix": "Same character, room, wardrobe and cinematic style.",
  "ratio": "16:9",
  "resolution": "1K",
  "seed": 20261212,
  "columns": 3,
  "cell_width": 960,
  "cell_height": 540,
  "gap": 8,
  "background": "white",
  "fit": "cover",
  "shots": [
    {"id": "enter", "prompt": "She enters the room and looks toward the desk."},
    {"id": "close-up", "prompt": "Close-up of her opening the laptop.", "seed": 20261213}
  ]
}
```

`reference_images` 可省略，最多 16 张，并附加到每个镜头；本地相对路径以清单所在目录为基准。`prompt_prefix` 会置于每镜提示词之前。`ratio` 接受 `16:9`、`9:16`、`4:3`、`3:4`、`1:1`，`resolution` 接受 `1K/2K/4K`。`shots` 为 1–16 项，`id` 唯一且可省略；每镜提示词与 `prompt_prefix` 合并后最多 5000 字符。未指定单镜 `seed` 时，从顶层 `seed` 开始按序号递增，顶层也省略则随机生成。`columns` 为 1–4，单元格边长为 64–4096，`gap` 为 0–64；行数按镜头数向上取整，末行空位保留 `background`，默认没有外边距。`fit=cover` 居中裁剪填满单元格，`fit=contain` 完整缩放后以背景色补边。

```bash
# 校验全部镜头并离线渲染生产工作流；不读取图片内容上传、不提交 GPU
python scripts/probe_storyboard_shots.py shots.json --dry-run

# 只真实生成第一镜，便于先检查单镜效果和成本
python scripts/probe_storyboard_shots.py shots.json --limit 1

# 顺序生成清单中的全部镜头并拼版
python scripts/probe_storyboard_shots.py shots.json
```

真实任务使用 `config.yaml` 的第一个 ComfyUI 实例，也可用 `--base-url` 指定；每镜独立计算输出限额和等待预算，失败即停止后续提交。每次运行新建目录，默认在 `generated_files/storyboard-shots-probe/`（可用 `--output-dir` 修改），保存 `manifest.json`、每镜 `workflow.json` 和原始输出、`cells/NNN.png` 以及最终 `storyboard.png`。`--limit` 只选择前 N 镜，不会复用旧运行目录或自动续跑；`--dry-run` 不提交 GPU，也不保证逐镜身份一致性、镜头语义、实际生成质量或 Design 回写。

#### 状态、任务与日志显示

- **状态卡片**：代理卡显示运行状态、任务与活动指标及地址；环境卡显示 ComfyUI 实例负载和预检、tela 开关与托管服务状态（未启动/启动中/就绪/让出/异常/未配置目录；旧代理回退节点活动/容量与缓存预检状态）、完成、失败、拒绝指标；Design 卡显示运行结论、接管来源或处理建议，以及版本/Build、文件状态、档案来源、转换器和备份状态。空间不足时省略文本，悬停可查看完整内容。旧代理不返回 tela 状态时不显示该段。
- **最近任务**：显示最近 8 条任务的时间、类型、执行方 / 服务、参数、状态和错误摘要；“执行方 / 服务”列显示实际执行任务的后端及服务，如 `comfyui · h3 t2i`、`comfyui · h3 edit`、`comfyui · qwen multi-shot`、`tela · image.t2i`、`tela · video.keyframes`，ComfyUI 服务由最终选定模板映射为稳定短标签（H3 视频/图片、Qwen、SeedVR2、BiRefNet、Music3、storyboard 等，未知模板回退模板名去掉 `api_` 前缀），tela 服务为路由键；升级前或尚未记录执行方/服务的旧任务回退显示请求侧提供方（如 `minimax`、`minimax_v3`）；参数列汇总比例、分辨率或像素、请求尺寸、参考图数量、多角度水平/垂直/zoom 原始值、重打光灯数/背景以及 seed 或时长/fps，失败标红、成功标绿。摘要列优先显示非空错误、否则显示提示词，表格内截断到 160 字符；单击摘要单元格可打开任务详情弹窗，查看未截断的完整错误或提示词并在只读可选文本框内拖选、`Ctrl+A`/`Ctrl+C`（macOS 为 `Cmd`）复制，或点击“复制”按钮整段写入系统剪贴板并短暂显示“已复制”。
- **运行日志**：显示运行事件及指标变化汇总，包括接收、复用、拒绝、请求体超限、完成、失败和实例切换；预检详细错误也进入运行日志。
- **日志复制**：两个日志面板底部各有“复制”按钮，将当前面板全部日志行按行拼接写入系统剪贴板，按钮可用条件为日志模型非空且有行，成功后底部短暂显示“已复制”。每行仍是可选中文本，支持单行内鼠标拖选与 `Ctrl+A`/`Ctrl+C`（macOS 为 `Cmd`）复制该行；跨行选择不合并，需多行时使用“复制”按钮。
- **请求分类**：关键日志标注“接收 / 出站 / 取回 / 下载 / 运行 / 错误”，规范 `INFO:` 后的对齐空白。入站行显示客户端来源和监听地址，出站行保留实际目标 URL；ComfyUI `/view` 取回与客户端 `GET /__proxy/files/` 下载分别标注。健康检查、任务轮询和普通 HTTP 请求默认隐藏。
- **颜色与缓冲**：真实失败标红；“标准错误：”文件标签及成功诊断说明不会被误标为错误。两个日志视图各保留最新 2000 行，UI 每轮最多处理 100 个事件，其余下轮处理，不阻塞写入或丢弃控制事件。
- **线程与过期结果**：健康、进程/端口、启停和日志读取由 daemon worker 执行，Qt 主线程通过 `QTimer` 更新界面；忙碌时禁止重复操作，过期动作和刷新结果丢弃。六项状态探测共享最多 5 个线程的有界池，单项等待 4 秒；单项异常或超时不阻断其他探测，关闭时不等待卡住线程。
- **探测失败**：连续两次健康失败才显示离线。任务探测失败时保留旧任务并显示“任务状态未知”；Design 进程探测失败显示“未知”并暂停启动；启动记录读取失败将运行中的客户端标为“来源未知”；网关检测失败会暂停启动/恢复；日志探测失败写入运行日志。

#### 日志文件、轮转与进程身份

- 控制台托管代理的 stdout、stderr 和控制台事件分别写入 `minimax_h3_proxy.stdout.log`、`minimax_h3_proxy.stderr.log`、`minimax_h3_proxy.client.log`；源码模式位于项目 `logs/`，打包模式位于用户数据目录的 `logs/`。目录自动创建，`logs/` 已加入 `.gitignore`。
- 启动代理时设置 `PYTHONIOENCODING=utf-8`，桌面按 UTF-8 完整行增量读取，避免 GBK 或读取边界造成中文乱码；修复前已经显示的乱码不会自动恢复。
- `client.log` 在当前大小加下一次写入达到 1 MiB 时滚动为 `minimax_h3_proxy.client.log.1` 并覆盖旧备份。stdout/stderr 在下次写入预计超过 4 MiB 时复制为同名 `.1`、覆盖旧备份，再原地截断当前文件。每类仅一份 `.1`；单条超长记录不拆分，因此当前文件可能超过阈值。
- 桌面增量读取当前文件，文件缩短时重置偏移；诊断导出只读取当前 stdout/stderr 末尾，不含 `.1`。无界面脚本直接输出到终端，不启用这组轮转；接管外部代理时不保证能读取其实时日志。
- 接管和停止前复核项目 ID、安装实例 ID、监听 PID 与进程启动令牌；身份不符或进程已替换时拒绝操作，不对未知进程树强杀。
- 健康、最近任务和停止前身份复核使用独立的无代理 opener 直连 `127.0.0.1:8787`，不继承系统或环境代理，也不受全局 opener 的失效缓存影响。

#### Design 客户端启动与网关适配

- 两端启动前都请求 `{proxy}/__proxy/health`，代理未就绪直接报错；随后向 Design 及其子进程设置 `CLOUD_GATEWAY_BASE_URL`、`HILO_LOCAL_CLOUD_GATEWAY_BASE_URL` 和 `HILO_VIBE_BASE_URL` 为 `http://127.0.0.1:8787`，启动成功后命令行同步输出这三个变量当前取值。前两个变量覆盖普通 cloud gateway，最后一个覆盖独立 Vibe 上游；只修改前者不能接管 Multi-Shot。
- 普通启动前自动补丁、状态检测和恢复要求 Design 已退出，并重新发现安装、复核版本/Build 和安装路径，再按版本/Build 与当前文件 SHA-256 选择档案、核验代码特征。未知 Build、未知哈希、档案冲突、版本读取失败或安装结构变化都会停止，不猜测替换位置；补丁、显式替换和恢复在备份或备份校验完成后、原子写入前还会再次复核当前安装身份及待替换文件内容。该检查只能阻止复核时已经发现的变化，不是与外部升级安装器之间的原子互斥，不能消除最后一次检查到写入之间的全部并发窗口；设置页显式“生成补丁文件”和“替换当前安装”的独立边界见下文。
- Windows 使用 `src/windows_gateway.py`，`scripts\start_design.ps1` 仅作开发诊断/恢复入口；控制台启动与独立适配器共用 `windows_gateway.launch`。启动后有界确认进程存活并复核启动时间，提前退出会明确失败并触发安全恢复；启动前从 Design 及其子进程环境移除 `ELECTRON_RUN_AS_NODE`，控制台自身环境不变。macOS 使用 `src/design_gateway.py`，时限和权限见上文。
- 控制台仅在 `patched_ready + backup available` 时允许恢复，并在确认后再次检查。恢复前核验备份，恢复后复核原始版本与哈希，不直接用 `.bak` 覆盖正在使用的文件。命令行恢复分别使用 `.\scripts\start_design.ps1 -Restore`、`./scripts/start_design.command --restore`。
- 当前网关已是原版时，恢复幂等成功且不要求备份存在。启动已补丁客户端不强制要求备份可用，但备份缺失、不匹配或损坏时不能恢复。
- Windows 打包模式备份位于用户数据目录的 `design-gateway-backup/`，源码模式位于项目根目录 `design-gateway-backup/`；macOS 无论源码或打包模式，备份根目录均为 `~/Library/Application Support/MiniMaxDesignLocalProxy/`。备份不写入客户端应用目录；目录布局与旧备份兼容规则见[备份目录与兼容规则](#备份目录与兼容规则)。
- 内置档案以 `platform + build + original_sha256` 为自然键。Windows 和 macOS 当前均保留 `4.0.18.174`、`4.0.19.176`、`4.0.20.178`，每条记录保存补丁 SHA-256 和 `cloud_gateway_env_v1` 转换器。档案存在不证明对应版本兼容，也不保证补丁、启动或恢复成功；实际操作仍受下述文件状态与复核门禁约束。

受支持的 Design 主进程会把网关子进程的 `CLOUD_GATEWAY_BASE_URL` 覆盖为官方地址，因此适配器会检查已知配置代码，并加入优先级更高的 `HILO_LOCAL_CLOUD_GATEWAY_BASE_URL`；不设置该变量时仍使用原逻辑。

`cloud_gateway_env_v1` 转换器包含两个字符串替换点：除上述 `cloudGateway.baseUrl` 环境变量链外，还把网关内置的 `IMAGE_DAG_CREDIT_ESTIMATES`（`generate_image:multi_shot` 60、`generate_image:relight` 60、`generate_image:storyboard` 50）整体归零。网关 `price()` 对命中该表的 capability 直接采用固定估价、不经过本地 `calculate-cost` 归零，零余额时 `billingWaitReason` 会以 `BILLING_INSUFFICIENT` 把任务拦在 `waiting_user`，不进入 DAG 提交；归零后预估积分为 0，余额前缀校验不再拦截，任务才能走到 `/vibe/dag/.../run` 的本地接管路径。两个替换点均要求官方原版特征恰好出现一次且补丁特征不存在，并共同计入补丁 SHA-256；单补丁时期的历史补丁哈希不再匹配，旧本地档案需按新哈希重建。

客户端升级后若版本、哈希或代码特征不匹配，普通启动和自动补丁会停止并要求重新核对兼容修改；显式补丁工具仅在两个已知代码特征仍唯一匹配时允许继续，不证明新版本兼容，也不保证启动或恢复成功。

#### 本地网关档案

- `gateway-profiles.user.json` 位于运行时数据目录：源码模式为项目根目录，打包模式为平台用户数据目录。
- 文件使用 `schema_version: 1`，只能声明平台、版本/Build、转换器、原始/补丁 SHA-256 和可选 `override_builtin`。未知字段、未知转换器、重复自然键、版本前缀不一致或其他 schema 错误会使整份本地档案不生效；内置档案仍可独立使用。
- 与内置同键但内容不同的记录必须显式设置 `override_builtin: true`；同一 Build 的不同原始哈希可作为新记录追加。

##### 导入与提交

“导入网关档案”先预览新增、更新、覆盖内置、移除本地覆盖、重复项及完整双哈希，不写入目标文件。只有点击“确认写入”，或在现有档案损坏时点击“确认替换并写入”，才原子提交：

- 现有档案损坏时不合并或保留坏内容，预览会明确提示将以导入内容重建完整文件。
- 提交前复核目标文件摘要；预览后发生外部修改则拒绝写入。
- 成功导入后强制重新检测网关。
- 存在未确认预览时不能保存设置；取消或关闭设置会丢弃计划。导入忙碌时不能保存或关闭设置。

##### 生成补丁文件与替换当前安装

设置页的“生成补丁文件”和“替换当前安装”用于客户端升级后尚未内置档案的场景，只处理平台安装发现的当前原版 `main.js`，不提供任意目标文件选择：

- **生成补丁文件**：在保存对话框中选择 `.js` 产物，默认文件名为 `main-<build>-patched.js`（无法读取 Build 时为 `main-patched.js`），源码模式默认位于项目 `data/`，打包模式位于运行时数据目录。产物是完整、已执行 `cloud_gateway_env_v1` 转换（两个替换点）的 `main.js`，不是 unified diff；不会登记档案或修改当前安装。必须通过严格 UTF-8、两个原版特征各恰好一次且补丁特征不存在等检查，输出路径不能等于当前网关。写入采用原子替换，回读核对补丁 SHA-256，成功提示版本/Build 和原版、补丁双哈希。
- **替换当前安装**：后台重新发现安装并生成候选及本地档案计划，确认面板展示 App、可执行文件、网关路径、版本/Build、双哈希和档案变更。确认后先登记档案，再要求 Design 已退出、重新发现安装并核对版本/Build、路径和当前哈希，随后复用现有备份、原子写入、回读校验及失败回滚流程。取消准备后的确认不会写档案或修改客户端；预览后档案文件或安装发生变化、客户端仍在运行时拒绝执行。
- 自动登记只允许“新增”或“与现有生效档案完全一致而无需写入”。已有条目更新、覆盖内置、损坏存储、哈希冲突及其他非预期计划均拒绝自动处理，需使用普通档案导入、修复或人工核对；不会自动设置 `override_builtin`。档案登记失败时不修改客户端；登记成功后若替换失败，已登记的有效本地档案会保留，便于核对状态后重试或恢复。
- 唯一已知代码特征校验只确认可以执行这项字符串转换，不表示官方 `main.js` 的其他部分已经审计，也不证明新版本客户端兼容、可启动或可恢复。该显式入口不放宽普通状态检测、启动前自动补丁和恢复的已知档案哈希门禁。

##### 档案目录与删除

“档案目录”展示内置、本地及可解析但未生效的本地条目，包括平台、版本/Build、转换器、来源、管理状态和双哈希；“刷新目录”重新读取并显示统计与校验错误。

- 内置条目不可删除。本地新增条目可“删除”；内置同键的本地副本可“移除副本”或“移除覆盖”；生效中的覆盖显示“恢复内置”。
- 确认后只从本地 JSON 移除该自然键并重写剩余条目，不修改 Design 安装、已补丁文件或备份。即使删除最后一项，也保留 `"profiles": []`。
- 删除计划使用打开确认框时的文件摘要，并在生成计划和正式提交时复核；剩余条目必须通过整张档案校验，否则不写入。
- JSON 完全无法解析时没有可信条目可单独列出，只能使用完整导入替换流程；可解析但合并失败的条目会标记为未生效并可移除。
- 删除后总是刷新目录，成功后另强制重新检测。待确认删除与导入预览互斥；删除忙碌或存在待确认删除时不能保存设置，关闭设置会放弃待确认状态而不删除文件。
- 档案始终按实际安装 Build 和文件哈希自动匹配，不能手动指定生效版本。

#### 网关检测、状态与缓存

`detect_gateway_state()` 和适配器 `--inspect-gateway` 本地 CLI 输出统一 JSON（不是代理 HTTP 端点）；Windows 开发入口对应 `.\scripts\start_design.ps1 -InspectGateway`，macOS 对应 `./scripts/start_design.command --inspect-gateway`。字段包括 `schema_version`、`platform`、`version`、`build`、`file_state`、`profile_source`、`transform_id`、`backup_state`、`errors`。

| 状态 | 取值 |
| --- | --- |
| `file_state` | `not_installed`、`unsupported_build`、`unknown_file`、`check_failed`、`original_ready`、`patched_ready` |
| `backup_state` | `not_needed`、`available`、`missing`、`mismatch`、`invalid` |

- CLI 检测只读，每次重新哈希网关，不创建备份。原版返回 `not_needed`，只有已补丁文件才检查备份。
- 只有 `original_ready` / `patched_ready` 可进入启动前补丁流程。`can_restore` 仅在已补丁且备份为 `available` 时为真；原版恢复调用幂等成功且不写文件。
- 桌面在尚未取得状态、检测异常、手动重检中或文件状态不支持时禁止启动；恢复门禁与确认后复检见[Design 客户端启动与网关适配](#design-客户端启动与网关适配)。
- “重新检测”强制清空显示缓存并使旧结果失效；“检测详情”展示平台、版本/Build、文件、档案、转换器、备份、错误及可用的进程和启动记录错误。手动重检完成后，即使网关快照未变化也写入一条“重新检测”结果摘要；普通周期刷新仍只在快照变化时记录摘要。
- “备份目录”在操作门禁可用时打开备份根目录，不自动创建目录；打开失败或目录不存在时警告。该入口不提供强制恢复或删除旧备份。
- 手动重检期间可临时显示 `checking`，检测失败且无有效备份结果时可显示 `unknown`；这两个值不是 CLI 返回的持久检测状态。
- Worker 普通刷新在平台、网关路径、版本/Build、文件大小和 `mtime_ns` 均匹配时使用内存缓存，跳过完整哈希和备份目录检查；安装发现和版本读取仍每次执行。手动重检、启动/恢复命令开始及其完成后的刷新强制重检。
- 底层补丁、恢复和启动前维护始终重新读取并校验当前文件与备份，不信任显示缓存。

#### 备份目录与兼容规则

- 新版备份按 `version-build/original_sha256` 组织，同一 Build 的不同原始哈希分别保存；目录内为 `main.js.original` 和 `manifest.json`。
- 检测和恢复优先使用当前原始哈希子目录。该目录不存在时，可原位使用完整有效且匹配当前身份的旧版 `version-build/main.js.original` 及同目录 manifest，不批量迁移旧备份。
- 同 Build 的旧平铺备份若完整有效且明确属于另一原始哈希，会保留不覆盖；下次补丁当前原始版本时另建哈希子目录。不会扫描或选用其他 Build 的备份。
- manifest 身份与当前档案不一致为 `mismatch`；缺少必要字段、无法读取或备份哈希错误为 `invalid`；备份和 manifest 均不存在为 `missing`。
- 从原版补丁或执行恢复时，已有备份校验失败会阻止覆盖或恢复，不会选用错误备份。启动记录中的升级阻断见下文。

#### 启动记录与升级阻断

- 两端启动记录包含 PID、高精度 UTC `started_at`、`proxy_url`、`launch_source`（`console` / `command_line`）、平台和进程启动令牌；Windows 还记录进程启动 FILETIME。
- 只有 PID 与进程启动身份同时匹配，控制台才确认记录归属。`launch_source=console` 显示“控制台接管”，命令行记录显示“外部启动（命令行）”；旧记录、缺失记录或身份不匹配显示“来源未确认”，详情写入日志。非控制台接管状态提示完全退出 Design 后再通过控制台启动。
- 新记录还包含 `pending_restore.version` 和 `pending_restore.build`。当前安装 Version/Build 与待恢复身份不一致时，持久写入 `restore_state=restore_blocked_upgrade` 和 `restore_block`（`reason=client_upgraded` 及两端版本信息），保留进程字段、待恢复信息和旧备份。
- 阻断状态是粘性的，即使版本切回旧值也不自动解除；旧记录缺少 `pending_restore` 时不推测比较。新警告及内容变化会写日志并弹窗一次，档案行显示“旧版自动恢复已阻断”，检测详情展示原因；记录写入失败会追加警告，本次刷新仍按阻断处理。
- 当前没有 Design 退出后依据启动记录自动恢复的后台任务。手动恢复不读取该标记，而由当前 Build 的文件状态、备份和确认门禁决定，并遵守上述备份校验后的写入前复核边界。

#### 开发质量检查

开发机在已准备的虚拟环境中安装 `requirements-dev.txt` 后，可从仓库根目录用一条命令依次执行 Ruff、文档自检和全量单元测试：

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe scripts\check_quality.py
```

macOS 将解释器路径换成 `.venv/bin/python`。检查范围为 `src/`、`tests/` 和 `scripts/` 中的 Python 文件，启用 `E4/E7/E9/F/I`；仅对 `tests/test_desktop_qt.py`、`tests/test_desktop_runtime.py`、`tests/test_desktop_services.py` 中设置隔离环境后的延迟导入豁免 E402。同一命令在单元测试前运行 `scripts/check_docs.py` 文档结构自检：核对文档相对链接与锚点、Markdown 内嵌图片的位置与替代文字、`docs/file-map.md` 对仓库文件的覆盖、除 TRAE 记忆镜像外各文档顶部的核对日期元数据以及旧名清单，也可单独运行 `python scripts/check_docs.py`；自检只做机械核对，不判断内容正确性、不访问网络，不检查 `.workbuddy/` 会话日志和 `docs/assets/evidence/` 证据目录。该命令不包含 QML/JavaScript 检查、类型检查、真实 ComfyUI 生成、真实客户端攻击链或 macOS 平台测试。当前不通过 GitHub Actions 执行验证、测试或发布；上述本地质量门禁和各平台核验记录是当前验收依据，以后需要时再补充工作流定义。

### 5.2 任务与产物

**本节导航**：[输出筛选](#任务标识与输出筛选) · [持久化与恢复](#持久化提交对账与重启恢复) · [去重与并发](#任务查询去重与并发上限) · [保留与清除](#保留清理与一键清除) · [实例与预算](#comfyui-调度预检与执行预算) · [健康指标与日志](#健康状态阶段指标与请求日志)

#### 任务标识与输出筛选

- 任务 ID 形如 `comfy_<uuid>`；ComfyUI 的 `prompt_id`、tela 图片 ID 或视频 job ID 保存为 `provider_task_id`，固定实例或 tela base URL 保存为 `instance_url`。
- `config.yaml` 的 `comfyui.base_urls` 每项必须是 `http://` 或 `https://` 地址；启动构造实例池时即校验，非法配置直接报错，不会拖到预检或首个任务才暴露。
- 图像任务返回全部识别到的图片 URL；视频和音乐任务各返回第一个识别到的对应类型文件，音乐通过完整 `audio_url` 返回。
- 结果下载只接受显式 `type=output` 的输出；缺少 `type`、`type=input`、`type=temp`（如 `PreviewImage` 预览）及其他自定义类型都会被跳过，不再下载后再删除。
- 调用 `/view` 前还会按任务类型筛选扩展名：图片匹配 `.png/.jpg/.jpeg/.webp` 并保留全部；音频匹配 `.mp3/.wav/.flac/.ogg/.m4a/.aac`，视频匹配 `.mp4/.webm/.mov/.mkv/.gif/.webp`，两者均只下载顺序中的首个匹配项。类型不匹配的描述符及音视频首个匹配之后的其他输出不产生 `/view` 请求，也不占用下载磁盘空间。
- `/view` 输出按块流式写入 `generated_files/` 内唯一的同卷 `.*.part` 临时文件，不整读响应；写入使用 1 MiB 有界缓冲合并线程提交，不整文件积攒到内存。完成时先原子改名为以本地 `file_id` 命名的 `comfy_file_*`，再于同一 SQLite 事务登记文件和成功状态。单个输出的网络错误或 5xx 按第 5.3 节配置有限重试，每个失败尝试都会清理自己的 `.part`。下载失败、取消、文件数/单文件/任务累计大小超限或事务失败会清理本次临时/已改名文件，重复完成保持原 `file_id` 并清理重复临时文件。完成失败等由任务存储执行的删除会先持久化精确路径，删除未成功时按下文待删记录重试；下载尝试中未删净的 `.*.part` 由下次启动的临时文件扫描兜底。

#### 空输出处理

- 任务标记为 `success` 但没有任何可用输出文件时按类型处理：`_wait_and_complete` 在下载结果为空时抛出明确错误，视频/图片查询接口遇到历史空文件记录返回 `status=failed`；音乐查询按第 2.2 节返回 `running`，不因索引缺失返回 500。

#### 云端透传的并发与流式响应

- 官方云端透传并发由 `cloud.max_concurrent_requests` 独立控制，默认 `4`，`0` 或负数表示不限制。超限请求排队，不因该限制返回 `429`；许可在读取请求体之前取得，直到响应流完整结束、提前关闭或异常才释放。该限制与本地生成的 `server.max_active_tasks` 互不改写。
- 官方云端透传响应使用 `StreamingResponse` 分块返回，结束、异常或客户端断开时关闭 upstream；流式中途失败不会再伪造成新的 502 响应。
- 兜底路由对 `POST /api/v1/credit/calculate-cost` 直接在本地返回 HTTP 200 `{"estimated_credits": 0}`，不占用云端透传并发、不读取请求体、不转发上游，并输出 `Design 计费报价本地归零` 日志；该行为不可配置。余额查询 `GET /api/v1/credit/balance` 和其他方法/路径的请求仍按云端透传处理。报价归零只影响客户端提交前的前置校验，本地接管任务的执行仍由 ComfyUI 或 tela 完成，真实云端计费与余额展示不受本代理虚报。

#### 持久化、提交对账与重启恢复

- 任务状态、固定实例、`prompt_id`、请求中的字符串 `prompt`、文件索引及待删除路径保存在任务数据库：源码模式默认为 `data/proxy_state.sqlite3`，打包模式为平台用户数据目录下的 `proxy_state.sqlite3`；WAL/SHM 与主文件同目录，可用 `storage.state_db` 覆盖。既有数据库在打开时自动补充 `prompt` 列、创建 `pending_file_deletions`、`task_executors` 表并为 `task_executors` 补充 `service` 列，旧记录的 `prompt`、`service` 为空；`task_executors` 以 `task_id` 为主键并外键级联删除，进入提交阶段时记录实际执行方 `executor`（`comfyui` 或 `tela`）及具体服务 `service`（ComfyUI 为最终模板对应的稳定短标签，如 `h3 t2v`、`h3 edit`、`qwen multi-shot`、`seedvr2 upscale`、`music3`、`storyboard`，未知模板回退去掉 `api_` 前缀的模板文件名，无模板时回退 `workflow_provider`/`provider`/`kind`；tela 为路由键，如 `image.t2i`、`image.edit`、`video.keyframes`），旧任务无记录时在恢复分流上按 ComfyUI 处理、在最近任务显示上回退请求侧提供方，不回填历史任务，也不给 `tasks` 主表增加执行器列；待删表保存精确路径、登记时间、尝试次数和最后错误。数据库不保存完整请求 payload，避免重复存储大型 data URL。成功任务的文件映射在代理重启后仍可查询和下载。首次启用 SQLite 前的旧内存任务和文件映射不能自动迁移，只有启用后的新记录支持重启恢复。
- 每个本地任务以 `client_id=task_id` 提交 ComfyUI。`POST /prompt` 超时、响应中断、HTTP 5xx，以及返回无效 JSON、非对象 JSON 或缺少 `prompt_id` 等无效响应时，只通过 `/queue`、`/history` 做限时只读对账，不盲目重投；默认窗口为 `comfyui.submission_reconcile_seconds: 30`。对账结果分三种：已找到 prompt 则继续轮询；所有实例在同一完整轮次均成功查询队列和历史后确认不存在，任务才失败并提示重新生成；查询失败、部分实例失败、轮次不完整或预算耗尽均为“无法确认”，任务保持 `unknown`，不得当成确认不存在。
- `unknown` 任务按 `comfyui.unknown_retry_seconds`（默认 60 秒）延迟再次只读对账，代理重启后也会恢复；已保存 prompt id 和实例的任务直接在原实例续查。确认不存在不会自动重新 POST，仍在 `pending` 的提交前任务因未保存完整 payload 而明确失败，不自动生成。活动 fingerprint 对应的孤儿记录若没有存活 worker，会在安全条件下重建 pending 执行或安排恢复，避免任务一直占用去重名额。
- 重启后，已有 `prompt_id` 的 `running/unknown` 任务只在原实例续查 history 并下载结果，续查前先用 `_prompt_exists_with_grace` 确认该 prompt 仍在 `/queue` 或 `/history`；网络类错误在 `comfyui.poll_error_grace_seconds` 内重试，确认不存在才快速失败而不是等待超时；没有 prompt id 的 `submitting/unknown` 任务只读对账，均不会重新 POST。实验性 Storyboard 任务是例外：`submitting/running/unknown` 直接失败并提示重新提交，不续查或下载已有镜头。
- `task_executors` 中已有 tela 记录的任务按历史执行器分流，即使当前 `tela.enabled=false`，重启恢复或 worker 取消处理也不会查询 ComfyUI `/queue`、`/history` 或重新 POST。图片没有可查询的远端任务 ID，`submitting/running/unknown` 重启时直接失败，生成、编辑、高清或下载中的取消按失败收尾并释放 tela 计数。视频只有同时保存了 `provider_task_id` 和 `instance_url`，才能在重启、等待超时/连接中断或取得 ID 后取消时按原 tela 实例恢复轮询与下载；恢复不依赖当前 tela 开关，成功后同样尽力删除远端 job。取得 ID 前的提交中断或取消不自动重提，直接失败并提示检查 tela，避免重复创建任务。只有尚未写入 tela 记录的 `pending` 任务沿用原有“提交前已取消”等语义。
- 任务运行期间轮询 `/history` 和 `/queue` 时，短暂网络或 HTTP 失败不会立即判定任务失败：在 `comfyui.poll_error_grace_seconds`（默认 60 秒）内持续重试，恢复后继续轮询并记录恢复日志，超过宽限才以明确错误失败。若任务既不在 `/queue` 也不在 `/history` 持续 `comfyui.missing_prompt_seconds`（默认 30 秒），视为已被取消或实例重启，任务快速失败并提示确认后重新生成，不再等到 `max_wait_seconds`。
- 总预算耗尽时任务以“ComfyUI 任务总等待时间已超时”失败，不会再于预算外调用 `cancel_pending()` 或向 `/queue` 发送删除请求，也不会创建后台清理任务；代理只记录未执行队列删除，避免清理请求本身突破总等待上限。
- 恢复或提交后对账调用 `find_prompt_id` 时，每轮都查 `/queue`，全量 `/history` 只在首轮和之后每 3 轮查询一次，降低 history 较大时多实例轮询的开销；命中仍需 `client_id` 匹配。
- 恢复与对账的每次 `/queue`、`/history` 探测使用 `comfyui.reconcile_timeout_seconds`（默认 10 秒）作为单次请求超时上限，并受独立对账窗口约束，避免某个离线实例以 120 秒的单请求超时拖住 30 秒对账窗口；提交工作流和结果下载仍以 `request_timeout_seconds` 为单次请求上限，且不得超过各自执行预算的剩余时间。

#### 任务查询、去重与并发上限

- `GET /__proxy/tasks?limit=N` 只读返回最近任务摘要（时间、类型、提供方 `provider`、实际执行方 `executor`、具体服务 `service`、状态、提示词、错误、文件数），`executor`/`service` 可能为 `null`，`provider` 保留请求侧语义，默认 10 条、上限 50 条；控制台每次刷新请求 8 条，在“最近任务”表格展示，其“执行方 / 服务”列显示 `executor · service`（如 `comfyui · h3 t2i`、`tela · image.edit`），两者缺失时回退 `provider` 或 `-`。“提示 / 错误摘要”列优先显示非空错误，否则显示提示词，两者皆空时显示 `—`；升级前未保存提示词的旧任务仍显示 `—`。按完整任务快照去重，提示词或状态等字段变化时重建，未变化时不重建。控制台任务行保留未截断的错误或提示词原文供详情弹窗与复制使用，完整快照变化（含原文变化）同样触发重建。
- 状态为 `pending/submitting/running/unknown` 时，相同规范化请求复用原任务；`success/failed` 后指纹释放，相同提示词可以再次生成。列表顺序、URL、data URL 和显式 seed 均参与指纹，云端透传请求不去重。
- 活动任务数量受 `server.max_active_tasks`（代码默认 `3`，配置缺失时也按 `3`；随附配置为 `4`，以容纳 Design「生成数量 ×4」拆分出的 4 个并发请求）约束：`get_or_create` 在同一 `BEGIN IMMEDIATE` 事务内先按指纹复用已有活动任务，未命中且活动数已达到上限时立即拒绝、不排队，也不插入任务或占用后台执行；`schedule_generation` 返回 HTTP 503 与 `base_resp.status_code=503`。同指纹活动请求仍可复用，不受上限拒绝；显式设为 `0` 可关闭上限。

#### 保留清理与一键清除

- 启动时总是重试 `pending_file_deletions` 中的精确路径，与 `retention_days` 是否大于 `0` 无关。启用保留期时，另在启动及后台周期清理中删除 `updated_at` 早于保留期的 `success/failed` 任务；过期任务的文件路径先登记到待删表，再与任务删除在同一事务提交，随后逐项删除，活动任务不受影响。每次 `purge_expired()` 即使没有新过期任务也先重试旧记录；`retention_days=0` 只关闭按年龄清理及周期任务。文件不存在视为已删除；其他 `OSError` 保留记录，增加尝试次数并记录最后错误，然后继续处理其余文件，后续启动或保留清理再重试。启用后后台周期由 `storage.retention_check_interval_seconds` 控制，默认 3600 秒。
- 启动时总是清理输出目录中的 `.*.part` 临时文件；这些临时文件及设置 `storage.cleanup_orphan_files=true` 后删除的未登记 `comfy_file_*` 也先登记精确路径，删除失败按同一机制重试。`files.path`、待删表和一键清除清单中的路径均视为已知文件，不会因任务或文件索引已删除而被误判为未登记孤儿；默认只统计并告警未被上述记录覆盖的 `comfy_file_*`，不删除启用 SQLite 前的历史产物。
- 桌面“一键清除”只删除代理 stdout/stderr 当前文件及其 `.1` 备份、`client.log` 及其轮转备份、日志目录的 `diagnostic-*.json`、按生效配置解析的任务 SQLite/`-wal`/`-shm`，以及当前输出目录直属的 `comfy_file_*` 文件和 `.*.part` 临时文件；不递归删除目录，保留配置、客户端备份、启动记录及输出目录中的其他文件。删除前会把旧清单与本次扫描到的输出精确路径合并，原子写入 `state_db.clear-pending.json`，然后才删除 SQLite 和其他目标；清单只包含输出文件，不包含数据库、日志或启动记录。version 2 清单同时保存可信输出根目录，且每个路径必须是该目录内的直接子文件；代理启动及每次保留清理只重试通过校验的精确路径，不重新扫描扩大范围。数据库待删记录也必须解析到输出目录内，非法路径会保留且不删除。全部处理后删除清单；清单无法读取、版本/输出根不匹配或路径越界时 fail closed，不执行该清单中的删除并保留记录，需人工核对输出目录和 `<state_db>.clear-pending.json`。旧版 version 1 清单没有输出根，只有调用方显式提供并匹配当前输出目录时才可迁移，否则同样不删除。配置解析或进程安全检查失败时不删除任何内容；删除过程中部分失败会继续处理其他目标并明确报告，原运行代理仍会尝试重启。完整成功后清空控制台现有日志和最近任务，再记录本次结果，因此客户端日志可能随即重新创建。
- 输入图片/视频/音频 HTTP(S) 下载的重试、重定向和资产计量规则统一见第 5.3 节。

#### ComfyUI 调度、预检与执行预算

- 实例选择按 `ComfyUIInstancePool` 记录的活动任务数升序，负载相同时按 `8000 → 8001 → 8002 → 8000` 的轮询起点顺序；任务在预检通过并写入固定实例后 `acquire`，`process_task` 与 `recover_task` 结束时 `release`。实例选择成功后创建的 HTTP 客户端在素材下载、末帧提取、工作流渲染、提交、等待、失败和取消路径统一 `aclose`，活动计数只释放一次；释放采用向下取整，重复释放不会让计数低于 0。
- 启动时并行预检三个实例的全部生产模板，不阻塞云端透传和已提交任务恢复。任务选定实例后，必须在续片末帧提取、任何上传及 `/prompt` 前等待所选模板预检；失败时按轮询顺序尝试其他实例，全部失败才终止。提交后不跨实例转移，仅下述特定图像执行错误会在同一实例重新提交一次；恢复任务不重新预检或重新 POST。
- 同一实例的并发检查共享一次 `/object_info`。成功结果按 `comfyui.preflight_cache_seconds` 缓存（默认 300 秒）；失败不作成功缓存，失败退避按 `comfyui.preflight_failure_cache_seconds`（默认 10 秒）仅作用于整实例失败或对应模板失败，同实例其他已通过模板仍可使用自己的成功缓存。缓存过期后重新确认；模板读取或兼容性计算异常记为 `failed` 并返回明确错误，不停留在 `checking`。
- 预检 `passed` 只表示节点和字面量模型的静态兼容性通过，不证明显存、权重加载或实际执行一定成功。
- 单次 ComfyUI 执行总预算支持按任务类型覆盖：`comfyui.video_max_wait_seconds` 与 `comfyui.image_max_wait_seconds`；音频及其他未单独配置的类型回落到 `comfyui.max_wait_seconds`。`max_wait_seconds` 的代码缺省为 1800 秒，当前配置为 3600 秒，并显式设置视频 3600 秒、图片 900 秒。该预算也用于上述 tela 图片生成/编辑/高清和视频等待、下载。新任务在工作流渲染完成后、`/prompt` 提交前建立一份墙钟预算，覆盖提交、`/history`/`/queue` 结果轮询以及全部 `/view` 输出下载和重试退避；未知提交的只读对账使用独立窗口，不受这份旧 deadline 截断。Storyboard 父任务使用同一图片预算。
- 图片任务在原实例收到 history 执行失败，且错误摘要包含 `Fault failed: 2` 时，会使用同一渲染工作流和 `client_id` 在原实例额外重新提交一次；两次提交共用上述总执行 deadline，不增加预算。第二次 `/prompt` 前任务清空旧 `prompt_id` 并回到 `submitting`，因此此期间停止或重启后按无 prompt id 的提交未知任务处理，不会继续跟踪旧失败 prompt。该重试仅一次且不跨实例；视频、其他执行错误、提交未知、网络轮询、prompt 消失、总预算和输出下载错误均不自动重新 POST，恢复任务也不因此重新提交。Storyboard 父任务同样适用这次整张图重试。
- 多实例对账共享一个局部窗口，不逐实例重置。找到 prompt 后，若原执行预算尚未耗尽则沿用剩余时间；若已被对账窗口耗尽，则从命中时重新获得一份按任务类型计算的完整结果等待预算。重启恢复从恢复入口重新获得一次按任务 `kind` 计算的预算，覆盖已有 prompt 的存在性探测及后续轮询、下载；没有 prompt id 的多实例对账仍使用独立窗口，不持久化跨重启绝对 deadline。
- 输入资产下载/上传、实例预检和 FFmpeg 末帧提取不计入这份预算；异步网络等待受预算约束，但本地线程写盘、SQLite 等不可抢占操作不保证硬实时截止。

#### 健康状态、阶段指标与请求日志

- `/__proxy/health` 只读配置、进程/任务计数和内存预检缓存，不因健康请求触发 ComfyUI `/object_info` 或 tela `/health`、`/v1/models`，并返回项目根目录 `project_root`、生效的请求体、活动任务、图片、视频、音频、累计资产和输出限额摘要、各 ComfyUI 实例当前活动任务数 `instances`、tela 开关、各节点 `active`/`capacity`/`preflight`/`error` 快照及托管服务快照 `service`（`managed`、`enabled`、`mode`、`state`、`studio_active`、`root_dir`、`endpoint`、`pid`、`log_path`、`last_error` 等），以及进程内指标计数 `metrics`（`accepted`、`reused`、`rejected`、`request_rejected`、`completed`、`failed`、`instance_switches`）。`tela.service.state` 可为 `unconfigured`、`stopped`、`starting`、`ready`、`conflict` 或 `error`；`studio_active` 表示检测到 Tela-H3-Studio 正在监听本地端口。控制台通过仅回环且校验 `X-Proxy-Process-Token` 的 `POST /__proxy/tela/action`（`action` 为 `start`/`stop`/`restart`/`check`）启停或检查托管服务，`check` 返回 `/health` 与 `/v1/models` 校验结果；未配置根目录时返回 409。tela `preflight` 为 `unknown` 表示当前没有有效预检缓存，不代表节点离线；`failed` 时 `error` 保留缓存的错误摘要。`limits.max_cloud_concurrent_requests` 显示生效的云端透传并发上限，非正数表示不限制。`/__proxy/health` 返回的资源目录 `project_root`、稳定 `project_id`、安装实例 `instance_id`、数据目录 `data_dir`、监听 `pid`、`process_start_token`、`version`、`active_workers`、`inflight_requests`、`accepting_new` 和 `draining` 供控制台及 Design 适配器确认 8787 端口归属并观察停止排空状态，避免接管或停止其它代理；桌面兼容缺少新增字段的旧代理，不把字段缺失误判为异常。`active_workers` 包含执行/恢复 worker 及已调度但尚未启动的任务，除 `GET /__proxy/health` 外，HTTP 在途计数在最终响应 body 发送后结束，不包含响应后的后台生成；健康检查始终可用于排空状态观测，不会阻止空闲代理停止。`completed`/`failed` 在任务结束时按最终状态各计一次，重启恢复任务完成或失败同样计入。
- 本地任务按阶段记录耗时日志：`prepare`（实例选择/预检、续片末帧、输入下载上传与模板渲染）、`submit`（`/prompt`）、`reconcile`（提交结果未知后的只读对账）、`recovery_probe`（重启后已有 prompt 的存活探测）、`queue_execute`（history/queue 轮询至输出可下载）和 `output_download`（输出流下载及重试）。日志关联 `task_id`、`prompt_id`、`instance_url`，并记录 `duration_ms`、`outcome`、`recovered` 和 `initial_status`；成功、失败、取消均尽量记录，观察回调异常不覆盖任务结果。恢复任务只记录重启后实际执行的阶段，不回填重启前的准备或提交耗时。Storyboard 父任务的图片提交、轮询和下载与其他图片任务一样记录上述阶段；其未完成任务在重启后直接失败，因此不产生恢复续查阶段。
- `/__proxy/health` 的 `timings` 为上述六个阶段提供固定键的进程内聚合：`count`、`total_ms`、`avg_ms`、`max_ms`。耗时取整到毫秒后累计，进程重启即归零，不写入 SQLite，也不提供分位数或持久化性能历史。

#### 结构化请求日志

- 请求决策和 ComfyUI 调用使用结构化文本日志。`Design 接管`、`Design 复用`、`Design 本地查询`、`Design 本地文件信息`、`Design 本地文件下载`、`Design 云端转发` 和 `Design 拒绝` 记录 method、path、适用的 `task_id`、决策原因、状态和耗时；`ComfyUI API` 记录 `task_id`、实例、method、path、HTTP 状态、耗时和异常类型，可通过 `task_id` 与已有 `prompt_id` 日志关联。`/queue`、`/history` 和 `/history/{prompt_id}` 轮询日志为 DEBUG，普通 API 成功为 INFO，非轮询 HTTP/网络失败为 WARNING；`/view` 在收到响应头时记录，不代表整个文件已下载完成。
- Uvicorn access log 已关闭，HTTPX 自身日志保持 WARNING，避免重复记录每个请求及完整 URL。新增请求日志不记录 query、请求 payload、Authorization、资产内容或 data URL；Host/Origin 拒绝日志仅记录来源校验所需的 Host 和规范化 Origin，错误摘要会去除换行。桌面控制台将普通云端转发、文件下载、ComfyUI 调用和接管/复用分别显示为 `[透传]`、`[下载]`、`[ComfyUI]` 和 `[接收]`，拒绝与失败仍显示为 `[错误]`。history 执行错误会附带节点类型和异常类型；ComfyUI 返回 traceback 时，代理另记录截断后的末尾 12,000 字符。HTTPX 异常消息为空时，错误摘要保留异常类型（如 `ConnectTimeout`），不再只留下空冒号。

### 5.3 请求体与输入资产限制

| 配置项 / 限制来源 | 默认值 | 限制对象 |
| --- | --- | --- |
| `server.max_request_body_bytes` | `268435456`（256 MiB） | 每个进入代理的 HTTP 请求体 |
| `comfyui.max_image_bytes` | `33554432`（32 MiB） | 单张输入图片，含续片提取的首帧 |
| `comfyui.max_video_bytes` | `134217728`（128 MiB） | 单个输入视频，含续片源视频 |
| `comfyui.max_audio_bytes` | `33554432`（32 MiB） | 单个 H3 R2V 参考音频 |
| `comfyui.max_total_asset_bytes` | `201326592`（192 MiB） | 单个本地任务全部输入图片、视频、音频及续片首帧的解码后累计大小 |
| tela 编辑/高清固定限制 | `50331648`（48 MiB） | 进入 tela 前全部参考图的原始字节累计值；不计入 ComfyUI 上传资产 |
| tela 编辑/高清固定限制 | `67108864`（64 MiB） | 紧凑 JSON 编辑或高清请求体的序列化字节数；不是所有 tela 节点统一的服务端上限 |
| tela 视频固定限制 | `268435456`（256 MiB） | 紧凑 JSON 视频请求体的序列化字节数；超过时在提交前回退 ComfyUI，节点自身上限更小时仍可能拒绝 |
| `comfyui.max_output_bytes` | `536870912`（512 MiB） | 单个输出文件的声明及实际写入大小 |
| `comfyui.max_output_files` | `32` | 每个任务经类型筛选、去重后实际下载的目标输出文件数 |
| `comfyui.max_total_output_bytes` | `1073741824`（1 GiB） | 每个任务全部已成功下载目标输出的累计大小 |

#### 请求体

- 请求体中间件同时检查声明的 `Content-Length` 和实际读取字节数，覆盖分块传输及声明长度不实的情况；即使下游路由未读取请求体，也会在首个响应开始前继续读取并核验剩余分块。超过限制时返回 HTTP 413，响应包含 `base_resp.status_code=413`，不会创建本地 SQLite 任务。恰好等于上限的请求体可通过。

#### 输入资产

- 图片、视频和音频的 data URL 按 65,536 个 Base64 字符分块解码，HTTP(S) 资产使用流式读取，并同时检查声明长度和实际累计字节数；下载或解码内容逐块写入系统临时目录中的 `h3-input-*.part`，上传时由 HTTPX 直接读取该文件，不再构造完整输入 `bytearray` 或完整 multipart 内存副本。每次下载尝试使用独立临时文件，上传或末帧提取结束以及下载失败、重试、取消时都会关闭并删除对应文件。HTTP 错误详情最多读取 2,000 字节。各任务独立累计资产大小，比较均为 `>`，恰好等于单文件或累计上限时可通过。
- 输入 URL 不得包含用户名或密码；默认拒绝解析到私网、回环、链路本地等非全局地址，域名解析出的全部地址都会检查，每次重定向后的目标也重新校验。`comfyui.allowed_input_hosts` 非空时只允许列出的主机；默认允许 ComfyUI 自身地址对应的主机，可通过 `allow_comfyui_input_host: false` 关闭。只有明确设置 `allow_private_inputs: true` 才允许私有地址，适用于受信任的局域网素材源。以上检查不能防御 DNS 校验后实际连接阶段的重绑定，部署时仍应限制代理可访问的网络范围。
- ComfyUI API 错误响应以及输入/输出下载错误正文最多读取并保留 2,000 字节，达到上限后停止拉取并关闭流式响应；可重试的下载 HTTP 错误和网络异常有次数上限与退避，不会因超大错误正文长期占用连接。
- 输入资产超限时当前本地任务以明确错误进入 `failed`，超限资产不会上传，任务不会向 ComfyUI 发送 `/prompt`；不会自动重试或切换实例。累计限制在多个资产之间生效，不撤销此前已成功上传的资产。
- 续片源视频按视频限额下载到临时文件，末帧由异步 `extract_last_frame(source_path)` 让 FFmpeg 直接读取该文件；取消、超时或异常会终止并回收子进程。源视频在末帧提取结束后删除，随后上传的 PNG 首帧使用独立临时文件；源视频和 PNG 首帧计入同一任务客户端的累计资产。控制视频继续使用现有 `/upload/image` multipart 协议，但通过独立的 `upload_video()` 应用视频限额。
- 参考音频通过独立的 `upload_audio()` 应用音频限额，复用 ComfyUI `/upload/image`，multipart 字段仍为 `image`。HTTP(S) 和 data URL 的 MIME 允许空类型、`audio/*`、`application/octet-stream`、`binary/octet-stream`，拒绝 HTML、JSON、图片和视频等类型；代理不转码，也不校验或生成参考音色。

#### 输出文件

- ComfyUI 输出同时受上表的单文件、任务文件数和任务累计字节限制。文件数在 `/view` 前按去重后的候选描述符检查；声明的 `Content-Length` 和分块实际写入量都会与单文件上限及任务累计剩余额度比较，比较均为 `>`，恰好等于上限可通过。累计值按已成功下载的最终文件大小计算，失败尝试的半成品不计入，但会立即删除；任一输出超限或后续事务失败时，本次已下载文件也会清理，不登记文件记录。
- `/view` 输出下载在该请求上单独启用 HTTPX 自动重定向：带有效 `Location` 的 301、302、303、307、308 会跟随到目标，按最终响应检查状态码、声明及实际大小并分块写入，媒体类型仅记录到文件索引，重定向响应正文不会作为最终输出。该设置未全局启用，不改变输入资产下载或官方云端透传。
- 渲染后的工作流中带 `filename_prefix` 的保存节点（如 `SaveImage`）会在提交前改为 `<模板原前缀>_<task_id>`，故事板再追加 `-storyboard`。多台 ComfyUI 共享输出目录且保存计数器按实例递增时，不加任务标识的同名文件会互相覆盖并让 `/view` 取到其他任务的产物；该改动只影响 ComfyUI 侧文件名，输出内容、下载命名和文件索引不变。

#### 下载重试与重定向

- 输出下载重试由 `comfyui.output_download_retries`（默认 `2`，即额外两次）和 `comfyui.output_download_retry_backoff_seconds`（默认 `0.5`）控制，按单个输出文件对 HTTPX 请求错误（含网络和重定向协议错误）和 5xx 做线性退避重试，等待依次为 0.5、1.0 秒；4xx、大小超限、本地写入错误和取消不重试。重试与退避均消耗第 5.2 节的同一任务总预算。
- 输入资产的重定向仅在输入下载 `_fetch` 内处理：跟随 HTTP 301、302、303、307、308，固定最多 5 跳；相对 `Location` 按当前响应 URL 解析，目标仍必须是带网络地址的 HTTP(S) URL。缺少 `Location`、目标 scheme 不受支持、其他 3xx 或超过跳数上限均立即失败且不进入下载重试，重定向响应体不会被当作图片、视频或音频资产。网络错误或 5xx 按 `comfyui.input_download_retries`（默认额外 2 次）和 `comfyui.input_download_retry_backoff_seconds`（默认 0.5 秒，线性退避）重试，每次都从原始 URL 开始；4xx 立即失败。最终成功响应仍执行声明长度、实际长度、单文件和任务累计大小检查，半成品内容会被丢弃，只有最终成功内容才计入累计资产。未全局启用 HTTPX 自动重定向，官方云端透传不因此改变。

### 5.4 运行路径与配置覆盖

#### 配置文件与存储路径

- **源码模式**：默认读取项目 [config.yaml](config.yaml)，再深度合并项目根目录的可选 `config.user.yaml`；相对模板和存储路径均以主配置文件目录为基准；控制台日志写入项目 `logs/`，打开生成目录时读取实际 `storage.output_dir`。
- **打包模式**：只读应用资源与可写用户数据分离。默认加载应用内 `config.yaml`，再深度合并用户数据目录中的可选 `config.user.yaml`；相对存储路径以用户数据目录为基准。
- **用户数据目录**：Windows 为 `%LOCALAPPDATA%\MiniMaxDesignLocalProxy`，macOS 为 `~/Library/Application Support/MiniMaxDesignLocalProxy`。未显式指定主配置时，默认用户覆盖文件位于运行时数据目录；源码模式默认即项目根目录，设置 `H3_PROXY_DATA_DIR` 后改到该目录。
- **诊断覆盖**：`H3_PROXY_CONFIG`、`H3_PROXY_USER_CONFIG` 和 `H3_PROXY_DATA_DIR` 可显式覆盖路径。只设置 `H3_PROXY_CONFIG` 时不自动合并默认 `config.user.yaml`，避免测试或诊断读取个人覆盖；需要独立覆盖层时同时设置 `H3_PROXY_USER_CONFIG`，其优先级高于默认路径。显式指定主配置时，相对存储仍以主配置目录为基准。

#### 未知配置键提醒

启动读取配置时，会分别检查基础配置和用户覆盖中的顶层键、`comfyui` / `cloud` / `server` / `storage` / `desktop` / `tela` 固定键，以及工作流 spec 的保留键。发现未知键时输出 WARNING，标明配置来源、文件和点分路径，但不打印配置值，也不会拒绝启动、删除键或改变深度合并与默认值。provider、mode 等选择名称，以及 `bindings`、`optional_inputs`、`optional_nodes`、`value_maps`、`resolution_megapixels` 内部的自定义名称不按键名白名单检查。

#### 数据迁移与打包运行边界

- Windows `onedir` 和 macOS `.app` 首轮使用时均不自动迁移源码模式的配置、SQLite、任务或生成结果；活动任务不得迁移或静默中断。
