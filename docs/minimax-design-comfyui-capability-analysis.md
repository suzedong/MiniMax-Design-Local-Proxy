# MiniMax Design 与 ComfyUI 能力调研及代理对照

> **适用范围**：MiniMax Design 端与 ComfyUI 端的带日期调研，以及四类模型能力与本地代理的对照关系。
> **核对日期**：2026-12-12；以下带日期的调研记录保留当时证据。
> **文档边界**：当前路由、工作流和运行行为以 [README](../README.md) 为准；真实生成、部署记录和未验证项以 [VERIFICATION](../VERIFICATION.md) 为准；本地官方参考件清单以[官方模板基准库总览](../_ref_官方模板/官方模板基准库总览.md)为准。本文不把界面展示、模板收录或静态调研写成真实生成验收。

## 一、四类能力与代理对照

文本、图片、视频、音频四类主业务均已有至少一条路径：文本走 Ark，图片走 H3 Image，视频走 H3，音乐走 Music-3.0。但 2026-12-12 的统一能力目录还包含 H3 Max、首末帧、参考视频、视频增强/擦字幕、语音隔离和媒体转写等能力，不能由“主业务已接管”推导出这些条目均已支持。Ark 接入按用户提供现状记录，模型目录截图也显示 `ark · ark-code-latest` 被选中；该链路不属于本仓库代理，本文不将其记为本仓库完成的文本生成端到端验收。

[查看 SVG 原图](minimax-design-capability-proxy-map.svg)

![MiniMax Design 四类模型能力与本地代理关系图](minimax-design-capability-proxy-map.svg)

下表按 2026-12-12 统一能力目录重新归并；“命中通用路由”只表示请求可能进入现有 H3 模板，不表示该能力的全部参数、输出语义和模型差异已经适配。准确的路径、provider、开关和兜底规则以 [README](../README.md#二请求接管规则) 为准。

状态图标：✅ 本地工作流已有真实 ComfyUI 生成证据（不等于所有 Design GUI 环节均已验收）；🟡 已有部分、通用或近似本地路径，但模型、参数、输出语义或验收不完整；🧪 已有代码和模拟回归，尚无对应真实 GPU/GUI 验收；☁️ 当前明确走云端/透传；⛔ 尚未做该能力的专用转换或等价接入；❓ 未做专用本地适配，实际入口或转发路径仍需核实；🔵 Ark 原生第三方接入，不经本代理；🖥️ Design 本地画布处理，无需代理。

| 类别 | 接入状态 | MiniMax Design 能力 | 当前实现与代理关系 | 本地候选／处理 |
| --- | --- | --- | --- | --- |
| 文本 | 🔵 Ark 直连 | Agent、LLM，M3、K3 等 | **已接入 Ark**。使用 Design 原生第三方接入，不经过 FastAPI 和 ComfyUI | 无需新增；文本继续使用 Ark |
| 图片主模型 | 🟡 部分接管 | H3 Image、H3 Image Highspeed、Design Image 2.6 Pro/Fast、2.5 Pro/Fast、Design Image 2、General Image 2/Pro、Seedream 5.0 Pro、悠船 8.2 | H3 Image T2I/Edit 接管 `provider=minimax` 的请求，其中 `minimax` 文生图完成 Design GUI 端到端验收。其余界面模型没有独立映射；`openai/qwen` 及 Seedream 普通生图仍转发云端。Seedream 已知重绘和擦除属于工具白名单，不代表 Seedream 主模型已独立适配，不能仅凭界面名称认定其他模型已适配 | Design Image 2.6 声明的 PNG/SVG/GIF、透明背景和 GIF 帧参数不等价于当前 H3 Image 输出 |
| 图片编辑 | ✅ 真实生成 | 单图与多图编辑 | H3 Image Edit 支持 1–16 张参考图；1 图已有真实 ComfyUI 编辑证据，2–16 图已于 2026-12-09 通过直接代理 HTTP API 和真实 ComfyUI 逐档生成、history 输入绑定及输出文件校验。Design 多图入口端到端仅完成静态验证 | 保留现有实现；真实 Design 入口、并发与长稳、显存及质量分布待核验。逐档任务和哈希见 [Windows 核验记录](../VERIFICATION-WINDOWS.md#windows-多图真实生成gui-实时日志与打包链路2026-12-09) |
| 图片工具 | 🧪 专用工作流模拟接入 | Redraw（重绘） | 已知 V2 Seedream 请求只有在固定模型、1–2 图、有效 bbox 且非固定擦除提示词时进入独立 `seedream_redraw`；其他请求云端。bbox 已转为像素 mask，保留其余重绘指令，并以首图为画布和合成底图；尚无真实 GUI/GPU 生成和质量验收 | 当前使用标准 H3 Image，不是专用局部重绘模型；需验证噪声 mask 响应、多框区域指令、第二参考图语义、边缘融合和区域外保持，规则见 [README](../README.md#21-minimax-design-图片工具路由) |
| 图片工具 | 🧪 专用工作流模拟接入 | Erase（擦除） | 与重绘共用 Seedream V2 路径；已知固定擦除前缀、单图和有效多框请求进入独立 `seedream_erase`，由代理生成像素 mask，并经 H3 inpaint latent、原图尺寸缩放和羽化合成。其他形态云端兜底；尚无真实 GUI/GPU 生成和质量验收 | 当前使用标准 H3 Image；需验证噪声 mask 响应、多框关系、边缘融合和区域外保持，规则见 [README](../README.md#21-minimax-design-图片工具路由) |
| 图片工具 | 🧪 专用工作流模拟接入 | Outpaint（扩图） | 4.0.18 旧静态资料与 4.0.22 当前安装核对的已知主链是 Nano Banana V1 同步接口；固定模型、图片列表和完整扩图提示词哈希匹配后进入本地 H3 任务，代理等待并返回单个 `image_url`，其他请求云端。静态代码确认客户端已把原图位置和白色扩展区烘焙进首图，另传可选 `org_input`；`aspect_ratio` 为最近预设比例。当前恰好 1 张画布图且有非空 `org_input` 时进入独立 `nano_outpaint`，由代理恢复原图几何、生成扩展区 mask，并在 H3 采样后与原画布合成；恢复失败或素材不可读时回退普通 H3 Edit，此时没有原图区域保护。`org_input` 不作为第二参考图。合成图单元测试、代理模拟和三实例只读预检已通过；2026-12-12 已用 CDP 真实指针取得完整真实出站请求样本（`nano_banana_2`、1 张 webp 画布图、非空 `org_input`、`16:9`、`2K`），但该请求被记录代理拦截，真实客户端图片、GPU 生成、Design 回写及云端等价尚未验收，入口结构与请求体见[入口结构核对](#2026-12-12-本地网关与图片工具入口结构cdp-真实指针取证) | 需用真实请求样本核验压缩/缩放后的几何恢复、复杂白边与透明图、mask 边缘、区域外保持和最终画布尺寸；规则见 [README](../README.md#21-minimax-design-图片工具路由) |
| 图片工具 | ✅ 真实生成 | Super resolution（图片高清） | 有效目标宽高或正数 `multiple` 进入 **SeedVR2 本地接入**，无效或缺失参数云端兜底；2026-12-12 已通过直接代理 API 在 `8000` 完成一次 `1344×768 → 2688×1536` 目标宽高模式的真实放大与下载，Design GUI、`multiple` 分支和 4K/8K 尚未验收 | 生产工作流使用 **SeedVR2 3B Int8 Image Upscale**；两个权重及节点要求见 [README](../README.md#31-实际模板) |
| 图片工具 | ✅ 真实生成 | Remove background（去背景） | 已知 `/api/v2/image/remove-background/generate` 的非空 `image_path` 请求进入 **BiRefNet V2** 本地异步任务，缺失或无效字段及无效 JSON 云端兜底；2026-12-12 已通过直接代理 HTTP API 完成单图生成、任务查询和 RGBA 下载，Design GUI 尚未验收 | RMBG-3、Qwen Image 2.1 Background Removal 未部署。发丝、透明物体、复杂背景、多主体、多图、并发和质量分布仍待核验；当前规则见 [README](../README.md#21-minimax-design-图片工具路由) |
| 图片工具 | 🟡 协议近似接入 | Layer decompose（图层拆分） | 已知 `/api/v1/image/seedream/layer-decompose` 的单图及固定参数白名单进入 **Qwen-Image-Layered**，同步返回 1 张完整图和 2 个图层；其他参数及旧版生成路径继续云端。已通过直接代理 HTTP API 验证响应和下载，但固定 2 层、空尺寸框、顺序 `z_index` 及缺失语义字段不等价于官方全部图层协议，Design GUI 尚未验收 | 更多层数、非方形/复杂主体、生产画质、前后景顺序稳定性、画布定位和云端等价仍需核验，见[核验记录](../VERIFICATION.md#birefnet-与-qwen-layered-直接代理接入2026-12-12) |
| 图片工具 | 🟡 近似接管 | Multi-shot（多角度） | 已接入**开关控制**的本地接管，默认 `desktop.multi_shot_engine: qwen` 使用 Qwen-Image-Edit-2511 int8 + 多角度 LoRA + 4-step Lightning，设为 `h3` 回退 H3 Image Edit 提示词近似；关闭开关后新任务及其他 DAG 走 Vibe 云端，未知 run 始终回官方。4.0.22 的单图、角度参数、DAG 和独立 Vibe 链路已核对；Qwen 权重未安装且无真实生成，真实 Design GUI 端到端尚未验收 | Qwen 引擎按 LoRA 要求的 `<sks>` 视角短语做提示词条件，仍不等于几何等价；H3 引擎只做提示词近似 |
| 图片工具 | 🧪 默认关闭的 `2×2` 实验接管；其余云端 | Storyboard（故事板／多宫格） | 4.0.22 已静态确认独立 Vibe DAG、网格白名单和单张总图输出。开关关闭时通用云端透传；开启后仅 `2×2` 请求进入四镜顺序生成和本地拼版，共享提示词及 1–4 张参考图，不自动拆镜，也不保证跨镜连续性、Design 切分或画布回写。已有整图探针和独立逐镜 CLI 原型；当前 DAG 适配只通过模拟 ComfyUI＋真实 FFmpeg 验证，尚无真实 GPU/GUI 端到端验收；2026-12-12 已用 CDP 真实指针取得 `3×3` 与 `2×2` 两次真实 DAG 提交样本（内容被 Mock 下游拦截），格式与静态核对一致，见[入口结构核对](#2026-12-12-本地网关与图片工具入口结构cdp-真实指针取证)。配置与恢复边界见 [README](../README.md#storyboard-vibe-dag实验性) | 精确镜头控制和逐镜一致性仍需独立镜头提示、状态与恢复；普通宫格切分是客户端本地操作 |
| 图片工具 | 🟡 近似接管 | Relight（重打光） | 已接入**独立开关控制的 H3 提示词近似接管**，默认开启；关闭后仅新提交回退 Vibe 云端，已提交本地任务仍可查询。协议、DAG ID、输出键和模拟回归已核对，尚无真实 Design 运行时样本及生产 GUI/GPU 端到端验收 | H3 Image 使用原图和可选灯光参考图，但无专用灯光语义；**Qwen-Image-Edit Relight 未接入，仅作备选** |
| 图片 | 🖥️ 无需代理 | 裁剪、旋转、翻转、本地抠图等 | Design 本地画布操作 | 无需代理、无需 ComfyUI |
| 视频主链路 | ✅ 真实生成 | H3 的 T2V、首帧 I2V、R2V、多帧、控制视频、续片 | **6 类 H3 工作流均有真实生成记录**，T2V、I2V 已完成 Design GUI 端到端验收；R2V 当前支持 1–9 张参考图和 0–3 路独立音频 | 保留现有实现；直接代理 API 的真实生成和 history 绑定证据见 [VERIFICATION](../VERIFICATION.md#已核验) |
| 视频新增边界 | ⛔ 未等价接入 | H3 首末帧、最多 3 个参考视频及组合媒体 | **尚未等价接入**。`last_frame_image` 虽随请求保留，但生产 I2V 只绑定 `first_frame_image`；`reference_videos` 当前只用于一个控制视频槽，容量和语义均不同于统一目录的多参考视频 | 先抓取真实请求和素材顺序，再扩展专用首末帧/R2V 模板；不能把控制视频当作参考视频，也不能声称未绑定字段会自动透传 |
| 视频模型 | ❓ 路径/模型待核实 | H3 Max；Wan 3.0、Wan 3.0 Prime、Kling 3.0 Omni、Kling Avatar 等其他模型 | H3 Max 没有独立分支、参数映射或验收；若到达现有 H3 endpoint，仍按内容选择标准 H3 spec，但实际出站路径未完整核对。其他视频模型未逐一接管，通常继续云端，完整路径仍需逐模型抓包 | H3 Max 的 `text-to-video`、480p/768p、5–15 秒和 `prompt_expansion_mode` 不能直接套用标准 H3；`api_minimax_h3_max_*` 需确认是否付费外部 API。其他主生成模型不新增独立本地候选，不能由现有 H3 链路处理时走云端 |
| 视频工具 | ⛔ 未专用接入 | Enhance（720p/1080p/2K/4K、30/60fps）、H3 Super Resolution、Erase subtitles | 当前没有对应的专用路由转换、工作流或真实任务验收，不能与图片 `enhance` 混为一谈 | 视频放大可评估索引中的 **SeedVR2 3B Int8 Upscale Video**；超分和字幕擦除还需核对区域、遮罩、音轨及输出协议 |
| 音乐 | ✅ Music3<br>☁️ 其他 | Music-3.0、Eleven Music V2 | Music-3.0 普通生成已本地接管，器乐与带歌词人声均通过 Design GUI 端到端；Eleven Music V2 无专用适配。参考音频、人声无歌词等不支持的 Music3 请求按现有规则云端处理 | 保留 Music3；音乐封面未出现在本次注册表快照，但旧路由仍存在，封面候选为 **YuE2 Music Cover** |
| 语音 | ❓ 未本地适配 | Speech-2.8-HD、Seed Audio 1.0、Voice Isolator | 无本地 TTS、声音克隆或人声隔离工作流；未命中已知本地规则时按现有转发逻辑处理，新统一入口的实际路径尚未逐项核实。旧快照中的 Speech Turbo、Voice Clone 不能据此认定已从客户端删除 | 暂不重复建设；若后续评估 Voice Isolator，需另行核验输入视频/音频、音轨和输出格式 |
| 媒体同步 | ❓ 未本地适配 | `edit_media:transcribe`，歌词/字幕及语言选择 | 无本地转写路由或工作流，未取得实际请求和输出样本 | 需先确认时间轴、字幕格式和回写画布协议，再决定是否评估本地 ASR |
| 图片旧入口 | ❓ 单样本已核实，其他分支待核实 | 360° 全景 | 未出现在本次统一目录快照，不等于入口已删除；4.0.22 已确认工具条入口 `canvas.node-panorama-reference` 与全景图面板（`2:1 · 2k · 低`、提示词上限 7500、60 积分），2026-12-12 已用一张成功加载的普通 PNG 节点取得一次真实 `POST /api/v2/image/openai/generate` 样本（`gpt-image-2`、`2880x1440`、`quality=low`、1 张 PNG data URL，生成与轮询被 Mock 拦截）；这只核实该次模型选择，静态代码中的 `minimax` T2I/Edit 及其他模型分支仍不能排除；结构与请求见[入口结构核对](#2026-12-12-本地网关与图片工具入口结构cdp-真实指针取证) | **Qwen Image 2512: 360 Panorama Image**；需独立模型映射和参数绑定 |

最小建设范围：

1. 保留 Ark 文本、`provider=minimax` 的 H3 图片主生成、H3 六类视频和 Music-3.0。视觉主生成不再新增 H3 以外的模型路线；除已明确的重绘/擦除/扩图内容白名单和 enhance 外，其他图片 provider 或请求继续云端，不能由现有 H3 链路等价处理时也走云端，不把“统一目录出现新条目”当成接管承诺。
2. 先补抓 H3 Max、首末帧和参考视频的真实出站请求，再决定是否扩展现有 H3 spec；这些参数和媒体顺序差异优先于盲目增加模板。
3. 专用工具模型不受上述主模型范围限制；去背景和图层拆分已按当前已知协议分别接入 BiRefNet V2、Qwen-Image-Layered，但仍需补 Design GUI、复杂输入和输出语义验收，视频放大仍需取得真实请求与输出协议后评估。重绘、擦除和 Nano 扩图已分别建立独立 mask 与合成链路但仍需真实效果验证；扩图几何恢复失败会回退普通 H3 Edit，不能把最小闭环视为已验证的官方 outpainting 等价实现；Storyboard 已完成静态协议核对、首轮 H3 网格效果探针及默认关闭的 `2×2` DAG 模拟接管；扩大网格或认定生产等价前，还需验证多种子／多参考图稳定性、真实 GPU 四镜效果以及真实 Design 切分与回写。高清 SeedVR2 继续补 Design GUI、倍数模式与高尺寸验收，Multi-Shot 继续补生产 GUI/GPU 端到端验收。
4. TTS、声音克隆、语音隔离、转写和其他同类视频模型暂不重复建设；未命中本地规则时按现有转发逻辑处理，实际新入口路径需逐项抓包确认。

上述新增模型候选来自对 ComfyUI `/templates/index.json` 的只读查询，仅说明工作流条目存在，不代表符合 [README 设计原则](../README.md#一程序职责)、节点和权重已就绪或已具备接入条件。实际接入前仍需核验节点、模型、输入输出协议及真实生成；依赖付费外部 API 或其他不满足条件的业务使用云端。详细验收边界见 [VERIFICATION 未验证项](../VERIFICATION.md#未验证)。

## 二、MiniMax Design 端调研

### 2026-12-12 统一能力注册表与提交协议复核

- 本机安装版本仍为 Windows `4.0.22.184`，本轮没有发现或安装更新的客户端二进制；这里的“升级后复核”指对运行中网关暴露出的新版统一能力目录和服务端参数契约重新取证，不写成已核验某个更高版本客户端。
- 从运行中 Design 的 `GET http://127.0.0.1:8001/api/v3/capabilities` 取得 HTTP 200 快照，共 **64 项**。该接口是统一能力注册与参数 schema，不是实际出站路由表，也不代表当前账户可提交、已计费或本地权重已安装。

| operation | 总数 | 非 `localWorkflow` | Design 内置 `localWorkflow` |
| --- | ---: | ---: | ---: |
| `generate_image` | 33 | 20 | 13 |
| `generate_video` | 24 | 9 | 15 |
| `generate_speech` | 3 | 3 | 0 |
| `generate_music` | 3 | 2 | 1 |
| `edit_media` | 1 | 1 | 0 |
| **合计** | **64** | **35** | **29** |

- 35 项非本地条目包括 11 个图片模型、9 个图片工具、6 个视频模型、3 个视频工具、3 个语音能力、Music-3.0 与 Eleven Music V2，以及 1 个同步转写。图片模型 ID 为 `MiniMax-H3-Image`、`MiniMax-H3-Image-Highspeed`、`gpt-image-2.6-sunburst/flare`、`gpt-image-2.5-sunburst/flare`、`gpt-image-2`、`nano_banana_2_flash`、`nano_banana_2`、`doubao-seedream-5-0-pro-260628`、`midjourney-8.2`。其中 2.6 两项声明 PNG/SVG/GIF、透明背景、quality 和 GIF 帧参数；这些是目录契约，不是当前 H3 Image 代理已具备的输出能力。
- 29 个内置本地条目为 15 个 H3 视频工作流、13 个图片工作流和 1 个 Music3 工作流。H3 部分由轻量/满血、官方超清及扩写、fal realism LoRA 等组合，各含 T2V、首尾帧 I2V、多参考 R2V；图片部分含 SD1.5 测试、8 个 Qwen Image 2.1/Turbo/BF16 条目和 4 个 H3 Image/BF16 条目。**全部为 `installed=false`、`selectable=false`、`readiness=missing`**，只能记为目录出现，不能记为 Design 本地生成已可用。
- Design 自己的本地 ComfyUI 运行时使用 `127.0.0.1:18188`、独立插件/Python 环境及 `/api/comfyui/*`；本仓库代理使用 `8787` 和外部 ComfyUI 三实例。两者目前没有自动发现、安装或工作流共享关系，上述 `localWorkflow` 的缺失状态也不能用来判断外部三实例的节点和权重。

新版渲染层和网关还可见 `/api/generate/video/submit`、`/api/generate/image/submit`、`/api/generate/music/submit` 等统一生成入口；但网关内 MiniMax H3 adapter 仍向本代理暴露旧版 `/api/v1/video/minimax-v3/generate` 和 `/continuation/generate`。因此不能仅凭新入口名称断定旧路由已失效，也不能把每个能力 ID 直接映射到某个旧 provider URL。本轮没有逐模型抓取全部真实出站请求，完整映射仍以实际提交样本为准；本仓库当前实现见 [README 请求接管规则](../README.md#二请求接管规则)。

#### H3 与 H3 Max 的目录契约

- 标准 H3：`mode=reference|first-last-frame`，默认 `reference`；`resolution=768p|2k`，默认 `2k`；`audio` 默认 true；`duration=4..15`，默认 5；比例包括 `adaptive`、`16:9`、`4:3`、`1:1`、`3:4`、`9:16`、`21:9`，默认 `adaptive`。
- 标准 H3 reference 最多 15 个媒体：9 图、3 视频、3 音频，`videoAudio=3`。视频和音频均要求 2–15 秒、各自总时长最多 15 秒；视频最大 50 MiB，音频最大 15 MiB，音频扩展名 `.mp3/.wav`。目录还声明视频 FPS 23.5–60.5、素材尺寸和比例限制。标准 H3 续写是在 `reference` 模式传一个源视频并描述后续动作，不等同于独立的 `/continuation/generate` 路径。
- `first-last-frame` 最多 2 图、`lastFrameOnly=true`，按顺序绑定开场帧和可选结束帧，不能混合其他媒体；使用源帧比例，固定比例会被拒绝。Design 本地 H3 I2V 条目的说明明确第一张是开场帧、第二张是结束帧，并可用 `null` 表示空开场帧；因此单图或空首帧的实际序列化仍需抓包确认，不能简单假定首帧必需。这些本地条目当前同样全部 missing。
- H3 Max 另有 `text-to-video` 模式；`resolution=480p|768p`，默认 `480p`；时长 5–15；`prompt_expansion_mode=disabled|balanced|quality`。reference 至少需要 1 个图或视频，音频不能脱离视觉输入；text-to-video 要求固定比例。不能把这些字段和限制直接并入标准 H3 spec。
- 网关静态 payload 已直接核对：普通 H3 生成写 `model`、`prompt`、`generate_audio`（H3 Max 系列除外）、`ratio`、`duration`、`resolution`；首末帧写 `first_frame_image`、`last_frame_image`；多参考写 `reference_images`、`reference_videos`、`reference_video_durations_ms`、`reference_audios`；H3 Max 还可写 `prompt_expansion_mode`。视频续写另有 `videoContinuationPath`，提交 `model`、`prompt`、`video_url`、`duration` 等字段及独立约束。

当前 `WorkflowManager` 的选择和绑定仍以 T2V、首帧 I2V、R2V、恰好四图 multiframe、控制视频和 continuation 为准。`_populate_media_context()` 会建立 `reference_video_1..N`，但生产配置只有控制视频的 `174.inputs.file` 一个槽位，超过一个视频会报错；它不是上述最多三个参考视频的完整实现。`last_frame_image` 会保留在上下文里，但生产首帧 I2V 没有尾帧绑定。路由层也没有按 `model` 排除 H3 Max，因此“到达旧 endpoint 后进入标准 H3 spec”与“H3 Max 实际走该 endpoint”必须分开表述，后者尚未抓包确认。

#### 图片、视频和同步工具的新增参数

| 能力 ID | 目录中的关键输入 | 当前对照要点 |
| --- | --- | --- |
| `generate_image:redraw` | 1–2 图；`resolution=1k/2k/4k`；`aspectRatio` | 已知最终请求把 bbox 写入提示词；符合代码白名单的 Seedream 5.0 Pro 请求进入独立 `seedream_redraw`，bbox 转 mask，首图为画布；分辨率按重绘 spec 映射，不套用通用 Edit 的比例裁剪/pad；2026-12-12 真实 GPU 抽验 3/3 框内显著重绘、框外逐像素不变，框内背景不延续原网格，见 [Windows 核验记录](../VERIFICATION-WINDOWS.md#重绘与擦除真实-gpu-验收2026-12-12) |
| `generate_image:erase` | 1 图；必需 `bboxes`；归一化 0..1000，`x1<x2`、`y1<y2` | 已知固定提示词形态由代理解析 bbox 并进入 `seedream_erase` 专用 mask/局部采样/合成模板；目录中的 `bboxes` 字段不等于旧 V2 最终请求也有顶层字段。模拟渲染和节点兼容检查已通过，真实生成尚未验收；2026-12-12 真实 GPU 抽验：多框 2/2 移除目标但留方形残影，单框固定提示词 7/7 未移除目标（剥离 `<bbox>` 后“仅擦除 区域”缺少对象语义），见 [Windows 核验记录](../VERIFICATION-WINDOWS.md#重绘与擦除真实-gpu-验收2026-12-12) |
| `generate_image:outpaint` | 1–2 图；必需 `aspectRatio`；`resolution=1k/2k/4k` | 已知旧 V1 Nano 固定扩图协议可被白名单识别；单图画布且有非空 `org_input` 时进入独立 `nano_outpaint`，恢复几何并生成扩展区 mask，由 FLUX.1 Fill dev fp8 只重绘扩展区后回贴原画布，不可靠时回退普通 H3 Edit。节点与权重已只读核对，真实图片与生成效果未验收；统一新入口的其他 payload 仍需抓包 |
| `generate_image:super_resolution` | 1 图；可选 `targetWidth/targetHeight`，范围 1–8192 | 代理另接受 `multiple`，有效参数进入 SeedVR2；以 README 当前规则为准 |
| `generate_image:remove_background` / `layer_decompose` | 各 1 图 | 分别需要 alpha 抠图和多图层输出协议 |
| `generate_image:multi_shot` | 1 图；水平角、垂直角、`zoom` | 已有开关控制的 H3 提示词近似和固定 DAG 转换，尚无真实 GUI 验收 |
| `generate_image:storyboard` | 1–4 图；`grid_setting`、`cell_ratio` | DAG 协议已静态核对；默认云端透传，`desktop.storyboard_local` 开启时仅 `2×2` 进入共享提示词/参考图的四镜本地编排、FFmpeg 拼版和 `storyboard_image` 映射；其他网格返回参数错误。真实 GPU、Design 切分/回写和完整恢复未验收，详见下文及 [README](../README.md#storyboard-vibe-dag实验性) |
| `generate_image:relight` | 画布协议恰好 2 图；`light1/2/3`、`background`、`effect`、`user_intent` | 已有独立开关控制的 H3 提示词近似生产转换、DAG 输出映射和模拟回归；尚无真实 Design 运行时样本及生产 GUI/GPU 端到端验收；独立探针真实生成范围见本节末尾 |
| `generate_video:enhance` | 1 视频；必需 `resolution=720p/1080p/2k/4k`、`fps=30/60` | 与图片增强是不同能力，当前未接管 |
| `generate_video:h3_super_resolution` | 1 视频 | 当前未接管，未确认其与 enhance 的实际上游差异 |
| `generate_video:erase_subtitle` | 1 视频；`mode=Subtitle/Text`；Text 使用归一化 0..1 的 `regions` | Subtitle 自动检测且不需要区域，Text 需要区域；当前未接管 |
| `generate_speech:voice_isolation` | 目录声明 1 个音频 | 当前未接管；不要与视频音轨分离混为一谈 |
| `edit_media:transcribe` | 必需 `mode=lyrics/subtitle`；`language=auto/zh/en/other`；1 个音频或视频 | subtitle 返回纯 SRT 文本 Resource，lyrics 返回带时间轴的歌词文本 Resource；当前未接管 |

本次快照没有出现 `generate_image:panorama` 或音乐封面能力 ID，但旧路由扫描仍可见 `/api/v1/audio/music/cover/generate`、`/api/v2/audio/music/cover/generate` 等字符串，匿名动态模型目录也曾出现音乐封面。因此只能写“未出现在本次统一注册表快照”，不能写“入口已删除”。

### 2026-12-12 重绘、擦除与扩图协议及本地边界

- Seedream 静态 `buildSeedreamBody` 与一次 Windows 真实重绘运行记录交叉表明：`POST /api/v2/image/seedream/generate` 的最终 JSON 使用 `model`（已知样本为 `doubao-seedream-5-0-pro-260628`）、`image_paths`、`aspect_ratio`、`size` 和 `prompt`；没有独立的 `operation`、`capability_id` 或顶层 `bboxes`。`<bbox>x1 y1 x2 y2</bbox>` 已进入提示词，坐标为归一化 0..1000，并要求 `x1<x2`、`y1<y2`。真实样本、任务 ID 和证据边界见 [Windows 核验记录](../VERIFICATION-WINDOWS.md#seedream-重绘与-nano-扩图协议核对2026-12-12)。
- 擦除使用固定提示词：单框以“请编辑图1，仅擦除”开头；多框同样以该前缀开头并列出多个 `<bbox>`，要求仅修改这些区域、区域外保持不变。当前重绘白名单要求模型、1–2 张图、有效 bbox 且非该固定擦除前缀，并选择独立的 `seedream_redraw`；擦除白名单另行要求同一模型、恰好 1 张图、固定前缀及 1–100 个有效框，并选择独立的 `seedream_erase`。这是已知客户端协议的内容识别，不是 UI 来源证明，也不覆盖未来版本的新提示词。未命中时安全回退云端，具体校验和输入映射以 [README](../README.md#21-minimax-design-图片工具路由) 为准。
- Nano Banana 扩图的已知主链是 `POST /api/v1/image/nano_banana/generate`：`model_name=nano_banana_2`、非空 `image_paths`、`aspect_ratio`、`resolution` 和固定长提示词。当前 4.0.22 安装中的提示词长 1304 字符，UTF-8 SHA-256 为 `2df5cecd0f2b7e620f2bc2d17128b34528fa07c74ea2266395c72eb151ec3e9d`。客户端同步等待并读取顶层非空 `image_url`，不是 V2 任务 ID 加轮询；因此代理本地等待后补回该字段。4.0.18 旧静态资料与 4.0.22 当前安装相互印证，但没有取得真实扩图完整 HAR。
- 同日继续追踪 4.0.22 渲染层和网关：扩图确认时先由归一化画布矩形计算 `targetWidth`、`targetHeight`、`offsetX`、`offsetY`，`compositeOutpaintCanvas()` 新建白色目标画布并按偏移绘制原图，导出 `outpaint-input.png`；随后引用顺序为该画布图、可选原图。网关 `submitCloud()` 最终提交 `prompt`、`model_name=nano_banana_2`、`image_paths`（仅烘焙画布图）、可选 `org_input`（原图，准备失败只记日志并省略）、`aspect_ratio`、`resolution`。不存在独立的方向、偏移或缩放 JSON 字段；`aspect_ratio` 由 `snapAspectRatio()` 按对数距离吸附到最近预设，可能不等于手工画布的精确比例。上述为静态代码路径，不是运行时 HAR；文件摘要和调用链证据见 [Windows 核验记录](../VERIFICATION-WINDOWS.md#seedream-重绘与-nano-扩图协议核对2026-12-12)。
- 重绘与擦除均已按“坐标转 mask、局部采样、输出尺寸映射和首图合成”接入，分别使用完全独立的 `api_image_minimax_h3_seedream_redraw.json` 与 `api_image_minimax_h3_seedream_erase.json`，不再把 bbox 仅作为文本交给普通 H3 Edit；具体节点和输入规则见 [README](../README.md#31-实际模板)。重绘完整模板已通过 `8000`、`8001`、`8002` 的只读节点类、模型引用及输入/连接结构检查，擦除已通过 `8000` 的节点/模型兼容检查，具体范围和证据见 [VERIFICATION](../VERIFICATION.md#seedream-重绘独立工作流模拟回归2026-12-12)。
- 节点兼容和模拟渲染只证明工作流可构造，不证明标准 H3 Image 适合 inpainting，也不证明生成尺寸与 latent 对齐、多框区域关系、第二参考图语义、边缘融合或区域外保持达到官方效果。多个 bbox 当前取 mask 并集并共用同一段全局提示词，不等价于逐框绑定不同重绘指令。两类请求的真实 ComfyUI 提交、输出下载、多框质量及 Design GUI 均未验收；若标准 H3 的噪声掩码响应不足，仍需评估真正的局部 inpainting 模型，不能把当前模板称为等价重绘或擦除。此前“重绘只把 bbox 交给普通 Edit”的结论仅适用于本轮独立模板接入前。
- 2026-12-12 真实 GPU 抽验（15 个任务，直接经代理提交，未经 Design GUI）补足部分空白：重绘框内重绘、框外逐像素不变；多框擦除可移除目标但留下方形残影和白色伪影；单框固定提示词连续 7 次未移除目标，原因是剥离 `<bbox>` 后提示词只剩“请编辑图1，仅擦除 区域……”，缺少被擦对象语义，同一 bbox 改用自然语言描述后成功。指标、任务 ID 和证据路径见 [Windows 核验记录](../VERIFICATION-WINDOWS.md#重绘与擦除真实-gpu-验收2026-12-12)；生产提示词转换未修改。
- Nano 扩图已在上述静态画布协议之后增加最小专用闭环：仅对单图画布和非空 `org_input` 恢复原图位置/尺寸，生成扩展区 mask，并以原画布作为最终合成底图；几何恢复或分析素材读取失败时回退普通 H3 Edit。此前“不解析 `org_input`、没有独立 mask 和原图合成保护”的结论只适用于该闭环接入前。当前只有合成图单元测试、代理模拟和三实例只读预检，真实客户端压缩图的配准、实际生成、原图保持、Design 画布回写及云端等价仍未验证，证据见 [VERIFICATION](../VERIFICATION.md#nano-扩图几何恢复最小闭环模拟回归2026-12-12)。

### 2026-12-12 本地网关与图片工具入口结构（CDP 真实指针取证）

- 入口链路：4.0.22 渲染层不直连云端，统一调用本机网关 `http://127.0.0.1:8001/api/v3/*`，本轮在运行中客户端确认 `GET /api/v3/capabilities`、`POST /api/v3/canvas/commands` 等调用；网关再按自身上游配置出站（普通云端走 `CLOUD_GATEWAY_BASE_URL`，Vibe 走 `HILO_VIBE_BASE_URL`）。因此工具的真实出站形态只能在网关上游侧观察，不能由画布 DOM 或能力目录反推。
- 取证方式：以 `HILO_LOCAL_CLOUD_GATEWAY_BASE_URL` 和 `HILO_VIBE_BASE_URL` 同时指向本地记录代理（`generated_files/design-request-capture-20261212/record_proxy.py`，监听 `127.0.0.1:8899`，扩图/多宫格逐请求写 `capture.jsonl`，全景图写 `capture-panorama.jsonl`），再用 `--remote-debugging-port=9222` 启动客户端，通过 CDP 投递真实指针事件。记录代理是非生产验收工具：非目标请求转发本仓库代理 `8787`，扩图、多宫格和图片类请求只记录不转发并返回合成任务标识，属 **Mock 下游**，不产生云端计费与真实生成结果。
- 画布图片节点 DOM 锚点为 `[data-action-ui-id="canvas.image-node"]`；对其执行脚本 `.click()` 不会选中，必须投递 CDP `Input.dispatchMouseEvent` 的 `mouseMoved`/`mousePressed`/`mouseReleased`。选中后工具条才出现，工具条按钮位置随节点位置变化，每次提交后画布还会因新增节点整体位移，复用时必须重新取坐标。
- 已确认 action id：`canvas.image-tool.crop`（裁剪）、`canvas.image-tool.super-resolution`（高清）、`canvas.image-tool.redraw`（重绘）、`canvas.node-panorama-reference`（全景图）、`canvas.toolbar-dropdown-more`（更多）。更多菜单可见顺序为：水印、擦除、扩图、去背景、调色、旋转、多宫格、标注、宫格切分、编辑工具栏，对应 `canvas.image-tool.watermark`、`.erase`、`.outpaint`、`.color-adjust`、`.rotate`、`.storyboard-grid`、`.image-inplace-edit`、`.split-grid`、`.customize-toolbar`。
- 工具面板的按钮多数**没有** `data-action-ui-id`，需按 `aria-label` 定位；本轮三个面板的实测结构如下：

| 面板 | 容器 | 关键控件与实测值 |
| --- | --- | --- |
| 扩图（`canvas.image-tool.outpaint`） | 标题文本“扩图”的 260 像素宽面板，**不是** `[data-popover-card]` | 缩放比例 `1x`、分辨率 `2K`、预设 `通用`、`原始比例` 与 10 个比例按钮；底部 `aria-label=取消`、`aria-label=生成` 两个图标按钮，面板内显示 60 积分 |
| 多宫格（`canvas.image-tool.storyboard-grid`） | `[data-popover-card]`，620×272 | 提示词计数 `0 / 5000`、单格比例 `16:9`、网格按钮矩阵（`aria-label` 形如 `3 × 3`，不可用组合带“此比例下无法使用此布局”）、`添加参考图`、`生成`；提示词为空时 `生成` 为 disabled |
| 全景图（`canvas.node-panorama-reference`） | `[data-popover-card]`，620×272 | 提示词计数 `0 / 7500`、比例与分辨率 `2:1 · 2k · 低`、参考图位（可从画布节点带入）、`生成`，面板内显示 60 积分 |

- 扩图真实出站请求（`POST /api/v1/image/nano_banana/generate`）：请求体键为 `prompt`、`model_name`、`image_paths`、`org_input`、`aspect_ratio`、`resolution`，无独立方向、偏移或缩放字段。本次样本 `model_name=nano_banana_2`、`aspect_ratio=16:9`、`resolution=2K`；`prompt` 长 1304 字符，SHA-256 为 `2df5cecd0f2b7e620f2bc2d17128b34528fa07c74ea2266395c72eb151ec3e9d`，与静态记录一致；`image_paths` 只有 1 张，是 `data:image/webp` 的烘焙画布图（895,676 字节），`org_input` 是 5,797,371 字节的原图 data URL，请求体总长 8.9 MB。这与“客户端把原图位置与白色扩展区烘焙进首图、另传 `org_input`”的静态结论一致。脱敏归档见 `generated_files/design-request-capture-20261212/outpaint-request-20261212.json`。
- 多宫格真实出站请求（`POST /vibe/dag/508770976364388360/run`）：顶层键为 `inputs` 与 `asset_keys`，`inputs` 为 `grid_setting`（JSON 字符串）、`user_prompt`、`aspect_ratio` 和四个 `reference_image_*`（缺位为空字符串）。本轮取得 `3×3` 与 `2×2` 两个真实样本，`grid_setting` 分别为 `{"rows":3,"cols":3,"cell_ratio":"16:9"}` 和 `{"rows":2,"cols":2,"cell_ratio":"16:9"}`，两者 `aspect_ratio` 均为 `16:9`；`reference_image_1` 是提交前经 `POST /api/v1/files/upload` 上传得到的 CDN 地址，上传体键为 `file_data`（PNG data URL）与 `file_prefix`。这与静态核对的提交形态一致，并补充了“参考图先上传再引用”的前置步骤。脱敏归档见同目录 `storyboard-requests-20261212.json`。
- 全景图真实出站请求（`POST /api/v2/image/openai/generate`）：改用项目中一张已成功加载的普通 PNG 图片节点后，面板自动带入 1 张参考图；用户提示词为空，客户端仍自动组合固定提示词 `Generate a 360-degree equirectangular panorama with seamless left and right edges, full horizontal 360° and vertical 180°, including zenith and nadir. an immersive 360 degree environment`。请求体键为 `prompt`、`model`、`size`、`image_paths`、`quality`、`n`，本次 `model=gpt-image-2`、`size=2880x1440`、`quality=low`、`n=1`；`image_paths` 只有 1 个 PNG data URL，字符串长 6,738,502，解码后 5,053,858 字节，请求 `Content-Length` 为 6,738,785，日志完整未截断。随后轮询 `GET /api/v2/image/openai/tasks/cap-image-0001`。脱敏归档见 [panorama-request-20261212.json](../generated_files/design-request-capture-20261212/panorama-request-20261212.json)。
- 早期两次全景提交未取得生成 POST：一次在渲染层报 `[panorama] Generation failed: Error: 相连的输入尚无可用图片，请先上传或生成图片`；另一次面板看似已带入参考图、输入 28 字符提示词且 `生成` 可点击，但网关与记录代理均无生成 POST。静态 V3 `CanvasPage` 显示，全景节点已有首条入边却无法从当前画布视图和引用草稿解析可用资源时，会在 `derive`/`start` 前抛出 `canvasV3.generation.referenceNotReady`（中文即“相连的输入尚无可用图片，请先上传或生成图片”），与上述失败现象相容；但当时没有逐节点读取完整草稿，不能把两次失败都唯一归因于这一分支，也不能由本次成功样本排除旧动态模型目录中的 `minimax` 或其他 provider 分支。
- 运维注意：带 `HILO_BODY_DEBUG=1` 启动时，网关在 `formatBodyDebugLine` 抛 `TypeError: Cannot read properties of undefined (reading 'length')`，会把扩图提交等 POST 直接吞掉且客户端无提示；去掉该变量后同一操作才产生上述真实请求。该变量不适合在需要提交生成请求的取证会话中开启。
- 证据边界：本节是 4.0.22 的静态代码核对加运行时 UI/DOM/网关日志与记录代理取证。扩图、多宫格和全景图的生成/DAG 请求是真实客户端发出的出站请求，已观察的生成轮询也被 Mock 拦截，因此**没有**真实云端生成结果、计费、画布回写或质量验收；多宫格前置的参考图上传 `POST /api/v1/files/upload` 未拦截，是真实云端上传（不属生成计费）。当前代理接管规则以 [README](../README.md#21-minimax-design-图片工具路由) 为准，本次取证的运行记录见 [Windows 核验记录](../VERIFICATION-WINDOWS.md#design-图片工具入口结构与出站请求取证2026-12-12)。

### 2026-12-01 MiniMax Design 模型服务计费调研

- 调研范围为 MiniMax Design 国内版客户端、MiniMax 开放平台 API 与本地 ComfyUI 三套独立计费体系；资料是带日期的快照，后续应以提交任务时的官方规则和实际计费结果为准。本轮只读调研，未提交模型任务、未修改官方参考件或代理行为。
- Design 官方[积分规则](https://design.minimax.cn/media-plan/protocol/points-rules)将视频、图片、TTS、音乐、Agent/LLM 和部分 AI 工具列为积分服务；积分类型包括充值积分、订阅会员权益积分、运营活动赠送积分和兑换码积分。存在免费积分不等于模型永久免费，失败、审核拦截、提交失败或超时的退积分规则以官方条款为准。
- 国内版[订阅页](https://design.minimax.cn/media-plan/subscribe)当时列出 Starter、Plus、Pro 月付价格分别为 ¥65、¥499、¥1,399，每月积分分别为 10,000、87,000、270,000；新用户免费积分自到账起 3 天有效，会员积分 31 天，充值积分 1 年。Music 3.0 套餐预计数量分别为 500、4,350、13,500 首，折算均约 20 积分/首；这只是订阅页套餐参考值，不是所有参数和任务下的固定单价。
- 本机官方应用 `GET /api/v1/billing/promotion` 与 `GET /api/v1/models/config` 均返回 HTTP 200。普通 H3 Image 的活动字段为 `priority_free_count`，表示优先使用免费次数；H3 Image Highspeed 的 `ruleDesc` 明确为“当前模型不参与免费次数活动”。因此只能记录普通 H3 Image 当时存在限次免费活动，不能扩展成 H3 Image 全部模式或其他模型永久免费；免费次数余额、适用账户、活动期限和结束后的积分单价均未取得。
- promotion 中各套餐存在 `grantsAmount=3000`，但 `ruleDesc=""`，不能仅凭该字段断言所有新注册用户无条件获得 3000 积分。公开计费表另显示“年卡活动：购买年卡，未来1年年卡有效期内H3系列+Wan3.0+图片模型消耗永久降低20%”；这是年卡有效期内的折扣，不是免费。
- 当时 models/config 列出的模型如下；除上述普通 H3 Image 限次活动外，没有取得这些模型永久免费的官方依据，逐项积分单价仍未确认：

| 类别 | 模型 |
| --- | --- |
| 文本 | MiniMax-M3、K3 |
| 图片 | Seedream-5.5、Seedream-5.0、Nano-Banana-Pro、Nano-Banana-2、Nano-Banana |
| 视频 | MiniMax-H3、MiniMax-H3-Max、Vidu-Q3、Kling-3.0、Wan-3.0、Sora-2、Grok-Imagine、Veo-3.1、Seedance-2.0 |
| 音频 | Speech-2.8-HD、Speech-2.8-Turbo、Music-3.0、MiniMax-Voice-Clone |

- 官方订阅页链接的[线上模型参数选项与计费明细](https://vrfi1sk8a0.feishu.cn/wiki/NSOPwofCnikYPqkSqUzcsbW1nGe?sheet=1c8YYE)可识别 `【视频】模型计费`、`【图片】模型计费`、`【音频】模型计费`、`【文本】模型计费` 四个子表，但匿名访问均提示“暂无当前工作表查看权限”，未读到完整单元格。未初始化 Lark 账户授权，也未修改表格；因此未把表格外壳或订阅页预计数量写成完整逐模型价格。
- `GET /api/v1/billing/pricing` 返回 HTTP 500，错误为 `missing user_id` / `user_id must be a positive integer`。未猜测或盗用用户 ID，登录账户对应的完整价格响应、实际扣分及免费次数余额均未验证。
- [开放平台按量价格](https://platform.minimaxi.com/docs/guides/pricing-paygo)当时列出 H3 768P ¥0.50/秒、2K ¥0.80/秒，H3-Max 480P ¥0.33/秒、768P ¥0.50/秒；H3 输入音频免费，5 张以内输入图片免费，超出部分 ¥0.20/张，输入视频按时长和生成分辨率收费。这些价格仅属于开放平台 API，不能套用到 Design 客户端积分。
- 开放平台音乐部分明确：自 2026-08-20 起，付费音乐/歌词 API 不再面向新用户，Music-3.0-free、Music-2.6-free、music-cover-free 已停止；表中 Music-3.0 ¥1/首和歌词 ¥0.05 为已下线项目。这不代表 Design 客户端 Music-3.0 免费或下线。
- [H3 官方页面](https://design.minimaxi.com/h3)将开放权重免费与托管 API 按量收费分开；本地运行仍承担自有硬件和电力成本。本地代理接管与官方计费是正交维度：当前真实 Design 端到端范围以 [VERIFICATION 未验证项](../VERIFICATION.md#未验证)中的边界为准，本轮没有进行账户积分前后对照，不能声称本地接管后 Design 客户端完全零扣分；未接管工具仍走官方云端并遵循其规则。

### 2026-12-01 MiniMax Design 模型目录界面截图记录

- 用户提供了 7 张 MiniMax Design 模型选择界面截图，拍摄时间约为当日 09:30–09:33。以下按 Agent、视频、图片和音频四类整理，共 28 个去重展示项；General Image 2、General Image Pro 在相邻滚动截图中重复出现，图片类只各计一次。
- 本记录只证明截图当时的界面展示名称与标注，不代表已取得对应 API 路径、`provider`、`model` 标识或 ComfyUI 工作流，也不构成这些模型的云端调用、本地接管或真实生成验收。本轮未修改代码、配置或官方参考件。

| Agent 模型 | 截图标注与说明 |
| --- | --- |
| Gamma | 低；稳定、均衡，适合日常任务 |
| Gamma-Op 5.5 | 中；超高智能、价格适中，适合复杂任务 |
| Gamma-Astra | 低；效果更强，适合复杂任务、3D 建模等 |
| ark · ark-code-latest | 截图中处于选中状态 |

| 视频模型 | 截图分辨率标注 | 截图时长标注 |
| --- | --- | --- |
| MiniMax H3 | 768p–2K | 4–15 秒 |
| MiniMax H3 Max | 480p–768p | 5–15 秒 |
| SD 2.5 样片 | 480p | 4–15 秒 |
| SD 2.5 | 480p–1080p | 4–30 秒 |
| SD 2.0 满血版 | 480p–4K | 4–15 秒 |
| Wan 3.0 | 480p–1080p | 2–30 秒 |
| Wan 3.0 Prime | 480p–1080p | 2–30 秒 |
| Kling 3.0 Omni | 未显示 | 3–15 秒 |
| Kling Avatar | 未显示 | 未显示 |

| 图片模型 | 截图分辨率标注 |
| --- | --- |
| MiniMax H3 Image | 1K–4K |
| MiniMax H3 Image Highspeed | 1K–4K |
| Design Image 2.6 Pro | 1K–4K |
| Design Image 2.6 Fast | 1K–4K |
| Design Image 2.5 Pro | 1K–4K |
| Design Image 2.5 Fast | 1K–4K |
| Design Image 2 | 1K–4K |
| General Image 2 | auto–4K |
| General Image Pro | auto–4K |
| Seedream 5.0 Pro | 1K–2K |
| 悠船 8.2 | 1K–2K |

| 音频模型 |
| --- |
| Speech-2.8-HD |
| Seed Audio 1.0 |
| Music-3.0 |
| Eleven Music V2 |

- 与[当前实际模板](../README.md#31-实际模板)对照，本地生产配置仍只有 H3、H3 Image 和 Music-3.0 的专用模板；H3 Max、H3 Image Highspeed 及其余截图模型没有据此新增独立映射。实际请求由本地接管还是透传云端，仍取决于 API 路径、`provider` 和 `model`，不能仅凭上述界面展示名判断。

### 2026-12-01 H3 R2V 参考音频来源与代理消费链路调研

- 调研对象为本机 MiniMax Design `4.0.18.174` 的 `/Applications/MiniMax Design.app/Contents/Resources/gateway/dist/main.js`，其版本和 SHA-256 与 [macOS 核验记录](../VERIFICATION-MACOS.md#已核验)中的 macOS 实机记录一致；同时核对当时的 `proxy.py`、`workflows.py`、`comfy.py` 和官方 H3 R2V UI/API Format 参考件。本轮调研是静态代码与模板调研，未抓取或提交真实含参考音频的 R2V 请求，未修改代码、配置或官方参考件。
- **R2V 不隐式生产参考音频。**Design 的 R2V 调用链没有自动调用 TTS、声音克隆、声音设计或音乐生成；它消费用户已有音频或已有音频资产。客户端静态代码中另有独立的 `/api/v2/audio/tts`、`/api/v1/audio/voice_clone`、`/api/v1/audio/voice_design`、`/api/v1/music/generation` 等接口，可以先生成音频再作为后续任务素材，但不能据此声称 R2V 内部会自动完成这些前置任务。

Design 静态代码显示的提交链路：

1. `prepareMiniMax()` 收集 `audio_paths` 和 `reference_audios`，内部参数先由 `jsonList()` 归一化；H3 处理器再合并、去重，并读取模型目录中的 `hailuo_reference_audio_constraints` 检查数量和时长。该内部 JSON 字符串形态不能替代对最终出站请求的格式判断，具体动态限制也未在本轮固化为代理默认值。
2. 本地音频会先解码/探测；需要转换的格式经 FFmpeg 转为 MP3，再以 `file_prefix=audio` 上传。已有远程 URL 可直接复用。通用上传实现使用 `POST /api/v1/files/upload`，取得音频 URL；本轮未验证 `asset://` 的完整解析和上传路径。
3. 最终提交给 `POST /api/v1/video/minimax-v3/generate` 的 `payload.reference_audios` 是音频 URL 字符串数组，与 `provider`、`model`、提示词及其他生成参数一起提交。即“音频生产/上传”和“R2V 消费”是两个环节，不应在视频代理中隐式增加一次 TTS。

与当前代理实现的关系：本节只保留节点、模板和协议调研证据；路由选择、输入来源、数量与顺序、资产限额及 Music-3.0 边界统一以 [README](../README.md#二请求接管规则)、[输入与节点绑定](../README.md#四输入与节点绑定)和[请求体与输入资产限制](../README.md#53-请求体与输入资产限制)为准，真实生成与验收范围以 [VERIFICATION](../VERIFICATION.md) 为准。

- `ComfyUIClient` 的音频消费链路为 `reference_audios → 下载与音频 MIME/限额校验 → /upload/image → LoadAudio → MiniMaxH3ReferenceToVideo.ref_audios.ref_audio_N`；代理不做音频转码。
- 生产派生模板 `workflows/api_video_minimax_h3_r2v_audio.json` 中，`137/139/150–156` 的 `LoadImage` 分别连接 `136.inputs.ref_images.ref_image_0..8`，`147/148/149` 的 `LoadAudio` 分别连接 `136.inputs.ref_audios.ref_audio_0..2`。
- 官方 [R2V UI 参考件](../_ref_官方模板/H3/UI/05_参考生视频/video_minimax_h3_r2v.json)的说明文字明确列出 **最多 9 张参考图、3 个参考视频（每个可带配对音轨）和 3 段独立参考音频**。UI/API 默认序列化的槽位数量不能用于推断能力上限；`8000/object_info` 已直接确认 `ref_images`、`ref_audios` 均为 `COMFY_AUTOGROW_V3`，上限分别为 9 和 3。官方 [R2V API Format 参考件](../_ref_官方模板/H3/API/api_video_minimax_h3_r2v.json)未修改。
- **后续扩展边界**：参考视频及其配对音轨不同于现有运动控制视频和独立音频，仍需单独接入与验收，不能计入当前 R2V 能力。真实生成、文件校验和既有任务 history 逐槽绑定证据见 [VERIFICATION](../VERIFICATION.md#已核验)；参考音色及 `<Picture N>` / `<Audio N>` 的模型语义效果不属于代理验收范围。

### 2026-12-12 高清增强 enhance 协议与代理链路

- 核对对象为 Windows Design `4.0.22.184` 的渲染层与 `resources/gateway/dist/main.js`。高清面板按原图比例计算目标宽高，可见 `1K/2K/4K/8K` 选项；宫格切分的“生成高清图片”路径另可见 `multiple=2/4`。提交为 `POST /api/v2/image/enhance/generate`，请求包含单图 `image_url`、`tool_version="professional"`，并可能携带 `target_width`、`target_height` 和 `multiple`；目标宽高与倍数不是互斥字段。
- 查询复用普通图片任务路径 `GET /api/v2/image/enhance/tasks/{task_id}`，网关 `parseEnhanceResult` 最终读取成功响应中的单数 `image_url`。现有通用图片查询同时返回 `image_url` 和 `image_urls`，因此本地任务只需匹配 kind/provider，无需另设查询响应。
- 代理采用“完整目标宽高优先、倍数为辅”的归一化，并对缺失或无效缩放参数保留云端兜底；精确字段规则和当前接管范围以 [README](../README.md#二请求接管规则)及[输入与节点绑定](../README.md#四输入与节点绑定)为准。该结论来自静态协议核对和模拟回归，不是 Design GUI 真实生成验收。

### 2026-12-12 多角度 Multi-Shot 协议与代理链路

- 核对对象为本机 Windows Design `4.0.22.184`（显示版本 `4.0.22`、国内生产配置）的 `resources/app.asar` 渲染层代码和 `resources/gateway/dist/main.js`，并对照当日真实云端运行日志。ASAR 内主要模块为 `out/renderer/assets/connector-reference-kgywtqKY.js`、`out/renderer/v3/assets/CanvasPage-CPjUMVMe.js`；网关符号包括 `VibeMultiShotService`、`MULTI_SHOT_DAG_ID` 和 `parseMultiShotQuery`。本轮没有重新核对其他图片工具，也没有取得完整的 `POST /api/v3/execute` 外层 JSON，因此不补猜 node/document 等画布上下文字段。
- 工具只接受 **1 张参考图**。UI 的水平角范围为 `-180..180`、步长 5，垂直角为 `-30..60`、步长 5；提交前水平角按 `(angle mod 360 + 360) mod 360` 规范化为 `0..359`。`zoom` 只允许 `0 / 5 / 10`，分别对应远景、中景、特写。预设值如下，预设 ID 不进入最终 DAG：

| 预设 | H | V | zoom |
| --- | ---: | ---: | ---: |
| 平视 `eye-level` | 0 | 0 | 5 |
| 特写 `close-up` | 0 | 0 | 10 |
| 低角度 `low-angle` | 0 | -30 | 5 |
| 高角度 `high-angle` | 0 | 30 | 5 |
| 鸟瞰 `birds-eye` | 0 | 60 | 0 |
| 左侧 `left-side` | 270（显示为 -90） | 0 | 5 |
| 右侧 `right-side` | 90 | 0 | 5 |
| 背影 `back` | 180 | 0 | 0 |
| 荷兰角 `dutch` | 45 | -30 | 0 |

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
- **接入前该链路绕过 `8787`**：Vibe base 由 `HILO_VIBE_BASE_URL` 或 `HILO_APP_API_BASE_URL` 决定，而接入前的 `cloud_gateway_env_v1` 补丁和启动环境只覆盖 `cloudGateway.baseUrl`。真实日志显示素材上传等请求经过 `8787`，DAG 提交和轮询则直接访问官方 `hailuoai.com`，代理日志没有 `/vibe/dag/` 或 `/api/v3/execute`。因此，仅在 FastAPI 增加 DAG 路由不会自动接管；最小客户端改动也必须同时覆盖提交与查询，或让 `HILO_VIBE_BASE_URL` 指向代理并接受影响其他 Vibe 工具的范围。2026-12-12 已让适配器和控制台启动环境设置 `HILO_VIBE_BASE_URL`，并把目标 DAG 的本地任务状态和输出映射为上述查询协议；当前行为以 [README](../README.md#多角度-vibe-dag) 为准。安装版客户端对 `run_id` 和输出 URL 的具体解析及格式复核证据见 [Windows 核验记录](../VERIFICATION-WINDOWS.md#多角度-vibe-multi-shot-协议与链路核对2026-12-12)；真实 GUI 验收仍未执行。
- 本次真实云端任务的输入 URL 已下载核对，确为用户提供的整张 `2560×1440` 四格房间接触表；客户端“单图输入”指这整张图片，并不表示代理会自动拆成四个独立场景。真实云端任务的时间、参数证据和未验证边界见 [Windows 核验记录](../VERIFICATION-WINDOWS.md#多角度-vibe-multi-shot-协议与链路核对2026-12-12)。

### 2026-12-12 重打光 Vibe DAG 输入协议静态核对

- 核对对象为 Windows Design `4.0.22.184` 的 `resources/gateway/dist/main.js` 与 `out/renderer/v3/assets/CanvasPage-CPjUMVMe.js`（文件哈希见 [Windows 核验记录](../VERIFICATION-WINDOWS.md#重打光-relight-协议静态核对2026-12-12)），并参考 `out/renderer/assets/connector-reference-kgywtqKY.js` 的 Agent 调用。以下是静态调用链，不是运行时抓包；该静态核对阶段未提交真实重打光任务，现有日志中也未找到重打光请求样本。后续独立 H3 探针的真实 ComfyUI 生成见本节末尾及 [Windows 核验记录](../VERIFICATION-WINDOWS.md#重打光-relight-协议静态核对2026-12-12)。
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
- 提交响应取 `data.run_id`，轮询 `GET /vibe/dag/run/{run_id}`；完成后从 `data.asset_outputs` 查找 `key="relight_image_v4"`，再检查输出 `status="finished"` 和 `url`。`sensitive`、`failed` 或缺少结果 URL 均按失败处理。生产代理已在 `desktop.relight_local=true`（默认）时将该 DAG 转换为 H3 Image Edit，并在本地查询成功时映射为上述 `finished` / `relight_image_v4` envelope；关闭开关只让新提交走云端，已提交本地任务仍可查询。任务记录持久化 `vibe_dag_id`，避免服务重启后与 Multi-Shot 的 `image_1` 输出键混淆。官方画布固定提交两个图片引用；生产转换为兼容单图/手动请求，允许 `reference_img` 缺失或空白，存在时才附加第二张参考图，并将缺失的 `background` 归一为 `default`。
- **H3 适配边界**：H3 Image Edit 最多接收 16 张参考图，可以同时接收原图和灯光参考图，也可以把上述灯参数、背景、效果和意图转成自然语言提示；但它没有 `lightType`、方位角、仰角、强度等专用条件，第二张图也只能作为普通参考图，不能保证被理解为 3D 灯光设置。因此 H3 是可验证的近似路线，不等于还原云端的双图语义、光效或结构保持能力；Qwen Relight 不是使用 H3 的前置条件。独立探针及命令见 [README 的 H3 重打光近似探针](../README.md#h3-重打光近似探针)。2026-12-12 已用同一房间原图、模拟灯参数和一张同场景生成参考图完成 3 次真实 ComfyUI 生成，目视可见冷暖色调与光影变化，同时存在物件细节漂移；这不验证真实 Design 请求、真正 3D 灯光参考、精确灯光或结构保持、Design GUI 端到端及云端等价性。任务和观察证据见 [Windows 核验记录](../VERIFICATION-WINDOWS.md#重打光-relight-协议静态核对2026-12-12)。

### 2026-12-12 多宫格 Storyboard Vibe DAG 协议静态核对

- 核对对象为 Windows Design `4.0.22.184` 的 `resources/gateway/dist/main.js` 和 `resources/app.asar` 中的渲染层代码；网关 SHA-256 为 `521ea2850c887442001dc52f2cc58a40ec1606333b18cbe455de353d66b2362b`。本条目专指 `generate_image:storyboard` / `vibe_storyboard` / `N-Storyboard` 图片生成，不是泛指的剧本拆解、角色场景分镜 Agent Skill 或 storyboard-to-video 流程。本轮只读静态核对，未提交官方或本地生成任务，也未取得运行时请求样本。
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
- 该 DAG 的完成结果是一张总图，不是逐格图片列表。README 已记录普通宫格切分由 Design 本地处理，“生成高清图片”才进入 enhance／SeedVR2 链路；因此不能把本地接入误解为必须返回多个 `storyboard_image_N` 资源。实际画布如何保存切分后的每一格，以及非标准白名单网格的交互，本轮未做 GUI 验证。
- 当前代理已为该 DAG 增加默认关闭的 `2×2` 本地校验、转换、父任务编排和 `storyboard_image` 输出映射；关闭开关时仍按通用路径转发官方云端，未知 run 查询也回官方。开启后不接受其他网格，且不做自动拆镜。这只能说明代码路径和模拟回归已核验，不等于真实 Design GUI 的提交、轮询、切分和画布回写已经验收；当前行为以 [README](../README.md#storyboard-vibe-dag实验性) 为准。

## 三、ComfyUI 端调研

### 2026-12-12 三实例版本与候选模板索引

- 对 `10.203.3.52:8000/8001/8002` 做只读查询，系统信息中的 ComfyUI 版本均为 `0.48.0`；`/templates/index.json` 三份响应均为 981031 字节，8000 快照解析为 13 个分类、747 个模板。该数量只代表索引条目，不代表节点、依赖和权重完整。
- 图层和抠图等专用工具候选包括 `image_qwen_image_layered`、`image_qwen_image_layered_control`、`utility_birefnet_v2_remove_background`、`utility_rmbg3_remove_background`、`image_qwen_image_2_1_background_removal`。
- 重打光与扩图候选包括 `image_qwen_image_edit_2509_relight`、`flux_fill_outpaint_example`、`api_bria_image_outpainting`；放大候选包括 `utility_seedvr2_3b_int8_upscale_image`、`utility_seedvr2_7b_int8_upscale_image`、`utility_seedvr2_3b_int8_upscale_video`；音乐封面可见 `audio_yue2_music_cover`。
- H3 首末帧和 H3 Max 匹配到 `api_minimax_h3_flf2v`、`api_minimax_h3_max_flf2v` 及其他 `api_minimax_h3_max_*` 条目，本次未匹配到本地 `video_minimax_h3_flf2v`。这些 `api_` 条目是否需要外部鉴权、是否计费以及实际节点/模型要求均未核验，不能直接视为满足本地免费条件的候选。
- 上述条目在该次索引复核时均未进行节点 `object_info` 全量核验、权重加载或真实生成；其中 SeedVR2、BiRefNet V2、Qwen-Image-Layered 随后已完成各自的专项核验并见下文。其他候选接入前仍需按 [README 接入流程](../AGENTS.md#二接入或调整官方模板)核对 `class_type`、模型文件、输入输出和代表性 payload，不能以模板索引存在替代验收；已有单次直接生成证据也不替代代理接入和代表性 payload 回归。

### 2026-12-12 SeedVR2 本地放大映射

- 生产派生模板 `workflows/api_image_seedvr2_upscale.json` 将单图载入、alpha 合并、`ResizeImageMaskNode`、SeedVR2 预处理/条件、单步采样、VAE 解码和后处理串联，目标是先按 Design 的目标宽高或倍数调整输入，再执行 SeedVR2 放大并保存。官方 UI 模板中的 subgraph 已展开为 API Format，官方参考件未修改。
- `ResizeImageMaskNode` 在 `resize_type="scale dimensions"` 时使用点号输入 `resize_type.width`、`resize_type.height`、`resize_type.crop`；在 `scale by multiplier` 时使用 `resize_type.multiplier`。代理按请求模式裁剪另一组动态输入，避免同时提交不适用字段。具体模型文件名、节点要求和下载来源见 [README](../README.md#31-实际模板)。
- 三个已知实例均已注册本次使用的 SeedVR2 节点。部署两个权重后复查，三个实例的 loader 均列出固定的两个模型名，`image.enhance` 的代表性 payload 兼容性检查也全部通过；随后已在 `8000` 完成一次真实目标宽高模式生成。该结果只覆盖此实例和一组尺寸，Design GUI、`multiple` 分支、4K/8K、显存和画质边界见 [公共核验记录](../VERIFICATION.md#seedvr2-直接代理真实放大2026-12-12)。

### 2026-12-12 本地抠图与图层拆分部署及代理接入

- **BiRefNet V2 DIS5K**：权重已通过 ComfyUI assets API 部署到三实例共享目录，三台 loader 均可见；`8000` 已完成一张人物照片的直接 API 真实抠图。最终接线需保留官方模板的 `InvertMask`，再接入 `JoinImageWithAlpha`，否则会得到反相透明区域。该结果最初只证明单实例单图可执行；随后已增加生产模板和代理路由，并通过直接代理 HTTP 验证，但仍不代表 Design GUI 已接管，详见 [公共核验记录](../VERIFICATION.md#birefnet-与-qwen-layered-直接代理接入2026-12-12)。
- **Qwen-Image-Layered**：主模型与 layered VAE 已部署到三实例共享目录，三台 loader 均可见；`8000` 已完成一张人物照片、`layers=2`、4-step 的直接 API 冒烟生成，经官方 `LatentCut`／`LatentCutToBatch` 路径得到 2 张图层，并额外解码 1 张完整图，三者均为 RGBA。4-step 冒烟结果不代表生产画质；随后生产模板已固定 20-step 并完成直接代理响应转换和真实生成，但不代表 Layered Control、更多层数或 Design GUI 已接入，详见[公共核验记录](../VERIFICATION.md#birefnet-与-qwen-layered-直接代理接入2026-12-12)。

### 2026-12-12 多角度 H3 近似能力核查

- **Qwen 多角度引擎已接入但未验证。**官方模板 `template_qwen_multiangle.app`（Generate Multiple Angles with 3D Camera Node）使用 Qwen-Image-Edit-2511 int8、`qwen-image-edit-2511-multiple-angles-lora` 和 2511 Lightning 4-step，并要求 `<sks> [方位] [仰俯] [距离]` 提示词。代理新增 `image.multi_shot_qwen` 派生模板与该触发词前缀，默认替代 H3 引擎，`desktop.multi_shot_engine: h3` 可切回。2026-12-12 核对三实例 `/object_info`：`CameraAngle`、`FluxKontextImageScale`、`TextEncodeQwenImageEditPlus` 等节点均存在，但 2511 UNet、`qwen_image_vae` 与两个 LoRA 均未安装，预检会逐项报告缺失模型。当前只有离线渲染、单元回归和缺失权重预检，没有真实 GPU 生成、Design GUI 或云端等价性证据。
- **H3 Image Edit 没有相机/角度数值条件。**生产模板的用户指令写入节点 `43`，`MiniMaxH3ImageConditioning` 只接收 prompt、宽高、CLIP、VAE 和 `image_1..16`。因此 H3 可以把角度翻译成自然语言后尝试编辑，但无法保证精确方位角、仰俯角、透视或遮挡修复；代理已于 2026-12-12 按现有 H3 模板增加转换和 DAG 接入，但这只解决请求映射，不提供几何相机条件。
- **首轮真实质量验证不足以支持等价接管。**用户补充的官方正确结果为 `1672×936`，是高位斜俯视并伴随明显的房间方位变化，不是严格的垂直俯视或平面图。2026-12-12 已通过现有 H3 Image Edit 直接 API 完成三组真实任务，history 均核对了对应提示词、seed 和参考图加载。与官方任务同输入的整图 H3 结果也是单张高角度内景，窗户和书桌同样转到画面左侧，但床、门、柜体的组合及空间结构与官方结果明显不同，未复现其布局和物件关系；是否混用其他分格仅属视觉推断，未由内部机制证明。两个左上单格任务与官方整图输入不同，只作补充；其中强化“正上方垂直俯视”的第三组是额外提示词探针，不能用来判定 H3 对官方 `(0,60,0)` 的能力上限。任务与 prompt ID 见 [Windows 核验记录](../VERIFICATION-WINDOWS.md#多角度-vibe-multi-shot-协议与链路核对2026-12-12)。
- 2026-12-12 后续固定同一张 `2560×1440` 原始整图、同一 H3 Image Edit workflow、`8000` 实例、串行执行和 `2K` 分辨率，完成 **4 组提示词 × 3 个 seed** 的 12 个有效真实任务。P1 是当前生产使用的纯视角短语；P0 增加房间结构、家具、材质保持及防拼图约束；P2 在 P0 前说明四格是同一房间的不同视角；P3 再要求重复分格中的同一物体只能出现一次。12 个输出均为 `2720×1536` 完整 PNG、SHA-256 互不相同，history 中的提示词和 seed 均与清单匹配。
- 本轮目视对照显示，seed 会明显改变床位、方位、家具数量和材质，提示词也会改变构图与重复物体表现；P3 的 `20261212` 样本相对干净，但其他 seed 仍出现重复床或门，且该样本也未复现官方房间布局。本轮没有得到能在三个 seed 下稳定保持空间关系的提示词组合，因此暂不修改生产 `camera_prompt()`，也不把某个提示词或 seed 固化为通用方案。P2/P3 含有四格、房间和物体计数假设，只是当前样本的诊断探针，不是通用提示候选；后续若继续优化，仍应采用不依赖网格或具体场景的指令；该轮本身未覆盖非四格、非室内或其他主体。seed 只作为实验变量，生产多角度继续使用角度/zoom 通用短语和缺省随机 seed，普通图片 API 的显式 seed 不受影响。结论仅限当前宿舍四格图、模板、实例和轮次，不能据此计算成功率、角度误差或跨图一致性，也不能外推到任意输入图片。
- 2026-12-12 又以客厅、人物肖像、手表产品和山景 4 张公开非网格单图，在同一生产通用提示词下各跑 3 个 seed，12 个直接 ComfyUI 任务全部成功并通过 history、输入和输出哈希审计。视觉结果仍显示空间与细节重绘、人物面部和背景变化、手表数量由两块或正背两只减为一只，以及山景轮廓重绘；这说明单图输入链路不依赖网格或房间假设，但不代表跨主体的多角度几何、身份、数量或结构保持已通过。seed 只增加候选变化，生产提示词和随机 seed 规则不变。范围、尺寸及证据链接见 [Windows 核验记录](../VERIFICATION-WINDOWS.md#多角度-vibe-multi-shot-协议与链路核对2026-12-12)。
- 仍需覆盖其他水平角、左右方向、zoom、更多提示词策略以及更多主体和构图，不能给出与云端等价的结论。用户此前认可当前 H3 效果并要求先完成程序接入；2026-12-12 已增加开关控制的 H3 DAG 适配，但这一决定不代表角度精度或空间一致性已达标。真实 Design GUI/Vibe DAG 端到端验收仍未执行。任务 ID、产物及首轮同名输出异常见 [Windows 核验记录](../VERIFICATION-WINDOWS.md#多角度-vibe-multi-shot-协议与链路核对2026-12-12)。

### 2026-12-12 Storyboard 的 ComfyUI 实现边界

- **单次 H3 Image Edit 是改动最小的近似路线。**现有模板可接收提示词和最多 16 张参考图，覆盖该 DAG 的 1–4 图；代理可把 `user_prompt`、行列、单格比例和阅读顺序写入提示词，并把 `aspect_ratio` 映射到现有图片尺寸逻辑。但 `MiniMaxH3ImageConditioning` 没有 rows、cols、cell ratio 或格线条件，不能保证格数、布局、跨格剧情和角色一致性，也不能把提示词中的“九宫格”当作确定性排版。是否足以配合客户端普通切分，必须用真实样本验证。
- **逐镜生成后拼接是另一种产品语义。**可由分镜脚本或多个镜头提示分别生成 N 张图，再按顺序拼成一张总图。ComfyUI 官方 [`ImageGrid`](https://docs.comfy.org/built-in-nodes/ImageGrid.md) 节点负责把已有 IMAGE 列表按 `columns`、`cell_width`、`cell_height` 和 `padding` 合成一张图，不负责剧本拆解、镜头生成、身份一致性或自动切分。该方案能精确控制行列和每格画面，但需要新增镜头提示来源、一对多任务调度、顺序与失败聚合、尺寸归一及一个 Design run 的结果映射；成本、耗时和重试语义都不同于一次云端 DAG。
- 公开工作流不能直接视为本地等价物。Comfy Hub 的[广告分镜工作流](https://comfy.org/hub/workflows/comfy-for-advertising-storyboard-creation-88c94d64ca5d/)和 [3×3 Contact Sheet](https://comfy.org/hub/workflows/3x3-contact-sheet/)分别使用 GPT Image／Gemini 和 Nano Banana 等云端模型；分镜转视频模板还可能连接 Seedance／Kling 等付费 API。[Qwen-Image-2.1 Next-Scene LoRA](https://comfyui-wiki.com/en/news/2026-10-07-qwen-image-2-1-next-scene-lora) 提供“上一帧 + 下一镜头指令”的链式生成，属于另一种逐镜连续性方案，需要额外底座、LoRA 和节点适配，不是当前 H3 Image 模板已有能力，也未在本机核验权重或效果。
- 2026-12-12 已按上述思路完成首轮不经过生产路由的 H3 探针：固定同一房间参考图和角色文字设定、同一 seed，覆盖默认 `3 行 × 3 列 · cell_ratio=16:9`、`2 行 × 3 列` 和 `3 行 × 2 列`。三次均生成目标行列，无编号、字幕或额外面板，房间、服装和人物基调大体连续；但 `2×3` 前两格动作近似重复，非默认布局存在视角和细节漂移。任务 ID、输出路径及边界测量见 [Windows 核验记录](../VERIFICATION-WINDOWS.md#多宫格-storyboard-协议静态核对2026-12-12)。
- `3×3` 与 `2×3` 输出有接近等分位置的白色细槽，`3×2` 为深色细边界，因此具备程序化等分并清理边缘的几何条件；这尚未经过 Design 普通切分验证，不能据此保证客户端裁切坐标、去槽或逐格保存行为。
- 非默认布局不能仅凭 `cell_ratio` 推断每格的实际像素比例。首轮满幅等分后，`3×3` 单格约为 `853×480`（`16:9`），`2×3` 约为 `853×720`（约 `1.185:1`），`3×2` 为 `1152×576`（`2:1`）。后两组提示词仍写了“每格约 `16:9`”，与指定整图画布中的等大满幅网格存在几何冲突；模型实际填满总图，所以这些样本不能用于判定官方 `cell_ratio` 保真，也不能把单格比例偏差全部归因于 H3。
- 路线判断：首轮说明 H3 能一次生成可用的分镜联系表，值得继续做默认 `3×3` 的小范围验证；但单 seed、单参考图且未验证 Design 回写，不足以支持全网格白名单的确定性接管。若必须精确控制镜头数量、逐镜内容、人物一致性或每镜独立高清，逐镜生成后再用“逐镜生成 + ImageGrid”／本地排版拼接仍更可控；生产化仍需一对多调度、失败聚合和 Design 结果映射，不应被描述成同一 DAG 的轻量参数适配。
- 2026-12-12 已新增独立的 `scripts/probe_storyboard_shots.py` 最小原型：显式镜头清单、顶层共享参考图与提示词前缀、逐镜 seed、顺序提交、统一 `cover/contain` 尺寸归一及本地 FFmpeg 叠加拼版。其输入 schema、命令和产物以 [README](../README.md#storyboard-逐镜生成与本地拼版原型) 为准。该工具只验证逐镜生成和本地排版路线，不自动拆镜、不传递上一镜输出、不接 Storyboard DAG，也不代表跨镜身份连续性或真实 GPU 效果已通过；当前仅完成离线工作流渲染、命令行 dry-run 和合成图片 FFmpeg 测试。
- 2026-12-12 生产代理新增默认关闭的实验性 `2×2` DAG 接管：`src/storyboard.py` 负责请求校验/转换和无间隙单元格拼版，`src/proxy.py` 在一个父任务内顺序执行四次 H3 并只登记最终总图。它与上述显式镜头 CLI 原型相互独立，没有每镜独立提示词、父子任务表、完整提交对账或断点续跑。模拟路由、四镜调度、SQLite 终态、查询映射、生产模板四参考图渲染和真实 FFmpeg 输出已通过测试；真实 GPU 画面、跨镜一致性、Design 切分/回写及重启恢复仍未验证，证据见[公共核验记录](../VERIFICATION.md#storyboard-22-dag-模拟接管2026-12-12)。

### 2026-12-01 局域网 ComfyUI 官方模板包快照

- 对 `10.203.3.52:8000/8001/8002` 执行只读查询：通过 `/system_stats` 核对版本，通过 `/templates/index.json` 读取官方模板包索引，并在 `8000` 核对 `/api/workflow_templates` 与 `/workflow_templates`。未提交 `/prompt`，未消耗 GPU。
- 三个实例均为 ComfyUI `0.45.3`，官方模板包 `comfyui-workflow-templates` 均为 `0.11.107`。三份索引均包含 12 个顶层分类、678 个模板且模板名称均唯一；按 UTF-8 文本计算的 SHA-256 均为 `b1fc46781bcac88fa02f0f8245c9bf020696d4fdcf67f63ca6419193cac36c19`。这是三实例共享的同一套 678 项索引，不应累计为 2034 项。
- 官方索引分类及主要模型/用途如下；完整明细可在同版本实例的 `/templates/index.json` 重新读取：

| 分类 | 数量 | 主要模型或用途示例 |
| --- | ---: | --- |
| 基础 / 图像 | 222 | FLUX、Qwen-Image、FLUX.2 Klein、Grok、Recraft、HiDream |
| 基础 / 图像工具 | 48 | Topaz、BRIA、Magnific、SeedVR2、Marigold |
| 基础 / 视频 | 211 | Wan、MiniMax H3、Seedance、LTX、Vidu |
| 基础 / 视频工具 | 37 | 重构图、镜头控制、口型同步、角色替换、视频增强 |
| 基础 / 音频 | 43 | ACE-Step、ElevenLabs、Fish Audio、Stable Audio、MiniMax Music 3 |
| 基础 / 3D 模型 | 50 | Hunyuan3D、Meshy、Tripo、Rodin |
| 基础 / 矢量图 | 9 | Quiver、Recraft、Ideogram |
| 基础 / LLM | 22 | Claude、ChatGPT、Gemini、Qwen |
| 基础 / 节点基础 | 5 | 基础节点和入门流程 |
| 应用 / 产品与广告 | 11 | 商品图、产品视频、广告素材 |
| 应用 / 角色与时尚 | 12 | 角色一致性、换装、时尚编辑 |
| 应用 / 品牌与设计 | 8 | 品牌视觉、海报及设计素材 |

- MiniMax 相关条目覆盖 H3 文生视频、图生视频、参考图生视频、多关键帧、续片、Fun ControlNet Union，H3 Max/Turbo API、FastH3、Pika H3 等视频变体，H3/H3 Image 文生图与图像编辑，以及 MiniMax Music 3 文生音乐。[当前生产配置](../README.md#31-实际模板)所依据的官方 H3/Music3 基准名称均出现在该索引中；R2V 音频版和 H3 Image Edit 16 路版是代理派生文件，不计入官方索引原始条目。
- `8000` 的 `/api/workflow_templates` 与 `/workflow_templates` 均只返回 `comfyui-kjnodes` 下的 `leapfusion_hunyuuanvideo_i2v_native_testing`；它属于自定义节点示例，不计入上述官方模板包的 678 项。
- 本记录是带日期的在线索引快照，不替代[本地官方模板基准库总览](../_ref_官方模板/官方模板基准库总览.md)中的 22 份参考件清单。模板被索引收录不等于对应模型、自定义节点或权重已经安装；本次未逐一下载和核验 678 份工作流，也不构成这些模板的真实生成验收。
