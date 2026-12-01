# MiniMax Design 与 ComfyUI 能力调研及代理对照

> **适用范围**：MiniMax Design 端与 ComfyUI 端的带日期调研，以及四类模型能力与本地代理的对照关系。
> **核对日期**：2026-12-01。
> **文档边界**：当前路由、工作流和运行行为以 [README](../README.md) 为准；真实生成、部署记录和未验证项以 [VERIFICATION](../VERIFICATION.md) 为准；本地官方参考件清单以[官方模板基准库总览](../_ref_官方模板/官方模板基准库总览.md)为准。本文不把界面展示、模板收录或静态调研写成真实生成验收。

## 一、四类能力与代理对照

文本、图片、视频、音频四类主业务均已有至少一条路径：文本走 Ark，图片走 H3 Image，视频走 H3，音乐走 Music-3.0。主要缺口是图片专用工具，以及 TTS、声音克隆等音频能力。Ark 接入按用户提供现状记录，模型目录截图也显示 `ark · ark-code-latest` 被选中；该链路不属于本仓库代理，本文不将其记为本仓库完成的文本生成端到端验收。

[查看 SVG 原图](minimax-design-capability-proxy-map.svg)

![MiniMax Design 四类模型能力与本地代理关系图](minimax-design-capability-proxy-map.svg)

同类模型不逐项展开，按“一种业务保留一个代表实现”归并。

| 类别 | MiniMax Design 能力 | 当前实现与代理关系 | 本地候选／处理 |
| --- | --- | --- | --- |
| 文本 | Agent、LLM，M3、K3 等 | **已接入 Ark**。使用 Design 原生第三方接入，不经过 FastAPI 和 ComfyUI | 无需新增；Qwen3.5 等 LLM 模板仅作备选 |
| 图片 | 文生图 | **已本地接管**：4 个 provider 路由复用 H3 Image T2I；H3 的 `minimax` 路由已完成客户端端到端验收 | 保留现有实现 |
| 图片 | 重绘、擦除、单图编辑 | **已本地接管**：H3 Image Edit；真实 ComfyUI 生成通过，Design 工具端到端仅完成静态验证；当前只接受恰好 1 张参考图 | 保留现有实现；双图编辑需另扩展输入协议 |
| 图片 | 图层拆分 | 当前为**官方云端透传**，未本地执行，也未提交真实云端任务验收 | **Qwen-Image-Layered**；需适配 RGBA 多图层输出协议 |
| 图片 | 360° 全景 | 尚无专用全景语义；普通 generate 可能进入通用 T2I/Edit，其余走云端 | **Qwen Image 2512: 360 Panorama Image**；需独立模型映射和参数绑定 |
| 图片 | 高清增强 | 当前走云端 | **SeedVR2 3B Int8 Image Upscale** |
| 图片 | 扩图 | 当前走云端 | **Flux.1 Outpaint** |
| 图片 | AI 去背景 | 当前走云端 | **BiRefNet Remove Background** |
| 图片 | 多角度、重打光 | Vibe DAG 请求当前走云端 | 多角度选 **Qwen Multiangle**；重打光选 **Qwen-Image-Edit Relight** |
| 图片 | 多宫格 | Vibe DAG 请求当前走云端 | 建议编排现有图片生成，不必单独引入模型 |
| 图片 | 裁剪、旋转、翻转、本地抠图等 | Design 本地画布操作 | 无需代理、无需 ComfyUI |
| 视频 | T2V、I2V、R2V、多帧、控制视频、续片 | **6 类 H3 工作流均已接管并有真实生成记录**；其中 T2V、I2V 已完成 Design 客户端端到端验收 | 现有 H3 已覆盖视频主业务，无需新增 |
| 视频 | R2V 参考图与独立音频消费 | **已本地接管**：支持 1–9 张参考图和 0–3 路独立音频；直接代理 API 真实生成、文件校验及既有任务 history 逐槽绑定通过；模型参考效果不属于代理验收范围 | 使用代理派生 H3 R2V 模板；实现与证据见下文 |
| 视频 | Vidu、Kling、Wan、Sora、Veo 等其他同类模型 | 未逐一接管，通常继续官方云端 | 官方虽有对应模板，但按当前目标无需重复接入 |
| 音频 | Music-3.0 普通音乐生成 | **已本地接管**；器乐与带歌词人声均已通过 Design GUI 端到端；代理验收覆盖歌词绑定、真实生成和媒体有效，不评价唱词模型效果 | 保留现有 Music3 |
| 音频 | Speech-2.8 HD/Turbo，TTS | 当前走云端 | 使用云端 |
| 音频 | Voice Clone | 当前走云端 | 使用云端 |
| 音频 | 歌词生成 | 当前走云端 | 使用云端 |
| 音频 | 音乐封面、续写、参考音频 | 当前走云端；参考音频尚未接入本地 Music3 | 封面可选 **YuE2: Music Cover**；其余可暂缓 |

最小建设范围：

1. 直接保留 Ark 文本、H3 图片主生成、H3 六类视频和 Music-3.0。
2. 优先核验图层拆分、高清和去背景等本地候选；TTS、声音克隆使用云端。
3. 按需扩展全景、扩图、多角度、重打光和音乐封面。
4. 无需建设其他同类视频模型、本地画布操作或多宫格专用模型。

上述候选来自对同版本 ComfyUI `/templates/index.json` 的只读查询，仅说明官方工作流存在，不代表符合 [README 设计原则](../README.md#一程序职责)或已具备接入条件。实际接入前仍需核验节点、模型、输入输出协议及真实生成；依赖付费外部 API 或其他不满足条件的业务使用云端。详细验收边界见 [VERIFICATION 未验证项](../VERIFICATION.md#未验证)。

## 二、MiniMax Design 端调研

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

- 调研对象为本机 MiniMax Design `4.0.18.174` 的 `/Applications/MiniMax Design.app/Contents/Resources/gateway/dist/main.js`，其版本和 SHA-256 与 [VERIFICATION 已核验](../VERIFICATION.md#已核验)中的 macOS 实机记录一致；同时核对当时的 `proxy.py`、`workflows.py`、`comfy.py` 和官方 H3 R2V UI/API Format 参考件。本轮调研是静态代码与模板调研，未抓取或提交真实含参考音频的 R2V 请求，未修改代码、配置或官方参考件。
- **R2V 不隐式生产参考音频。**Design 的 R2V 调用链没有自动调用 TTS、声音克隆、声音设计或音乐生成；它消费用户已有音频或已有音频资产。客户端静态代码中另有独立的 `/api/v2/audio/tts`、`/api/v1/audio/voice_clone`、`/api/v1/audio/voice_design`、`/api/v1/music/generation` 等接口，可以先生成音频再作为后续任务素材，但不能据此声称 R2V 内部会自动完成这些前置任务。

Design 静态代码显示的提交链路：

1. `prepareMiniMax()` 收集 `audio_paths` 和 `reference_audios`，内部参数先由 `jsonList()` 归一化；H3 处理器再合并、去重，并读取模型目录中的 `hailuo_reference_audio_constraints` 检查数量和时长。该内部 JSON 字符串形态不能替代对最终出站请求的格式判断，具体动态限制也未在本轮固化为代理默认值。
2. 本地音频会先解码/探测；需要转换的格式经 FFmpeg 转为 MP3，再以 `file_prefix=audio` 上传。已有远程 URL 可直接复用。通用上传实现使用 `POST /api/v1/files/upload`，取得音频 URL；本轮未验证 `asset://` 的完整解析和上传路径。
3. 最终提交给 `POST /api/v1/video/minimax-v3/generate` 的 `payload.reference_audios` 是音频 URL 字符串数组，与 `provider`、`model`、提示词及其他生成参数一起提交。即“音频生产/上传”和“R2V 消费”是两个环节，不应在视频代理中隐式增加一次 TTS。

调研后的当前实现与证据：

- `POST /api/v1/files/upload` 仍未命中专用路由，继续透传官方云端；本地 H3 R2V 消费该上传链路返回的音频 URL，也接受 HTTP(S) URL、data URL 或包含 `url` / `download_url` 的对象。`asset://` 仍明确不支持。具体输入、数量和顺序规则见 [README 输入与节点绑定](../README.md#四输入与节点绑定)。
- `ComfyUIClient` 已实现 `reference_audios → 下载与音频 MIME/限额校验 → /upload/image → LoadAudio → MiniMaxH3ReferenceToVideo.ref_audios.ref_audio_N`，音频与图片、控制视频共用累计资产限额，另有独立单音频上限；代理不做音频转码。限额和重试规则见 [README 请求体与输入资产限制](../README.md#53-请求体与输入资产限制)。
- 当前生产使用独立派生模板 `workflows/api_video_minimax_h3_r2v_audio.json`：`137/139/150–156` 的 `LoadImage` 分别连接 `136.inputs.ref_images.ref_image_0..8`，`147/148/149` 的 `LoadAudio` 分别连接 `136.inputs.ref_audios.ref_audio_0..2`。R2V 支持 1–9 图和 0–3 个音频，未使用的尾部节点和连接会删除；请求、上传和槽位保持顺序，调用方按同一顺序使用 `<Picture 1..9>`、`<Audio 1..3>`，代理不改写提示词。
- 官方 [R2V UI 参考件](../_ref_官方模板/H3/UI/05_参考生视频/video_minimax_h3_r2v.json)的说明文字明确列出 **最多 9 张参考图、3 个参考视频（每个可带配对音轨）和 3 段独立参考音频**。UI/API 默认序列化的槽位数量不能用于推断能力上限；`8000/object_info` 已直接确认 `ref_images`、`ref_audios` 均为 `COMFY_AUTOGROW_V3`，上限分别为 9 和 3，三实例启动预检另行确认了节点与模型兼容性。官方 [R2V API Format 参考件](../_ref_官方模板/H3/API/api_video_minimax_h3_r2v.json)仍未修改。
- **路由兼容规则**：默认 `reference_mode=auto` 时，4 图且无独立音频仍进入固定 4 图多时间点模板，其余参考图请求进入 R2V；4 图带独立音频也进入 R2V。普通 4 图 R2V 可显式传 `reference_mode=reference_to_video`，固定多时间点可传 `reference_mode=multiframe_reference`，后者必须恰好 4 图且不支持独立音频。
- **后续扩展边界**：参考视频及其配对音轨仍未实现或验收，不能把现有运动控制视频或独立音频当作此能力。0–3 路独立音频及 9 图 + 3 独立音频的直接代理 API 真实生成、文件校验和既有任务 history 逐槽绑定已通过。代理保持请求中的资产顺序和提示词，不评价参考音色或 `<Picture N>` / `<Audio N>` 的模型语义效果，这些不作为代理补验项。证据与限制见 [VERIFICATION](../VERIFICATION.md#已核验)。
- 音频生产边界不变：本地 R2V 不隐式执行 TTS、声音克隆、声音设计或音乐生成；Music-3.0 的 `audio_url` / `reference_audios` 继续云端透传。

## 三、ComfyUI 端调研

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

- MiniMax 相关条目覆盖 H3 文生视频、图生视频、参考图生视频、多关键帧、续片、Fun ControlNet Union，H3 Max/Turbo API、FastH3、Pika H3 等视频变体，H3/H3 Image 文生图与图像编辑，以及 MiniMax Music 3 文生音乐。[当前生产配置](../README.md#31-实际模板)使用的 6 个视频、2 个 H3 Image 和 1 个 Music3 模板名称均出现在该索引中。
- `8000` 的 `/api/workflow_templates` 与 `/workflow_templates` 均只返回 `comfyui-kjnodes` 下的 `leapfusion_hunyuuanvideo_i2v_native_testing`；它属于自定义节点示例，不计入上述官方模板包的 678 项。
- 本记录是带日期的在线索引快照，不替代[本地官方模板基准库总览](../_ref_官方模板/官方模板基准库总览.md)中的 20 份参考件清单。模板被索引收录不等于对应模型、自定义节点或权重已经安装；本次未逐一下载和核验 678 份工作流，也不构成这些模板的真实生成验收。
