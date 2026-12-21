# MiniMax Design 与 ComfyUI 能力调研及代理对照

> **适用范围**：MiniMax Design 端与 ComfyUI 端的协议调研结论，以及四类模型能力与本地代理的对照结论。本地执行后端仅为 ComfyUI；当前路由、开关与请求边界以 [README](../README.md) 为准；真实样本范围、效果与未验证项统一见 [VERIFICATION](../VERIFICATION.md) 及 Windows/macOS 分册，本文不重复。
> **核对日期**：2026-12-21。  
> **文档边界**：能力对照表只写结论；第二章起保留仍有参考价值的协议、入口和候选模板调研。真实生成、部署验收与未验证项统一维护在 [VERIFICATION](../VERIFICATION.md) 及 Windows/macOS 分册，本文只保留链接。当前路由、工作流和运行行为以 [README](../README.md) 为准；本地官方参考件清单以[官方模板基准库总览](../_ref_官方模板/官方模板基准库总览.md)为准。



## 一、四类能力与代理对照

文本走 Ark，图片主生成走 H3 Image，专用图片工具分别使用 Qwen、SeedVR2、BiRefNet 等工作流，视频按内容使用标准 H3 模板（按业务拆分，一种业务一个模板），音乐仅接管 Music-3.0 的已知生成形态。统一能力目录中的 H3 Max、首末帧、多参考视频、视频增强/擦字幕、语音隔离和媒体转写等，不能由“主业务已接管”推定为均已支持。Ark 链路不属于本仓库代理。

[查看 SVG 原图](topic-minimax-design-capability-map.svg)

![MiniMax Design 四类模型能力与本地代理关系图](topic-minimax-design-capability-map.svg)

下表按 2026-12-12 统一能力目录归并，列出每个 Design 能力在 ComfyUI 本地代理中的覆盖范围；“命中通用路由”只表示请求可能进入现有 H3 模板，不表示该能力的全部参数、输出语义和模型差异已经适配。准确的路径、provider、开关和兜底规则以 [README](../README.md#二请求接管规则) 为准，图片工具的路由与开关另见 [README 图片工具路由](../README.md#21-minimax-design-图片工具路由)。

表中“ComfyUI 本地代理”列使用状态标记：✅ 已代理、🟡 部分代理、⛔ 未代理、❓ 待核实；写明执行器/工作流与模型、进入条件或覆盖范围、开关与缺省值。“兜底与边界”只写未命中的去向、效果短语与共同限制。表内只写能力结论与路由边界；真实样本范围、效果分布与未验证项统一见 [VERIFICATION](../VERIFICATION.md) 及平台分册，不在表中展开。验收口径见 [AGENTS.md](../AGENTS.md#25-验收口径)：当前代码与生产配置下的单元测试、协议回归、模板渲染和模拟链路均可作为验收证据。

| MiniMax Design 能力 | ComfyUI 本地代理 | 兜底与边界 |
| --- | --- | --- |
| **图片主模型**：H3 Image、H3 Image Highspeed、Design Image、Seedream、悠船等模型目录条目 | ✅ 普通 `minimax` 文生图：`provider=minimax` 的无参考图请求进入 H3 Image T2I；不读 `model`，H3 Image、H3 Image Highspeed、Design Image 共用同一模板；无独立开关 | 目录中其他模型不进入 H3 主生成：Seedream 仅已知重绘/擦除、Nano Banana 仅已知扩图走专用本地链路，其余模型与形态走云端 |
| **图片编辑**：单图与多图编辑 | ✅ H3 Image Edit：`provider=minimax` 且带参考图，支持 1–16 张；无独立开关 | 更多参考图、未知参数或非白名单形态走云端，不承诺等价支持 |
| **Redraw（重绘）**：Seedream V2 重绘 | ✅ Qwen-Image-Edit-2511 局部重绘：Seedream 白名单（`model=doubao-seedream-5-0-pro-260628`、1–2 图、有效 bbox、非固定擦除前缀）；`desktop.redraw_local` 默认开启，关闭或未命中走云端 | （效果良好）框外保持不变，复杂区域仍有模型质量波动；任务失败不切换其他模板或引擎 |
| **Erase（擦除）**：Seedream V2 擦除、多 bbox | ✅ Qwen-Image-Edit-2511 擦除：Seedream 白名单（同一 `model`、恰好 1 图、固定擦除前缀、1–100 个有效 bbox），多框取并集后只合成框选区域；`desktop.erase_local` 默认开启，关闭或未命中走云端 | （效果需优化）大目标通常有效，小物体或高对比边界易出现平色块；任务失败不切换其他模板或引擎 |
| **360° 全景**：2:1 全景、有/无参考图 | ✅ 已知 2:1 全景白名单（`gpt-image-2`、`n=1`、全景提示词、0 或 1 张 data URL 参考图）：有参考图优先 Qwen-Image-2.1 全景 LoRA + SeedVR2 放大，参考图非 data URL 或预处理失败时改走 H3 Image Edit，空闲实例预检失败时也改出 H3 版本（带参考图的全景任务只由 ComfyUI 执行）；无参考图 H3 Image T2I；`desktop.panorama_local` 默认开启，关闭或未命中走云端 | 输出下载后混合左右接缝；多参考图、非 2:1 和未知参数走云端；本地任务执行失败不自动改云端或 H3 |
| **Outpaint（扩图）**：Nano Banana V1 扩图 | ✅ 已知 Nano Banana V1 扩图白名单且 `desktop.outpaint_local` 开启：单画布图且 `org_input` 非空时优先走 Qwen-Image-Edit-2511 指令式扩图，几何不可恢复、扩图模板不适用或空闲实例预检失败时改出 H3 Image 默认编辑版本（非 H3 分支实例全忙直接失败）；其他已放行形态（如多张 `image_paths` 或缺少非空 `org_input`）直接走 H3 Image 默认编辑工作流，由空闲 ComfyUI 执行，实例全忙或不可用时任务失败 | （效果一般）重绘原图区，不保证原图像素不变；提交前几何预检或素材读取失败改走 H3 编辑（不再走云端），任务创建后的准备失败标记失败且不切换引擎 |
| **Super resolution（图片高清）**：目标宽高或倍数高清 | ✅ SeedVR2 放大：`desktop.enhance_local` 开启且缩放参数有效时创建本地任务，默认由空闲 ComfyUI 执行 | 缺失或无效缩放参数在入口走云端；仅图片，不含视频 enhance |
| **Remove background（去背景）**：已知单图去背景 | ✅ BiRefNet V2：非空单数 `image_path`，路由转为单图；`desktop.remove_background_local` 默认开启，关闭后直接透传云端 | 缺失或无效 `image_path`、多图或未映射参数走云端；发丝、透明物体和复杂背景的质量分布仍需抽样 |
| **Layer decompose（图层拆分）**：单图多层拆分 | ✅ Qwen-Image-Layered：已知单图形态（`size=auto`、`output_format=png`、`optimize_mode=standard`、`watermark=false`），`layers` 默认 2、可指定 1–16；`desktop.layer_local` 默认开启，关闭后透传云端 | 基底图不计入层数；其他参数形态及旧版路径走云端 |
| **Multi-shot（多角度）**：Vibe Multi-Shot | ✅ 固定 DAG `522773312714575872`：自动优先使用 Qwen-2511 + 多角度 LoRA，仅模板不适用或空闲 ComfyUI 实例预检失败时改出 H3 提示词近似版本；H3 版本由空闲 ComfyUI 执行，实例全忙或不可用时任务失败；Qwen 分支实例全忙直接失败；`desktop.multi_shot_local` 默认开启，关闭后新提交转发官方 Vibe | （效果一般）只接管该固定 DAG；角度、景别由提示词近似，不保证精确机位、透视和遮挡 |
| **Storyboard（故事板／多宫格）**：Vibe Storyboard 单张多格 | ✅ 固定 DAG `508770976364388360`：H3 多格工作流一次生成整张分镜；`desktop.storyboard_local` 默认开启，关闭后转发官方 Vibe | （效果良好）支持 1–5 行、1–5 列且总格数至少 2，开启后不合法请求返回 Vibe 参数错误；`2×2`–`5×5` 为已抽样范围，不是支持边界；句子少于格数时尾部可能重复构图 |
| **Relight（重打光）**：Vibe Relight | ✅ 固定 DAG `510954878823452675`：单张参考图时自动优先使用 Qwen-Image-2509 + Relight LoRA；带 `reference_img` 的两图请求直接使用 H3 参数式提示词版本，单图仅模板不适用或空闲 ComfyUI 实例预检失败时改出 H3 版本；H3 版本由空闲 ComfyUI 执行，实例全忙或不可用时任务失败；Qwen-2509 分支实例全忙直接失败；`desktop.relight_local` 默认开启，关闭后新提交转发官方 Vibe | （效果需优化）灯参数只转成提示词，不保证物理正确的方向、阴影和材质响应 |
| **视频主链路**：T2V、首帧 I2V、R2V、多帧参考、控制视频、参考视频、首末帧、续片 | ✅ 标准 H3 业务模板：T2V、首帧 I2V、首末帧、R2V（1–9 张参考图、0–3 路独立音频）、固定四帧、控制视频、参考视频（1–3 路）、续片，按请求内容选择；一种业务一个模板，无独立开关 | 不做等价接管；请求按内容选标准 H3 模板由 ComfyUI 执行，实例全忙或不可用时任务失败；真实样本范围与未验证项见 [VERIFICATION](../VERIFICATION.md) |
| **首末帧与扩展参考视频**：首末帧、最多 3 个参考视频及组合媒体 | ✅ 首末帧 `image_to_video_first_last` 支持 `first_frame_image`/`last_frame_image` 单独或同时；参考视频 `reference_video_to_video` 支持 1–3 路（`auto` 下 1 路走控制视频、2–3 路走参考视频，可显式指定）；首帧单图仍走 `image_to_video` | 控制视频不能视为多参考视频；参考视频不能与首帧或参考图片同时提供；普通图片/音频 R2V 不受参考视频排除影响 |
| **视频模型**：标准 H3、H3 Max、Wan、Kling 等 | ✅ 普通 `minimax_v3` 视频：不读 `model`，H3 Max、Wan、Kling 等请求均按请求内容选标准 H3 模板；无独立开关 | 模型级参数不映射，同名模型效果不等价 |
| **视频工具**：视频 Enhance、H3 Super Resolution、Erase subtitles | ⛔ 未接入：无专用路由、工作流与输出协议转换 | 不能与图片高清接口混用，图片 upscaler 不扩展到视频 |
| **音乐**：Music-3.0、Eleven Music V2 等 | 🟡 仅 Music-3.0 已知生成形态：`model` 经规范化后为 `music-3.0`，且为器乐或带非空 `lyrics` 的人声；含 `audio_url` / `reference_audios` 的请求不接管 | Eleven Music V2 等其他模型、无歌词人声和歌词生成接口走云端 |
| **语音**：Speech、Seed Audio、Voice Isolator、声音克隆等 | ❓ 入口待核实：无本地 TTS、克隆或人声隔离工作流 | 未命中本地规则时按现有转发逻辑处理，新统一入口路径尚未逐项确认 |
| **媒体同步**：`edit_media:transcribe`、歌词/字幕和语言选择 | ❓ 入口待核实：无本地转写工作流 | 实际请求、时间轴、字幕格式和回写协议尚未确认；未命中本地规则时按现有转发边界处理 |

不经过本地代理的能力单列如下：

- **文本**：Agent、LLM，M3、K3 等。🔵 Ark 直连，使用 Design 原生第三方接入，不经过 FastAPI 或 ComfyUI。
- **图片画布操作**：裁剪、旋转、翻转等。🖥️ Design 本地操作，无需代理或 ComfyUI。

最小建设范围：

1. 保留 Ark 文本、`provider=minimax` 的 H3 图片主生成、标准 H3 视频业务模板和 Music-3.0 已知白名单。视觉主生成不新增同名模型路线；未命中专用工具或主生成放行规则的请求继续云端，不把能力目录中的新条目视为接管承诺。
2. 不为 H3 Max、Wan、Kling 等新增专用视频模型路线；旧 endpoint 收到这些模型请求时仍按标准 H3 内容模板近似执行。首末帧与参考视频已按单一业务模板接入（见 README 路由与绑定）；新增业务时新建独立模板，不改现有模板，不使用动态节点。
3. 图片专用工具、多角度、Storyboard、重打光、全景和图层拆分均已有本地路径及默认开启的接管开关；剩余工作是效果、参数覆盖、并发和长稳等质量边界，不把模型质量波动等同于路由未接入。
4. TTS、声音克隆、语音隔离、媒体转写和视频增强暂不建设；新入口先确认实际协议，未命中本地规则时继续按现有逻辑转发。

ComfyUI 模板索引中的候选仅表示工作流条目存在，不代表符合 [README 设计原则](../README.md#一程序职责)，也不代表节点、权重和输入输出协议已经就绪。详细验收边界见 [VERIFICATION 未验证项](../VERIFICATION.md#未验证)。

Design 积分、开放平台按量价格与本地硬件成本是三套独立计费体系，本地接管不等于 Design 云端账户零扣分。Design 客户端会在提交生成任务前调用 `POST /api/v1/credit/calculate-cost` 做余额前置校验，余额为 0 时任务会被官方网关的计费门槛拦在 `waiting_user`，不会进入本地代理；本代理因此在兜底路由本地把该报价请求归零（返回 `{"estimated_credits": 0}`），让已接管的本地生成在额度为 0 时仍可提交。除该报价接口外，网关 `price()` 对命中内置 `IMAGE_DAG_CREDIT_ESTIMATES` 的 capability（`generate_image:multi_shot` 60、`generate_image:relight` 60、`generate_image:storyboard` 50）直接采用固定估价、不调用本地 `calculate-cost`；零余额时仍会因 `BILLING_INSUFFICIENT` 被拦在 `waiting_user`，不会进入 DAG 提交，因此 `cloud_gateway_env_v1` 补丁同时把该估价表整体归零（详见 [README 网关适配](../README.md#design-客户端启动与网关适配)）。`GET /api/v1/credit/balance` 等余额接口仍真实透传云端，查看余额仍反映真实账户状态；该归零只用于解除客户端前置拦截，不代表云端免费或官方计费被修改。界面展示名不等于已取得 API 路径或本地工作流；模板索引收录不等于节点、依赖和权重已安装。

## 二、MiniMax Design 端调研

### 2026-12-12 统一能力注册表与提交协议复核

- 本机安装版本仍为 Windows `4.0.22.184`，没有发现或安装更新的客户端二进制；以下是对运行中网关统一能力目录和服务端参数契约的取证，不代表已核验更高版本客户端。
- 从运行中 Design 的 `GET http://127.0.0.1:8001/api/v3/capabilities` 取得 HTTP 200 快照，共 **64 项**。该接口是统一能力注册与参数 schema，不是实际出站路由表，也不代表当前账户可提交、已计费或本地权重已安装。

| operation | 总数 | Design 内置 `localWorkflow` |
| --- | ---: | ---: |
| `generate_image` | 33 | 13 |
| `generate_video` | 24 | 15 |
| `generate_speech` | 3 | 0 |
| `generate_music` | 3 | 1 |
| `edit_media` | 1 | 0 |
| **合计** | **64** | **29** |

- 35 项非本地条目包括 11 个图片模型、9 个图片工具、6 个视频模型、3 个视频工具、3 个语音能力、Music-3.0 与 Eleven Music V2，以及 1 个同步转写。图片模型 ID 为 `MiniMax-H3-Image`、`MiniMax-H3-Image-Highspeed`、`gpt-image-2.6-sunburst/flare`、`gpt-image-2.5-sunburst/flare`、`gpt-image-2`、`nano_banana_2_flash`、`nano_banana_2`、`doubao-seedream-5-0-pro-260628`、`midjourney-8.2`；目录声明的输出参数只是契约，不代表代理已具备对应输出能力。
- 29 个内置本地条目为 15 个 H3 视频工作流、13 个图片工作流和 1 个 Music3 工作流。H3 部分由轻量/满血、官方超清及扩写、fal realism LoRA 等组合，各含 T2V、首尾帧 I2V、多参考 R2V；图片部分含 SD1.5 测试、8 个 Qwen Image 2.1/Turbo/BF16 条目和 4 个 H3 Image/BF16 条目。**全部为 `installed=false`、`selectable=false`、`readiness=missing`**，只能记为目录出现，不能记为 Design 本地生成已可用。
- Design 自己的本地 ComfyUI 运行时使用 `127.0.0.1:18188`、独立插件/Python 环境及 `/api/comfyui/*`；本仓库代理使用 `8787` 和外部 ComfyUI 三实例。两者目前没有自动发现、安装或工作流共享关系，上述 `localWorkflow` 的缺失状态也不能用来判断外部三实例的节点和权重。

新版渲染层和网关还可见 `/api/generate/video/submit`、`/api/generate/image/submit`、`/api/generate/music/submit` 等统一生成入口；但网关内 MiniMax H3 adapter 仍向本代理暴露旧版 `/api/v1/video/minimax-v3/generate` 和 `/continuation/generate`。因此不能仅凭新入口名称断定旧路由已失效，也不能把每个能力 ID 直接映射到某个旧 provider URL。2026-12-17 对 4.0.22.184 真实 GUI 的 12 个图片生成/编辑提交做了出站抓包，全部仍走旧路由，未观察到统一新入口或 `capability_id`（见[全量出站协议复核](#2026-12-17-design-4022-图片工具全量出站协议复核)）。本仓库当前实现见 [README 请求接管规则](../README.md#二请求接管规则)。

#### H3 与 H3 Max 的目录契约

|  |  |  |
| --- | --- | --- |
- 标准 H3：`mode=reference|first-last-frame`，默认 `reference`；`resolution=768p|2k`，默认 `2k`；`audio` 默认 true；`duration=4..15`，默认 5；比例包括 `adaptive`、`16:9`、`4:3`、`1:1`、`3:4`、`9:16`、`21:9`，默认 `adaptive`。
- 标准 H3 reference 最多 15 个媒体：9 图、3 视频、3 音频，`videoAudio=3`。视频和音频均要求 2–15 秒、各自总时长最多 15 秒；视频最大 50 MiB，音频最大 15 MiB，音频扩展名 `.mp3/.wav`。目录还声明视频 FPS 23.5–60.5、素材尺寸和比例限制。标准 H3 续写是在 `reference` 模式传一个源视频并描述后续动作，不等同于独立的 `/continuation/generate` 路径。
- `first-last-frame` 最多 2 图、`lastFrameOnly=true`，按顺序绑定开场帧和可选结束帧，不能混合其他媒体；使用源帧比例，固定比例会被拒绝。Design 本地 H3 I2V 条目的说明明确第一张是开场帧、第二张是结束帧，并可用 `null` 表示空开场帧；因此单图或空首帧的实际序列化仍需抓包确认，不能简单假定首帧必需。
|  |  |  |
| --- | --- | --- |
- H3 Max 另有 `text-to-video` 模式；`resolution=480p|768p`，默认 `480p`；时长 5–15；`prompt_expansion_mode=disabled|balanced|quality`。reference 至少需要 1 个图或视频，音频不能脱离视觉输入；text-to-video 要求固定比例。不能把这些字段和限制直接并入标准 H3 spec。
- 网关静态 payload 已直接核对：普通 H3 生成写 `model`、`prompt`、`generate_audio`（H3 Max 系列除外）、`ratio`、`duration`、`resolution`；首末帧写 `first_frame_image`、`last_frame_image`；多参考写 `reference_images`、`reference_videos`、`reference_video_durations_ms`、`reference_audios`；H3 Max 还可写 `prompt_expansion_mode`。视频续写另有 `videoContinuationPath`，提交 `model`、`prompt`、`video_url`、`duration` 等字段及独立约束。

当前 `WorkflowManager` 的选择和绑定仍以 T2V、首帧 I2V、R2V、恰好四图 multiframe、控制视频和 continuation 为准。`_populate_media_context()` 会建立 `reference_video_1..N`，但生产配置只有控制视频的 `174.inputs.file` 一个槽位，超过一个视频会报错；它不是上述最多三个参考视频的完整实现。`last_frame_image` 会保留在上下文里，但生产首帧 I2V 没有尾帧绑定。路由层也没有按 `model` 排除 H3 Max，因此“到达旧 endpoint 后进入标准 H3 spec”与“H3 Max 实际走该 endpoint”必须分开表述；按[验收口径](../AGENTS.md#25-验收口径)，H3 Max 的真实出站路径不验证，本地只保证到达后按请求内容选标准 H3 模板。

#### 图片、视频和同步工具的新增参数

| 能力 ID | 目录声明与已知真实请求的差异 |
| --- | --- |
| `generate_image:redraw` | 目录声明 `resolution=1k/2k/4k` 和 `aspectRatio`，但已知最终请求把 bbox 写进 `prompt`、尺寸由 `size` 控制，没有顶层 bbox 字段；代理重绘 spec 不读取分辨率，也不套用通用 Edit 的比例裁剪/pad |
| `generate_image:erase` | 目录把 `bboxes` 列为必填（归一化 0..1000，`x1<x2`、`y1<y2`），已知旧 V2 请求只在固定提示词中写入 `<bbox>`，没有顶层字段；代理按固定前缀识别 |
| `generate_image:outpaint` | 目录声明 1–2 图和 `aspectRatio`，旧 V1 请求实际以烘焙画布图加 `org_input` 表达几何，`aspect_ratio` 取源图/最近预设比例；2026-12-17 4.0.22 真实 GUI 抓包仍为该 V1 形态，统一新入口的 payload 未被触发 |
| `generate_image:super_resolution` | 目录只声明 `targetWidth/targetHeight`（1–8192），代理另接受 `multiple` |
| `generate_image:remove_background` / `layer_decompose` | 各 1 图；分别需要 alpha 抠图和多图层输出协议 |
| `generate_image:multi_shot` | 目录声明 1 图和水平角、垂直角、`zoom`；已知 DAG 只接收这三个字符串参数，没有自由提示词、预设 ID 或 seed |
| `generate_image:storyboard` | 目录声明 1–4 图和 `grid_setting`、`cell_ratio`；已知 DAG 只接受白名单网格，完成结果是一张总图而非逐格列表 |
| `generate_image:relight` | 目录要求恰好 2 图（原图与灯光参考）；已知 DAG 的 `light1..3` 是 JSON 字符串，`effect` 不枚举 |
| `generate_video:enhance` | 1 视频，必需 `resolution=720p/1080p/2k/4k`、`fps=30/60`；与图片增强是不同能力，未接管 |
| `generate_video:h3_super_resolution` | 1 视频；未接管，未确认其与 enhance 的实际上游差异 |
| `generate_video:erase_subtitle` | 1 视频，`mode=Subtitle/Text`；Subtitle 自动检测且不需要区域，Text 需要归一化 0..1 的 `regions`；未接管 |
| `generate_speech:voice_isolation` | 目录声明 1 个音频；未接管，不要与视频音轨分离混为一谈 |
| `edit_media:transcribe` | 必需 `mode=lyrics/subtitle`、`language=auto/zh/en/other`，1 个音频或视频；subtitle 返回 SRT 文本，lyrics 返回带时间轴歌词；未接管 |

本次快照没有出现 `generate_image:panorama` 或音乐封面能力 ID，但旧路由扫描仍可见 `/api/v1/audio/music/cover/generate`、`/api/v2/audio/music/cover/generate` 等字符串，匿名动态模型目录也曾出现音乐封面。因此只能写“未出现在本次统一注册表快照”，不能写“入口已删除”。

### 2026-12-17 Design 4.0.22 图片工具全量出站协议复核

- 以 Windows `MiniMax Design 4.0.22.184` 真实 GUI 在记录代理前运行：新建独立项目并导入单张 1024×768 合成图，逐一触发 12 类图片工具；目标生成请求只记录不转发，轮询本地返回失败。请求脱敏样本与证据见[Windows 核验记录](../VERIFICATION-WINDOWS.md#design-4022-图片工具全量出站协议复核2026-12-17)和[归档说明](../docs/assets/evidence/design-image-capture-20261217/evidence-notes.json)。
- **统一新入口未出现**：12 个提交全部命中本仓库已接管的旧路由，无 `/api/generate/image/submit`、无 `capability_id`、无顶层 `bboxes`/`operation`。
- 新增/确认的运行时字段：① 重绘/擦除仍共用 `POST /api/v2/image/seedream/generate`，模型 `doubao-seedream-5-0-pro-260628`，分别以 `prompt` 内 `<bbox>` 和固定擦除前缀“请编辑图1，仅擦除 … 区域，并用周围环境自然补全。区域外内容保持不变。”区分；② 扩图为 `nano_banana_2`，固定 1304 字符提示词哈希与 2026-12-12 一致，`image_paths` 为烘焙画布 data URL、`org_input` 为原图 data URL、`aspect_ratio=4:3`、`resolution=2K`；③ 多角度固定 DAG `522773312714575872`，`inputs` 仅 `image_url`、`horizontal_angle`、`vertical_angle`、`zoom`（字符串），`asset_keys=[]`；④ 重打光固定 DAG `510954878823452675` 取得首个真实 GUI 样本，`inputs` 含 `input_img`、`reference_img`、`light1..3`（JSON 字符串）、`background`、`effect`、`user_intent`，`asset_keys=["relight_image_v4"]`；⑤ 故事板固定 DAG `508770976364388360`，`grid_setting` 为 JSON 字符串，选图触发时先上传并填入 `reference_image_1`，其余 `reference_image_2..4` 为空字符串；⑥ 全景 `POST /api/v2/image/openai/generate` 自动在用户提示词前加 360° 等距柱状固定前缀，带 1 张原图 data URL 参考，`model=gpt-image-2`、`size=2880x1440`、`quality=low`、`n=1`；⑦ 高清 2K 为 `target_width=2048`、`target_height=1536`（源图 1024×768）；⑧ 去背景为 `POST /api/v2/image/remove-background/generate`，仅 `{image_path: 原图 data URL}`；⑨ 图层拆分为 `POST /api/v1/image/seedream/layer-decompose`，字段 `image`（CDN）、`prompt`、`size=auto`、`output_format=png`、`optimize_mode=standard`、`watermark=false`；⑩ H3 图片编辑经对话代理时先改写提示词再走 `POST /api/v2/image/minimax/generate`，`image_paths` 为 CDN URL，`prompt` 为自然语言长描述而非 `<Picture N>` 标签。
- 范围限制：每类仅 1 个默认参数样本；高清仅 2K、多宫格仅 3×3、多角度/重打光仅默认值、扩图仅原始比例 1x 2K；目标响应均为本地模拟失败，无真实云端生成、回写、画质或计费结论。抓包结论仅覆盖 4.0.22.184。本机随后已自然升级至 4.0.24.187；对 4.0.24 `main.js` 的只读静态比对仍可见 4.0.22 抓包涉及的旧路由端点字面量，并新增 `happywan`/`happywan-prime` 模型条目，但未重跑真实 GUI 全量出站抓包，因此不能据此认定实际入口未变或统一新入口已切换，新增模型也不代表已接入。

### 2026-12-12 重绘、擦除与扩图协议及本地边界

- Seedream 静态 `buildSeedreamBody` 与一次 Windows 真实重绘运行记录交叉表明：`POST /api/v2/image/seedream/generate` 的最终 JSON 使用 `model`（已知样本为 `doubao-seedream-5-0-pro-260628`）、`image_paths`、`aspect_ratio`、`size` 和 `prompt`；没有独立的 `operation`、`capability_id` 或顶层 `bboxes`。`<bbox>x1 y1 x2 y2</bbox>` 已进入提示词，坐标为归一化 0..1000，并要求 `x1<x2`、`y1<y2`。真实样本、任务 ID 和证据边界见 [Windows 核验记录](../VERIFICATION-WINDOWS.md#seedream-重绘与-nano-扩图协议核对2026-12-12)。
- 擦除使用固定提示词：单框以“请编辑图1，仅擦除”开头；多框同样以该前缀开头并列出多个 `<bbox>`，要求仅修改这些区域、区域外保持不变。当前重绘白名单要求模型、1–2 张图、有效 bbox 且非该固定擦除前缀，并选择独立的 `seedream_redraw`；擦除白名单另行要求同一模型、恰好 1 张图、固定前缀及 1–100 个有效框，并选择独立的 `seedream_erase`。这是已知客户端协议的内容识别，不是 UI 来源证明，也不覆盖未来版本的新提示词。未命中时安全回退云端，具体校验和输入映射以 [README](../README.md#21-minimax-design-图片工具路由) 为准。
- Nano Banana 扩图的已知主链是 `POST /api/v1/image/nano_banana/generate`：`model_name=nano_banana_2`、非空 `image_paths`、`aspect_ratio`、`resolution` 和固定长提示词，4.0.22 安装中的提示词哈希与代理白名单一致。客户端同步等待并读取顶层非空 `image_url`，不是 V2 任务 ID 加轮询，因此代理本地等待后补回该字段。渲染层在确认时由归一化画布矩形计算 `targetWidth`、`targetHeight`、`offsetX`、`offsetY`，用 `compositeOutpaintCanvas()` 生成白色画布并按偏移绘制原图，导出 `outpaint-input.png` 后放在引用首位；网关 `submitCloud()` 提交 `image_paths`（仅烘焙画布图）、可选 `org_input`（原图，准备失败只记日志并省略）、`aspect_ratio` 和 `resolution`，没有独立的方向、偏移或缩放字段，`aspect_ratio` 由 `snapAspectRatio()` 吸附到最近预设。以上为静态代码路径，不是运行时 HAR；文件摘要和调用链证据见 [Windows 核验记录](../VERIFICATION-WINDOWS.md#seedream-重绘与-nano-扩图协议核对2026-12-12)。
- 重绘与擦除共用 `workflows/api_image_qwen_edit_2511_inpaint.json`：代理把 bbox 转为原图尺寸 mask 和框内涂黑画布，Qwen-Image-Edit-2511 整图重绘后只合成框选区域。当前节点和输入规则见 [README](../README.md#31-实际模板)，真实抽样和质量限制见 [Windows 核验记录](../VERIFICATION-WINDOWS.md)。
- 多个 bbox 当前取 mask 并集并共用同一段全局指令，不等价于逐框绑定不同重绘指令。擦除固定指令要求移除框内物体并延续周围背景，禁止纯色块与轮廓残影；同底图对照见 Windows 核验记录中的现行擦除抽样。
- Nano 扩图仅对单图画布和非空 `org_input` 恢复原图位置/尺寸并判定扩展方向；任务创建前的几何恢复或素材读取失败可转发云端，任务创建后的准备失败则将任务标记失败。Qwen-2511 指令式整图重绘的白边填充与接缝较自然，但原图区不保像素，并有 1 MP 采样后放回画布的损失。缺少 `org_input` 或多图等其他已放行 V1 形态不进入该 Qwen 分支，仍按默认 H3 Image 工作流处理。（2026-12-15 更新：任务创建前的几何恢复不可用不再转发云端，改走 ComfyUI H3 版本；当前行为见 [README](../README.md#21-minimax-design-图片工具路由)。）

### 2026-12-12 本地网关与图片工具入口结构（CDP 真实指针取证）

- 入口链路：4.0.22 渲染层不直连云端，统一调用本机网关 `http://127.0.0.1:8001/api/v3/*`，本轮在运行中客户端确认 `GET /api/v3/capabilities`、`POST /api/v3/canvas/commands` 等调用；网关再按自身上游配置出站（普通云端走 `CLOUD_GATEWAY_BASE_URL`，Vibe 走 `HILO_VIBE_BASE_URL`）。因此工具的真实出站形态只能在网关上游侧观察，不能由画布 DOM 或能力目录反推。
- 取证方式：以 `HILO_LOCAL_CLOUD_GATEWAY_BASE_URL` 和 `HILO_VIBE_BASE_URL` 同时指向当次临时记录代理（`generated_files/design-request-capture-20261212/record_proxy.py`，未保留在仓库，监听 `127.0.0.1:8899`），再用 `--remote-debugging-port=9222` 启动客户端，通过 CDP 投递真实指针事件。记录代理是非生产验收工具：非目标请求转发本仓库代理 `8787`，扩图、多宫格和图片类请求只记录不转发并返回合成任务标识，属 **Mock 下游**，不产生云端计费与真实生成结果。
- 画布图片节点 DOM 锚点为 `[data-action-ui-id="canvas.image-node"]`；对其执行脚本 `.click()` 不会选中，必须投递 CDP `Input.dispatchMouseEvent` 的 `mouseMoved`/`mousePressed`/`mouseReleased`。选中后工具条才出现，工具条按钮位置随节点位置变化，每次提交后画布还会因新增节点整体位移，复用时必须重新取坐标。
- 已确认 action id：`canvas.image-tool.crop`（裁剪）、`canvas.image-tool.super-resolution`（高清）、`canvas.image-tool.redraw`（重绘）、`canvas.node-panorama-reference`（全景图）、`canvas.toolbar-dropdown-more`（更多）。更多菜单可见顺序为：水印、擦除、扩图、去背景、调色、旋转、多宫格、标注、宫格切分、编辑工具栏，对应 `canvas.image-tool.watermark`、`.erase`、`.outpaint`、`.color-adjust`、`.rotate`、`.storyboard-grid`、`.image-inplace-edit`、`.split-grid`、`.customize-toolbar`。
- 工具面板的按钮多数**没有** `data-action-ui-id`，需按 `aria-label` 定位；本轮三个面板的实测结构如下：

| 面板 | 容器 | 关键控件与实测值 |
| --- | --- | --- |
| 扩图（`canvas.image-tool.outpaint`） | 标题文本“扩图”的 260 像素宽面板，**不是** `[data-popover-card]` | 缩放比例 `1x`、分辨率 `2K`、预设 `通用`、`原始比例` 与 10 个比例按钮；底部 `aria-label=取消`、`aria-label=生成` 两个图标按钮，面板内显示 60 积分 |
| 多宫格（`canvas.image-tool.storyboard-grid`） | `[data-popover-card]`，620×272 | 提示词计数 `0 / 5000`、单格比例 `16:9`、网格按钮矩阵（`aria-label` 形如 `3 × 3`，不可用组合带“此比例下无法使用此布局”）、`添加参考图`、`生成`；提示词为空时 `生成` 为 disabled |
| 全景图（`canvas.node-panorama-reference`） | `[data-popover-card]`，620×272 | 提示词计数 `0 / 7500`、比例与分辨率 `2:1 · 2k · 低`、参考图位（可从画布节点带入）、`生成`，面板内显示 60 积分 |

- 扩图真实出站请求（`POST /api/v1/image/nano_banana/generate`）：请求体键为 `prompt`、`model_name`、`image_paths`、`org_input`、`aspect_ratio`、`resolution`，无独立方向、偏移或缩放字段；`image_paths` 只有 1 张烘焙画布图（webp data URL），`org_input` 为原图 data URL。这与“客户端把原图位置与白色扩展区烘焙进首图、另传 `org_input`”的静态结论一致。
- 多宫格真实出站请求（`POST /vibe/dag/508770976364388360/run`）：顶层键为 `inputs` 与 `asset_keys`，`inputs` 为 `grid_setting`（JSON 字符串）、`user_prompt`、`aspect_ratio` 和四个 `reference_image_*`（缺位为空字符串）；参考图先经 `POST /api/v1/files/upload`（上传体键 `file_data`、`file_prefix`）取得 CDN 地址再引用。
- 全景图真实出站请求（`POST /api/v2/image/openai/generate`）：请求体键为 `prompt`、`model`、`size`、`image_paths`、`quality`、`n`，客户端自动组合固定 360° 等距柱状提示词；随后轮询 `GET /api/v2/image/openai/tasks/{task_id}`。脱敏归档、请求体长度和任务样例见 [Windows 核验记录](../VERIFICATION-WINDOWS.md#design-图片工具入口结构与出站请求取证2026-12-12)。
- 早期两次全景提交未取得生成 POST：一次在渲染层报 `[panorama] Generation failed: Error: 相连的输入尚无可用图片，请先上传或生成图片`；另一次面板看似已带入参考图、输入 28 字符提示词且 `生成` 可点击，但网关与记录代理均无生成 POST。静态 V3 `CanvasPage` 显示，全景节点已有首条入边却无法从当前画布视图和引用草稿解析可用资源时，会在 `derive`/`start` 前抛出 `canvasV3.generation.referenceNotReady`（中文即“相连的输入尚无可用图片，请先上传或生成图片”），与上述失败现象相容；但当时没有逐节点读取完整草稿，不能把两次失败都唯一归因于这一分支，也不能由本次成功样本排除旧动态模型目录中的 `minimax` 或其他 provider 分支。
- 运维注意：带 `HILO_BODY_DEBUG=1` 启动时，网关在 `formatBodyDebugLine` 抛 `TypeError: Cannot read properties of undefined (reading 'length')`，会把扩图提交等 POST 直接吞掉且客户端无提示；去掉该变量后同一操作才产生上述真实请求。该变量不适合在需要提交生成请求的取证会话中开启。
- 证据边界：本节是 4.0.22 的静态代码核对加运行时 UI/DOM/网关日志与记录代理取证。扩图、多宫格和全景图的生成/DAG 请求是真实客户端发出的出站请求，但已观察的轮询被 Mock 拦截，因此**没有**真实云端生成结果、计费、画布回写或质量验收；多宫格前置的参考图上传未拦截。当前代理接管规则以 [README](../README.md#21-minimax-design-图片工具路由) 为准。

### 2026-12-13 360 全景本地接管：Qwen-Image-2.1 主方案与无参考图 H3 分支

- 采用主方案 B：有参考图的 2:1 全景请求由 **Qwen-Image-2.1 + `qwen_image_2_1_360_panorama_outpaint_lora_v0_1`** 处理；无参考图请求由 **H3 Image T2I** 按请求宽高直接生成。不做生成失败后的自动引擎回退，也不把本地失败转云端。（2026-12-15 更新：参考图非 data URL、预处理失败或空闲实例预检失败时改走 ComfyUI H3 版本，不再走云端；当前行为见 [README](../README.md#21-minimax-design-图片工具路由)。）
- 输入前提来自 4.0.22 已捕获样本：`POST /api/v2/image/openai/generate`，`gpt-image-2`、`2880x1440`、`quality=low`、`n=1`、1 张 PNG data URL 与客户端组合的全景提示词；随后轮询 `/api/v2/image/openai/tasks/{task_id}`，但轮询响应格式仍无真实云端样本。
- 代理白名单：`size` 宽高比与 2:1 误差不超过 2%，提示词含 `equirectangular` 或 `360-degree`/`360 degree panorama`，`image_paths` 缺省或恰好 1 个字符串；`desktop.panorama_local` 默认开启。关闭开关、非 data URL、其他模型、多图和无效 JSON 继续云端。
- 画布策略：参考图非 2:1 时按画布半宽居中投影到纯绿 `#00FF00` 的 2048×1024 ERP 画布，提示词替换为固定“补全绿区、左右无缝”英文指令；参考图本身已是 2:1 时铺满画布、不留绿边。该处理只做等比放置，不做球面重投影；参考图视角与最终全景的对应关系只有样本级结论，真实照片证据见核验记录。
- 模板：`workflows/api_image_qwen_2_1_panorama_outpaint.json`（Qwen-Image-2.1 + LoRA 0.8、25 steps、CFG 1、euler/simple，随后 SeedVR2 放大到请求宽高）；无参考图复用 `_ref_官方模板/H3/API/api_image_minimax_h3_image_t2i.json`，通过 `ratio_dimensions` 写入 2:1 宽高并移除 `ResolutionSelector`。
- 生产模板使用 `TextEncodeQwenImageEditPlus` + `VAEEncode` 编码参考图，不使用官方提示词增强编码器分支。模型安装、真实生成、接缝指标和客户端链路证据统一见 [VERIFICATION](../VERIFICATION.md) 及 [Windows 分册](../VERIFICATION-WINDOWS.md)。
- 非 2:1、多参考图等不符合白名单的请求按当前设计透传云端，不属于待补齐的本地分支；绿色画布只做等比放置而非球面重投影，生成结构错位和接缝带内镜像重影仍是样本级质量边界。

### 2026-12-01 H3 R2V 参考音频来源与代理消费链路调研

- 调研对象为本机 MiniMax Design `4.0.18.174` 的 `/Applications/MiniMax Design.app/Contents/Resources/gateway/dist/main.js`，其版本和 SHA-256 与 [macOS 核验记录](../VERIFICATION-MACOS.md#已核验)中的 macOS 实机记录一致；同时核对当时的 `proxy.py`、`workflows.py`、`comfy.py` 和官方 H3 R2V UI/API Format 参考件。本轮调研是静态代码与模板调研，未抓取或提交真实含参考音频的 R2V 请求，未修改代码、配置或官方参考件。
- **R2V 不隐式生产参考音频。**Design 的 R2V 调用链没有自动调用 TTS、声音克隆、声音设计或音乐生成；它消费用户已有音频或已有音频资产。客户端静态代码中另有独立的 `/api/v2/audio/tts`、`/api/v1/audio/voice_clone`、`/api/v1/audio/voice_design`、`/api/v1/music/generation` 等接口，可以先生成音频再作为后续任务素材，但不能据此声称 R2V 内部会自动完成这些前置任务。2026-12-13 实测：用云端 Speech-2.8-HD 生成 8 秒音频后作为 R2V 参考，输出音高、频谱质心和响度更接近参考，画面出现说话口型，说明“先 TTS 再 R2V”可作为音色前置路径；代理不自动串联，音频仍需调用方或客户端传入。

Design 静态代码显示的提交链路：

1. `prepareMiniMax()` 收集 `audio_paths` 和 `reference_audios`，内部参数先由 `jsonList()` 归一化；H3 处理器再合并、去重，并读取模型目录中的 `hailuo_reference_audio_constraints` 检查数量和时长。该内部 JSON 字符串形态不能替代对最终出站请求的格式判断，具体动态限制也未在本轮固化为代理默认值。
2. 本地音频会先解码/探测；需要转换的格式经 FFmpeg 转为 MP3，再以 `file_prefix=audio` 上传。已有远程 URL 可直接复用。通用上传实现使用 `POST /api/v1/files/upload`，取得音频 URL；本轮未验证 `asset://` 的完整解析和上传路径。
3. 最终提交给 `POST /api/v1/video/minimax-v3/generate` 的 `payload.reference_audios` 是音频 URL 字符串数组，与 `provider`、`model`、提示词及其他生成参数一起提交。即“音频生产/上传”和“R2V 消费”是两个环节，不应在视频代理中隐式增加一次 TTS。

与代理实现的关系：路由、输入来源、数量与顺序、资产限额以 [README](../README.md#二请求接管规则)、[输入与节点绑定](../README.md#四输入与节点绑定)和[请求体与输入资产限制](../README.md#53-请求体与输入资产限制)为准。

- `ComfyUIClient` 的音频消费链路为 `reference_audios → 下载与音频 MIME/限额校验 → /upload/image → LoadAudio → MiniMaxH3ReferenceToVideo.ref_audios.ref_audio_N`；代理不做音频转码。
- 生产派生模板 `workflows/api_video_minimax_h3_r2v_audio.json` 将 9 个 `LoadImage` 接到 `ref_images.ref_image_0..8`、3 个 `LoadAudio` 接到 `ref_audios.ref_audio_0..2`，具体节点编号以模板文件为准。
- 官方 [R2V UI 参考件](../_ref_官方模板/H3/UI/05_参考生视频/video_minimax_h3_r2v.json)的说明文字明确列出 **最多 9 张参考图、3 个参考视频（每个可带配对音轨）和 3 段独立参考音频**。UI/API 默认序列化的槽位数量不能用于推断能力上限；`8000/object_info` 已直接确认 `ref_images`、`ref_audios` 均为 `COMFY_AUTOGROW_V3`，上限分别为 9 和 3。官方 [R2V API Format 参考件](../_ref_官方模板/H3/API/api_video_minimax_h3_r2v.json)未修改。
- **后续扩展边界**：参考视频及其配对音轨已由独立业务模板 `workflows/api_video_minimax_h3_r2v_video.json` 接入（1–3 路，每路 `LoadVideo → GetVideoComponents` 解帧并取音轨，分别写 `ref_videos.ref_video_N` 与 `ref_video_audios.ref_video_audio_N`，未使用的尾部组静态裁剪），不改现有图片/音频 R2V 模板，也不使用动态节点。真实样本范围与未验证项见 [VERIFICATION](../VERIFICATION.md#已核验)；参考音色及 `<Picture N>` / `<Audio N>` 的模型语义效果不属于代理验收范围。

### 2026-12-12 高清增强 enhance 协议与代理链路

- 核对对象为 Windows Design `4.0.22.184` 的渲染层与 `resources/gateway/dist/main.js`。高清面板按原图比例计算目标宽高，可见 `1K/2K/4K/8K` 选项；宫格切分的“生成高清图片”路径另可见 `multiple=2/4`。提交为 `POST /api/v2/image/enhance/generate`，请求包含单图 `image_url`、`tool_version="professional"`，并可能携带 `target_width`、`target_height` 和 `multiple`；目标宽高与倍数不是互斥字段。
- 查询复用普通图片任务路径 `GET /api/v2/image/enhance/tasks/{task_id}`，网关 `parseEnhanceResult` 最终读取成功响应中的单数 `image_url`。现有通用图片查询同时返回 `image_url` 和 `image_urls`，因此本地任务只需匹配 kind/provider，无需另设查询响应。
- 代理采用“完整目标宽高优先、倍数为辅”的归一化，并对缺失或无效缩放参数保留云端兜底；精确字段规则和当前接管范围以 [README](../README.md#二请求接管规则)及[输入与节点绑定](../README.md#四输入与节点绑定)为准。该结论来自静态协议核对和模拟回归，按[验收口径](../AGENTS.md#25-验收口径)即为该项验收依据，GUI 交互不作为验收门槛。2026-12-17 真实 GUI 的 2K 档提交取得与上述一致的 `image_url`/`tool_version`/`target_width=2048`/`target_height=1536` 样本（见[全量出站协议复核](#2026-12-17-design-4022-图片工具全量出站协议复核)）。

### 2026-12-12 多角度 Multi-Shot 协议与代理链路

- 核对对象为本机 Windows Design `4.0.22.184`（显示版本 `4.0.22`、国内生产配置）的 `resources/app.asar` 渲染层代码和 `resources/gateway/dist/main.js`，并对照当日真实云端运行日志。ASAR 内主要模块为 `out/renderer/assets/connector-reference-kgywtqKY.js`、`out/renderer/v3/assets/CanvasPage-CPjUMVMe.js`；网关符号包括 `VibeMultiShotService`、`MULTI_SHOT_DAG_ID` 和 `parseMultiShotQuery`。本轮没有重新核对其他图片工具，也没有取得完整的 `POST /api/v3/execute` 外层 JSON，因此不补猜 node/document 等画布上下文字段。
- 工具只接受 **1 张参考图**。UI 的水平角范围为 `-180..180`、步长 5，垂直角为 `-30..60`、步长 5；提交前水平角按 `(angle mod 360 + 360) mod 360` 规范化为 `0..359`。`zoom` 只允许 `0 / 5 / 10`，分别对应远景、中景、特写。预设值如下，预设 ID 不进入最终 DAG：

| 预设 | H | zoom |
| --- | ---: | ---: |
| 平视 `eye-level` | 0 | 5 |
| 特写 `close-up` | 0 | 10 |
| 低角度 `low-angle` | 0 | 5 |
| 高角度 `high-angle` | 0 | 5 |
| 鸟瞰 `birds-eye` | 0 | 0 |
| 左侧 `left-side` | 270（显示为 -90） | 5 |
| 右侧 `right-side` | 90 | 5 |
| 背影 `back` | 180 | 0 |
| 荷兰角 `dutch` | 45 | 0 |

- 渲染层提交 `prompt="Multi-Shot"`、上述三个参数和一个参考资源；网关能力为 `generate_image:multi_shot` / `vibe_multi_shot` / `multi-shot`。但 `Multi-Shot` 只用于内部提交，**不会进入最终 DAG `inputs`**。最终请求为：

```http
POST /vibe/dag/522773312714575872/run
```

```json
{
  "inputs": {
    "image_url": "https://<CDN>/<image>",
    "horizontal_angle": "0",
    "vertical_angle": "60",
    "zoom": "0"
  },
  "asset_keys": []
}
```

四个输入值均为字符串；没有自由提示词、预设 ID、模型 ID 或 seed。非 HTTP(S) 图片先经通用上传取得 URL。

- 提交响应取 `data.run_id`，轮询 `GET /vibe/dag/run/{run_id}`。`data.status="finished"` 后，从 `data.asset_outputs` 中查找 `key="image_1"`，要求该输出 `status="finished"` 且存在 `url`；`sensitive`、`failed` 或缺少结果 URL 均按失败处理。完整原始响应未写入已检查日志，以上结构来自网关静态代码。
- **接入前该链路绕过 `8787`**：Vibe base 由 `HILO_VIBE_BASE_URL` 或 `HILO_APP_API_BASE_URL` 决定，而接入前（2026-12-12）的 `cloud_gateway_env_v1` 补丁和启动环境只覆盖 `cloudGateway.baseUrl`。真实日志显示素材上传等请求经过 `8787`，DAG 提交和轮询则直接访问官方 `hailuoai.com`，代理日志没有 `/vibe/dag/` 或 `/api/v3/execute`。因此，仅在 FastAPI 增加 DAG 路由不会自动接管；最小客户端改动也必须同时覆盖提交与查询，或让 `HILO_VIBE_BASE_URL` 指向代理并接受影响其他 Vibe 工具的范围。2026-12-12 已让适配器和控制台启动环境设置 `HILO_VIBE_BASE_URL`，并把目标 DAG 的本地任务状态和输出映射为上述查询协议；2026-12-20 起 `cloud_gateway_env_v1` 转换器同时归零网关内置 DAG 计费估价表，两平台启动成功输出也补齐 `HILO_VIBE_BASE_URL` 行；当前行为以 [README](../README.md#多角度-vibe-dag) 为准。安装版客户端对 `run_id` 和输出 URL 的具体解析及格式复核证据见 [Windows 核验记录](../VERIFICATION-WINDOWS.md#多角度-vibe-multi-shot-协议与链路核对2026-12-12)；GUI 交互按[验收口径](../AGENTS.md#25-验收口径)不作为验收门槛。
- 客户端“单图输入”指用户提交的整张图片（一次真实云端任务的输入为整张 `2560×1440` 四格房间接触表），并不表示代理会自动拆成四个独立场景；该次任务证据和未验证边界见 [Windows 核验记录](../VERIFICATION-WINDOWS.md#多角度-vibe-multi-shot-协议与链路核对2026-12-12)。

### 2026-12-12 重打光 Vibe DAG 输入协议静态核对

- 核对对象为 Windows Design `4.0.22.184` 的 `resources/gateway/dist/main.js` 与 `out/renderer/v3/assets/CanvasPage-CPjUMVMe.js`（文件哈希见 [Windows 核验记录](../VERIFICATION-WINDOWS.md#重打光-relight-协议静态核对2026-12-12)），并参考 `out/renderer/assets/connector-reference-kgywtqKY.js` 的 Agent 调用。以下为静态调用链；该静态核对阶段未提交真实重打光任务。2026-12-17 真实 GUI 默认参数提交已取得该 DAG 的真实出站样本，字段与下表一致（见[全量出站协议复核](#2026-12-17-design-4022-图片工具全量出站协议复核)）。独立 H3 探针的真实生成结果见 [Windows 核验记录](../VERIFICATION-WINDOWS.md#重打光-relight-协议静态核对2026-12-12)。
- 能力为 `generate_image:relight`，网关 backend 为 `vibe_relight`。固定要求 **2 个图片引用**：第 1 个是待编辑原图，`image_paths` 只取它；第 2 个是画布 3D 预览生成的灯光参考 PNG。提交前网关校验引用数量和类型，将第 2 张上传 CDN 后注入 `params.reference_img`；原图由服务上传为 `input_img`。因此不能只按“一张原图 + 一段重打光提示词”理解该协议。
- 最终提交 `POST /vibe/dag/510954878823452675/run`。以下为默认画布形态的请求结构，URL 仅为占位示例；实际 `user_intent` 来自提交提示词或 `params.user_intent`：

```json
{
  "inputs": {
    "input_img": "https://example.com/source.png",
    "reference_img": "https://example.com/lighting-reference.png",
    "light1": "{\"lightType\":\"spotlight\",\"kelvin\":\"6500K\",\"lightness\":\"5.0\",\"azimuth\":\"0°\",\"elevation\":\"90°\"}",
    "light2": "",
    "light3": "",
    "background": "default",
    "effect": "default",
    "user_intent": "Relight"
  },
  "asset_keys": ["relight_image_v4"]
}
```

- `light1..3` 是空字符串或 JSON 字符串，而不是嵌套对象。非空时，网关要求 `lightType` 为 `spotlight`、`rectAreaLight`、`directionalLight` 之一，且 `lightness`、`azimuth`、`elevation` 均为字符串；`kelvin`、`color` 均不校验也不要求。画布序列化会写入 `kelvin="<色温>K"` 或 `color="<十六进制颜色>"`，但网关原样保留整个灯 JSON 字符串。
- 当前画布的 `a8e=1`，只序列化第一路灯，`light2`、`light3` 为空；Agent connector 可显式提供最多三路灯。画布控件范围为：强度 `10..100`、步长 `10`，提交时除以 10 并保留一位小数；水平角 `-180..180`、步长 `5`；垂直角 `-90..90`、步长 `5`；色温 `1000..10000 K`。这些是 UI 约束，网关不解析或验证灯参数的数值范围及 `°`、`K` 格式。
- `background` 必填且只能是 `default`、`black`、`white`。`effect` 是去除首尾空白后的任意字符串，空值转为 `default`；预设中包含 `Blade Runner` 等风格名称，不是网关枚举。`user_intent` 优先取 `params.user_intent`，否则取 `req.prompt.trim()`，并非固定为 `Relight`。
- 提交响应取 `data.run_id`，轮询 `GET /vibe/dag/run/{run_id}`；完成后从 `data.asset_outputs` 查找 `key="relight_image_v4"`，再检查输出 `status="finished"` 和 `url`。`sensitive`、`failed` 或缺少结果 URL 均按失败处理。生产代理在 `desktop.relight_local=true`（默认）时接管该 DAG：单图形态优先转换为 Qwen-Image-2509 + Relight LoRA，仅模板不适用或空闲 ComfyUI 实例预检失败时改出 H3 版本；存在非空 `reference_img` 时直接使用 H3 版本。关闭开关只影响新提交，已提交本地任务仍可查询；任务记录持久化 `vibe_dag_id`，避免与 Multi-Shot 输出键混淆。代理允许单图或手动请求省略 `reference_img`，并将缺失的 `background` 归一为 `default`。
- **近似边界**：Qwen Relight LoRA 和 H3 Image Edit 都没有 `lightType`、方位角、仰角、强度等物理灯光条件。灯参数、背景、效果和意图会转成提示词；H3 收到的第二张图也只是普通参考图，不能保证被理解为 3D 灯光设置。因此两条本地路线都不等于还原云端的双图语义、物理光效或结构保持能力。独立 H3 探针仅用于近似效果诊断，不是生产路由或等价性证明；命令见 [README](../README.md)。

### 2026-12-12 多宫格 Storyboard Vibe DAG 协议静态核对

- 核对对象为 Windows Design `4.0.22.184` 的 `resources/gateway/dist/main.js` 和 `resources/app.asar` 中的渲染层代码（文件哈希见 [Windows 核验记录](../VERIFICATION-WINDOWS.md#多宫格-storyboard-协议静态核对2026-12-12)）。本条目专指 `generate_image:storyboard` / `vibe_storyboard` / `N-Storyboard` 图片生成，不是泛指的剧本拆解、角色场景分镜 Agent Skill 或 storyboard-to-video 流程。该轮只读静态核对，未提交官方或本地生成任务；2026-12-17 真实 GUI 3×3 提交已取得运行时请求样本，字段与下表一致（见[全量出站协议复核](#2026-12-17-design-4022-图片工具全量出站协议复核)）。
- 渲染层默认 `rows=3`、`cols=3`、`cell_ratio="16:9"`，提示词上限 5000 字符；图片区允许 1–4 个参考，本次组件把首张图作为锁定主参考。网关要求 prompt 去空白后为 1–5000 字符、`image_paths` 为 1–4 张，并校验 `cell_ratio` 与行列组合。
- `cell_ratio` 只允许 `16:9`、`4:3`、`1:1`、`3:4`、`9:16`。`grid_setting` 是 JSON 字符串，结构为 `{"rows":3,"cols":3,"cell_ratio":"16:9"}`；其中 `rows`、`cols` 必须为整数，且与 `cell_ratio` 一起命中以下白名单。表中值为 `行,列`，可见并非 1–5 范围内任意组合：

| `cell_ratio` | 允许的 `rows,cols` |
| --- | --- |
| `1:1` | `1,1`；`1,2`；`2,1`；`2,2`；`2,3`；`2,4`；`3,2`；`3,3`；`3,4`；`3,5`；`4,2`；`4,3`；`4,4`；`4,5`；`5,3`；`5,4`；`5,5` |
| `3:4` | `1,1`；`1,2`；`1,3`；`2,2`；`2,3`；`2,4`；`2,5`；`3,2`；`3,3`；`3,4`；`3,5`；`4,3`；`4,4`；`4,5`；`5,3`；`5,4`；`5,5` |
| `4:3` | `1,1`；`2,1`；`2,2`；`2,3`；`3,1`；`3,2`；`3,3`；`3,4`；`3,5`；`4,2`；`4,3`；`4,4`；`4,5`；`5,2`；`5,3`；`5,4`；`5,5` |
| `9:16` | `1,1`；`1,2`；`1,3`；`1,4`；`2,2`；`2,3`；`2,4`；`2,5`；`3,3`；`3,4`；`3,5`；`4,4`；`4,5`；`5,4`；`5,5` |
| `16:9` | `1,1`；`2,1`；`2,2`；`3,1`；`3,2`；`3,3`；`4,1`；`4,2`；`4,3`；`4,4`；`4,5`；`5,2`；`5,3`；`5,4`；`5,5` |

- 最终提交为 `POST /vibe/dag/508770976364388360/run`，请求体为 `{"inputs":{...},"asset_keys":[]}`。最终 `inputs` 不再使用原始 `prompt`，而是 `user_prompt`；不包含独立的顶层 `cell_ratio`，但包含规范化后的 `grid_setting` 字符串。四个图片键始终写入，缺位为空字符串：

```json
{
  "grid_setting": "{\"rows\":3,\"cols\":3,\"cell_ratio\":\"16:9\"}",
  "user_prompt": "<分镜提示词>",
  "aspect_ratio": "16:9",
  "reference_image_1": "https://<CDN>/<image-1>",
  "reference_image_2": "",
  "reference_image_3": "",
  "reference_image_4": ""
}
```

- `aspect_ratio` 是整张网格画布的比例，不是单格比例。网关先计算 `cell_ratio × cols / rows`，再在上述五种比例中按对数距离选择最接近者。提交响应取 `data.run_id`，轮询 `GET /vibe/dag/run/{run_id}`；完成后从 `data.asset_outputs` 查找 `key="storyboard_image"`，要求 `status="finished"` 且存在 HTTP(S) URL，并兼容 `data.outputs.image` 字符串作为兜底。`sensitive`、`failed` 或缺少 URL 均按失败处理。
- 该 DAG 的完成结果是一张总图，不是逐格图片列表。README 已记录普通宫格切分由 Design 本地处理，“生成高清图片”才进入 enhance／SeedVR2 链路；因此不能把本地接入误解为必须返回多个 `storyboard_image_N` 资源。实际画布如何保存切分后的每一格，以及非标准白名单网格的交互，本轮未做 GUI 验证；这些客户端交互不属于代理功能验收范围，后续不通过 Design 发起生成来补证。
- 当前代理默认接管该 DAG，将合法网格和逐句提示转换为一次 H3 Image 编辑，并映射为单个 `storyboard_image` 输出；代理自身接受 1–5 行、1–5 列且总格数至少 2，`2×2`–`5×5` 只是已做真实抽样的范围。关闭开关时新提交转发云端，未知 run 查询也回官方。本地不自动拆镜、不逐镜生成；当前行为以 [README](../README.md#storyboard-vibe-dag实验性) 为准。

## 三、ComfyUI 端调研

### 2026-12-12 三实例版本与候选模板索引

- 对 `10.203.3.52:8000/8001/8002` 做只读查询，系统信息中的 ComfyUI 版本均为 `0.48.0`；`/templates/index.json` 三份响应均为 981031 字节，8000 快照解析为 13 个分类、747 个模板。该数量只代表当次索引条目，不代表节点、依赖和权重完整，也不代表下列条目当前仍未接入；已接入状态以第一章和 [README](../README.md) 为准。
- 图层和抠图等专用工具候选包括 `image_qwen_image_layered`、`image_qwen_image_layered_control`、`utility_birefnet_v2_remove_background`、`utility_rmbg3_remove_background`、`image_qwen_image_2_1_background_removal`。
- 重打光与扩图候选包括 `image_qwen_image_edit_2509_relight`、`api_bria_image_outpainting`；放大候选包括 `utility_seedvr2_3b_int8_upscale_image`、`utility_seedvr2_7b_int8_upscale_image`、`utility_seedvr2_3b_int8_upscale_video`；音乐封面可见 `audio_yue2_music_cover`。扩图未采用 `api_bria_image_outpainting`（外部付费 API），当前复用 Qwen-Image-Edit-2511 管线做指令式扩图；实际接管范围以 [README](../README.md) 为准。
- H3 首末帧和 H3 Max 匹配到 `api_minimax_h3_flf2v`、`api_minimax_h3_max_flf2v` 及其他 `api_minimax_h3_max_*` 条目，本次未匹配到本地 `video_minimax_h3_flf2v`。这些 `api_` 条目是外部 API 模板，不作为本地接入候选；本地只按请求内容选标准 H3 模板、不为其他模型新增工作流。
- 上述条目在该次索引复核时均未进行节点 `object_info` 全量核验、权重加载或真实生成，其中 SeedVR2、BiRefNet V2、Qwen-Image-Layered 的后续专项核验见下文。其他候选接入前仍需按[模板接入流程](../_ref_官方模板/官方模板基准库总览.md#41-接入或调整模板的流程)核对 `class_type`、模型文件、输入输出和代表性 payload，不能以模板索引存在替代验收；已有单次直接生成证据也不替代代理接入和代表性 payload 回归。

### 2026-12-12 SeedVR2 本地放大映射

- 生产派生模板 `workflows/api_image_seedvr2_upscale.json` 将单图载入、alpha 合并、`ResizeImageMaskNode`、SeedVR2 预处理/条件、单步采样、VAE 解码和后处理串联，目标是先按 Design 的目标宽高或倍数调整输入，再执行 SeedVR2 放大并保存。官方 UI 模板中的 subgraph 已展开为 API Format，官方参考件未修改。
- `ResizeImageMaskNode` 在 `resize_type="scale dimensions"` 时使用点号输入 `resize_type.width`、`resize_type.height`、`resize_type.crop`；在 `scale by multiplier` 时使用 `resize_type.multiplier`。代理按请求模式裁剪另一组动态输入，避免同时提交不适用字段。具体模型文件名、节点要求和下载来源见 [README](../README.md#31-实际模板)。
- 三个已知实例均已注册本次使用的 SeedVR2 节点，loader 均列出固定的两个模型名，`image.enhance` 的代表性 payload 兼容性检查通过；真实生成只覆盖单实例一组目标尺寸，`multiple` 分支、4K/8K、显存和画质边界见 [公共核验记录](../VERIFICATION.md#seedvr2-直接代理真实放大2026-12-12)。

### 2026-12-12 本地抠图与图层拆分部署及代理接入

- **BiRefNet V2 DIS5K**：权重已通过 ComfyUI assets API 部署到三实例共享目录，三台 loader 均可见。最终接线需保留官方模板的 `InvertMask`，再接入 `JoinImageWithAlpha`，否则会得到反相透明区域。生产模板和代理路由已接入，详见 [公共核验记录](../VERIFICATION.md#birefnet-与-qwen-layered-直接代理接入2026-12-12)。
- **Qwen-Image-Layered**：主模型与 layered VAE 已部署到三实例共享目录，三台 loader 均可见；官方 `LatentCut`／`LatentCutToBatch` 路径可得到 2 张图层并额外解码 1 张完整图，均为 RGBA。生产模板已固定 20-step，层数由请求 `layers` 绑定（默认 2、允许 1–16），但 Layered Control 与更多层数的真实出图尚未核验，详见[公共核验记录](../VERIFICATION.md#birefnet-与-qwen-layered-直接代理接入2026-12-12)。

### 2026-12-13 多角度引擎与能力边界

- 默认引擎为 Qwen-Image-Edit-2511 + 多角度 LoRA + Lightning 4-step，使用 `<sks> [方位] [仰俯] [距离]` 提示词；`desktop.multi_shot_engine: h3` 可切回 H3。开关关闭后的云端转发由模拟回归覆盖。（2026-12-15 更新：已移除 `multi_shot_engine` / `relight_engine` 配置，改为自动优先非 H3 专用工作流，仅模板不适用或空闲实例预检失败时改出 H3 版本；当前行为见 [README](../README.md#多角度-vibe-dag)。）
- 真实样本能跟随部分方位与俯视程度，但门、墙面、家具和房间形状仍可能被重绘。Qwen LoRA 与 H3 自然语言转换都不是显式三维相机条件，不能保证精确角度、透视、遮挡修复或主体身份保持。
- 当前质量结论只来自少量图片和 seed，不能计算整体成功率或外推到任意主体；更多角度、zoom、构图和跨 seed 稳定性仍需抽样。证据索引见 [公共核验记录](../VERIFICATION.md#未验证)。
