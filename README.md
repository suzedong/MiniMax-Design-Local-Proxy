# MiniMax Design 本地代理

> **适用范围**：当前目录中的 FastAPI 本地代理程序及 PySide6 + Qt Quick/QML 桌面管理器。
> **核对日期**：2026-12-09。
> **开发与维护**：代码导航、模板调整规范和文档治理见 [AGENTS.md](AGENTS.md)，本文不重复这些内容。
> **核验记录**：公共/跨平台证据见 [VERIFICATION.md](VERIFICATION.md)，Windows、macOS 专属记录见 [VERIFICATION-WINDOWS.md](VERIFICATION-WINDOWS.md) 与 [VERIFICATION-MACOS.md](VERIFICATION-MACOS.md)；本文不复制核验明细。
> **调研与对照**：MiniMax Design 端、ComfyUI 端调研及四类能力—代理对照见[能力调研及代理对照](docs/minimax-design-comfyui-capability-analysis.md)。
> **官方模板索引**：见 [_ref_官方模板/官方模板基准库总览.md](_ref_官方模板/官方模板基准库总览.md)；本文不重复模板清单。

## 一、程序职责

本程序默认监听 `127.0.0.1:8787`，作为 MiniMax Design 与官方云端、局域网 ComfyUI 之间的反向代理：

**设计原则：仅接管本地免费能力，官方云端兜底。** 只有能够由局域网 ComfyUI 工作流（包括基于这些工作流派生的变体）实现、且不依赖付费外部服务的业务，才由本代理接管，以避免云端模型调用费用；其他业务继续透传 MiniMax Design 官方云端服务。工作流模板存在不代表业务已可本地接管，仍须完成路由、输入输出绑定与核验。

![MiniMax Design 本地代理系统架构](docs/system-architecture.svg)

[交互式架构图](docs/system-architecture.html) · [Archify 源文件](docs/system-architecture.json)

架构图展示桌面控制台、Design 网关、FastAPI 代理、ComfyUI、官方云端、工作流渲染和持久化之间的关系。图中源码引用固定核对至 `07ec959`，是该 revision 的历史架构快照，不代表当前 HEAD；截至该基线，运行代码与代码架构诊断基线 `41962e5` 相同。内部模块未展开为独立节点，当前路由与行为以本文为准。本地生成请求的主要执行顺序为：

```text
MiniMax Design
  │
  ├─ 命中已接管的图像 / 视频 / Music-3.0 音乐生成路由
  │    → FastAPI 创建本地任务
  │    → 按 config.yaml 选择官方或代理派生的 API Format 工作流
  │    → 写入 prompt、比例、时长、歌词、seed 等绑定值
  │    → 按实例活动任务数选择 ComfyUI 实例（平局轮询），同一任务固定实例
  │    → 通过 /object_info 预检所选模板的节点和模型
  │    → 续片提取末帧并上传所需首帧 / 参考图片 / 控制视频 / 参考音频
  │    → POST ComfyUI /prompt
  │    → 轮询 /history/{prompt_id}
  │    → 将 /view 输出流式下载到 generated_files/
  │
  └─ 其他请求
       → 转发到 https://design.minimax.cn
```

节点和模型预检、模拟协议回归不等于真实生成已经验收。H3 enhancement 等未接管请求仍会透传云端。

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
| `POST /api/v2/image/{provider}/generate` | `minimax`、`openai`、`qwen`、`seedream` 本地接管；`seedream` 的图层拆分模型请求透传云端；其余 provider 转发云端 |
| `GET /api/v2/image/{provider}/tasks/{task_id}` | 任务存在且 kind、provider 均匹配时返回本地状态；否则转发云端 |
| `GET /__proxy/files/{file_id}` | 返回本地文件；文件或持久化文件记录不存在时返回 404 |
| `GET /__proxy/health` | 返回配置地址、代理进程信息、持久化/活动任务数、指标计数、固定阶段耗时聚合及预检缓存摘要；不主动访问 ComfyUI |
| `GET /__proxy/tasks?limit=N` | 只读返回最近任务摘要，默认 10 条、上限 50 条；不触发 ComfyUI 请求 |
| 其他路径 | 通过兜底路由转发官方云端 |

`minimax` 是 H3 Image 路由；`openai`、`qwen`、`seedream` 是兼容接管路由，除 `seedream` 图层拆分模型透传外，当前同样映射到 H3 Image 官方模板，不能根据 URL 推断云端原始模型。Design 自带 Qwen 本地模型入口不经过上述 FastAPI 路由，其 GUI、模型下载和生成不纳入本项目代理验收；`qwen` API 路由名不代表该入口。

### 2.1 MiniMax Design 4.0.18 图片工具路由调研

以下结论来自对 `resources/app.asar` 内 V3 `CanvasPage` 工具分发和 `resources/gateway/dist/main.js` 实际网关路由的静态调用链核对，不是按工具名称推测，也未逐工具提交真实生成。

| 截图工具 | 当前 V3 主链 | 本地代理结果 |
| --- | --- | --- |
| 重绘、擦除 | `POST /api/v2/image/seedream/generate`，携带原图 `image_paths` | 选择 H3 Image Edit |
| 图层拆分 | 同一 Seedream 生成路径，但请求带 `model=seedream-5-layer-decompose` | 识别图层拆分模型并透传官方云端；不创建本地任务，后续查询也透传 |
| 全景图 | 由动态模型目录和当前模型选择决定 | 受支持 provider 且带参考图时选择 Edit；无参考图时选择 T2I；其他 provider 透传云端 |
| 高清 | `POST /api/v2/image/enhance/generate` | 透传云端 |
| 扩图 | `POST /api/v2/image/nano_banana/generate` | 透传云端 |
| 去背景 | `POST /api/v2/image/remove-background/generate` | 透传云端 |
| 多角度、重打光、多宫格 | `POST /vibe/dag/{DAG_ID}/run` 等专用 Vibe DAG 请求 | 透传云端 |
| 裁剪、水印、调色、旋转、标注、编辑工具栏 | 本地画布或图片处理 | 不提交生成任务 |
| 宫格切分 | 普通切分为本地处理；可选“生成高清图片”走 `enhance` | 普通切分不生成；高清子动作透传云端 |

接管边界：

- 重绘的原图已占一个参考图输入；再附加一张参考图时总计两张，仍进入 H3 Image Edit，不会因多图而转走 T2I。数量上限见第 3.2 节。
- 客户端包内还并存旧 `/api/edit/*-banana` 调用代码，但不属于本次截图对应的 V3 主链，不能与上述当前路由混为一谈。
- MiniMax Design 文生图提供 `1K`、`2K`、`4K`，Image Edit 相关工具提供 `1K`、`2K`，均不区分大小写；具体节点映射见第四节。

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
| `video.default.reference_to_video` | `workflows/api_video_minimax_h3_r2v_audio.json` | 1–9 张参考图及 0–3 个参考音频生视频；移除未使用的尾部图片/音频节点与输入 |
| `video.default.multiframe_reference` | `api_video_minimax_h3_multiframe_reference.json` | 官方多时间点模板，固定 4 张参考图 |
| `video.default.control_video` | `api_video_minimax_h3_fun_controlnet_union.json` | 单个控制视频 |
| `video.continuation` | `api_video_minimax_h3_i2v_continuation.json` | 提取源视频末帧后续片 |
| `image.default.t2i` | `api_image_minimax_h3_image_t2i.json` | H3 Image 文生图 |
| `image.default.edit` | `workflows/api_image_minimax_h3_image_edit_16.json` | H3 Image 1–16 张参考图编辑；移除未使用的尾部图片链与输入 |
| `audio.default.music` | `api_audio_minimax_music_3.json` | Music-3.0 普通音乐生成；绑定提示词、歌词和共享 SeedNode |

其余 H3 文件位于 `_ref_官方模板/H3/API/`，Music3 文件位于 `_ref_官方模板/Music3/API/`。R2V 与 H3 Image Edit 使用 `workflows/` 下的代理派生模板，官方参考件不修改。三个实例优先选择活动任务最少的实例，负载相同时按 `8000 → 8001 → 8002 → 8000` 轮询；上传、提交、历史和结果下载始终使用同一实例。预检失败时会在任何上传和提交之前依次尝试其余实例，全部未通过才终止任务；提交后不做故障转移。

启动时为三个实例并行执行全部生产模板的后台预检，不阻塞云端透传和已提交任务恢复。任务选定实例后，必须在续片末帧提取、任何上传及 `/prompt` 前等待所选模板预检；预检失败时按轮询顺序尝试其余实例，全部未通过才终止当前任务，提交后不换实例。同一实例的并发检查共享一次 `/object_info` 请求，成功结果按 `comfyui.preflight_cache_seconds` 缓存（默认 300 秒），失败结果不作为成功缓存复用；失败退避按 `comfyui.preflight_failure_cache_seconds`（默认 10 秒）只作用于整实例预检失败（如 `/object_info` 不可达）或该模板自身失败，同实例其它已通过模板仍按成功缓存正常使用，缓存过期后会重新确认，不会被无关模板的失败连带拒绝。预检过程内部异常（如模板读取或兼容性计算失败）会统一记录为 `failed` 并返回明确错误，不会让实例状态停留在 `checking`。恢复任务不重新预检，也不会重新 POST。

### 3.2 选择规则

```text
kind=video，provider=minimax_v3
  ├─ 含 reference_videos
  │    → control_video（不支持同时提供首帧或参考图片）
  ├─ 含参考图
  │    ├─ reference_mode=multiframe_reference，或 auto 下 4 图且无独立音频
  │    │    → multiframe_reference（恰好 4 图，不支持独立音频）
  │    └─ 其他（含显式 reference_mode=reference_to_video）
  │         → reference_to_video（1–9 图、0–3 个参考音频；不支持 first_frame_image）
  ├─ 含 first_frame_image
  │    → image_to_video
  └─ 其他
       → text_to_video

kind=video，provider=continuation
  → continuation

kind=image，provider=minimax / openai / qwen / seedream
  ├─ 含参考图 → edit（1–16 张）
  └─ 无参考图 → t2i

kind=audio，provider=minimax
  → music（仅第 2.2 节允许的普通 Music-3.0 请求）
```

## 四、输入与节点绑定

| 输入 | 当前行为 |
| --- | --- |
| `prompt` | 按当前模板的 `bindings` 写入文本节点；未提供时保留模板原值 |
| `size` | 支持 `{ "width": ..., "height": ... }`、`1024x1024`、`1024*1024`；也可直接传 `width` / `height`；用于推导比例和 `megapixels`，与可识别的 `resolution` 同传时，后者覆盖 `megapixels`，但保留尺寸推导的比例 |
| `resolution` | H3 视频的 `768P`、`2K` 均映射为 `1 MP`（16:9 对应 1344×768）；H3 Image T2I 映射为 `1K=1 MP`、`2K=4 MP`、`4K=16 MP`，Image Edit 映射为 `1K=1 MP`、`2K=4 MP`，不区分大小写 |
| `duration`、`fps` | H3 视频时长直接按秒写入时长节点，默认 `fps=24`，不再使用 Wan 示例的 `4n+1` 帧数换算 |
| `seed` | 请求未给值时生成 `0` 至 `2^31-1` 的随机整数 |
| `aspect_ratio` / `ratio` | 映射到 `ResolutionSelector` 的实际选项，如 `16:9 (Widescreen)` |
| `first_frame_image` | 上传后写入首帧节点；续片请求由代理自动生成该值 |
| `last_frame_image` | 只有配置对应绑定时才支持；当前生产模板未绑定 |
| `reference_images` | 支持 `image_paths`、`image_urls`、`images`、`reference_image_urls`、`image` 别名；R2V 支持 1–9 张，多时间点固定 4 张，H3 Image Edit 支持 1–16 张 |
| `reference_mode` | 可选 `auto`（默认）、`reference_to_video`、`multiframe_reference`；`auto` 下 4 图且无独立音频走多时间点，其余参考图请求走 R2V，4 图带独立音频也走 R2V |
| `reference_videos` | 上传到选中实例并写入控制视频节点，当前配置支持 1 个 |
| `lyrics` | Music3 写入 `37:13.inputs.lyrics`；器乐强制为空，人声必须为非空字符串才本地接管 |
| `is_instrumental` | 仅布尔值 `true` 视为器乐；其他取值按人声规则处理 |
| `reference_audios` | H3 R2V 在 1–9 张参考图基础上支持 0–3 个；仅音频或其他本地工作流携带音频会明确失败；Music3 的 `audio_url` / `reference_audios` 继续透传云端 |

图片、控制视频和参考音频来源支持 HTTP(S) URL、data URL，或包含 `url` / `download_url` 的对象；`reference_audios` 也接受单个字符串或对象并按一项处理。不支持直接填写本机文件路径，`asset://` 引用也尚不支持。

R2V 参考图片和音频分别按请求顺序上传，第 N 项绑定 `ref_images.ref_image_N-1`、`ref_audios.ref_audio_N-1`；提示词需要由调用方按相同顺序使用 `<Picture N>`、`<Audio N>`，代理不改写提示词语义。未使用的尾部连接及 `LoadImage` / `LoadAudio` 节点会一并移除，不上传空图片、空音频或静音占位。第 10 张图片、第 4 段音频或节点绑定容量不足时会在任何资产上传前失败。

H3 Image Edit 的每张参考图使用独立的 `LoadImage → 缩放 → 缩放` 链，并分别连接节点 `32` 的 `images.image_N` 与节点 `34` 的 `images.imageN`，不能合并为单个 IMAGE batch。图片按请求顺序上传和绑定，调用方负责让 `<Picture N>` 与该顺序一致。渲染保留前 N 路并删除其余尾部连接和节点；首图继续连接 `50 GetImageSize` 和 `62.image_a`，所有保留图片链使用同一 `megapixels`。总计超过 16 张时，在任务创建和上传前返回 503，不截断、不只取首图，也不回退 T2I。

官方参考容量包括最多 9 张参考图、3 个参考视频及配对音轨、3 段独立参考音频；当前只接入 9 图与 3 段独立音频，参考视频及配对音轨仍未实现。官方依据见[能力调研及代理对照](docs/minimax-design-comfyui-capability-analysis.md#2026-12-01-h3-r2v-参考音频来源与代理消费链路调研)。

绑定路径格式为 `节点ID.inputs.字段`。字段名本身可以包含点号，例如 `136.inputs.ref_images.ref_image_0` 对应字面量输入键 `ref_images.ref_image_0`。节点不存在时会在渲染阶段报错；未配置绑定的请求字段不会自动写入节点。绑定目标为列表时，列表值按位置逐项写入，标量值广播到全部目标；值数量超过目标容量会报错。`optional_inputs` 和 `optional_nodes` 的每一项既可以是单个路径/节点 ID，也可以是同组路径/节点 ID 列表；存在 `reference_images` 等列表上下文时保留前 N 组，并删除其余组。

执行模板必须为 ComfyUI **API Format**：节点 ID 位于顶层，节点包含 `class_type` 与 `inputs`。UI Format 不能直接作为执行模板。

## 五、启动与运行边界

### 5.1 桌面应用与源码入口

源码开发、诊断和回退入口仍是 Windows `.\scripts\start_console.ps1`、macOS `./scripts/start_console.command`。启动器准备环境并打开 `src/proxy_client.py`，不会修改客户端；源码模式默认不自动启动代理。启动器创建或复用项目 `.venv`，检查 Python 3.10+，安装 `requirements-desktop.txt` 中的核心与 PySide6 桌面依赖，并核验 QtQml、QtQuick 和 QtQuickControls2；Windows 最终通过 `pythonw.exe` 打开 QML 控制台，macOS 按启动器规则选择解释器。`scripts/start_proxy.*` 只安装 `requirements.txt` 并启动无界面 FastAPI，不修改客户端。

桌面 GUI 统一使用 PySide6 + Qt Quick/QML，不提供 `--tk` 或 QML 加载失败后的隐式 Tk 回退。`--proxy-child` 与 `--design-gateway` 在导入 Qt 和创建图形连接前分派，确保内部子进程不依赖显示环境。

当 `server.host` 为 `127.0.0.1`、`localhost` 或 `::1` 时，代理对每个 HTTP 请求校验唯一的 `Host`：默认只允许当前端口的 `127.0.0.1`、`localhost`、`[::1]` 以及 `server.public_base_url` 的主机和端口（netloc），非法 Host 返回 400。存在 `Origin` 时，仅允许本机同源、`public_base_url`、`cloud.base_url` 的来源及 `server.allowed_origins` 精确列出的完整来源，其他来源返回 403；无 `Origin` 的 Design 网关、桌面和其他原生请求不因此被拦截。`server.allowed_hosts` 可按 `主机:端口` 精确追加 Host，`server.allowed_origins` 可按 `scheme://主机[:端口]` 追加网页来源；非回环 `server.host` 不启用这组限制。该检查用于减少 DNS rebinding 和恶意网页跨站请求，不替代云端鉴权，也不代表所有浏览器攻击链已经过实机验收。

Windows 当前 QML 版本已有 PyInstaller `onedir` 本机候选包，入口为 `dist\MiniMaxDesignLocalProxy\MiniMaxDesignLocalProxy.exe`；仓库 `dist` 中现有包于 2026-12-08 重建并包含窗口图标及 MiniMax Design 4.0.20 适配，但早于后续控制台网关状态与操作门禁改动以及 H3 Image Edit 1–16 图模板改动，尚未包含这些新界面行为或多图模板。2026-12-09 已在临时验收目录从当前工作区重新构建 `onedir` 候选包，核对上述 QML 和模板资源，并完成打包 GUI、子代理及直接 HTTP 16 图真实生成验证，但未覆盖更新上述 `dist` 目录；证据与边界见 [Windows 核验记录](VERIFICATION-WINDOWS.md#windows-多图真实生成gui-实时日志与打包链路2026-12-09)。必须保留并移动整个 `MiniMaxDesignLocalProxy` 目录，不能只复制主 EXE，也不使用 `onefile`。macOS `.app` 已使用当前 QML 源码完成临时目录构建及隔离冒烟。两者都不是已完成的安装包、签名发行版或全平台正式发行；Windows 原生界面、真实客户端启动、一次本地 H3 生成、退出与网关恢复已在之前的 4.0.19 链路中核验，4.0.20 的核验范围和未通过项见 [Windows 核验记录](VERIFICATION-WINDOWS.md)；macOS 构建与真实客户端证据见 [macOS 核验记录](VERIFICATION-MACOS.md)。

桌面应用与代理使用以下方式运行：

- 打包应用运行时不调用系统 Python、项目 `.venv`、pip、PowerShell 或源码启动脚本。主 EXE 通过内部 `--proxy-child` 入口启动独立 FastAPI 子进程；Windows QML 当前直接调用 `windows_gateway`，macOS QML 通过内部 `--design-gateway` 子进程调用对应适配器，冻结 EXE 也保留该内部入口用于适配器诊断。这些内部参数不是普通用户入口。
- 打包应用首次启动显示设置页；保存 ComfyUI 地址、生成目录及“自动启动”选项后，按选项启动或安全接管代理。重复启动会激活已有实例并退出新实例。源码开发控制台保留手动启动默认值。
- `config.user.yaml` 无法解析、编码非法、顶层不是映射或桌面字段无效时，打开设置会载入可编辑的默认草稿并显示具体错误；非首次启动也会自动打开设置。普通读取或权限错误只报错，不提供覆盖草稿。保存时先验证新设置；若原覆盖层无效，先将原文件备份到同目录的 `<原文件名>.invalid-<time_ns>`，备份失败则拒绝覆盖，再原子写入新配置。可解析配置中的其他高级值会保留；无法解析的原文备份后，新覆盖层只保留本次桌面设置。修复保存成功后清除错误；非首次启动此前未就绪时恢复就绪，并按“自动启动”选项启动或接管代理。取消非首次修复设置不会恢复自动启动，首次设置取消仍可进入主界面。
- 打包默认可写数据位于 Windows `%LOCALAPPDATA%\MiniMaxDesignLocalProxy`、macOS `~/Library/Application Support/MiniMaxDesignLocalProxy`；默认配置、生产模板、应用 QML 和 FFmpeg 位于只读应用资源目录。打包器嵌入平台应用图标，Qt 同时将随包 H3 PNG 设为默认窗口图标，供主窗口、设置窗口和 Windows 任务栏使用。首轮不自动迁移源码目录中的配置、SQLite、任务或生成结果。
- “设置”保存后如代理在线，会询问是否安全重启；活动任务会阻止停止。“恢复客户端”要求 MiniMax Design 已退出、当前为已补丁文件且原始备份可用，并在确认对话框及正式恢复前再次检查状态；如恢复后网关仍修改，客户端将无法联网。正常退出可由用户选择保留代理，或在没有活动任务时停止本实例代理。“导出诊断”会执行结构化递归脱敏：隐藏运行时数据、用户配置和日志根目录、当前及常见平台用户目录（含 JSON 转义路径）、配置的内网主机、URL 凭据与查询参数和令牌字段；损坏 URL 按无效 URL 脱敏且不会中断导出，同时排除任务错误详情。源码导出路径已有回归覆盖，macOS 与 Windows 打包 GUI 导出的 JSON 报告均已完成递归全文扫描；具体证据和检查边界见 [Windows 核验记录](VERIFICATION-WINDOWS.md)与 [macOS 核验记录](VERIFICATION-MACOS.md)。
- 管理栏“一键清除”需要二次确认；原代理运行中须在无活动任务时安全停止后才清理，完成后重新启动，原已停止则保持停止。清理范围、保留边界和部分失败语义见第 5.2 节。
- 启动器本身不修改系统代理或 hosts；普通用户也无需手动修改全局代理设置。仅客户端适配操作按其版本、哈希、备份及权限规则执行。Windows QML 客户端启动按钮与独立适配器共用 `windows_gateway.launch`；启动后会有界确认进程持续存活并复核启动时间，提前退出会返回明确失败并触发安全恢复，不再仅凭 `Popen` 返回判定成功。启动 Design 前还会从传给客户端及其子进程的环境中移除 `ELECTRON_RUN_AS_NODE`，避免继承宿主 Electron/Node 运行变量；控制台自身环境不变。源码回归已覆盖存活、提前退出、身份复核失败、恢复失败及该环境清理；真实 Windows 打包 GUI 完整链路的验收范围与边界见 [Windows 核验记录](VERIFICATION-WINDOWS.md)。

打开控制台后，确认代理健康及 ComfyUI 预检状态，再完全退出 MiniMax Design（Windows 含托盘）并点击“启动 MiniMax Design”。macOS 补丁操作需要实际桌面宿主获得“App 管理”权限；权限不足会明确报错，不改变原始文件。桌面窗口只管理本机代理和客户端适配，是否登录及云端功能可用性仍取决于 MiniMax Design 与官方服务。

主控制台默认尺寸为 1440×900，最小为 900×560；窗口高度低于 650 时，最近任务压缩为一行，窗口宽度低于 1040 时隐藏路由说明，管理操作、状态、双日志和任务表仍保留。设置窗口默认尺寸为 1120×820，最小为 860×600，品牌栏和底部操作固定；档案目录默认折叠，折叠时默认尺寸下一屏显示全部基础设置，展开后中部滚动并自动定位到目录，较小窗口同样保留滚动。字体族按平台选择，控件字号由 QML 主题集中定义，标题另设字号和字重。

#### 构建桌面包（开发/发布机器）

构建机仍需 Python 3.10+ 和项目依赖，最终用户运行时不需要这些构建工具。在已准备的项目虚拟环境中安装桌面依赖与 PyInstaller，再执行同一 spec：

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-desktop.txt
.\.venv\Scripts\python.exe -m pip install "pyinstaller>=6.22,<7"
.\.venv\Scripts\python.exe -m PyInstaller --noconfirm --clean packaging/MiniMaxDesignLocalProxy.spec
```

macOS 使用 `.venv/bin/python` 执行等价的 `python -m` 命令。spec 收集 `config.yaml`、生产配置实际引用的模板、`src/qml/`、应用图标及当前平台的 `imageio-ffmpeg` 可执行文件，并通过 `packaging/hooks/hook-PySide6.QtQml.py` 限定 Qt QML 模块范围；不收集 `.venv`、SQLite、日志、生成结果、客户端备份或未被生产引用的早期示例。Windows 输出上述 `onedir` 目录；macOS 目标为 `dist/MiniMax Design Local Proxy.app`，Bundle ID 为 `com.minimax.design.localproxy`。实际构建和验收状态见 [Windows 核验记录](VERIFICATION-WINDOWS.md)、[macOS 核验记录](VERIFICATION-MACOS.md)及[公共核验记录](VERIFICATION.md)，签名、公证及 Windows 安装包不能由源码配置视为已完成。

无界面运行或命令行诊断时，仍可绕过控制台使用 `scripts/` 中的开发脚本：

```powershell
# Windows：分别在不同终端运行
.\scripts\start_proxy.ps1
.\scripts\start_design.ps1

# 仅恢复原始网关，不启动客户端；此操作不依赖本地代理
.\scripts\start_design.ps1 -Restore
```

Windows 适配器 `src/windows_gateway.py` 直接读取 EXE 版本资源并核验网关哈希，不再由控制台调用 PowerShell 适配器；支持范围由下述 Windows 内置及本地档案共同决定，历史版本的真实验收仍按 [Windows 核验记录](VERIFICATION-WINDOWS.md) 与 [公共核验记录](VERIFICATION.md) 区分。诊断脚本优先使用项目 `.venv`，否则使用 `py.exe -3`；网关适配器要求 Python 3.10+。

```zsh
# macOS：分别在不同终端运行
./scripts/start_proxy.command
./scripts/start_design.command

# 仅恢复原始网关，不启动客户端；此操作不依赖本地代理
./scripts/start_design.command --restore

# 只读输出统一检测 JSON，不修改网关或备份
./scripts/start_design.command --inspect-gateway
```

`scripts/start_design.command` 只使用 Python 标准库，可复用项目 `.venv` 或选择系统 Python 3.10+。macOS 适配器要求 MiniMax Design 的 bundle 为 `com.minimax.hub`，并按平台、版本/Build 和当前网关 SHA-256 选择档案；修改前精确校验主程序、网关哈希和唯一代码特征，不匹配时拒绝写入。首次修改前将原始网关及版本、哈希元数据备份到 App Bundle 外的 `~/Library/Application Support/MiniMaxDesignLocalProxy/` 下对应版本目录；补丁和恢复均原子写入并回读校验，补丁写入失败时按实际修改情况回滚，重复执行保持幂等。

macOS `launch()` 从入口建立 30 秒共享启动预算，健康检查、进程检查、`open` 和主进程轮询均使用剩余时间；失败后另有 5 秒清理宽限用于最终进程状态复核。控制台对启动脚本使用由两者得出的 35 秒外层超时，超时或非零退出会保留并合并 stdout/stderr（含 bytes 输出的容错解码），不会只显示“无输出”而丢失已产生日志。启动失败且确认未出现客户端主进程时会自动恢复原始网关；无法确认进程状态时会明确报告且不会擅自恢复。

补丁会改变 App 内已签名文件，原始代码签名校验预期失效；适配器不会重签，也不会使用 `sudo`、关闭或绕过 Gatekeeper。系统权限不足时会停止并保留原始文件，不应通过禁用系统安全机制继续操作。

macOS 的“App 管理”隐私权限与文件属主权限不同。若已确认 App 目录可写，仍在创建同目录临时文件时收到 `Operation not permitted`，需在“系统设置 → 隐私与安全性 → App 管理”中允许实际启动控制台的宿主应用。该权限属于宿主，不会从另一终端自动继承；授权并重启宿主后，源码运行需从已获授权的终端执行 `./scripts/start_console.command` 重新启动控制台，打包应用则需重新打开桌面应用，再重试补丁或恢复。无需也不应通过 `sudo`、重签或关闭 Gatekeeper 绕过。

控制台状态区保留代理服务、运行环境和 MiniMax Design 三张卡片：代理卡显示运行、任务与活动指标及代理地址，环境卡显示实例负载以及预检、完成、失败和拒绝指标，两者正文各两行；Design 卡除运行结论及接管来源、代理状态或处理建议外，还显示版本/Build/文件状态和档案来源/转换器/备份状态。代理 URL 不在主行重复；空间不足时各行省略，悬停可查看完整文本。下方“最近任务”表格显示最近 8 条任务的时间、类型、提供方、状态与错误摘要，失败标红、成功标绿。运行日志区显示运行事件，并在指标变化时写出一行汇总（接收、复用、拒绝及请求体超限、完成、失败、实例切换）；预检详细错误进入运行日志。日志着色会排除“标准错误：”文件标签和“不含任务错误详情”的成功诊断说明，日志路径按普通信息显示、导出成功按成功显示，真实失败仍标红。关键代理日志按内容标注“接收 / 出站 / 取回 / 下载 / 运行 / 错误”，并将 `INFO:` 等日志级别前缀后的对齐空白规范为一个空格；入站行显式显示“客户端 来源IP:临时端口 → 代理 127.0.0.1:8787”，出站行保留实际目标 URL，据此区分 ComfyUI `8000/8001/8002` 或官方云端。ComfyUI `/view` 结果取回与客户端 `GET /__proxy/files/` 下载分别标注；健康检查、任务轮询和其他普通 HTTP 请求默认隐藏。代理日志和关键请求两个文本视图均只保留最新 `2000` 行；UI 每轮最多处理 `100` 个事件，其余留到下一轮，事件队列不因此阻塞写入或丢弃控制事件。健康请求、进程/端口检查、启停等待和日志读取由 daemon worker 执行，Qt GUI 主线程只通过 `QTimer` 消费队列并更新模型与属性；按钮忙碌时禁止重复操作，过期动作和刷新结果会被丢弃。连续两次健康失败才显示离线，单次闪断保留上一状态。健康、最近任务、Design 进程、启动记录、网关检测和日志六项探测使用共享的有界 daemon 线程池（最多 5 个线程复用），单项等待上限为 4 秒；某项异常或超时不会阻断其余探测，关闭控制台时也不会等待卡住的探测线程。任务探测失败时保留上次成功的任务行并显示“任务状态未知”，没有旧结果时提示暂时无法获取；Design 进程探测失败时状态显示“未知”并暂停启动，启动记录读取失败时将已运行客户端标为“来源未知”，网关检测失败时显示检测失败和错误并暂停启动/恢复，日志探测失败则在运行日志中提示。

由控制台启动的代理会将 stdout/stderr 写入 `minimax_h3_proxy.stdout.log` 和 `minimax_h3_proxy.stderr.log`，控制台事件写入 `minimax_h3_proxy.client.log`。源码模式的三个文件位于项目内 `logs/`，打包模式位于第 5.1 节平台用户数据目录下的 `logs/`；目录不存在时自动创建，运行日志已加入 `.gitignore`。控制台启动代理时设置 `PYTHONIOENCODING=utf-8`，并按 UTF-8 完整行增量读取 stdout/stderr，避免 Windows 默认 GBK 输出或读取边界切断中文字符而产生乱码；修复前已经显示的乱码不会自动恢复。客户端事件日志在当前大小与下一次写入内容的编码字节数之和达到或超过 `1 MiB` 时，先滚动为唯一的 `minimax_h3_proxy.client.log.1`，旧备份被覆盖，然后继续写入新文件；控制台托管的代理在当前 stdout/stderr 文件已有内容且下一次写入预计超过 `4 MiB` 时，先把现有内容复制为同名 `.1` 并覆盖旧备份，再原地截断当前文件继续写入；每类仅保留一份 `.1`，单条超长记录不拆分，可能使当前文件超过阈值。桌面仍增量读取当前文件并在文件缩短时重置偏移，诊断导出只读取当前 stdout/stderr 的末尾内容、不包含 `.1`。直接使用无界面启动脚本时代理仍输出到当前终端，不启用这组文件轮转。接管外部启动的代理时，不保证能读取该进程的实时日志。关闭窗口会按第 5.1 节策略询问保留或停止代理；活动任务会阻止停止，不会静默中断。Windows 与 macOS 接管和停止前都会复核项目 ID、安装实例 ID、监听 PID 与进程启动令牌，身份不符或进程已替换时拒绝操作，不会对整个未知进程树强杀。桌面控制台的健康、最近任务请求及停止前健康身份复核使用独立的无代理 opener 直连 `127.0.0.1:8787`，不继承系统或环境代理，也不受全局 opener 已缓存的失效代理配置影响。

Windows 和 macOS 启动适配都先请求 `{proxy}/__proxy/health`，代理未就绪时直接报错；随后设置 `CLOUD_GATEWAY_BASE_URL` 和 `HILO_LOCAL_CLOUD_GATEWAY_BASE_URL` 为 `http://127.0.0.1:8787`。Windows 运行时由 `src/windows_gateway.py` 处理，`scripts\start_design.ps1` 仅保留为开发诊断/恢复入口；macOS 使用 `src/design_gateway.py`。两端都要求 MiniMax Design 已退出，执行补丁或恢复前重新发现安装并复核版本、Build 和安装路径，再按版本/Build 和当前文件 SHA-256 选择档案、核验代码特征；首次修改前在应用目录外备份，写入后回读校验。未知 Build、未知哈希、档案冲突、版本读取失败或安装结构变化均停止，不猜测替换位置。命令行可分别使用 `.\scripts\start_design.ps1 -Restore`、`./scripts/start_design.command --restore`，控制台仅在 `patched_ready + backup available` 时允许发起恢复并二次确认；恢复前核验备份，恢复后复核原始版本与哈希，不直接用 `.bak` 覆盖正在使用的文件。当前网关已经是原版时，恢复幂等返回且不要求备份存在；已补丁客户端直接启动不强制要求备份可用，但备份缺失、不匹配或损坏时不能恢复。Windows 打包模式备份位于第 5.1 节所述平台用户数据目录下的 `design-gateway-backup/`，源码模式位于项目根目录 `design-gateway-backup/`；macOS 无论源码还是打包运行，备份根目录均为 `~/Library/Application Support/MiniMaxDesignLocalProxy/`。两者均不写入客户端应用目录。

内置档案以 `platform + build + original_sha256` 为自然键：Windows 保留 4.0.18.174、4.0.19.176、4.0.20.178，macOS 保留 4.0.18.174、4.0.19.176、4.0.20.178；每条记录同时保存补丁 SHA-256 和已注册的 `cloud_gateway_env_v1` 转换器。保留历史档案不等于每个版本都已在当前机器完成真实补丁、启动或恢复，实际验收范围以 [Windows 核验记录](VERIFICATION-WINDOWS.md)、[macOS 核验记录](VERIFICATION-MACOS.md)和[公共核验记录](VERIFICATION.md)为准。

运行时数据目录可包含 `gateway-profiles.user.json`：源码模式位于项目根目录，打包模式位于第 5.1 节所述平台用户数据目录。该文件使用 `schema_version: 1`，只能声明平台、版本/Build、转换器、原始/补丁 SHA-256 和可选 `override_builtin`；未知字段、未知转换器、重复自然键、版本前缀不一致或其他 schema 错误会导致整份本地档案不生效，内置档案仍可独立使用。与内置同键但内容不同的记录必须显式声明 `override_builtin: true`，同一 Build 的不同原始哈希可作为新记录追加。设置页的“导入网关档案”可选择本地 JSON，先显示新增、更新、覆盖内置、移除本地覆盖、重复项及完整双哈希；预览不会写入目标文件，只有点击“确认写入”或损坏现有档案时的“确认替换并写入”后才原子提交。现有档案损坏时不会尝试合并或保留坏内容，预览会明确警告本次将以导入内容重建完整文件；提交前还会复核目标文件摘要，预览后发生外部修改则拒绝写入。成功导入后强制重新检测网关；存在未确认预览时不能直接保存设置，取消或关闭设置会丢弃待确认计划，导入忙碌时不能保存或关闭设置。

设置页底部的“档案目录”可展开查看内置、本地及可解析但未生效的本地条目，每行列出平台、版本/Build、转换器、来源、管理状态和原始/补丁 SHA-256；“刷新目录”重新读取本地文件并显示条目统计及校验错误。内置条目不可删除；本地新增条目可“删除”，与内置同键的本地副本可“移除副本”或“移除覆盖”，生效中的覆盖条目显示“恢复内置”。操作前必须确认完整条目信息，确认后只从本地 JSON 移除该自然键并重写剩余条目，不修改 Design 安装、已补丁文件或备份；即使移除最后一个条目也保留写入 `"profiles": []` 的档案文件。删除计划使用打开确认框时的文件摘要，并在计划生成和正式提交时复核；删除后的剩余本地条目仍须通过整张档案校验，否则本次不写入。JSON 完全无法解析时没有可信条目可单独列出，仍使用上述完整导入替换流程；可解析但合并失败的本地条目会标记为未生效并可移除，以修复冲突。删除成功或失败后都会刷新目录，成功后另强制重新检测网关；待确认删除与导入预览互斥；删除忙碌时不能保存或关闭设置，存在待确认删除时保存会被阻止，关闭设置则放弃待确认状态而不删除文件。档案仍按实际安装 Build 和文件哈希自动匹配，不能在目录中手动指定生效版本。

两个适配器的 `detect_gateway_state()` 及 `--inspect-gateway` 本地 CLI 会输出统一 JSON，字段包括 `schema_version`、`platform`、`version`、`build`、`file_state`、`profile_source`、`transform_id`、`backup_state` 和 `errors`，不是代理 HTTP 端点。`file_state` 为 `not_installed`、`unsupported_build`、`unknown_file`、`check_failed`、`original_ready` 或 `patched_ready`；`backup_state` 为 `not_needed`、`available`、`missing`、`mismatch` 或 `invalid`。命令行检测只读且每次重新哈希网关，不创建备份；原版返回 `not_needed`，已补丁文件才检查备份。只有原版/补丁版可进入启动前补丁流程；状态层的 `can_restore` 仅在已补丁且备份 `available` 时为真，原版上的恢复调用按幂等成功处理且不写文件。

桌面控制台随现有刷新调用同一检测函数，并在启动/恢复入口失败关闭：尚未取得状态、检测异常、手动重检中或文件不是 `original_ready`/`patched_ready` 时不允许启动；恢复还要求备份为 `available`，确认后再次检查。管理栏提供“重新检测”和“检测详情”：前者强制清空显示缓存并使旧刷新结果失效，后者展示平台、版本、Build、文件/档案/转换/备份状态、错误以及可用的进程和启动记录错误。“备份目录”在相同操作门禁可用时打开平台备份根目录（不是某个 Build 子目录），可查看当前及历史备份；目录不存在时不自动创建，系统打开失败或目录尚不存在时显示警告，成功只记录日志，不提供强制恢复或删除旧备份。控制台手动重检期间可临时显示 `checking`，检测失败且没有有效备份结果时可显示备份 `unknown`；这两个值不是 CLI 同步检测返回的持久文件/备份状态。

Worker 的普通刷新使用内存显示缓存，匹配平台、网关路径、当前版本/Build、文件大小和 `mtime_ns` 时跳过完整哈希及备份目录检查；安装发现和版本/Build 读取仍每次执行。手动重检、启动/恢复命令开始及启动/恢复完成后的刷新会强制重新检测，其他操作完成后的普通刷新仍可使用未失效缓存。底层补丁、恢复和启动前维护流程始终重新读取并校验当前文件及备份，不信任该缓存。

备份目录按 `version-build/original_sha256` 组织，同一 Build 的不同原始哈希分别保存，目录内仍为 `main.js.original` 和 `manifest.json`。检测和恢复优先使用当前原始哈希子目录；该目录不存在时，可原位使用完整有效且匹配当前身份的旧版 `version-build/main.js.original` 与同目录 manifest，不批量迁移旧备份。同 Build 的旧平铺备份若完整有效且明确属于另一原始哈希，会保留不覆盖；下次补丁当前原始版本时可为当前哈希另建子目录。不会扫描或选用其他 Build 的备份；manifest 身份与当前档案不一致为 `mismatch`，缺少必要字段、无法读取或备份哈希错误为 `invalid`，备份和 manifest 均不存在为 `missing`。从原版执行补丁或执行恢复时，已有备份校验失败会阻止覆盖或恢复，不会选用错误备份；启动记录的升级阻断状态见下文。

Windows 和 macOS 的启动记录均包含 PID、高精度 UTC `started_at`、`proxy_url`、`launch_source`（`console` 或 `command_line`）、平台与进程启动令牌；Windows 还记录进程启动 FILETIME。控制台只有同时匹配 PID 与进程启动身份才确认记录归属，缺少启动身份或 PID 被复用时均不会误判；归属匹配且 `launch_source=console` 时才在状态卡显示“控制台接管”，匹配命令行记录时显示“外部启动（命令行）”，旧记录、缺失记录或身份不匹配时显示“来源未确认”，完整描述仍写入运行日志。非控制台接管状态均提示“请完全退出 MiniMax Design 后再通过控制台启动”。

新版成功写入的启动记录还包含 `pending_restore.version` 和 `pending_restore.build`。控制台刷新取得当前安装身份后会与该待恢复身份比较；Version 或 Build 不一致时，在同一记录持久写入 `restore_state=restore_blocked_upgrade` 及 `restore_block`（`reason=client_upgraded`、两端 Version/Build），保留 PID、进程令牌、`pending_restore` 等字段和旧备份。该状态为粘性，即使当前版本之后切回旧值也不会自动解除；旧记录缺少 `pending_restore` 时不推测比较。新警告及警告内容变化会写入日志并弹窗一次，Design 档案行追加“旧版自动恢复已阻断”，检测详情展示完整原因；记录写入失败会追加到警告，本次刷新仍按阻断处理。当前没有 Design 退出后依据启动记录自动恢复的后台任务；手动恢复不读取该标记，而由当前 Build 的文件状态、当前备份和确认门禁决定，两个平台的执行前复核会拒绝操作期间发生的 Version/Build 变化，避免跨 Build 覆盖。

受支持的 MiniMax Design 主进程会把内部网关子进程的 `CLOUD_GATEWAY_BASE_URL` 覆盖为官方地址。Windows 和 macOS 适配器因此都会检查已知配置代码，并增加优先级更高的可选变量 `HILO_LOCAL_CLOUD_GATEWAY_BASE_URL`；正常启动且不设置该变量时仍使用原逻辑。客户端升级后若版本、哈希或代码特征不匹配，适配器会停止而不会猜测替换位置，需重新核对兼容修改。

#### 开发质量检查

开发机在已准备的虚拟环境中安装 `requirements-dev.txt` 后，可从仓库根目录用一条命令依次执行 Ruff 和全量单元测试：

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe scripts\check_quality.py
```

macOS 将解释器路径换成 `.venv/bin/python`。检查范围为 `src/`、`tests/` 和 `scripts/` 中的 Python 文件，启用 `E4/E7/E9/F/I`；仅对 `tests/test_desktop_qt.py`、`tests/test_desktop_runtime.py`、`tests/test_desktop_services.py` 中设置隔离环境后的延迟导入豁免 E402。该命令不包含 QML/JavaScript 检查、类型检查、真实 ComfyUI 生成、真实客户端攻击链或 macOS 平台验收，也未据此配置 CI。

### 5.2 任务与产物

- 任务 ID 形如 `comfy_<uuid>`，ComfyUI 的 `prompt_id` 保存为 `provider_task_id`。
- `config.yaml` 的 `comfyui.base_urls` 每项必须是 `http://` 或 `https://` 地址；启动构造实例池时即校验，非法配置直接报错，不会拖到预检或首个任务才暴露。
- 图像任务返回全部识别到的图片 URL；视频和音乐任务各返回第一个识别到的对应类型文件，音乐通过完整 `audio_url` 返回。
- 结果下载只接受显式 `type=output` 的输出；缺少 `type`、`type=input`、`type=temp`（如 `PreviewImage` 预览）及其他自定义类型都会被跳过，不再下载后再删除。
- 调用 `/view` 前还会按任务类型筛选扩展名：图片匹配 `.png/.jpg/.jpeg/.webp` 并保留全部；音频匹配 `.mp3/.wav/.flac/.ogg/.m4a/.aac`，视频匹配 `.mp4/.webm/.mov/.mkv/.gif/.webp`，两者均只下载顺序中的首个匹配项。类型不匹配的描述符及音视频首个匹配之后的其他输出不产生 `/view` 请求，也不占用下载磁盘空间。
- `/view` 输出按块流式写入 `generated_files/` 内唯一的同卷 `.*.part` 临时文件，不整读响应；写入使用 1 MiB 有界缓冲合并线程提交，不整文件积攒到内存。完成时先原子改名为以本地 `file_id` 命名的 `comfy_file_*`，再于同一 SQLite 事务登记文件和成功状态。单个输出的网络错误或 5xx 按第 5.3 节配置有限重试，每个失败尝试都会清理自己的 `.part`。下载失败、取消、文件数/单文件/任务累计大小超限或事务失败会清理本次临时/已改名文件，重复完成保持原 `file_id` 并清理重复临时文件。完成失败等由任务存储执行的删除会先持久化精确路径，删除未成功时按下文待删记录重试；下载尝试中未删净的 `.*.part` 由下次启动的临时文件扫描兜底。
- 官方云端透传并发由 `cloud.max_concurrent_requests` 独立控制，默认 `4`，`0` 或负数表示不限制。超限请求排队，不因该限制返回 `429`；许可在读取请求体之前取得，直到响应流完整结束、提前关闭或异常才释放。该限制与本地生成的 `server.max_active_tasks` 互不改写。
- 官方云端透传响应使用 `StreamingResponse` 分块返回，结束、异常或客户端断开时关闭 upstream；流式中途失败不会再伪造成新的 502 响应。
- 任务状态、固定实例、`prompt_id`、请求中的字符串 `prompt`、文件索引及待删除路径保存在任务数据库：源码模式默认为 `data/proxy_state.sqlite3`，打包模式为平台用户数据目录下的 `proxy_state.sqlite3`；WAL/SHM 与主文件同目录，可用 `storage.state_db` 覆盖。既有数据库在打开时自动补充 `prompt` 列并创建 `pending_file_deletions` 表，旧记录的 `prompt` 为空；待删表保存精确路径、登记时间、尝试次数和最后错误。数据库不保存完整请求 payload，避免重复存储大型 data URL。成功任务的文件映射在代理重启后仍可查询和下载。
- 每个本地任务以 `client_id=task_id` 提交 ComfyUI。`POST /prompt` 超时、响应中断、HTTP 5xx，以及返回无效 JSON、非对象 JSON 或缺少 `prompt_id` 等无效响应时，只通过 `/queue`、`/history` 做限时只读对账，不盲目重投；默认窗口为 30 秒，未命中会失败并提示确认后重新生成。
- 重启后，已有 `prompt_id` 的 `running` 任务只在原实例续查 history 并下载结果，续查前先用 `_prompt_exists_with_grace` 确认该 prompt 仍在 `/queue` 或 `/history`；网络类错误在 `comfyui.poll_error_grace_seconds` 内重试，确认不存在才快速失败而不是等待超时；`submitting/unknown` 任务只读对账，均不会重新 POST。仍在 `pending` 的提交前任务因未保存完整 payload 而明确失败，不自动生成。
- 任务运行期间轮询 `/history` 和 `/queue` 时，短暂网络或 HTTP 失败不会立即判定任务失败：在 `comfyui.poll_error_grace_seconds`（默认 60 秒）内持续重试，恢复后继续轮询并记录恢复日志，超过宽限才以明确错误失败。若任务既不在 `/queue` 也不在 `/history` 持续 `comfyui.missing_prompt_seconds`（默认 30 秒），视为已被取消或实例重启，任务快速失败并提示确认后重新生成，不再等到 `max_wait_seconds`。
- 总预算耗尽时任务以“ComfyUI 任务总等待时间已超时”失败，不会再于预算外调用 `cancel_pending()` 或向 `/queue` 发送删除请求，也不会创建后台清理任务；代理只记录未执行队列删除，避免清理请求本身突破总等待上限。
- 恢复或提交后对账调用 `find_prompt_id` 时，每轮都查 `/queue`，全量 `/history` 只在首轮和之后每 3 轮查询一次，降低 history 较大时多实例轮询的开销；命中仍需 `client_id` 匹配。
- 恢复与对账的每次 `/queue`、`/history` 探测使用 `comfyui.reconcile_timeout_seconds`（默认 10 秒）作为单次请求超时上限，并同时受对账窗口和任务总预算剩余时间约束，避免某个离线实例以 120 秒的单请求超时拖住 30 秒对账窗口；提交工作流和结果下载仍以 `request_timeout_seconds` 为单次请求上限，且不得超过任务总预算剩余时间。
- `GET /__proxy/tasks?limit=N` 只读返回最近任务摘要（时间、类型、提供方、状态、提示词、错误、文件数），默认 10 条、上限 50 条；控制台每次刷新请求 8 条，在“最近任务”表格展示。“提示 / 错误摘要”列优先显示非空错误，否则显示提示词，两者皆空时显示 `—`；升级前未保存提示词的旧任务仍显示 `—`。按完整任务快照去重，提示词或状态等字段变化时重建，未变化时不重建。
- 状态为 `pending/submitting/running/unknown` 时，相同规范化请求复用原任务；`success/failed` 后指纹释放，相同提示词可以再次生成。列表顺序、URL、data URL 和显式 seed 均参与指纹，云端透传请求不去重。
- 活动任务数量受 `server.max_active_tasks`（默认 `3`，配置缺失时也按 `3`）约束：`get_or_create` 在同一 `BEGIN IMMEDIATE` 事务内先按指纹复用已有活动任务，未命中且活动数已达到上限时立即拒绝、不排队，也不插入任务或占用后台执行；`schedule_generation` 返回 HTTP 503 与 `base_resp.status_code=503`。同指纹活动请求仍可复用，不受上限拒绝；显式设为 `0` 可关闭上限。
- 启动时总是重试 `pending_file_deletions` 中的精确路径，与 `retention_days` 是否大于 `0` 无关。启用保留期时，另在启动及后台周期清理中删除 `updated_at` 早于保留期的 `success/failed` 任务；过期任务的文件路径先登记到待删表，再与任务删除在同一事务提交，随后逐项删除，活动任务不受影响。每次 `purge_expired()` 即使没有新过期任务也先重试旧记录；`retention_days=0` 只关闭按年龄清理及周期任务。文件不存在视为已删除；其他 `OSError` 保留记录，增加尝试次数并记录最后错误，然后继续处理其余文件，后续启动或保留清理再重试。启用后后台周期由 `storage.retention_check_interval_seconds` 控制，默认 3600 秒。
- 启动时总是清理输出目录中的 `.*.part` 临时文件；这些临时文件及设置 `storage.cleanup_orphan_files=true` 后删除的未登记 `comfy_file_*` 也先登记精确路径，删除失败按同一机制重试。`files.path`、待删表和一键清除清单中的路径均视为已知文件，不会因任务或文件索引已删除而被误判为未登记孤儿；默认只统计并告警未被上述记录覆盖的 `comfy_file_*`，不删除启用 SQLite 前的历史产物。
- 桌面“一键清除”只删除代理 stdout/stderr 当前文件及其 `.1` 备份、`client.log` 及其轮转备份、日志目录的 `diagnostic-*.json`、按生效配置解析的任务 SQLite/`-wal`/`-shm`，以及当前输出目录直属的 `comfy_file_*` 文件和 `.*.part` 临时文件；不递归删除目录，保留配置、客户端备份、启动记录及输出目录中的其他文件。删除前会把旧清单与本次扫描到的输出精确路径合并，原子写入 `state_db.clear-pending.json`，然后才删除 SQLite 和其他目标；清单只包含输出文件，不包含数据库、日志或启动记录。清单保存后，即使输出删除失败或进程中断，代理启动及每次保留清理也只重试清单中的精确路径，不重新扫描扩大范围；全部处理后删除清单，清单无法读取时只告警且不据此删除。配置解析或进程安全检查失败时不删除任何内容；删除过程中部分失败会继续处理其他目标并明确报告，原运行代理仍会尝试重启。完整成功后清空控制台现有日志和最近任务，再记录本次结果，因此客户端日志可能随即重新创建。
- 输入图片/视频/音频 HTTP(S) 下载的重试、重定向和资产计量规则统一见第 5.3 节。
- 实例选择按 `ComfyUIInstancePool` 记录的活动任务数升序，负载相同时沿用轮询起点顺序；任务在预检通过并写入固定实例后 `acquire`，`process_task` 与 `recover_task` 结束时 `release`。实例选择成功后创建的 HTTP 客户端在素材下载、末帧提取、工作流渲染、提交、等待、失败和取消路径统一 `aclose`，活动计数只释放一次；释放采用向下取整，重复释放不会让计数低于 0。
- 单次 ComfyUI 执行总预算支持按任务类型覆盖：`comfyui.video_max_wait_seconds`（默认 3600）与 `comfyui.image_max_wait_seconds`（默认 900）；音频及其他未配置类型回落到 `comfyui.max_wait_seconds`。新任务在工作流渲染完成后、`/prompt` 提交前建立一份墙钟预算，覆盖提交、提交后只读对账、`/history`/`/queue` 轮询以及全部 `/view` 输出下载和重试退避。
- 对账局部窗口和单次请求超时均受剩余预算约束，多实例对账不逐实例重置；对账命中后结果等待沿用原预算，不重新计时。重启恢复从恢复入口重新获得一次按任务 `kind` 计算的预算，覆盖已有 prompt 的存在性探测或 `unknown` 多实例对账及后续轮询、下载，不持久化跨重启绝对 deadline。
- 输入资产下载/上传、实例预检和 FFmpeg 末帧提取不计入这份预算；异步网络等待受预算约束，但本地线程写盘、SQLite 等不可抢占操作不保证硬实时截止。
- 首次启用 SQLite 前的旧内存任务和文件映射无法自动迁移；只有启用后的新记录支持上述恢复。
- `/__proxy/health` 只读配置、进程/任务计数和内存预检缓存，不因健康请求触发 `/object_info`，并返回项目根目录 `project_root`、生效的请求体、活动任务、图片、视频、音频、累计资产和输出限额摘要、各实例当前活动任务数 `instances`，以及进程内指标计数 `metrics`（`accepted`、`reused`、`rejected`、`request_rejected`、`completed`、`failed`、`instance_switches`）。`limits.max_cloud_concurrent_requests` 显示生效的云端透传并发上限，非正数表示不限制。`/__proxy/health` 返回的资源目录 `project_root`、稳定 `project_id`、安装实例 `instance_id`、数据目录 `data_dir`、监听 `pid` 和 `process_start_token` 供控制台及 Design 适配器确认 8787 端口归属，避免接管或停止其它代理。`completed`/`failed` 在任务结束时按最终状态各计一次，重启恢复任务完成或失败同样计入。其中 `passed` 仅表示节点与字面量模型的静态兼容性预检通过，不是显存、权重加载或真实生成就绪证明。
- 本地任务按阶段记录耗时日志：`prepare`（实例选择/预检、续片末帧、输入下载上传与模板渲染）、`submit`（`/prompt`）、`reconcile`（提交结果未知后的只读对账）、`recovery_probe`（重启后已有 prompt 的存活探测）、`queue_execute`（history/queue 轮询至输出可下载）和 `output_download`（输出流下载及重试）。日志关联 `task_id`、`prompt_id`、`instance_url`，并记录 `duration_ms`、`outcome`、`recovered` 和 `initial_status`；成功、失败、取消均尽量记录，观察回调异常不覆盖任务结果。恢复任务只记录重启后实际执行的阶段，不回填重启前的准备或提交耗时。
- `/__proxy/health` 的 `timings` 为上述六个阶段提供固定键的进程内聚合：`count`、`total_ms`、`avg_ms`、`max_ms`。耗时取整到毫秒后累计，进程重启即归零，不写入 SQLite，也不提供分位数或持久化性能历史。
- 任务标记为 `success` 但没有任何可用输出文件时按类型处理：`_wait_and_complete` 在下载结果为空时抛出明确错误，视频/图片查询接口遇到历史空文件记录返回 `status=failed`；音乐查询按第 2.2 节返回 `running`，不因索引缺失返回 500。
- 请求决策和 ComfyUI 调用使用结构化文本日志。`Design 接管`、`Design 复用`、`Design 本地查询`、`Design 本地文件信息`、`Design 本地文件下载`、`Design 云端转发` 和 `Design 拒绝` 记录 method、path、适用的 `task_id`、决策原因、状态和耗时；`ComfyUI API` 记录 `task_id`、实例、method、path、HTTP 状态、耗时和异常类型，可通过 `task_id` 与已有 `prompt_id` 日志关联。`/queue`、`/history` 和 `/history/{prompt_id}` 轮询日志为 DEBUG，普通 API 成功为 INFO，非轮询 HTTP/网络失败为 WARNING；`/view` 在收到响应头时记录，不代表整个文件已下载完成。
- Uvicorn access log 已关闭，HTTPX 自身日志保持 WARNING，避免重复记录每个请求及完整 URL。新增请求日志不记录 query、请求 payload、Authorization、资产内容或 data URL；Host/Origin 拒绝日志仅记录来源校验所需的 Host 和规范化 Origin，错误摘要会去除换行。桌面控制台将普通云端转发、文件下载、ComfyUI 调用和接管/复用分别显示为 `[透传]`、`[下载]`、`[ComfyUI]` 和 `[接收]`，拒绝与失败仍显示为 `[错误]`。

### 5.3 请求体与输入资产限制

| 配置项 | 默认值 | 限制对象 |
| --- | --- | --- |
| `server.max_request_body_bytes` | `268435456`（256 MiB） | 每个进入代理的 HTTP 请求体 |
| `comfyui.max_image_bytes` | `33554432`（32 MiB） | 单张输入图片，含续片提取的首帧 |
| `comfyui.max_video_bytes` | `134217728`（128 MiB） | 单个输入视频，含续片源视频 |
| `comfyui.max_audio_bytes` | `33554432`（32 MiB） | 单个 H3 R2V 参考音频 |
| `comfyui.max_total_asset_bytes` | `201326592`（192 MiB） | 单个本地任务全部输入图片、视频、音频及续片首帧的解码后累计大小 |
| `comfyui.max_output_bytes` | `536870912`（512 MiB） | 单个输出文件的声明及实际写入大小 |
| `comfyui.max_output_files` | `32` | 每个任务经类型筛选、去重后实际下载的目标输出文件数 |
| `comfyui.max_total_output_bytes` | `1073741824`（1 GiB） | 每个任务全部已成功下载目标输出的累计大小 |

- 请求体中间件同时检查声明的 `Content-Length` 和实际读取字节数，覆盖分块传输及声明长度不实的情况；即使下游路由未读取请求体，也会在首个响应开始前继续读取并核验剩余分块。超过限制时返回 HTTP 413，响应包含 `base_resp.status_code=413`，不会创建本地 SQLite 任务。恰好等于上限的请求体可通过。
- 图片、视频和音频的 data URL 按 65,536 个 Base64 字符分块解码，HTTP(S) 资产使用流式读取，并同时检查声明长度和实际累计字节数；下载或解码内容逐块写入系统临时目录中的 `h3-input-*.part`，上传时由 HTTPX 直接读取该文件，不再构造完整输入 `bytearray` 或完整 multipart 内存副本。每次下载尝试使用独立临时文件，上传或末帧提取结束以及下载失败、重试、取消时都会关闭并删除对应文件。HTTP 错误详情最多读取 2,000 字节。各任务独立累计资产大小，比较均为 `>`，恰好等于单文件或累计上限时可通过。
- 输入资产超限时当前本地任务以明确错误进入 `failed`，超限资产不会上传，任务不会向 ComfyUI 发送 `/prompt`；不会自动重试或切换实例。累计限制在多个资产之间生效，不撤销此前已成功上传的资产。
- 续片源视频按视频限额下载到临时文件，末帧由异步 `extract_last_frame(source_path)` 让 FFmpeg 直接读取该文件；取消、超时或异常会终止并回收子进程。源视频在末帧提取结束后删除，随后上传的 PNG 首帧使用独立临时文件；源视频和 PNG 首帧计入同一任务客户端的累计资产。控制视频继续使用现有 `/upload/image` multipart 协议，但通过独立的 `upload_video()` 应用视频限额。
- 参考音频通过独立的 `upload_audio()` 应用音频限额，复用 ComfyUI `/upload/image`，multipart 字段仍为 `image`。HTTP(S) 和 data URL 的 MIME 允许空类型、`audio/*`、`application/octet-stream`、`binary/octet-stream`，拒绝 HTML、JSON、图片和视频等类型；代理不转码，也不校验或生成参考音色。
- ComfyUI 输出同时受上表的单文件、任务文件数和任务累计字节限制。文件数在 `/view` 前按去重后的候选描述符检查；声明的 `Content-Length` 和分块实际写入量都会与单文件上限及任务累计剩余额度比较，比较均为 `>`，恰好等于上限可通过。累计值按已成功下载的最终文件大小计算，失败尝试的半成品不计入，但会立即删除；任一输出超限或后续事务失败时，本次已下载文件也会清理，不登记文件记录。
- `/view` 输出下载在该请求上单独启用 HTTPX 自动重定向：带有效 `Location` 的 301、302、303、307、308 会跟随到目标，按最终响应检查状态码、声明及实际大小并分块写入，媒体类型仅记录到文件索引，重定向响应正文不会作为最终输出。该设置未全局启用，不改变输入资产下载或官方云端透传。
- 输出下载重试由 `comfyui.output_download_retries`（默认 `2`，即额外两次）和 `comfyui.output_download_retry_backoff_seconds`（默认 `0.5`）控制，按单个输出文件对 HTTPX 请求错误（含网络和重定向协议错误）和 5xx 做线性退避重试，等待依次为 0.5、1.0 秒；4xx、大小超限、本地写入错误和取消不重试。重试与退避均消耗第 5.2 节的同一任务总预算。
- 输入资产的重定向仅在输入下载 `_fetch` 内处理：跟随 HTTP 301、302、303、307、308，固定最多 5 跳；相对 `Location` 按当前响应 URL 解析，目标仍必须是带网络地址的 HTTP(S) URL。缺少 `Location`、目标 scheme 不受支持、其他 3xx 或超过跳数上限均立即失败且不进入下载重试，重定向响应体不会被当作图片、视频或音频资产。网络错误或 5xx 按 `comfyui.input_download_retries`（默认额外 2 次）和 `comfyui.input_download_retry_backoff_seconds`（默认 0.5 秒，线性退避）重试，每次都从原始 URL 开始；4xx 立即失败。最终成功响应仍执行声明长度、实际长度、单文件和任务累计大小检查，半成品内容会被丢弃，只有最终成功内容才计入累计资产。未全局启用 HTTPX 自动重定向，官方云端透传不因此改变。

### 5.4 运行路径与桌面改造状态

当前源码入口保持原有行为：默认读取项目 `config.yaml`，相对模板路径以该文件目录为基准，相对存储路径也位于配置目录；控制台日志写入项目 `logs/`，打开生成目录时读取实际 `storage.output_dir`，不再硬编码 `generated_files`。

代码已加入打包模式路径分支：应用内只读资源与用户数据分离，默认加载应用内 `config.yaml`，再深度合并用户数据目录中的可选 `config.user.yaml`；Windows 数据默认位于 `%LOCALAPPDATA%\MiniMaxDesignLocalProxy`，macOS 位于 `~/Library/Application Support/MiniMaxDesignLocalProxy`，相对存储路径以该数据目录为基准。`H3_PROXY_CONFIG`、`H3_PROXY_USER_CONFIG` 和 `H3_PROXY_DATA_DIR` 可用于显式诊断或测试覆盖；显式指定主配置时，相对存储仍以主配置目录为基准。

启动读取配置时，会分别检查基础配置和用户覆盖中的顶层键、`comfyui` / `cloud` / `server` / `storage` / `desktop` 固定键，以及工作流 spec 的保留键。发现未知键时输出 WARNING，标明配置来源、文件和点分路径，但不打印配置值，也不会拒绝启动、删除键或改变深度合并与默认值。provider、mode 等选择名称，以及 `bindings`、`optional_inputs`、`optional_nodes`、`value_maps`、`resolution_megapixels` 内部的自定义名称不按键名白名单检查。

上述路径、内部子进程和桌面生命周期均已进入当前源码；macOS 当前 QML `.app` 的构建与隔离验证，以及 Windows 当前 QML `onedir` 候选包的构建、隔离及本机真实 GUI 完整链路验收见 [Windows 核验记录](VERIFICATION-WINDOWS.md)，macOS 对应记录见 [macOS 核验记录](VERIFICATION-MACOS.md)，两者均不视为正式发行。首轮不自动迁移源码模式的配置、SQLite、任务或生成结果；桌面使用新数据目录，活动任务不得迁移或静默中断。
