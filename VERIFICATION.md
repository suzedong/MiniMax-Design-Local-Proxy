# MiniMax Design 本地代理核验记录

> **适用范围**：当前目录中的 FastAPI 本地代理程序及桌面管理器。
> **核对日期**：2026-12-08。
> **文档边界**：使用说明和当前行为见 [README.md](README.md)，开发与维护规则见 [AGENTS.md](AGENTS.md)；本文只保存历史核验证据，不作为当前行为说明书。
> **调研与对照**：MiniMax Design 端、ComfyUI 端调研及能力—代理对照见[能力调研及代理对照](docs/minimax-design-comfyui-capability-analysis.md)。

## 已核验

以下按能力域归并历史证据，日期表示证据取得时间。真实生成、Design GUI 端到端、真实网络或协议复测、模拟回归、静态检查和预检分别记录，不相互替代。当前路由、模板、输入绑定和运行行为见 [请求接管规则](README.md#二请求接管规则)、[当前工作流](README.md#三当前工作流)、[输入与节点绑定](README.md#四输入与节点绑定)及[启动与运行边界](README.md#五启动与运行边界)，此处不复制完整功能说明。

### 真实生成与 Design GUI 端到端

本主题只把明确具有真实 ComfyUI、云端或客户端证据的项目计为真实生成；直接代理 API 与 Design GUI 是不同验收入口。

#### H3 图片、视频与多实例执行

- 2026-11-29，三个实例按 `8000 → 8001 → 8002` 各完成一张 1024×1024 H3 Image T2I。直接代理 API 还真实完成 T2V（864×480、24 fps、约 1.63 秒、H.264/AAC）、以真实 T2I 图片为首帧的 I2V（640×640、24 fps、约 1.63 秒）及 Image Edit；上传、history 绑定、代理下载、本地文件 SHA-256、完整解码和人工内容查看均通过。产物保存在 `generated_files/`。
- 2026-12-02，Windows 4.0.19 适配验收期间，通过直接代理 API 完成 H3 Image T2I：任务 `comfy_dd26a1d4cf854a60933566de98935e8e` 固定到 `http://10.203.3.52:8000`，ComfyUI prompt 为 `a60e62c7-629b-4a36-97e5-cf5f53c14a1b`；输出 `generated_files/comfy_file_22ef17faf9704352a1b159ce505d53fd.png` 为 1024×1024 PNG、1,082,012 字节，SHA-256 为 `2edd2b4aee738c9fdf11adea4a76f5b59440833e19d459ccf5c081ee8593f838`，代理下载、本地哈希及人工内容查看通过，画面为白色摄影棚中的蓝色立方体。该任务不是从 MiniMax Design 4.0.19 GUI 发起。
- 同日在活动任务和各实例队列均为 0 的条件下，严格串行完成以下验收，未自动重试或切换实例：

| 用例 | 本地任务 | 实例 | 实际输出与关键 history 绑定 |
| --- | --- | --- | --- |
| R2V 单图 / 双图 | `comfy_0c17c1bec5ed4fa697497ff5f04cc137`<br>`comfy_1d94a568aa984d20b727f1b2bb1a63be` | `8000` / `8001` | 均为 1024×1024、39 帧、24 fps、约 1.63 秒；分别绑定 1 / 2 张参考图 |
| 控制视频 | `comfy_7014d6e827c348a0a41c162b77aa5273` | `8000` | 同上；绑定控制视频且无参考图片输入 |
| 续片 | `comfy_cdfccbfe3e7e421b938a1dd5476f421a` | `8001` | 864×480、39 帧、24 fps、约 1.63 秒；源视频末帧自动提取并绑定为首帧 |
| Image Edit `1K` / `2K` | `comfy_938b365915f2443f9b80ce1574a1d7e2`<br>`comfy_bf76a7e6a7eb459b849e2375c2734dfe` | `8002` / `8000` | 分别为 1024×1024 / 2048×2048 PNG；`megapixels=1/4`，各绑定 1 张参考图 |
| Image T2I `2K` / `4K` | `comfy_a4a5bdf26a6041caaf928dc2329a9d10`<br>`comfy_ecaabab1f541433cb3a629f7213fa59e` | `8001` / `8000` | 分别为 2048×2048 / 4096×4096 PNG；`megapixels=4/16`、1:1 |
| 四图多帧 | `comfy_fc30672c050141b48196d6c0a4da4dce` | `8002` | 1024×1024、124 帧、24 fps、约 5.17 秒；1 MP、1:1、5 秒，绑定 4 张参考图 |

  上述任务均通过提示词/seed、history、任务查询、代理下载与本地文件一致性、完整解码及人工查看；图片主体、构图和目标动作或编辑效果符合对应用例。
- 2026-12-01 复核将控制视频任务的实例由原记 `8002` 更正为 `8000`，依据是任务提交时持久化的 `instance_url` 和 `provider_task_id=6a431013-b676-4054-a7ce-e508465b1a2f`。本次三实例对应 history 查询均返回 502，未重新核验该任务的其他字段。
- 2026-11-29 至 2026-11-30 的后续短任务复测结论一致。`resolution=2K` 别名任务 `comfy_272c43d59f7c4a5a909180963eccb06b` 的 history 仍为 `megapixels=1`，输出 `comfy_file_9959c256dcf444278e1284746043caee.mp4` 仍为 1024×1024，并非 2K；控制视频任务 `comfy_75bf54744f5046b08cf61d111bd9144f` 只登记 1 个 MP4，未把临时预览图下载或入库。
- 2026-11-30，三并发 T2I `H3OPT-CONC-20261130-D/E/F` 分别固定到 `8001`、`8002`、`8000`；采样时各有 1 条运行且无排队积压，约 43 秒完成，三张 1024×1024 PNG 内容均符合提示。
- 多轮 R2V 抽帧确认主体和主要构图稳定并有目标动作，但部分木牌小字发生模型生成漂移，另有一轮末帧变为近景推进；不保证参考图小字逐字一致或构图绝对不变。

#### H3 在真实 MiniMax Design 中的结果

- 2026-11-29，MiniMax Design 4.0.18 经 `start_design.ps1` 启动，在独立项目 `H3本地代理端到端验证-20261129` 完成 H3 Image T2I。任务 `comfy_1af8611a47ae4fda8e492e6ed90a70dc` 由 `8000` 执行，history 的提示词、`H3LOCAL1K-20261129` 和 `megapixels=1` 匹配；客户端展示 1024×1024 图片，项目文件、代理下载与 `generated_files/comfy_file_a0a39745b9e944d7bedbd9cd2b6d3ea6.png` 的 SHA-256 一致。该轮暴露的小写 `1k` 未识别问题已在归一化修复后经真实生成复测。
- 同项目随后完成 `6 秒、16:9` H3 T2V：任务 `comfy_c4c4f9fb6e9a41a9b02608a96175cff5` 由 `8000` 执行，history 为 `duration=6.0`、`16:9 (Widescreen)`、24 fps；客户端收集并展示视频，实际输出 864×480、158 帧、约 6.583 秒、H.264/AAC，项目资产、版本文件、代理下载与 `generated_files/comfy_file_8ea1c86c084a41b9a32d69ad61aa03eb.mp4` 哈希一致。158 帧来自官方模板的 17 帧对齐公式；控件虽显示 `2k`，当时模板实际为 `megapixels=0.4`，不是 2K。
- 2026-11-30 至 2026-12-01，macOS MiniMax Design 4.0.18.174 项目 `macOS真机验收-20261130` 完成 H3 T2I 和 I2V。T2I 任务 `comfy_8d710b0f9394414d8d1775f5e8961175` 在客户端展示橘猫、红围巾、雪景窗台及指定木牌文字，`generated_files/comfy_file_014226a34d234b4aa25ec056822efb65.png` 实为 1024×1024 JPEG；I2V 任务 `comfy_7aabeaac2b20417c861397c68e2925f0` 输出 `generated_files/comfy_file_bd8e86f95fa94c109032865764b72828.mp4`，为 H.264/AAC、1024×1024、24 fps、107 帧、4.458333 秒。两项均由 `8000` 执行，客户端资产、项目文件、代理下载与本地文件一致，完整解码和人工查看通过。
- 同项目完成 H3 高清放大真实云端透传：客户端任务 `tsk_016e26dca58d`、云端任务 `838mGe0JDJ0m`，请求为 `provider=qwen_edit`、`model=minimax-h3-image`、`scale=2`，最终为 2048×2048 PNG；不计为 Qwen 图片入口验收。

#### OpenAI、Qwen、Seedream 与云端边界

- 2026-12-01，以下直接代理 API 用例严格串行完成，均为真实 ComfyUI 生成；提示词、seed、history、任务查询、下载与本地哈希、完整解码及人工查看通过，但不代表对应 Design GUI 入口可用：

| 用例 | 本地任务 / 实例 | 真实输出 |
| --- | --- | --- |
| OpenAI 图片 | `comfy_392dc7d9ddeb4a97a466c2c864a657f3` / `8001` | 1024×1024 PNG |
| Qwen 图片 | `comfy_84f3b83be2ce4884b783a4a1e612798a` / `8002` | 1024×1024 PNG |
| Seedream 图片 | `comfy_7cff086297c34614b328744a9174a183` / `8000` | 1024×1024 PNG |

- **OpenAI GUI 通过**：2026-12-01，macOS Design 任务 `tsk_6dba8e6677e8` 为 `completed`，输入为 `backend=openai`、`modelId=gpt-image-2.6-flare`、`resolution=1k`；代理任务 `comfy_31dbcd9667aa4bf681053fb81ed94a31` 在 `8000` 成功，history 记录实际英文改写提示词、seed `474227944351139` 和 `megapixels=1.05`。`generated_files/comfy_file_73525745241345f1813cfd20d7c461ec.png`、项目 `store/ver_8ce9dede2337.png` 与代理 HTTP 下载的大小和 SHA-256 一致；实际为 1056×1056、RGB24 PNG，完整解码和人工查看通过，杯身完整显示 `GUI-OPENAI-20261201-A`，并非 1024×1024。
- **Qwen GUI 未通过**：带 `GUI-QWEN-20261201-B` 的误提交任务 `tsk_5947816256ba` 实际为 `provider=nano_banana`、`modelId=nano_banana_2_flash`，不计为 Qwen 验收。`@qwen` 无结果，本地模型条目仍要求下载且“我的本地模型”为空；静态映射中的 `General Image 2` / `General Image Pro` 也均指向 `nano_banana_2_flash`，本轮没有 Qwen 代理生成任务。
- **Seedream GUI 按限制跳过**：`@seedream` 和 `GUI-SEEDREAM-20261201-C` 只得到当前会话未启用及需手动启用重发的提示，没有生成或代理任务；按要求不继续尝试确定依赖云端的服务，不记为通过。
- 2026-11-29，`seedream-5-layer-decompose`、`seedream-layer-decompose-small` 的大小写/下划线归一化云端透传测试通过，普通 Seedream 重绘、擦除仍创建本地任务；未提交真实云端图层拆分任务，此项仅为路由与模拟透传证据。

#### Music-3.0 与云端音频

- 2026-11-30 至 2026-12-01，官方模板 `_ref_官方模板/Music3/API/api_audio_minimax_music_3.json` 保持未修改，SHA-256 为 `AC6DC98581058CA1FB2D23CEA736BA9907DA233F506641B3147DD4D82B451930`；三个实例的真实 `/object_info` 预检均识别所需节点、模型及 `SaveAudioAdvanced`。预检不作为生成验收，当前接管范围见[音乐生成](README.md#22-music-30-音乐生成)。
- **直接 API 真实生成**：器乐任务 `comfy_ea0d7efc60004611a3f807157a67bfe1` 在 `8000` 执行，history 确认 caption、器乐空歌词、固定 seed 及共享 seed 链接；`generated_files/comfy_file_23142bc7bfe4428f945122fac261006f.mp3` 为 44.1 kHz 双声道、约 128 kb/s、26.522 秒，完整解码通过。带歌词女声任务 `comfy_6c6c88e05fb6492796f5295623124af9` 在 `8001` 执行，history 包含中文女声 caption 和完整歌词；MP3 为 44.1 kHz 双声道、54.950023 秒，完整解码通过。后者未做听感、唱词或转写质量验收，两项均不是 Design GUI 验收。
- **Design 器乐失败修复后通过**：真实 GUI 任务 `comfy_1cdb3e315b9640a6a4afda845fcc6fdf` 已在 `8001` 生成，但代理最初返回相对 `audio_url`，Design 记录 `Invalid download URL` 并停留“生成中”。`query_music_task()` 改为返回基于 `server.public_base_url` 的完整地址后，真实 Tk 控制台重启代理，Design 自动重试原 `provider_task_id`，未再次提交 ComfyUI；Design 任务 `tsk_596744c991b2` 最终 `completed`，画布出现目标音乐节点，播放进度推进且可暂停。`generated_files/comfy_file_680d26f358ce416b912d5b6a844cb57b.mp3` 与 Design 项目文件大小、SHA-256 一致，`MediaPrepare` 记录为 MP3 直通。
- **Design 人声链路与歌词绑定通过**：任务 `tsk_f789f624becb` 为 `completed`，代理任务 `comfy_cfe49d6744774565af005840688a3c4c` 在 `8002` 成功；history 的 caption 与项目提示词/四句中文歌词一致。文件在初读与收尾复读间由 749,944 变为 932,317 字节，原因未确定，以最终 `generated_files/comfy_file_794f74c6858e4d10851da756923f2bda.mp3` 为准：29.918912 秒、44.1 kHz 双声道，完整解码通过且非静音。人声清晰度和实际唱词仍未人工听辨或转写验收；上述结论仅覆盖歌词绑定、真实生成及媒体有效性。
- 2026-12-01 另完成三项真实 Design 云端音频，均完整解码通过，但未做人工听感、音色自然度或转写质量验收：

| 服务 | 客户端 / 云端任务 | 实际输出 |
| --- | --- | --- |
| Eleven Music V2 | — / `nyJpy3OVOP9a` | MP3，48 kHz 双声道，20.040000 秒 |
| Speech-2.8-HD | `tsk_d350b179a645` / `xymp8dpZEngw` | MP3，32 kHz 单声道，5.537969 秒；字幕首段与输入一致并含逐词时间戳 |
| Seed Audio 1.0 | `tsk_345f3935ba13` / `aRVpxa7J7xoZ` | 经 `/api/v2/audio/tts` 输出 WAV，PCM s16le、24 kHz 双声道、7.680000 秒 |

### H3 R2V 参考音频与多参考输入

- 2026-12-01，三实例真实 `/object_info` 均返回 200，派生模板节点/模型预检通过：`ref_audios` 为 `COMFY_AUTOGROW_V3`、`max=3`，`ref_images` 为 `min=0`、`max=9`，`ref_videos` 与 `ref_video_audios` 上限均为 3。派生模板扩为 9 个图片槽并保留 3 个独立音频槽，官方参考件未修改；官方 UI JSON 只序列化 `ref_audio_0`，不能作为三路 UI 绑定证据，参考视频及配对音轨未接入。
- 模拟协议回归和 `py_compile` 覆盖 0–3 路音频、1–9 图路由与顺序绑定、尾部清理、第 10 图上传前拒绝、来源/MIME、资产限额、重试/重定向和完整任务管线，以及 Music3 参考音频和文件上传继续云端透传；未消耗真实 GPU，不单独计为真实生成。
- 真实代理启动时，三实例对全部 9 个生产工作流预检均为 `passed`。以下直接代理 API 任务均真实上传、执行和下载，未自动重试或切换实例：

| 用例 | 本地任务 / 实例 | 后续 history 图片槽 / 音频槽 |
| --- | --- | --- |
| 1 图、无音频 | `comfy_4fec5ef8dbbf48e5b3272bae0191d90d` / `8001` | 1 / 0 |
| 1 图 + 1 路 WAV | `comfy_c9472c3e71aa43c4831aa38991ce2149` / `8001` | 1 / 1 |
| 1 图 + 2 路 WAV/MP3 | `comfy_e53c4d1ddec043f4870f3d12a3faa716` / `8002` | 1 / 2 |
| 1 图 + 3 路 WAV/MP3/WAV | `comfy_cb1cd7ac5ed94522986ee49c16b7d7d6` / `8001` | 1 / 3 |
| 9 图 + 3 路独立 WAV | `comfy_65f15f248af64755add009445648304b` / `8000` | 9 / 3 |

- 五项任务查询均为 `success`，代理下载、本地文件和校验副本 SHA-256 一致，完整 FFmpeg 解码无错误。前四项均为 1024×1024、1.625 秒的 H.264 视频和 AAC 32 kHz 双声道音频；测试音频由代理外的 macOS `say` 和 FFmpeg 准备，代理未新增转码能力。
- 9 图 + 3 音频任务以 data URL 提交 9 张不同 PNG 和 3 段不同 WAV，未传 `reference_mode`，同时覆盖 9 图的 `auto` 路由；输出 `comfy_file_ab9c09e1b5ea460988e7ad070531b50d.mp4`（当前工作区未保留该文件）为 864×480、1.625 秒，含视频流和音频流。
- 任务刚完成时，逐项 `/history/{prompt_id}` 曾出现 30 秒超时或 `502 Bad Gateway`，不能据此判断槽位或把已成功任务改写为生成失败；后续三实例全量 `/history` 均为 200，五个 prompt 均存在，节点 `136` 的逐槽 `LoadImage`/`LoadAudio` 类型、数量和顺序断言通过，图片与音频交叉引用为 0，history 绑定由此补齐。参考音色相似度及 `<Picture N>` / `<Audio N>` 语义未做模型质量验收。本节验收范围为直接代理 API；Design GUI、`asset://`、参考视频及配对音轨不属于这组已验证输入。
- 一次 health 缓存曾显示 `8000` 预检 `failed`，但独立请求 `8000/object_info/LoadAudio` 返回 200；health 不主动刷新预检缓存，该状态不等于节点缺失，也不推翻任务生成时的预检。真实生成覆盖 0–3 路音频及 1 图、9 图组合，未逐一覆盖 3–8 图。

### 输入输出、协议与故障恢复

#### 模拟回归、静态检查与预检

2026-11-29 至 2026-12-01 的历史回归按类型归并如下，不累计各轮测试数：

- **工作流渲染与绑定**：H3 各模式的渲染、参数注入、三实例轮询、单图 R2V 第二输入裁剪及真实 FFmpeg 末帧提取通过；T2I `1K/2K/4K`、Edit `1K/2K`（含小写）通过 `minimax`、`seedream` 路由渲染，写入节点分别为 `14`、`56`。这些渲染、绑定和本地处理结果不等于真实生成。
- **持久化与调度**：覆盖 SQLite 重启往返、活动指纹去重、终态释放、完成幂等、提交响应丢失后的只读对账和仅一次 `/prompt`、恢复取消、队列/history 对账、负载选择、提交前预检失败切换及提交后不故障转移，以及轮询错误宽限、任务消失、共享对账预算、history 降频、待执行项清理、空输出保护和指标计数。
- **请求与文件**：覆盖定长/chunked/虚假长度、413 零 SQLite 副作用、资产限额、增量 data URL、控制视频与续片共同计量、输出类型过滤、声明/实际大小边界、重试、断流、302/307、`.part` 清理、共享墙钟预算及云端二进制流式透传。当前行为见[任务与产物](README.md#52-任务与产物)和[请求体与输入资产限制](README.md#53-请求体与输入资产限制)。
- **控制台与可观测性**：覆盖健康闪断、重复操作、乱序事件、旧退新启、PID/启动令牌身份、日志截断与滚动、指标和最近任务、云端并发许可释放、启动来源及分阶段耗时；相关 Python 和脚本另做编译或语法检查。
- **桌面运行路径（2026-12-01）**：覆盖源码路径兼容、Windows/macOS 打包数据目录、显式目录覆盖、用户配置深度合并、模板资源路径与相对存储路径分离，以及控制台按实际配置打开生成目录。统一路径实现位于 `runtime_paths.py`，当前仍只有临时目录和单元回归证据。
- 上述项目使用 MockTransport、Fake 客户端、伪时钟、事件门控、临时文件或静态检查；除另列的真实 Uvicorn、HTTP 和客户端证据外，不代表真实 ComfyUI/云端故障注入，也未消耗真实 GPU。
- 2026-12-03，输出下载前类型筛选、音视频首个匹配、文件数去重边界、跨文件声明/实际累计超限及失败清理的 3 项新增回归通过；既有单文件声明/实际超限、输出断流重试和重试耗尽清理用例也通过。独立临时 Python 3.12 环境执行全量 `unittest discover -s tests`，共 249 项通过。证据仅覆盖 MockTransport 和临时目录，未连接真实 ComfyUI、未提交生成，也未重新执行真实 512 MiB 边界传输；当前行为见[任务与产物](README.md#52-任务与产物)及[请求体与输入资产限制](README.md#53-请求体与输入资产限制)。

#### 真实协议、大小边界与受控网络故障

- **请求体**：2026-11-30，以真实 Uvicorn、临时 SQLite 和 13 字节上限验证定长/chunked 恰好边界返回 200、超限返回 413，未访问 ComfyUI 或云端。2026-12-01，隔离代理保持生产上限 `268435456`，真实 TCP/HTTP 发送无 `Content-Length` 的 257 MiB chunked POST，收到 413；不涉及真实资产下载或 GPU 任务。
- **输入与输出边界**：真实本地 HTTP/multipart 中，32 MiB 单图、128 MiB 视频及累计 192 MiB 资产恰好边界均成功，各增加 1 字节则在上传前拒绝；恰好 512 MiB 输出下载成功，512 MiB+1 返回超限且无 `.part` 残留。这些是本地传输边界，不是大文件真实生成。
- **真实输出上的重试、断流与重定向修复**：复用 `8002` 已有 `minimax_h3_image_t2i_00029_.png`（1,721,766 字节，SHA-256 `a4c317460349aa6f96d8526dc1d2803463a3487971c7f3eb49f17a240c58ffe3`），本机依次注入 503、半长度断流和完整 200，第三次请求得到相同文件，失败尝试无陈旧 `.part`。302/307 复测曾错误成功并保存 0 字节；在 `ComfyUIClient._download_output()` 的 `/view` 请求设置 `follow_redirects=True` 后，两者均取得上述真实 PNG，最终响应仍检查状态、声明及实际大小并分块写入，媒体类型仅记录到文件索引。故障均由本机注入，未提交新生成，也不代表 ComfyUI 自身返回过重定向。
- **真实公网输入**：生产 `_fetch()` 从 MiniMax CDN 直接 200 下载 1024×1024 RGB PNG，未发生重定向；[公开 GitHub 附件](https://github.com/Logisim-Ita/Logisim/issues/48)样本则真实经过 302 → AWS 签名地址 → 200，得到 1402×820 RGBA PNG，签名到期后另真实返回 403、`AccessDenied` 和 `Request has expired`。这些证据不证明 MiniMax CDN 会出现相同行为；两项均只读公网资产，未上传 ComfyUI、提交生成或写入本地产物。
- **真实本地网络异常**：输入或输出停滞时，0.2 秒读取超时和配置重试按预期抛出错误或清理 `.part`；既有真实 PNG 分块慢速发送时，生产下载得到原文件，临时 `TaskStore.complete()` 原子完成且 SQLite 完整性为 `ok`。本地回环服务还核验 302、307、相对 `Location` 成功，`file://` 和超过 5 跳被拒绝。慢速、停滞及状态码均为真实 HTTP 收发或生产代码路径故障注入，不冒充真实 ComfyUI/CDN 自身故障，临时任务也不是新生成。

#### 流式输入与有限默认并发（2026-12-03）

- 新增大图片/视频/音频分块上传及节点绑定、下载取消、上传取消和默认并发四项回归，并更新下载重试、媒体类型拒绝和续片临时文件断言；测试记录实际文件读取块不超过 65,536 字节，覆盖失败、取消、重试后的文件关闭与删除。独立 Python 3.12 环境执行全量 `unittest discover -s tests`，共 **253 项通过**，耗时 6.893 秒。
- 使用生产配置和本地真实 HTTP 服务并发执行图片编辑、控制视频及 3 图 + 3 音频 R2V 三条准备链路。代表性素材为 9,446,921 字节 PNG、13,681,556 字节 MP4 和 5,292,078 字节 WAV；8 次 multipart 上传共 67,349,324 字节，逐文件 SHA-256 与源素材一致，计数为图片 4 次、视频 1 次、音频 3 次。图片节点 `45`、视频节点 `174`、R2V 图片节点 `137/139/150` 和音频节点 `147/148/149` 均绑定到对应上传响应，8 个输入临时文件全部删除。
- 三个并发任务准备完成后、整读和解析 multipart 前采样：`tracemalloc` 峰值为 4,930,284 字节，进程 `ru_maxrss` 为 49,709,056 字节；后者是包含解释器和依赖的进程历史最高 RSS，不是增量内存。该数据仅来自上述本地验证脚本，不是真实 ComfyUI、GPU 或长稳压测结论。
- 使用真实 FFmpeg 直接读取上述 MP4 完成末帧提取，生成 199,524 字节 PNG，并完整解码通过。默认准入另以 16 个线程并发提交不同指纹：配置键缺失时 3 个接受、13 个立即返回 503，health 显示上限 3；既有回归继续覆盖显式上限 1 时的同指纹活动任务复用。
- 本轮上传目标是本机模拟 ComfyUI `/upload/image`，**未进行真实 ComfyUI 大素材上传、`/prompt` 提交或 GPU 生成**；真实 FFmpeg 冒烟也不替代真实续片生成验收。

#### 删除失败的持久重试与一键清除恢复（2026-12-03）

- 新增 6 项聚焦回归，覆盖任务与文件索引同事务登记后模拟提交崩溃、`EACCES`/`EBUSY` 逐项失败且不阻断其他文件、无新过期任务时再次执行保留清理、asyncio 取消后底层删除结束并保留记录、opt-in 孤儿清理失败后的精确重试，以及一键清除先删除损坏 SQLite 后仍由独立 JSON 清单恢复。既有活动任务拒绝、单文件失败继续处理和保留边界回归同时通过；隔离 Python 环境执行全量 `unittest discover -s tests`，共 **259 项通过**。
- 使用当前源码在仓库外构建 macOS `onedir` 真实 App，并在 `H3_PROXY_DATA_DIR` 与 `config.user.yaml` 隔离的数据/输出目录中三次启动内部 `--proxy-child`，均通过 `/__proxy/health`。从现有源码库克隆的 SQLite 原有 tasks=0、files=0，首次启动自动创建 `pending_file_deletions`；随后以目录权限 `0500` 造成真实 `EACCES`，2 条 SQLite 待删记录均 `attempts=1` 且保留错误，JSON 清单中的 1 个输出也保留并告警。恢复目录权限后再次启动，SQLite 待删记录和 JSON 清单均清空，3 个登记输出删除，未登记 `comfy_file_*` 历史文件及个人文件保留；两次完整性检查为 `ok`，任务数仍为 0。`codesign --verify --deep --strict` 通过，仅表示本地构建完整性。
- 上述包验证使用克隆数据库和隔离构造的路径，不是真实生成或生产数据清除；`EBUSY` 来自故障注入，**未实测真实 Windows 文件占用，也未执行 Windows 包 GUI 验收**。当前删除边界见 [README 第 5.2 节](README.md#52-任务与产物)。

#### 对账与 health 实测

- 2026-12-01，临时任务 `comfy_ee62c95df10e4e7d853e9c98a6004a93` 以真实连接超时开始，对账期间服务恢复；默认 30 秒窗口实际 30.018 秒，最终任务为 `failed`，错误明确“未自动重试”，没有重新提交。该结果不是 30 秒全程离线或多实例故障验收。
- 对 `8000` 使用不存在的 client ID 运行生产 `_find_prompt_id()`，34 轮均真实请求 `/queue`，仅每三轮请求 `/history`，合计 34 次 queue、12 次 history，全部 200，最终 `not_found`。当时三实例 history 为 32/15/10 条，只证明普通真实规模下的降频，不是大 history 压测。
- 对另一会话正在运行的代理执行 100 次真实 health GET，均包含固定顶层字段及 `prepare`、`submit`、`reconcile`、`recovery_probe`、`queue_execute`、`output_download` 六阶段指标；本轮未提交任务或停止该代理。

### 桌面控制台、Design 启动/恢复与部署

#### macOS 实机、权限与恢复

- 2026-11-30，实际执行 `start_proxy.command` 和 `start_console.command`，真实 Tk 控制台及 `ProxyWorker` 完成外部代理接管、停止、自有代理启动和停止，监听进程与健康信息匹配，停止后 8787 释放。当时三台 ComfyUI 均连接失败，预检失败不作为启动失败，未提交生成。
- 首次适配真实 `/Applications/MiniMax Design.app` 时，App 同目录临时文件创建被 `PermissionError: [Errno 1] Operation not permitted` 阻断，未进入补丁写入；原始网关 SHA-256 保持 `39c21f67579c8aab7e43e585a6fd9e9b402735a6ecaa6db9ef4f1a370c3118f8`，App Bundle 外备份哈希相同，`codesign` 与 `spctl` 通过。代理离线时 `--restore` 正确报告已是原始版本，但这只是原状恢复分支，不是补丁后恢复。
- 按[桌面应用与源码入口](README.md#51-桌面应用与源码入口)授予“终端”macOS“App 管理”权限后，真实 MiniMax Design 4.0.18.174 完成补丁启动：网关哈希变为预期补丁值，两个网关子进程均指向 `http://127.0.0.1:8787`，配置、模型、钱包等请求经本地代理转发官方云端并获得 200；`skill_loading_config` 的 404 是云端响应。重复启动被“已在运行”拒绝且进程和补丁不变；正常退出后执行 `start_design.command --restore`，网关恢复原始哈希并再次通过验签。真实 T2I 结果见 H3 主题。
- 真实控制台“启动 MiniMax Design”按钮分别覆盖未授权报错且原文件不变、已授权启动及退出后恢复两条路径。命令行和控制台启动均记录匹配的 `launch_source`、PID 与启动令牌；2026-12-01 控制台显示“运行中 · 已由控制台接管”并启动健康临时代理。自动化点击未能触发 Tk 按钮，最终由用户手动点击，这是自动化输入限制，不据此判定控制台功能缺陷。
- macOS 启动器还在临时项目副本和桩 `proxy_client.py` 中实际验证复用环境及全新创建环境；该测试未打开真实 GUI、未启动代理或消耗 GPU。

#### macOS 剪辑导出与现场限制

- 2026-12-01，在外部项目 `/Users/szd/Movies/Hub/Projects/macOS真机验收-20261130` 的现有 1 秒剪辑工程中，通过“剪辑 → 导出到本地 → MP4 标准”生成 `macOS真机验收-20261130-剪辑导出-20261201.mp4`，SHA-256 为 `fbb3f1f296647c7f96c12212a395a85fe76fa774f9c44c98d219819e359127`，文件不纳入本仓库。输出为 1.000 秒、H.264 High、1080×1080、30 fps、30 帧，AAC LC、48 kHz 立体声且非静音；完整解码和抽帧比对通过，客户端显示“导出成功”。项目未新增生成任务或资产记录，此项只计为本地剪辑导出，不计为新模型生成。
- 收尾时代理活动任务为 0、SQLite 完整性 `ok`、无 `.part`，但直连 ComfyUI `/queue` 超时，远端队列是否为空未复核。临时代理和控制台已停止，Design 保留运行；选择导出图标时还触发一次剪映草稿导出并打开剪映，该草稿不计入 MP4 验收且未删除，剪映退出因自动化授权超时未强行结束。

#### Windows 控制台、外部接管与测试限制

- 2026-11-30，Windows PowerShell 实际执行 `start_console.ps1`，分别在复用现有 `.venv` 和临时项目全新创建 `.venv` 两条路径完成依赖检查、真实 `pythonw.exe` Tk 控制台启动；全新环境首次联网安装未修改工作区环境。实机发现旧 stderr 警告实际为 GBK 字节，子进程补充 `PYTHONIOENCODING=utf-8`、控制台只解码完整 UTF-8 日志行后，GUI 中文及原始日志解码正常。三台 ComfyUI 当时预检均连接失败，不作为启动失败，本轮未生成。
- `start_proxy.ps1` 外部启动后，真实 Tk 控制台完成接管、停止和再启动，health、项目根目录和模板预检正确，未提交生成。项目 `logs/` 内的客户端事件、stdout/stderr 均实际生成，旧临时日志停止增长；启动来源修复后，脚本外部启动记录 `command_line`，控制台启动记录 `console`，启动记录与真实进程 FILETIME 身份匹配。
- 对 GUI、启动器和代理做 60 秒空闲采样，未见句柄或线程增长；该短期结果不能排除长期内存泄漏，也不验证日志轮转。
- 2026-12-01，Windows 使用项目 `.venv` 运行 `python -m unittest discover -s tests -v`，共 146 项，145 项通过；唯一失败为 `DesignGatewayTests.test_patch_is_idempotent_and_never_overwrites_original_backup`，预期 `0o640`、实际 `0o666`。早期 Windows 轮次亦有同类权限位失败；不同轮次的测试数量不累计，本结果不记为全部通过。
- 同日确认上述失败是 Windows 不模拟 POSIX mode 位的测试平台语义，未改生产原子权限逻辑，仅在非 Windows 平台断言 `0o640`。随后实际执行 `.venv\Scripts\python.exe -m unittest discover -s tests -p "test_*.py"`，含新增桌面路径用例共 **150 项全部通过**。本轮未生成或运行桌面包，也未验证真实安装目录只读、免 Python 运行、真实生成、FFmpeg、签名或公证。
- `start_design.ps1` 的代理未就绪探测和补丁幂等逻辑仅有语法、模拟及临时副本证据；不可达端口真实退出码为 1，在补丁和启动前终止且未修改真实客户端。真实补丁后恢复见下述记录。
- 同日通过临时目录中的 `tkinter.py` 主动抛出 `ModuleNotFoundError` 模拟无 Tk，实际执行 `start_console.ps1` 的退出码为 1，明确提示需要带 Tk 的 Python 3.10+，未进入依赖安装或 GUI 启动。当前脚本没有自动安装 Tk 的分支；该结果只核验无 Tk 时的报错停止路径，不是官方 Python 无 Tk 发行环境实机验收。
- 同日首次确认真实 Windows MiniMax Design `4.0.18.174` 未运行，网关具有补丁签名，SHA-256 为 `B757BE048854E7933DC8CAE20794C83AB1EE4A5FD9EE0BBF3355EC3AAB9AB00B`，安装目录没有 `main.js.bak`。实际执行 `start_design.ps1 -Restore` 的退出码为 1，提示未找到备份，执行前后网关哈希相同且未生成备份；这只是缺失备份时拒绝恢复的证据。
- 同日随后完成有效原始备份恢复：当前补丁签名唯一，逆向移除该签名所得原文 SHA-256 为 `39C21F67579C8AAB7E43E585A6FD9E9B402735A6ECAA6DB9EF4F1A370C3118F8`，与同版本已核验的 macOS 原始网关哈希完全一致；重新应用补丁的往返哈希与上述 Windows 补丁文件一致。将该原文写入 `main.js.bak` 并再次确认客户端退出后，实际执行 `start_design.ps1 -Restore` 的退出码为 0；真实网关和保留备份均为上述原始哈希，原始签名各 1 处、补丁签名均为 0。本轮未启动 Design，不记为恢复后的 GUI 或云端链路验收。

#### Windows 桌面生命周期与 onedir 候选包（2026-12-01）

- 最终实现及本轮复跑均实际执行 `.venv\Scripts\python.exe -m unittest discover -s tests -p "test_*.py"`，**194 项全部通过**；本轮耗时 13.457 秒。代理、控制台、运行路径、桌面设置/单实例、跨平台进程身份、Windows/macOS 网关、工作流/存储模块及测试文件均通过 `py_compile`。新增用例覆盖打包 macOS 网关内部命令、权限提示、参数与退出码转发。本轮日志：`C:\Users\SZD\AppData\Roaming\Trae CN\ModularData\ai-agent\command-execution\89c65b2b34f9f6e91a1f99e7e6d1171d\output.log`。
- 使用 Python 3.12.10、PyInstaller 6.22.3 和根目录 `MiniMaxDesignLocalProxy.spec` 实际完成干净 Windows `onedir` 构建，主程序为无控制台窗口 EXE。产物包含 `config.yaml`、生产配置引用的 9 个模板、两个图标及 `imageio-ffmpeg` 的 Windows FFmpeg 9.0.2；未将 `.venv`、开发 SQLite、日志、生成结果或客户端备份作为资源收集。该结果是当前机构建，不是安装包或免 Python 机器验收。
- 最终重建后，在临时目录 `C:\Users\SZD\AppData\Local\Temp\h3-onedir-smoke-20261201-mv5bte9n` 写入独立用户配置，将 ComfyUI 指向 `http://127.0.0.1:9`，仅设置 `H3_PROXY_DATA_DIR` 启动打包 EXE。直接 `--proxy-child` 健康检查通过：`project_id` 匹配，资源根为包内 `_internal`，实例 ID 为外层 EXE 目录，PID 和 OS 启动令牌匹配，临时 SQLite 生效，任务及活动任务均为 0。
- 随后实际启动完整桌面 EXE，由 GUI 自动拉起另一 PID 的打包子代理；健康身份再次通过，单实例端点登记 GUI PID，第二次启动同一 EXE 退出码为 0。测试结束通过已拥有的 GUI 句柄和已核验 PID/启动令牌终止本次测试进程，8787 已释放。未自动点击设置、诊断、恢复或关闭确认按钮，进程清理不写成这些 GUI 操作的验收。
- 包内 FFmpeg 实际执行 `-version` 返回 9.0.2。未通过打包代理执行真实续片或末帧提取，因此这里只证明随包二进制可启动，不证明真实生成或打包续片链路通过。冒烟结果及直接/完整 GUI 日志保存在上述临时目录；未访问真实 ComfyUI、未修改真实 MiniMax Design。
- 同日在 `C:\Users\SZD\AppData\Local\Temp\h3-release-acceptance-20261201-qjzco35v` 将候选包复制到含空格和中文的源码外目录，从独立工作目录启动；进程环境清除 `PYTHON*`、`H3_PROXY_*`，`PATH` 仅保留 System32，并隔离 `LOCALAPPDATA`、`TEMP`、`TMP`。完整 GUI 自动启动子代理，健康接口的项目、资源根、实例、数据目录、PID/启动令牌及 ComfyUI `127.0.0.1:9` 均匹配；第二实例退出码为 0。强制结束 GUI 后，新实例接管同一代理 PID；通过真实窗口消息分别验证关闭选“否”保留代理、选“是”在无活动任务时停止代理，再次启动产生新代理 PID。用户配置跨重启未变化，1033 个包文件的大小、mtime 和 SHA-256 均不变。
- 同轮对复制包显式保留当前用户 `RX`，拒绝 `DE,WD,AD,WEA,DC,WA`，应用目录写入探针实际被 `PermissionError` 拒绝。完整 GUI 和子代理仍正常启动；隔离用户配置生效，SQLite、stdout/stderr/client 日志、输出目录及输出写入探针均成功，包内容再次保持不变并正常停止。隔离与只读两份 SQLite 的 `PRAGMA integrity_check` 均为 `ok`；测试 ACE 已移除，候选包进程及 8787 监听已清理。结构化证据保存在该目录 `acceptance-result.json`。早期通用 `W` 拒绝 ACE 也使系统 `hostname.exe` 无法创建进程，改用上述具体权限后通过，因此该测试工具问题不记为应用缺陷。

#### 开发入口目录整理回归（2026-12-01）

- 6 个 `start_*` 开发入口已归入 `scripts/`，当前用法见 [README 第 5.1 节](README.md#51-桌面应用与源码入口)。3 个 PowerShell 脚本通过无执行语法解析，`proxy_client.py`、`design_gateway.py` 和 `tests/test_proxy_state.py` 通过 `py_compile`；194 项 unittest 全部通过，耗时 3.018 秒。
- 从仓库外临时工作目录调用 `scripts\start_proxy.ps1`，通过 `H3_PROXY_CONFIG` 和 `H3_PROXY_DATA_DIR` 使用独立端口 10052 及临时目录 `h3-directory-entry-smoke-9d30927ca2e945ae9b6e7b50dc6630c0`；health 返回的 `project_root` 为仓库根、`data_dir` 为隔离目录，临时 SQLite `integrity_check=ok`。ComfyUI 指向 `127.0.0.1:9`，未提交真实生成，未访问 8787 或项目 SQLite；核验 PID 和启动令牌后停止测试代理，启动器退出码为 0，临时端口无监听残留。
- 未重新构建候选包。当前 `dist/MiniMaxDesignLocalProxy/` 与 `h3-release-acceptance-20261201-qjzco35v/Read Only 应用/` 只读验收副本逐文件 SHA-256 对比：1033 个文件，缺失、额外及内容差异均为 0。`scripts/start_console.ps1` 和 `scripts/start_design.ps1` 仅完成语法解析，未重新执行 GUI 启动或客户端适配/恢复；3 个 macOS `.command` 仅静态核对 ROOT 和文件模式，未在 macOS 实机执行。

#### 源码与打包目录整理回归（2026-12-01）

- 十个生产 Python 模块移至 `src/`，`MiniMaxDesignLocalProxy.spec` 移至 `packaging/`；未创建 `src/__init__.py`，保留顶层模块导入。当前文件职责见 [AGENTS 文件职责](AGENTS.md#一文件职责)，启动和构建入口见 [README 第 5.1 节](README.md#51-桌面应用与源码入口)。
- 整理后完整 unittest 回归为 **195 项全部通过**：仓库内运行耗时 14.965 秒；从仓库外临时工作目录、清除 `PYTHONPATH` 后再次运行，195 项全部通过，耗时 15.266 秒。3 个 PowerShell 脚本通过无执行语法解析，两个 Python 网关的直接 `--help` 入口通过；3 个 macOS `.command` 未在 macOS 实机执行。
- 源码隔离冒烟使用端口 1838，实际读取全部 9 份生产模板；health 的资源根和实例 ID 均为仓库根，SQLite 与输出位于独立临时数据目录，既有源码数据未变化。PID 32192 经启动令牌复核后停止，端口无残留。结构化结果保存在 `C:\Users\SZD\AppData\Local\Temp\h3-src-layout-76eb4fb02d54436dba7e78510d22f6e7\source-smoke-result.json`。
- 使用项目虚拟环境从 `packaging/MiniMaxDesignLocalProxy.spec` 在同一证据目录的 `package-build/` 中实际完成干净 `onedir` 重建，构建返回码为 0；出现非阻断警告 `Hidden import "tzdata" not found!`，不据此单独判定运行验收。新包仅写入临时目录，未覆盖仓库 `dist/`。
- 新包共 1033 个文件；配置、图标和 9 份模板与源文件一致，指定开发数据未进入包，包内 FFmpeg 实际执行 `-version` 返回 9.0.2。复制到含中文和空格的源码外目录后，独立 `--proxy-child` 使用端口 32915，资源根、实例 ID、隔离数据目录、SQLite/输出及 PID/启动令牌均通过核验并正常停止。完整 GUI 使用 8787，自动启动子代理、第二实例退出码 0、激活已有窗口、单主窗口及双方进程身份均通过；通过真实 `WM_CLOSE` 和关闭确认“是”停止自有代理并关闭 GUI，8787 释放且实例记录删除。源码既有数据和复制后的包均未变化；未触发真实 Design 或生成。结构化结果及日志保存在上述证据目录的 `package-smoke-result.json` 和 `package smoke 中文 空格/`。
- 完成后重新计算仓库旧 `dist/MiniMaxDesignLocalProxy/` 清单，与整理前基线逐路径比较：1033 个文件、总字节 148423812，缺失、额外、大小或 SHA-256 内容差异均为 0，确认旧候选包未被本轮构建覆盖。其余正式发行和真实客户端/生成限制仍以下文“未验证”为准。

#### 任务数据库目录迁移（2026-12-02）

- 迁移前确认 8787 无监听、无 `src/proxy.py` 进程，对根目录 `proxy_state.sqlite3` 执行 `PRAGMA wal_checkpoint(TRUNCATE)`，`integrity_check=ok`，含 34 条任务和 36 条文件索引。原 WAL/SHM 已随检查点合并，仅移走主文件到 `data/proxy_state.sqlite3`；迁移后再次校验 `integrity_check=ok`，任务数、文件索引和 45056 字节大小均保持一致，根目录不再生成数据库。数据库原被 Git 跟踪，本次已移出版本索引并新增 `data/` 忽略规则，未提交。
- 源码模式默认数据库路径改为 `data/proxy_state.sqlite3`，打包模式仍为平台用户数据目录下的 `proxy_state.sqlite3`，不新增嵌套目录，也不自动迁移旧打包数据；`storage.state_db` 仍可覆盖。目录职责见 [AGENTS 文件职责](AGENTS.md#一文件职责)，当前行为见 [README 第 5.2 节](README.md#52-任务与产物)。
- 完整 unittest 回归 195 项全部通过：仓库内 13.396 秒，从仓库外工作目录再次运行 13.729 秒；新增断言覆盖源码默认路径、打包模式默认文件名及真实 `config.yaml` 不再覆盖数据库路径。本轮未重新构建或重新执行打包冒烟，打包布局结论来自上述单测断言，不替代隔离 EXE 验收。

#### 控制台赛博科技风视觉实施（2026-12-02）

- 新增 `src/ui_theme.py`，集中控制台配色、字体、ttk 样式、品牌栏和日志配色；`src/proxy_client.py` 主窗口与设置弹窗套用该主题。控件属性名、刷新逻辑、按钮文案和尺寸约束均保持原样，未修改代理、Design、任务、配置或存储行为。
- `py -3 -m compileall -q src` 通过；项目 `.venv` 执行 `python -m unittest discover -s tests -p "test_proxy_state.py"`，**168 项全部通过**，耗时 13.273 秒。
- 真实 Windows Tk 控制台分别以 1280×760 和最小 900×560 运行并截图，品牌栏、七项操作、状态面板、左右双日志和五列任务表均完整显示，无重叠裁切；设置弹窗截图确认地址框、生成目录、自动接管、路径、连接检查及取消/保存完整。截图位于 `C:\Users\SZD\AppData\Local\Temp\trae\screenshots\`（`h3-console-cyber-ui2.png`、`h3-console-cyber-900x560.png`、`h3-console-cyber-settings.png`）。
- 本轮未提交真实生成，也未重新构建桌面包；视觉渲染结果不替代功能、真实生成或打包验收。

#### macOS 源码目录与视觉改造回归（2026-12-02）

- 初次完整 unittest 回归 195 项中有 6 项失败：5 项将 macOS 临时目录的 `/var` / `/tmp` 形式与规范化后的 `/private/var` / `/private/tmp` 直接比较，1 项在本身没有 `ctypes.WinDLL` 的环境无条件删除该属性。仅在 `tests/test_proxy_state.py` 和 `tests/test_windows_gateway.py` 修正测试平台假设，未改生产源码；从仓库外工作目录、清除 `PYTHONPATH` 后重跑，**195 项全部通过**，耗时 5.111 秒。
- `src/*.py` 与 `tests/*.py` 通过 `py_compile`，3 个 macOS `.command` 均通过 `zsh -n`，`scripts/start_design.command --help` 正常退出。本轮只核验 Design 入口帮助，未执行真实补丁、启动或恢复。
- 使用隔离配置和数据目录，从仓库外实际执行 `scripts/start_proxy.command` 与 `scripts/start_console.command`：独立代理在 18787 监听，控制台经键盘操作成功启动内部代理并在 8787 监听；health 返回的 `project_root` 为仓库根、`data_dir` 为规范化后的隔离目录。ComfyUI 均指向 `127.0.0.1:9`，9 个工作流预检连接失败符合离线测试预期，未访问真实 ComfyUI。
- 真实 Tk 截图确认品牌栏、七项操作、状态区、双日志、任务表及设置弹窗完整可见，无明显重叠或裁切。自动化坐标点击未触发 Tk 按钮，改用 Tab 聚焦和 Space 激活后成功启动代理、打开设置；记为自动化输入限制，不据此认定产品按钮缺陷。
- 隔离 SQLite 的 `PRAGMA integrity_check` 为 `ok`、任务数为 0，测试控制台、子代理及监听端口均已清理。本轮未提交真实生成，未修改真实 MiniMax Design，也未重新构建或验证 macOS 桌面包、签名或公证。
- 随后的高保真界面改造继续使用真实 macOS Tk：主窗口在 1440×900、1280×760 和最小 900×560 下均通过控件映射及合成事件断言，覆盖七个按钮的忙碌/离线/在线状态、Tab/Space、日志滚动与文本选择、日志分栏、任务行标签及设置打开/取消。最小窗口的两个日志正文高度均为 59px、最近任务为 1 行；1440×900 下两个日志正文高度均为 295px、最近任务为 5 行。主窗口 1440×900、900×560 及设置弹窗 1280×760、860×600 的截图确认功能控件、固定操作区和滚动区可见；设置小窗口的合成 MouseWheel、连接检查、取消及隔离保存通过。
- 上述键盘、滚轮和选择验证均由产品控件上的 Tk `event_generate()` 或状态检查完成，不计为物理鼠标、触控板或滚动条拖拽验收；物理自动化输入未可靠送达，Return 键未验证。当前窗口尺寸与紧凑布局见 [README 第 5.1 节](README.md#51-桌面应用与源码入口)。
- 最终代码实际执行 `.venv/bin/python -m unittest discover -s tests -v`，**199 项全部通过**，耗时 5.176 秒；`src/*.py` 与 `tests/*.py` 随后全部通过 `py_compile`。本轮仍未提交真实生成、修改真实 MiniMax Design 或重新构建桌面包。

#### PySide6 + QML 控制台迁移与 macOS 打包（2026-12-02）

- 默认桌面入口已迁移为 `src/proxy_client.py` 薄入口、GUI 无关的 `desktop_runtime.py`、Qt controller/model 和完整 QML 主窗/设置/HUD 组件；`--proxy-child` 与 `--design-gateway` 在导入 Qt 前分派。停止并退出成功后记录“代理进程已停止”，保留代理退出则记录“保留代理进程”，未改变 FastAPI、ComfyUI、SQLite 或 Design 网关业务。
- 最终执行 `.venv/bin/python -m unittest discover -s tests -v`，**214 项全部通过**，耗时 5.623 秒；`src`、`tests` 的 `compileall` 和 3 个 macOS `.command` 的 `zsh -n` 通过。`pyside6-qmllint` 返回成功，但仍有未限定上下文属性、内联组件/单例遮蔽及一条 `qmlimportscanner` 提示；当前环境没有 `pwsh`，本轮未执行 PowerShell 语法或 Windows QML 实机验收。
- macOS 原生源码及打包界面核验覆盖默认/最小窗口、Retina 中文与日志显示、SplitView、设置滚动和固定底栏、键盘焦点/复制/目录选择、单实例、取消关闭及忙碌关闭提示。使用隔离的合成活动任务确认界面显示“活动任务仍在运行”并保留控制台和代理；暂停本次测试代理后，第二次 Cmd+W 显示“操作正在进行”，停止超时显示失败且窗口保留，恢复代理后可正常停止。合成任务随后对账为失败，不是真实生成。
- 使用 Python 3.14.10、PyInstaller 6.22.3 在 macOS 26.2 arm64 上从 `packaging/MiniMaxDesignLocalProxy.spec` 全新构建 `/tmp/minimax-qml-final.MPag4S/dist/MiniMax Design Local Proxy.app`。`codesign --verify --deep --strict` 通过仅表示本地构建完整性检查，不是发布签名或公证；包内配置、生产模板、QML 和 arm64 FFmpeg 均已核对。打包 `--design-gateway --help` 退出码为 0，未初始化 Qt，也未修改真实客户端。
- 同日继续按用户截图移除默认设置页的多余垂直空白：双面板由 214 降为 176 px、ComfyUI 地址区由 112 降为 96 px、连接检查面板由 128 降为 96 px。离屏实测默认 1120×820 窗口的设置内容高 501 px、可视区高 544 px，内容完整且无需滚动；高度缩至 600 px 时仍按预期启用滚动。新增 `test_settings_default_size_fits_without_scrolling`，全量 **216 项测试通过**；重新构建的应用已核对上述四处 QML 尺寸、签名及 H3 图标引用。
- 同日按用户实机截图收紧设置控件：输出目录输入/浏览行、连接检查、取消和保存按钮的首选及最大高度均设为 32 px，修复父布局把原 40 px 输出行拉伸到 63 px 的问题。新增 `test_settings_controls_use_compact_height`；离屏渲染实测输入框与浏览按钮均为 32 px，全量 **215 项测试通过**。重新构建仓库 `dist` 应用后，包内四处尺寸约束均已核对，签名、H3 图标引用及内部网关帮助入口检查通过；本轮视觉预览为离屏渲染，不记为新的原生交互验收。
- 同日修复 macOS 图标未替换：`BUNDLE` 现显式使用 `assets/h3_proxy.icns`，该文件由现有 1024×1024 H3 PNG 生成并包含完整 Retina 尺寸。重新构建仓库 `dist/MiniMax Design Local Proxy.app` 后，`CFBundleIconFile=h3_proxy.icns`，包内 ICNS 与源文件逐字节一致，不再包含 PyInstaller 默认 `icon-windowed.icns`；`codesign --verify --deep --strict` 通过并已刷新 LaunchServices 注册。本项是包结构与图标资源核验，不是发布签名或公证。
- 打包 GUI 使用隔离用户配置和数据目录实际启动内部代理；health 确认仅访问 `http://127.0.0.1:1`，资源根位于 App 的 `Contents/Resources`，实例 ID 基于稳定的 `Contents/MacOS`，数据目录为 `/private/tmp/minimax-qml-final.MPag4S/runtime`，任务和活动任务均为 0，离线预检按预期失败。选择停止并退出后主程序、内部代理均终止，8787 释放，日志记录“控制台已关闭；代理进程已停止。”最终隔离运行未访问真实 ComfyUI；整个迁移验收未提交真实生成，亦未启动、补丁或恢复真实 MiniMax Design。
- 同日完成状态面板三卡两行正文布局的离屏核验：在 1440×900、1280×760、900×560 下检查实际行高、单行省略和完整文本保留，并以模拟健康数据核对在线、离线、检查中、忙碌、控制台接管、外部启动和来源未确认状态。完整 unittest 共 **217 项**通过（6.537 秒），Python 编译、QML lint 和 `git diff --check` 通过；`Main.qml` 仅有既有未限定上下文属性警告。重新构建 `dist/MiniMax Design Local Proxy.app` 后，`codesign --verify --deep --strict` 通过，包内 `ProxyStatusPanel.qml`、`Main.qml` 与源码一致，`CFBundleIconFile=h3_proxy.icns` 且 ICNS 与源文件一致，内部 `--design-gateway --help` 退出码为 0。本轮未启动真实代理或 Design，未执行补丁、恢复或真实生成；当前行为见[桌面应用与源码入口](README.md#51-桌面应用与源码入口)。
- 同日修复 Windows QML 窗口及任务栏缺少应用图标：`proxy_client.py` 在创建 `QGuiApplication` 后设置随包 H3 PNG 为默认窗口图标，spec 同时保留 EXE 的 ICO 嵌入并收集 PNG 运行资源。使用 PyInstaller 6.22.3 实际重建 `dist/MiniMaxDesignLocalProxy`，确认 EXE 可提取内嵌图标、包内 PNG 与源文件逐字节一致且 Qt 能加载并设为默认窗口图标。全量 217 项测试中 215 项通过；失败项为 `test_desktop_qt.QmlIntegrationTests.test_settings_browse_uses_folder_dialog_and_updates_draft` 的 Windows 路径分隔符断言，以及 `test_proxy_state.DarwinCompatibilityTests.test_design_gateway_child_forwards_arguments_and_exit_code` 在 Windows 上返回 0 而非测试期待的 7。两项在 4.0.19 常量修改前的基线运行中同样失败，本次未修改相关逻辑。本项未做 Windows 原生窗口或任务栏视觉验收。
- 同日完成 Windows 真实 MiniMax Design 4.0.19（build `4.0.19.176`）适配：`windows_gateway.py` 对 18,468,870 字节网关确认原始特征 1 处、补丁特征 0 处，原始/补丁 SHA-256 分别为 `e2f8e1b259fdc6c4fe563c5539078ae30443e33b12c84111d4461c02b02c1900` / `e0b7a67b7dc0c1837c8bc7ef288d509c32b590deafba59a7f720e5de77d45008`。已在应用目录外创建 `design-gateway-backup/4.0.19-4.0.19.176/main.js.original` 及 manifest，完成原子补丁、补丁后复核和真实启动；启动记录为 `%TEMP%/minimax_h3_proxy.design.json`，PID 为 15088。代理日志确认 4.0.19 客户端的 `/api/v1/credit/wallet`、`/api/v1/models/config` 和 `/api/v1/client_config` 经本地代理返回 HTTP 200。通过客户端“退出”对话框正常关闭后，恢复原网关并复核原始哈希，无残留 Design 进程。这里只证明启动和 GET 云端透传，不证明 GUI 本地生成或云端生成。
- 同日再次重建最新 Windows `onedir` 包，包含 4.0.19 适配和上述图标修复。将已校验原始备份及 manifest 复制到打包运行时备份目录后，内部 `--design-gateway --restore` 在客户端原始状态下退出码为 0、stderr 为空，原始哈希保持不变；该项仅覆盖 frozen 适配器精确识别与幂等恢复，未由打包 GUI 重新补丁或启动客户端。
- 同日晚些时候，实际显示并操作上述最新 Windows 包的原生 QML 主窗口和设置窗口。21:19:46 保存桌面设置；21:22:25 经确认停止复核后的自有代理 PID 18536，21:22:27 启动 PID 18592，启动后的健康与进程身份检查通过。本项证明当前包的设置保存和安全重启路径，不代表安装包或干净机器验收。
- 23:14:15 通过打包 GUI 导出 `logs/diagnostic-20261202-231415.json`，JSON 可解析，包含 `schema`、`created_at`、`health`、`recent_tasks` 和 `logs`，任务列表仅保留约定状态字段。但内容复核未通过：`user_config_path` 和 `health.data_dir` 仍含 `C:\Users\SZD`，`health.comfyui`、`instances` 和 `preflight` 仍含内网主机 `10.203.3.52`。因此只能记为导出动作成功，不能按界面提示将整个报告记为完全脱敏。
- 打包 GUI 的“启动 MiniMax Design”两次记录已启动 PID 596、17772，但客户端随即退出，状态分别立即或约 1 秒后回到“未运行”，实际进程检查也为 0；该按钮入口未通过。独立调用同一个冻结 EXE 的 `--design-gateway --launch-source console` 曾成功启动 PID 27352，仅证明独立适配器入口可用，不替代 GUI 按钮验收。23:35:08 和 23:40:31 两次通过 GUI“恢复客户端”并确认，均按外部备份恢复并复核；最终网关 SHA-256 回到 `e2f8e1b259fdc6c4fe563c5539078ae30443e33b12c84111d4461c02b02c1900`，无真实客户端残留进程。
- 通过独立冻结适配器启动真实 MiniMax Design 4.0.19 后，在既有项目 `H3本地代理端到端验证-20261129` 的 GUI 中提交标识 `H3GUI4019-20261202`，明确使用 MiniMax H3 Image 单张生成 1K、1:1 图片。GUI 显示生成完成且画布新增带该标识的图片；任务 `comfy_a577c5c39b674dd9bb70dad5a3f6130f` 固定到 `http://10.203.3.52:8000`，ComfyUI prompt `3b5c9915-e37e-4807-997e-dab37ff66d4f` 的 history 为 `success/completed`。文件 `comfy_file_e541648171254f3bb19bdb66549be60d` 经当前打包内部代理下载返回 200，PNG 解码及 1024×1024 尺寸检查通过。本项证明真实 4.0.19 GUI 经本地代理生成，不改变上述 GUI 启动按钮未通过的结论。
- 通过当前打包内部代理直接提交标识 `MUSICPKG-20261202` 的 Music-3.0 任务 `comfy_421ff21dcfe4454bb3c217c2c266f90a`，实例 `http://10.203.3.52:8002`、prompt `3cf889e8-e4e6-4cde-b161-e7df0979c257`、history 成功。文件 `comfy_file_c87959cf34874ab79af40816a10db95f` 的代理下载与本地文件均为 961,978 字节，SHA-256 均为 `961b51ec40407e160f6633d2b4da63e5c22d5dac778d6f6bd0c09fc57968409f`；随包 FFmpeg 解码通过，媒体为 MP3、44.1 kHz、双声道、约 31.11 秒。
- 通过当前打包内部代理直接提交标识 `H3PKGVIDEO-20261202` 的 H3 T2V 任务 `comfy_73a6d15168b14c53931c14df6ae81117`，实例 `http://10.203.3.52:8001`、prompt `6704fe3b-669b-47e3-a26d-d45824b7d6c6`、history `success/completed`。文件 `comfy_file_5bfe4fa70ec04eeea4d15f514c2b5680` 的代理下载与本地文件均为 3,973,111 字节，SHA-256 均为 `00e46ae71913feac5f25a1a3b159e660d507f65009463a54c8b35d03a3705897`；随包 FFmpeg 完整解码返回 0，媒体为 H.264/AAC、1376×768、24 fps、158 帧、约 6.58 秒。
- 将上述视频的同代理文件 URL 作为 `video_url` 提交标识 `H3PKGCONT-20261202` 的真实续片，任务 `comfy_2f9d13735afd402a8dc4e3851ea659ea` 固定到 `http://10.203.3.52:8000`，prompt `81d72ae1-9360-4297-ae1d-ec4b9ad3e135`、history `success/completed`。运行中 prompt 的 `LoadImage` 绑定上传文件 `520396e29df14750941f8760a6700dd7_image.png`；该文件为 503,827 字节，SHA-256 为 `4478385350f6bc0f965ff3f1c2b29287c2c52031fb20d707b2b53d8d5dac0434`，与使用包内 `ffmpeg-win-x86_64-v9.0.2.exe` 从源视频提取的末帧逐字节一致。续片文件 `comfy_file_133064d44cb34b0c94f65a4d8f49a09d` 的代理下载与本地文件均为 3,988,503 字节，SHA-256 均为 `7b6e65c8fa0fdc34362782fc235eebedd2d80aa95097f19cc90d22addfae4320`；随包 FFmpeg 完整解码返回 0，媒体为 H.264/AAC、1376×768、24 fps、158 帧、约 6.58 秒。本项验证实际末帧提取和生成链路，不只是随包资源存在性。
- 生成结束后，健康响应为 `active_tasks=0`，三实例活动计数及 ComfyUI 运行/等待队列均为 0。通过打包 GUI“关闭”→“停止并退出”后，控制台 PID 5612 和内部代理 PID 18592 均退出，`127.0.0.1:8787` 连接检查确认端口已释放；SQLite `integrity_check=ok`，4 个任务均为 `success`、文件索引为 4 条，`wal_checkpoint(TRUNCATE)` 返回 `(0,0,0)`，输出目录无 `.part` 文件。最终再次确认真实客户端进程为 0，网关保持上述原始 SHA-256。

#### 桌面关键代理日志分类修复（2026-12-03）

- 根据真实 Windows 打包代理日志核对入站 Uvicorn 访问记录与 HTTPX 出站记录，确认 `127.0.0.1:<临时端口>` 是客户端来源，`127.0.0.1:8787` 是代理监听地址，ComfyUI 实际目标地址和 `8000/8001/8002` 端口位于此前被桌面过滤器隐藏的 `HTTP Request:` 行。
- 桌面显示层现按内容区分生成请求接收、代理出站、ComfyUI 结果取回、客户端下载和运行/错误事件；入站行显式标注来源与监听地址，出站行保留实际目标 URL，`INFO:` 等前缀后的多余对齐空白压缩为一个空格。当前行为见 [README 第 5.1 节](README.md#51-桌面应用与源码入口)。
- 新增真实格式样例的回归，覆盖入站来源/目标、ComfyUI `/prompt` 出站、`/view` 取回、云端生成出站、客户端下载以及 history/云端高频轮询过滤。实际执行 `.venv\Scripts\python.exe -m unittest discover -s tests -p "test_proxy_state.py"`，共 168 项，167 项通过；唯一失败仍是既有 `DarwinCompatibilityTests.test_design_gateway_child_forwards_arguments_and_exit_code` 在 Windows 返回 0 而非 7，与本轮日志修改无关。
- 全量 `.venv\Scripts\python.exe -m unittest discover -s tests -p "test_*.py"` 共 218 项，216 项通过；除上述 Darwin 用例外，另一项为既有 `QmlIntegrationTests.test_settings_browse_uses_folder_dialog_and_updates_draft`。Python 编译和 `pyside6-qmllint src\qml\Main.qml` 通过，Windows `onedir` 已用 PyInstaller `--noconfirm --clean` 重建。
- 原生启动可见新的“接收 / 出站 / 取回 / 下载 / 错误”分类标题；计算机使用观察在后台客户端日志已记录代理就绪后仍停留于初始绘制，因此本轮不宣称原生日志行内容已验收，也不以文本解析单测替代。测试实例通过“停止并退出”关闭，控制台 PID 24468、代理 PID 1776 均退出，`8787` 无监听；未提交新生成任务。

#### 最近任务提示词持久化与显示修复（2026-12-03）

- 针对“最近任务”成功行的“提示 / 错误摘要”均为 `—`，只读检查 Windows 实际用户数据库确认：`tasks` 表当时没有 `prompt` 列，截图对应的四条近期成功任务均为 `error=NULL`。原 QML 又只读取 `error`，因此界面空摘要同时涉及未持久化和未绑定提示词，并非刷新延迟。
- 已按[任务与产物](README.md#52-任务与产物)补齐链路：创建本地任务时仅保存字符串 `prompt`，旧库打开时自动补列，`GET /__proxy/tasks` 返回提示词；控制台优先显示非空错误，否则显示提示词，空值仍为 `—`。完整任务快照参与去重，提示词或原始状态变化可触发模型及界面更新。
- 回归覆盖旧库迁移、SQLite 提示词往返、活动请求去重后的提示词保留、最近任务接口字段及 limit 钳制、错误优先级、提示词变化通知和空值回退。`TaskModel` 回归与离屏 QML 集成测试实际创建三行 delegate，逐项读到 `蓝色立方体`、`明确错误`、`—`，不是仅检查源码或模型。
- 全量 `unittest discover` 共 221 项，219 项通过；两项仍为既有失败：`test_desktop_qt.QmlIntegrationTests.test_settings_browse_uses_folder_dialog_and_updates_draft` 的 Windows 路径分隔符比较，以及 `test_proxy_state.DarwinCompatibilityTests.test_design_gateway_child_forwards_arguments_and_exit_code` 在 Windows 返回 0 而非预期 7。本次聚焦用例均通过。
- 相关 Python `py_compile`、`pyside6-qmllint src/qml/Main.qml` 和 `git diff --check` 通过；qmllint 仅报告既有 unqualified access 警告。PyInstaller `--noconfirm --clean packaging/MiniMaxDesignLocalProxy.spec` 成功重建 `dist/MiniMaxDesignLocalProxy/MiniMaxDesignLocalProxy.exe`。
- 本轮未发起真实生成，也未消耗云端额度。升级前任务没有可安全回填的提示词，仍显示 `—`；新任务的提示词链路已有持久化、接口和离屏 QML 证据，但尚未在重建后的原生打包窗口中完成新任务视觉验收。

#### 信息性日志颜色修复（2026-12-03）

- 复核“标准错误”文件路径和“诊断已导出（不含任务错误详情…）”两条事件，确认源事件均非失败；红色来自 `LogModel` 对正文中“错误”关键词的再次匹配。现仅排除这两个明确的信息性短语，stderr 文件路径使用普通色、诊断导出成功使用成功色，真实“诊断导出失败”和“标准错误：代理启动失败”仍为红色。当前行为见 [README 第 5.1 节](README.md#51-桌面应用与源码入口)。
- 实际执行 `LogModelTests` 聚焦回归，2 项通过；覆盖用户给出的两种文本及上述两种真实失败文本。全量 `unittest discover` 共 222 项，220 项通过；两项仍为既有失败：`test_desktop_qt.QmlIntegrationTests.test_settings_browse_uses_folder_dialog_and_updates_draft` 的 Windows 路径分隔符比较，以及 `test_proxy_state.DarwinCompatibilityTests.test_design_gateway_child_forwards_arguments_and_exit_code` 在 Windows 返回 0 而非预期 7。
- 相关 Python `py_compile` 通过；PyInstaller `--noconfirm --clean packaging/MiniMaxDesignLocalProxy.spec` 成功重建 `dist/MiniMaxDesignLocalProxy/MiniMaxDesignLocalProxy.exe`。本轮未发起真实生成或消耗云端额度，也未做重建后原生窗口日志颜色的视觉验收，不以颜色函数和模型测试替代该项。

#### 桌面一键清除程序产物（2026-12-03）

- 管理栏新增“一键清除”和不可撤销操作的二次确认；原代理运行时先安全停止、清理后重启，原已停止则保持停止，活动任务、状态未知或停止失败均不进入删除。精确删除范围、保留边界及部分失败语义见 [README 第 5.2 节](README.md#52-任务与产物)。
- 7 项聚焦状态回归全部使用临时目录，覆盖日志、诊断、SQLite 三件套及生成文件的精确删除，配置、客户端备份、个人文件和嵌套目录保留；另覆盖代理仍监听时预检零删除、单文件占用后继续处理其他目标、活动任务拒绝、停止失败不删除，以及原运行时代理在全部成功或部分失败后均尝试重启、原停止代理不启动。离屏 QML 回归覆盖按钮、错误级确认框、“永久清除”、取消不排队命令和确认信号；`LogModel` 重复清空回归通过。
- 全量 `unittest discover` 共 **235 项，233 项通过**，耗时 17.025 秒；两项仍为既有失败：`test_desktop_qt.QmlIntegrationTests.test_settings_browse_uses_folder_dialog_and_updates_draft` 的 Windows 路径分隔符比较，以及 `test_proxy_state.DarwinCompatibilityTests.test_design_gateway_child_forwards_arguments_and_exit_code` 在 Windows 返回 0 而非预期 7。相关 Python `py_compile`、`pyside6-qmllint src/qml/Main.qml` 和 `git diff --check` 通过；qmllint 仅报告既有 unqualified access 警告。
- PyInstaller `--noconfirm --clean packaging/MiniMaxDesignLocalProxy.spec` 成功重建 `dist/MiniMaxDesignLocalProxy/MiniMaxDesignLocalProxy.exe`。本轮未清除真实用户数据、未提交生成或消耗云端额度，也未做重建后原生窗口交互和视觉验收；临时目录删除及离屏测试不替代这些项目。

#### P0 正确性、隐私与 Windows 启动状态修复（2026-12-03）

- **ComfyUI 客户端生命周期**：`process_task` 将客户端关闭移入统一清理路径，实例选择成功后的素材下载、续片末帧提取、工作流渲染、提交、等待、失败和取消都会执行 `aclose`，活动计数只释放一次；关闭异常会记录告警，但不会阻止实例释放和终态指标。新增 4 项聚焦回归覆盖素材上传失败、末帧提取失败、渲染失败和准备阶段取消，断言客户端关闭、实例计数归零、释放仅一次且失败路径不提交 `/prompt`。
- **诊断结构化脱敏**：`desktop_services` 新增结构化递归脱敏，覆盖 JSON 键和值、Windows（含 JSON 转义路径）与 macOS/Linux 用户目录、配置内网主机（生成稳定别名以避免键冲突）、URL 凭据与查询参数以及 token/secret/password 等字段；公开云端主机和回环地址保留。新增回归使用 Windows 报告格式与 macOS 路径样例，导出后递归遍历 JSON 全部键和值并确认结构可解析。该轮证据只覆盖源码导出路径。
- **Windows GUI 启动状态**：`windows_gateway.launch` 在 `Popen` 后按有界稳定性窗口确认进程持续存活，并复核进程列表中 PID 与启动 FILETIME 一致；提前退出会报告退出码并触发安全恢复，身份复核失败或恢复失败都有明确错误。新增/更新回归覆盖存活、提前退出、身份不一致和恢复失败；GUI 与独立适配器共用同一 `launch`，环境和工作目录一致。本轮未执行真实打包 GUI 启动、生成和恢复。
- 实际执行 `.venv\Scripts\python.exe -m unittest discover -s tests`，共 **246 项，244 项通过**，耗时约 16 秒；两项仍为既有失败：`QmlIntegrationTests.test_settings_browse_uses_folder_dialog_and_updates_draft` 的 Windows 路径分隔符比较，以及 `DarwinCompatibilityTests.test_design_gateway_child_forwards_arguments_and_exit_code` 在 Windows 返回 0 而非预期 7。Python `compileall` 通过。PyInstaller `--noconfirm --clean packaging/MiniMaxDesignLocalProxy.spec` 成功重建 `dist/MiniMaxDesignLocalProxy/MiniMaxDesignLocalProxy.exe`。本轮未发起真实生成、未修改真实客户端网关、未消耗云端额度，也未运行重建包执行 GUI 启动或诊断导出。
- **macOS 打包 GUI 诊断复核**：使用当前源码执行 PyInstaller `--noconfirm --clean packaging/MiniMaxDesignLocalProxy.spec` 成功重建 macOS `.app`，并在真实打包控制台点击“导出诊断”，生成 `diagnostic-20261203-141454.json`（167,851 字节）。JSON 可正常解析，递归遍历全部键、字符串和嵌套值后，检查实际用户目录、用户名 token、macOS `/Users/...`、Windows `C:\Users\...`（含 JSON 转义形式）、私网 IPv4、URL 凭据与查询参数、Bearer、敏感键值及配置的内网主机；共复核 1 个经 `desktop_services.is_internal_host()` 判定的内网主机，发现 0 项。生命周期与诊断脱敏的 7 项聚焦测试同时通过。该证据仅覆盖 macOS 打包 GUI，不替代 Windows 包；本轮未发起真实生成，也未修改、补丁或恢复 MiniMax Design 网关。

#### P1 桌面探测隔离与损坏配置恢复（2026-12-03）

- 健康、最近任务、Design 进程、启动记录和日志探测已逐项隔离并增加独立超时；任务失败保留上次成功结果，Design 进程失败显示未知并阻止启动，启动记录失败保留进程运行结论但不判断接管来源。无效 YAML、非法 UTF-8、顶层结构或桌面字段可在设置中恢复，保存前备份无效原文并保留可解析的高级配置。当前行为见 [README 第 5.1 节](README.md#51-桌面应用与源码入口)。
- 新增回归覆盖探测异常与超时、其他探针结果保留、任务旧行及恢复提示、Design 进程和记录异常、非首启取消阻塞与修复后自动启动，以及无效配置备份、高级值保留、不可解析 YAML 重建、新设置无效时不备份不覆盖和备份失败拒绝写入。两个离屏 QML 用例还实际检查默认草稿、警告、可编辑 URL、保存后错误清除，以及任务提示、空表文本和启动按钮状态恢复。
- 实际执行 `.venv\Scripts\python.exe -m compileall -q src tests` 通过；`.venv\Scripts\python.exe -m unittest tests.test_desktop_services tests.test_desktop_runtime tests.test_proxy_state.ConsoleStateTests` 共 **54 项通过**。上述两个新增 QML 用例单独执行共 **2 项通过**。全量 `unittest discover -s tests` 共 **270 项，2 项失败**，失败仍为 `QmlIntegrationTests.test_settings_browse_uses_folder_dialog_and_updates_draft` 的 Windows 路径分隔符断言，以及 `DarwinCompatibilityTests.test_design_gateway_child_forwards_arguments_and_exit_code` 在 Windows 返回 0 而非预期 7；本轮未修改这两个既有平台问题，也未将全量结果记为通过。
- 上述证据均为临时目录中的单元、会话状态和 offscreen QML 测试。本轮未进行可见原生 GUI 验收，未重建 Windows `onedir`，现有 `dist/MiniMaxDesignLocalProxy` 仍是 P0 阶段构建、不含本轮修改；未执行真实 Design 补丁、启动或恢复、ComfyUI 生成及云端任务，未清除真实用户数据。

#### 平台相关测试断言修复（2026-12-03）

- `QmlIntegrationTests.test_settings_browse_uses_folder_dialog_and_updates_draft` 的失败原因是 Windows `QUrl.toLocalFile()` 返回正斜杠路径，而断言直接比较 `tempfile` 提供的反斜杠路径。现改为两侧经 `Path` 归一后比较，实际选择目录行为不变。
- `DarwinCompatibilityTests.test_design_gateway_child_forwards_arguments_and_exit_code` 的失败原因是测试只假设 `--design-gateway` 子进程分派到 `design_gateway`，而 Windows 实际分派到 `windows_gateway`。现分别固定 `sys.platform` 为 `darwin` 和 `win32` 覆盖两条分支；`windows_gateway` 只在 Windows 分支内导入，因为其依赖的 `ctypes.wintypes` 仅在该平台可导入。
- 实际执行上述两项聚焦测试，共 **2 项通过**；全量 `unittest discover -s tests -p "test_*.py"` 共 **270 项全部通过**，耗时 16.043 秒；`compileall -q src tests` 和 `git diff --check` 通过。本轮为测试断言适配，未修改生产代码，也未运行 macOS 全量测试；双平台门禁仍需在 macOS 上实际执行。

#### Windows 打包诊断导出与路径脱敏复核（2026-12-03）

- 真实 Windows `onedir` 控制台首次导出失败，暴露失败响应漏传 `process` 参数；源码复现进一步确认，日志中紧贴中文标点的畸形 URL 会在读取 `parsed.port` 时抛出 `ValueError`，并被上述次级异常掩盖。现已修复无效 URL 的主机/端口解析和导出失败响应，并补充回归。
- 重建后成功导出 `diagnostic-20261203-194533.json`，但递归扫描发现 `user_config_path`、`health.data_dir` 和日志仍保留隔离数据目录的完整名称；当时仅隐藏了用户主目录，因此该次不能记为通过。随后将运行时数据目录、用户配置父目录和日志目录加入精确路径别名，覆盖正斜杠、反斜杠及 JSON 转义形式，并新增独立回归；诊断脱敏与导出相关聚焦测试通过。
- 最终 Windows 包再次重建成功，使用同一隔离配置、数据库和日志目录启动，并在预置用户名、临时目录、内网地址及合成 API Key/Bearer 标记后，由真实 GUI 导出 `diagnostic-20261203-195611.json`（9,190 字节，`schema=1`、`packaged=true`、`platform=win32`）。递归遍历 **143 个字典键、列表项和标量节点**并检查原始 JSON 文本，上述用户名、用户目录、隔离目录名、`10.203.3.52`、两个合成凭据均为 0 命中；其他非回环私网 IPv4、未脱敏敏感键值和任务错误详情字段也为 0。报告中的运行时路径和主机分别使用 `<path-N>`、`<host-N>` 别名，任务列表仅含约定状态字段。该结论只覆盖本次样本和检查规则，不证明任意未知秘密都能被识别。
- 通过真实窗口“关闭 → 停止并退出”结束最终实例，控制台 PID 21244、内部代理 PID 27912 均退出，`127.0.0.1:8787` 无监听。最终代码的 `compileall -q src tests`、`git diff --check` 通过；全量 `unittest discover -s tests -p "test_*.py"` 共 **272 项全部通过**，耗时 20.536 秒。本轮未执行 macOS 全量测试，未发起真实生成或云端任务，也未补丁、启动或恢复真实 MiniMax Design 网关。

#### macOS MiniMax Design 4.0.19 适配（2026-12-03）

- 真实 `/Applications/MiniMax Design.app` 的 Info.plist 为 `version=4.0.19`、`build=4.0.19.176`、`bundle=com.minimax.hub`，主程序及网关路径符合适配器预期。网关原始 SHA-256 为 `e2f8e1b259fdc6c4fe563c5539078ae30443e33b12c84111d4461c02b02c1900`，与已核验的 Windows 4.0.19 原始备份逐字节相同；原始/补丁代码特征计数分别为 1/0，单次替换后的 SHA-256 为 `e0b7a67b7dc0c1837c8bc7ef288d509c32b590deafba59a7f720e5de77d45008`。当前支持范围见 [README 第 5.1 节](README.md#51-桌面应用与源码入口)。
- 使用上述真实网关的临时副本完成补丁、重复补丁、恢复和重复恢复，最终内容与真实原始文件一致；新增回归确认 macOS 检查接受 4.0.19 并拒绝 4.0.18。全量 `unittest discover` 共 **236 项全部通过**，相关 Python 编译及 `git diff --check` 通过。
- 使用 PyInstaller 6.22.3 重建仓库 `dist/MiniMax Design Local Proxy.app`，`codesign --verify --deep --strict` 通过。打包内部 `--design-gateway` 在代理离线时通过真实客户端版本、结构及网关哈希检查，随后按预期以本地代理未响应退出；调用前后真实网关 SHA-256 均保持上述原始值。本轮未对真实客户端执行补丁、启动或恢复，也不将该离线识别检查记为 GUI 启动验收。

#### Windows 真实打包链路只读预检（2026-12-03）

- 仅读取安装结构、版本、文件哈希、进程、配置、备份和既有产物，未修改网关，未启动真实 Design 或代理，未上传素材、提交 `/prompt` 或发起云端任务。真实 MiniMax Design 为 `4.0.19`（build `4.0.19.176`），网关当前为原始 SHA-256 `e2f8e1b259fdc6c4fe563c5539078ae30443e33b12c84111d4461c02b02c1900`；无相关客户端/代理进程，`127.0.0.1:8787` 无监听。打包默认数据目录中的原始备份及 manifest 存在，`schema=1`、`platform=win32`、版本、构建、原始/补丁哈希均与当前支持版本一致，备份文件哈希等于上述原始值。
- 当前 Windows 包内 `config.yaml` 与仓库 `config.yaml` 的 SHA-256 一致，且存在打包用户覆盖配置；生效的 ComfyUI 仍为 `10.203.3.52:8000/8001/8002`。三个地址的 `GET /system_stats`、`GET /queue`、`GET /object_info` 均超时；在沙箱外对 `8000/system_stats` 以 8 秒超时复核仍超时。当前未配置 HTTP(S) 代理，到该主机的路由经 WLAN 默认网关。因此当时只能确认**从本机当前网络不可达**，不能据此判断远端服务是否离线，也未取得当时的队列、节点和模型兼容性证据；网络恢复后的复查结果见下条。
- 打包输出目录已有 4 个媒体文件：`comfy_file_e541648171254f3bb19bdb66549be60d.png` 为 1024×1024 PNG；`comfy_file_133064d44cb34b0c94f65a4d8f49a09d.mp4` 和 `comfy_file_5bfe4fa70ec04eeea4d15f514c2b5680.mp4` 均为 1376×768、24 fps、6.58 秒 H.264/AAC；`comfy_file_c87959cf34874ab79af40816a10db95f.mp3` 为 31.11 秒 MP3。它们可作为后续首帧图生视频、续片或参考音频候选，本轮未重新生成、上传或在 Design 中选用。
- 同日网络恢复后复查：三个实例均返回 ComfyUI `0.45.3` 和 RTX 4090 设备信息，`/queue` 均为 `running=0`、`pending=0`；`/object_info` 分别返回 1311、1064、1064 个节点定义。使用当前包内配置和 9 个生产 spec 逐项检查节点、模型选项及输出节点，三台均为 `failed_specs=0`、`total_errors=0`。该结果只证明复查时在线、队列为空且静态兼容检查通过，不等于真实生成已成功。
- 结论：客户端版本、原始备份、本地测试素材以及 ComfyUI 可达性、队列、节点/模型预检均已通过，可进入真实打包 GUI 链路验收。预检当时尚未执行真实打包 GUI 的“启动→保持运行→本地生成→退出→恢复原始网关”，该限制只描述预检阶段；后续修复与完整链路结果见下条。

#### Windows 真实打包 GUI 完整链路与启动环境修复（2026-12-03）

- 首次通过真实打包控制台按钮启动时，Design 提前退出，控制台于 21:04:20 报告“客户端启动后立即退出（退出码 0），未保持运行”，并自动恢复原始网关；该次没有提交生成。只读环境检查发现旧控制台进程带有 `ELECTRON_RUN_AS_NODE=1`。随后仅在 `windows_gateway.launch` 构造的 Design 子进程环境中移除该变量，保留两个本地网关地址变量，不修改控制台自身环境；未做单变量 A/B 实验，因此不将其表述为所有机器上的唯一根因。
- 更新后的启动回归断言会从继承环境中剔除 `ELECTRON_RUN_AS_NODE`。实际执行全量 `unittest discover -s tests -p "test_*.py"`，共 **272 项通过**；PyInstaller `--noconfirm --clean packaging/MiniMaxDesignLocalProxy.spec` 成功重建 Windows `onedir`。修复后的验收控制台自身仍故意保留 `ELECTRON_RUN_AS_NODE=1`，通过真实“启动 MiniMax Design”按钮启动的 Design PID 15636 于 21:28:17 被记录为已启动并由控制台接管，随后保持运行；没有以独立 CLI 或离屏测试替代该按钮入口。
- 在 Design 中只发送一次本地 H3 图片生成。打包 SQLite 的任务总数由 4 增至 5，唯一新任务 `comfy_48e5ae9f67f543288b81e7f7eb67064e` 为 `kind=image`、`provider=minimax`、`status=success`、`error=None`，`provider_task_id=1c73bc8f-616b-4f60-9223-acc09a1bb0c3`，实际执行实例为 `http://10.203.3.52:8000`；最终活动任务为 0，控制台指标为接收 1、完成 1、失败 0、拒绝 0、实例切换 0。
- ComfyUI history 为 `status_str=success`、`completed=true`，SaveImage 输出 `minimax_h3_image_t2i_00039_.png`。代理文件记录指向 `%LOCALAPPDATA%\MiniMaxDesignLocalProxy\generated_files\comfy_file_fb01c83a919a4b90a5bcf1205f96045a.png`；文件实际存在，大小 1,445,007 字节，PNG 签名有效，尺寸 1024×1024，`media_type=image/png`。Design 当前回复和画布显示该图片已完成并保存至作品“深蓝背景卡片台灯产品摄影”。没有再次发送、重试、修改或从该结果重新生成，也没有视频、音频或云端生成。
- 退出 Design 并选择“退出”后，其根进程及全部相关进程均确认结束；控制台于 21:39:32 记录网关已按外部备份恢复并复核，独立 SHA-256 检查等于原始值 `e2f8e1b259fdc6c4fe563c5539078ae30443e33b12c84111d4461c02b02c1900`。随后通过真实“关闭控制台 → 停止并退出”结束控制台，日志于 21:40:25 确认控制台 PID 556、内部代理 PID 30396 退出，代理进程已停止。最终复核确认两个 PID 均未运行、`127.0.0.1:8787` 无监听、无 `MiniMax Design` 或 `MiniMaxDesignLocalProxy` 进程，网关 SHA-256 仍为原始值。
- 本证据仅覆盖本机 Windows 4.0.19（build 4.0.19.176）、当前打包实例、一次 H3 图片生成及上述退出路径，不扩展为 macOS、其他客户端版本、其他生成类型或所有环境的长稳验收。本轮未提交云端任务、未清理真实用户数据，也未删除生成图片、任务数据库、备份或启动记录。

#### 生产部署与启动清理

- 2026-11-29 至 2026-11-30 的生产部署均在活动任务为 0、三个 ComfyUI 队列为空时通过真实 Tk 控制台接管或重启，复核健康接口、`console_owned`、实例负载、限额/指标及模板预检；部署后的真实短任务归入 H3 主题。收尾复核 SQLite 完整性、WAL、活动和实例计数及 `.part` 清理；重启期间的健康探测超时不写成生成失败。
- **启动清理曾造成不可恢复删除**：2026-11-30 首次部署默认删除 5 个未被 SQLite 索引的历史产物（4 张参考 PNG、1 个源 MP4），包括 `comfy_file_a0a39745b9e944d7bedbd9cd2b6d3ea6.png`，这些启用 SQLite 前的文件确认不可恢复。孤儿删除随后改为默认关闭，仅 `storage.cleanup_orphan_files=true` 时删除；真实重启确认 `.part` 和未登记 `comfy_file_*` 各清理 1 个，修复版不再删除已索引文件。生产 `retention_days=0` 未启用定时保留清理，后者只有单元测试覆盖。

#### 回环请求防护、下载合并写盘与开发质量门禁（2026-12-03）

- `design-gateway-backup/` 已加入 `.gitignore`，仅取消跟踪两个已有文件并保留本地原件；未重写历史、删除备份或改变网关备份、补丁和恢复路径。`git ls-files design-gateway-backup` 无输出，忽略规则和原件存在性检查通过。
- 回环 Host/Origin 防护新增中间件单元及路由前集成回归，覆盖无 Origin、本机和显式信任来源，缺失、重复、畸形及越权 Host，跨站、`null`、后缀混淆、畸形和重复 Origin，以及健康检查、任务、文件下载和云端透传路径。另以真实 Uvicorn、隔离配置和端口 `18787` 复核：原生无 Origin、localhost 和 `https://design.minimax.cn` 来源健康检查均为 200，非法 Host 为 400，跨站 Origin 为 403。当前规则见 [README 第 5.1 节](README.md#51-桌面应用与源码入口)；这些结果不等于真实浏览器攻击链或 Design GUI 已验收。
- `/view` 下载新增有界缓冲合并写入的内容一致性和写盘分片回归；测试将缓冲阈值缩小为 8 字节，输入分片最终写为 `[8, 2]` 字节、内容为 `abcdefghij`，且无残留 `.part`。既有下载限额、重试、取消和清理相关测试随全量套件通过，本轮未提交真实 ComfyUI 生成。
- 桌面控制台的五项状态探测改由单个有界 daemon 线程池（最多 5 个线程）复用执行，替代每次探测新建线程；单项 4 秒等待上限、异常传播到对应探测项、其余探测不受阻断及刷新事件内容保持不变。新增用例覆盖连续提交只复用不超过上限的线程、多项探测挂起时线程数不增长、线程池关闭不等待挂起探测，以及 Worker 收到 `close` 后拒绝再提交。当前行为见 [README 第 5.1 节](README.md#51-桌面应用与源码入口)。
- 将回环请求来源校验与来源规范化从 `src/proxy.py` 拆到 `src/proxy_guards.py`，中间件顺序、400/403 响应结构和 `app.add_middleware` 注册保持不变；Ruff 通过，全量测试仍为 **282 项通过**。
- 实际执行 `.\.venv\Scripts\python.exe scripts\check_quality.py`：Ruff 报告 `All checks passed!`，`unittest discover -s tests` 共 **282 项全部通过**，进程退出码为 0。检查范围和未覆盖项见 [开发质量检查](README.md#开发质量检查)。本轮未重建 Windows/macOS 包，未执行真实云端任务、Design GUI 或 macOS 验收，也未清理真实用户数据。

#### 桌面运行时探测模块拆分（2026-12-04）

- 将平台进程探测、健康/最近任务 HTTP 探测、代理监听进程识别、Design 启动记录匹配和有界探测线程池从 `src/desktop_runtime.py` 拆到 `src/desktop_probes.py`；`ProxyWorker`、`ConsoleSession`、健康状态归约、指标与任务行格式化仍保留在 `desktop_runtime`。探测符号继续按原名称导出，测试对 `desktop_runtime` 的 `patch.object` 语义不变。
- 实际执行 `.\.venv\Scripts\python.exe scripts\check_quality.py`：Ruff 报告 `All checks passed!`，`unittest discover -s tests` 共 **282 项全部通过**，进程退出码为 0。本轮未重建 Windows/macOS 包，未执行打包启动与健康检查、真实生成、Design GUI 或 macOS 验收。

#### 测试模块拆分（2026-12-04）

- 将 `tests/test_proxy_state.py` 的共享临时配置、`H3_PROXY_CONFIG` 设置、模块导入、`compatible_object_info`、`make_comfy_file`、`AsyncChunks`、`FakeComfyUIClient` 和 `ProxyStateTestCase` 迁到不参与测试发现的 `tests/proxy_state_support.py`；共享 `proxy.store` 改由 `atexit` 在进程退出时关闭，避免多个测试模块重复关闭。
- 原文件保留 `RequestGuardTests`、`ProxyStateTests`、`ReferenceAudioWorkflowTests`、`ProxyLimitTests`、`ProxyP2Tests`、`ProxyP1Tests`；`ConsoleStateTests`、`DesktopRuntimePathTests`、`DarwinCompatibilityTests` 移到 `tests/test_desktop_state.py`，`DesignGatewayTests` 移到 `tests/test_design_gateway.py`。类名、测试方法和断言未改动。
- 两个新测试模块先导入共享支持模块，再由其完成 `src` 路径与临时配置初始化，因此可独立发现运行：`test_proxy_state.py` 138 项、`test_desktop_state.py` 64 项、`test_design_gateway.py` 9 项，均通过。
- 实际执行 `.\.venv\Scripts\python.exe scripts\check_quality.py`：Ruff 报告 `All checks passed!`，`unittest discover -s tests` 共 **282 项全部通过**，进程退出码为 0。本轮未重建 Windows/macOS 包，未执行打包启动与健康检查、真实生成、Design GUI 或 macOS 验收。

#### Windows 打包重建与启动健康检查（2026-12-04）

- 使用 Python 3.12.10、PyInstaller 6.22.3 和 `packaging/MiniMaxDesignLocalProxy.spec` 实际执行 `--noconfirm --clean` 构建，`dist/MiniMaxDesignLocalProxy` 为 `onedir` 主程序。产物包含 `config.yaml`、生产配置引用的 9 个模板、QML 主窗口资源和 `imageio-ffmpeg` 的 Windows FFmpeg 9.0.2；包内 FFmpeg 实际执行 `-version` 返回 `9.0.2`。
- 在临时目录 `C:\Users\SZD\AppData\Local\Temp\h3-onedir-smoke-20261204-4b287b29` 写入独立用户配置，将 ComfyUI 指向 `http://127.0.0.1:9`，仅设置 `H3_PROXY_DATA_DIR` 启动打包 EXE 的 `--proxy-child`。健康检查通过：`status=ok`、`project_id` 匹配、PID 与启动进程一致、实例 ID 为外层 EXE 目录、资源根为包内 `_internal`、数据目录匹配、任务及活动任务均为 0、进程启动令牌存在，临时 SQLite `PRAGMA integrity_check=ok`；停止后 8787 已释放。
- 另在 `C:\Users\SZD\AppData\Local\Temp\h3-onedir-gui-20261204-7fe4f21c` 以 `desktop.auto_start=true` 实际启动完整桌面 EXE，GUI 拉起了另一 PID 的打包子代理；健康身份、资源根、数据目录和临时 SQLite 再次通过。测试结束终止本次 GUI 与子代理，8787 已释放；未点击设置、诊断、恢复或关闭确认按钮，进程清理不写成这些 GUI 操作的验收。
- 本轮未访问真实 ComfyUI 或真实 MiniMax Design，未执行真实生成、续片、Design 补丁/恢复、macOS 构建、签名、公证或净机启动；上述链路仍未验证。

#### 网关公共逻辑收敛（2026-12-04）

- 新增 `src/gateway_common.py`，统一 `GatewayError`、`sha256`、原子写入、网关哈希/代码特征校验、外部备份与 manifest 校验、补丁/恢复流程、启动记录格式和代理健康请求；`src/design_gateway.py` 与 `src/windows_gateway.py` 改为调用共享实现，保留安装识别、进程识别、启动方式、平台健康身份字段和 manifest 身份键差异。macOS 的 `patch.multiple` 哈希注入与 `_backup_paths` 测试入口继续可用；测试补丁目标同步改为 `gateway_common.atomic_write` 和 `gateway_common.read_gateway`。
- 实际执行 `.\.venv\Scripts\python.exe scripts\check_quality.py`：Ruff 报告 `All checks passed!`，`unittest discover -s tests` 共 **282 项全部通过**，进程退出码为 0。
- 使用 PyInstaller 6.22.3 重新构建 Windows `onedir` 包；`--proxy-child` 隔离冒烟健康检查通过：`status=ok`、PID 匹配、实例 ID 与资源根匹配、数据目录匹配、任务与活动任务为 0、启动令牌存在、临时 SQLite `PRAGMA integrity_check=ok`，停止后 8787 已释放。另以 `desktop.auto_start=true` 启动完整桌面 EXE，GUI 拉起独立子代理，健康身份和临时 SQLite 再次通过。
- 本轮未在 macOS 上运行测试，也未使用真实 MiniMax Design 执行补丁、启动或恢复；共享实现不替代第一节保留的 macOS 实机验收。

#### Windows MiniMax Design 4.0.20 适配（2026-12-08）

- 本机 `MiniMax Design.exe` 版本资源为 **4.0.20.178**，`resources/gateway/dist/main.js` 原始 SHA-256 为 `d4ae9c6620334945e42193b63416b27336465c335922a5c935e29293585dae2d`；原有云端网关代码特征仍唯一匹配，无需改变替换内容。Windows 支持版本及原始/补丁哈希已更新，macOS 4.0.19 的哈希常量保留在 `design_gateway.py`，不再与 Windows 共用版本哈希。
- 先在真实文件临时副本完成补丁、重复补丁幂等和恢复；随后在客户端完全未运行时对真实安装目录执行补丁写入、补丁 SHA-256 回读及恢复，并逐字节确认回到原始文件。源码模式备份写入 `design-gateway-backup/4.0.20-4.0.20.178/`。本轮未启动 4.0.20 客户端。
- 网关聚焦测试 33 项通过；实际执行 `.\.venv\Scripts\python.exe scripts\check_quality.py`：Ruff 通过，全量 **289 项 unittest 全部通过**，退出码为 0。使用 PyInstaller 6.22.3 重建 Windows `onedir` 包成功；本轮未重新执行打包子代理/GUI 冒烟、真实 Design 请求、生成或客户端退出恢复，也未在 macOS 上执行变更后测试。

#### 多版本档案层自动化回归（2026-12-08）

- 新增 `tests/test_gateway_profiles.py` 共 10 项测试，并更新 Windows/macOS 网关适配器测试使用临时本地档案。覆盖 5 条迁移内置记录、哈希规范化、严格字段/类型/schema 校验、危险版本字段、未知转换器、重复自然键、同 Build 多原始哈希、显式内置覆盖、损坏或冲突本地文件只禁用本地条目、补丁哈希歧义，以及导入新增/更新/覆盖/移除覆盖/重复项、确认要求、原子写入、损坏文件显式替换和预览后文件变化阻断提交。
- 在 macOS 使用 `.venv/bin/python scripts/check_quality.py` 实际执行质量门禁：Ruff 报告 `All checks passed!`，`unittest discover -s tests` 共 **302 项全部通过**，退出码为 0。适配器测试中的原始/补丁文件、安装目录和备份均为临时测试夹具，不等于真实客户端验收。
- 本轮未在 Windows 重跑测试，未重建 Windows/macOS 包，未对迁移后的 4.0.18/4.0.19 或同 Build 多哈希变体执行真实 Design 补丁、启动、恢复，也未接入 QML 导入入口或验证按哈希隔离备份。上述后两项限制仅属于该次核验范围，已由同日后续变更实现并记录于下节；真实客户端与安装包限制仍成立。历史真实补丁、启动和生成证据仍只对应上文各节标明的版本、代码基线及环境；当前行为边界见 [README 第 5.1 节](README.md#51-桌面应用与源码入口)。

#### 统一网关检测与安全状态自动化回归（2026-12-08）

- 为 macOS/Windows 适配器增加统一文件状态、备份状态和 `--inspect-gateway` JSON 回归，覆盖原版、已补丁、未知 Build、未知文件、安装/版本检查失败、备份 `available`、`missing`、`mismatch`、`invalid`，以及未知哈希不创建备份、恢复身份不匹配/损坏备份被拒绝、原版无备份幂等恢复、操作前 Build 变化阻断、检测 CLI 输出和已补丁客户端在备份缺失时仍可启动。
- 实际执行聚焦命令 `.venv/bin/ruff check src/gateway_common.py src/gateway_profiles.py src/design_gateway.py src/windows_gateway.py tests/test_design_gateway.py tests/test_windows_gateway.py && .venv/bin/python -m unittest discover -s tests -p '*gateway*.py'`：Ruff 通过，网关及档案测试 **50 项全部通过**。随后在 macOS 执行 `.venv/bin/python scripts/check_quality.py`：Ruff 报告 `All checks passed!`，全量 **309 项 unittest 全部通过**，退出码为 0。
- Windows 测试是在 macOS 上使用临时安装目录、模拟版本资源和平台接口执行，不是真实 Windows 客户端验收；该轮检测层核验未重建安装包，未对真实 Design 执行检测、补丁、启动或恢复，也未验证 Worker/QML 状态展示、显示缓存、按原始哈希隔离备份或启动记录层面的升级阻断。后续控制台自动化范围见下一节，当前行为边界见 [README 第 5.1 节](README.md#51-桌面应用与源码入口)。

#### 控制台网关状态与操作门禁自动化回归（2026-12-08）

- `ProxyWorker` 的现有刷新流程已接入平台网关检测及显示缓存，`refresh` 命令通过 `force_gateway` 请求强制重检；Controller/QML 已展示版本、Build、文件状态、档案来源、转换器、备份状态和检测详情，并提供“重新检测”入口。无状态、检测失败或 `checking` 均不允许启动；恢复仅允许 `patched_ready + available`，确认恢复时会再次检查。新增回归覆盖缓存签名命中与 mtime 失效、强制刷新序列号、启动/恢复失败关闭、确认期间状态变化、检测错误合成及 QML 详情行和按钮状态。
- 在 macOS 临时 Python 3.12 环境安装 `requirements-dev.txt` 后，实际执行 `python scripts/check_quality.py`：Ruff 报告 `All checks passed!`，`unittest discover -s tests` 共 **311 项全部通过**，退出码为 0。另执行桌面状态、Qt、macOS 网关和 Windows 网关聚焦测试共 **132 项通过**；Qt 部分使用 offscreen/software 平台，只证明 QML 组件创建、绑定、尺寸和自动化交互，不等同于原生窗口视觉或真实鼠标操作验收。
- Windows 检测与状态测试仍在 macOS 上使用临时安装目录、模拟版本资源和平台接口执行，不是真实 Windows 客户端验收。本轮未重建 Windows/macOS 包，未在真实 Design 安装上点击启动、补丁、恢复或重新检测，也未执行真实客户端请求或生成。设置页档案导入、按原始哈希隔离备份和启动记录层面的升级阻断在该轮核验时尚未实施，属于当时的范围限制；前两项随后由同日记录覆盖，最后一项见后续记录，当前行为以 [README 第 5.1 节](README.md#51-桌面应用与源码入口)为准。

#### 设置页档案导入与哈希隔离备份自动化回归（2026-12-08）

- 设置页已接入 JSON 文件选择、Worker 预览、差异与完整哈希展示、坏档整体替换警示、明确确认和原子提交；预览不写目标文件，提交前复核预览后的目标摘要，成功提交后强制刷新网关。新增回归覆盖预览后坏档原文不变、确认后重建本地档案、目标文件被外部修改时拒绝提交、忙碌/取消/失败后的计划清理、保存与关闭门禁、确认后强制刷新，以及 QML 预览卡片和取消交互。8 项导入定向测试实际执行通过。
- 网关备份新增 `<version-build>/<original_sha256>/` 布局，并保留旧版平铺备份的只读兼容；回归覆盖当前哈希候选、旧平铺完整匹配、同 Build 其他有效变体不被覆盖、损坏或身份不匹配候选失败关闭，以及不扫描其他 Build。旧备份不批量迁移，网关备份不随一键清除删除。
- 在 macOS 的 Python 3.12 临时虚拟环境中实际执行 `/tmp/minimax-proxy-test-venv/bin/python scripts/check_quality.py`：Ruff 报告 `All checks passed!`，`unittest discover -s tests` 共 **324 项全部通过**，退出码为 0；`git diff --check` 通过。Qt 用例使用 offscreen/software 平台，只证明 QML 组件创建、绑定、尺寸和自动化交互，不等同于原生窗口视觉或真实鼠标操作验收。
- Windows 网关测试仍在 macOS 上使用临时目录、模拟版本资源和平台接口执行，不是真实 Windows 客户端验收。本轮未重建 Windows/macOS 包，未在真实 Design 安装上导入维护者档案、创建多哈希备份或执行补丁/恢复，也未做真实双平台客户端验收；启动记录层面的升级阻断在该轮核验时尚未实施，随后见同日完成记录，当前行为以 [README 第 5.1 节](README.md#51-桌面应用与源码入口)为准。

#### 档案目录与本地条目管理自动化回归（2026-12-08）

- 设置页已增加默认折叠的档案目录、统计与校验错误、刷新、平台/版本/Build/转换器/来源/双哈希展示，以及本地新增删除、同键本地副本/覆盖移除和生效覆盖恢复内置。删除需确认完整条目，计划与提交均复核本地文件摘要，剩余条目仍须通过整表合并校验；只重写本地档案，不触碰 Design 安装或备份。新增回归覆盖可解析但合并失败的本地条目、删除确认、过期摘要、缺失或非法自然键、提交前文件变化、删除后集合无效时阻止写入及随后移除冲突修复，以及 Worker、会话忙碌/事件/强制刷新和 QML 展开、自动滚动、确认对话框、Controller 转发与删除后模型更新。
- 在 macOS 的 Python 3.12 临时虚拟环境中实际执行 `QT_QPA_PLATFORM=offscreen PYTHONPATH=src:tests /tmp/minimax-proxy-test-venv/bin/python scripts/check_quality.py`：Ruff 报告 `All checks passed!`，`unittest discover -s tests` 共 **335 项全部通过**（8.042 秒），退出码为 0；`git diff --check` 通过。Qt 用例使用 offscreen/software 平台和自动化事件，不等同于原生窗口视觉、真实鼠标或人工确认对话框验收。
- Windows 相关测试仍在 macOS 上使用临时目录、模拟版本资源和平台接口执行，不是真实 Windows 客户端验收。本轮未重建 Windows/macOS 包，未在真实 Design 安装上刷新或删除维护者档案，也未执行真实补丁、启动、恢复、客户端请求或生成；启动记录层面的升级阻断和“打开备份目录”在该轮核验时尚未实施，随后见下节，当前行为以 [README 第 5.1 节](README.md#51-桌面应用与源码入口)为准。

#### 启动记录升级阻断与打开备份目录自动化回归（2026-12-08）

- 新增或扩展启动记录 `pending_restore`、Version/Build 不一致时的 `restore_blocked_upgrade` 标记、原字段保留、重复核对粘性、相同 Build 不修改，以及 macOS/Windows 执行前 Build 变化拒绝写入等回归；覆盖控制台警告只对新内容提示、新记录后清除、备份目录命令忙碌门禁和失败事件，以及 Worker 在 macOS 打开已存在备份根目录、目录缺失时不调用系统打开并返回失败。
- 新增 QML offscreen 回归，实际找到 `openDesignBackupsButton` 并验证点击转发至 Controller/Session、忙碌时禁用、升级警告进入档案摘要和检测详情；本轮 `qml_warnings` 为空。该测试是组件信号与绑定验证，不是原生鼠标、Finder/资源管理器窗口或视觉验收。
- 在 macOS 的 Python 3.12 临时虚拟环境中实际执行 `QT_QPA_PLATFORM=offscreen PYTHONPATH=src:tests /tmp/minimax-proxy-test-venv/bin/python scripts/check_quality.py`：Ruff 报告 `All checks passed!`，`unittest discover -s tests` 共 **342 项全部通过**（8.308 秒），退出码为 0。
- Windows 用例继续在 macOS 上使用临时目录、模拟版本资源和平台接口，不代表真实 Windows 安装或 `os.startfile` 验收。该轮自动化回归未重建 Windows/macOS 包，未执行真实客户端升级、升级后的旧记录提示、真实补丁/恢复或原生打开备份目录，也未新增 Design 退出后的自动恢复调度器；后续 macOS 真实原生验收见下节；当前记录语义和手动恢复边界见 [README 第 5.1 节](README.md#51-桌面应用与源码入口)，剩余真实验收见 [DEVELOPMENT_PLAN.md](DEVELOPMENT_PLAN.md)。

#### macOS 当前源码控制台真实网关回归与模拟升级记录（2026-12-08）

- 4.0.19 验收环境为 macOS、源码 revision `02572ca`、Python 3.12 临时虚拟环境和原生 Qt/QML；仅用临时 `/tmp` 应用包装帮助辅助功能定位及 TCC 归属，包装在收尾时删除，不代表 `dist` 包、正式签名或公证验收。Design 初始及最终均为 4.0.19 / Build `4.0.19.176`，Bundle ID `com.minimax.hub`；全程未点击客户端的“重启升级”，未安装或运行真实 4.0.20。
- 控制台实际显示 `original_ready`、`builtin`、`cloud_gateway_env_v1`、`backup=not_needed` 和无进程错误；“检测详情”可打开。点击“备份目录”后，Finder 实际打开 `/Users/szd/Library/Application Support/MiniMaxDesignLocalProxy`，可见历史 `4.0.18-4.0.18.174` 与 `4.0.19-4.0.19.176` 目录。
- 18:34 的首次真实补丁被 macOS 权限阻断，日志记录 `Operation not permitted` 和临时文件 `.main.js.qt7qp8ff`；复核原件未改变且无临时残留。在“App 管理”授权并完全重启实际控制台宿主后，18:41 真实补丁和启动成功，Design 主进程 PID 为 41407；当时启动记录的 PID 与 `process_identity.process_start_token(41407)` 一致，控制台显示“运行中 · 已由控制台接管”。未通过该客户端发起真实代理请求或生成。
- Design 退出后，18:46 从控制台手动恢复成功，随后状态为 `original_ready`、`backup=not_needed`。最终当前 `main.js` 与本轮使用的旧平铺备份 `4.0.19-4.0.19.176/main.js.original` 的 SHA-256 均为 `e2f8e1b259fdc6c4fe563c5539078ae30443e33b12c84111d4461c02b02c1900`，dist 目录无 `.main.js.*` 临时残留；这同时验证了旧平铺备份的真实恢复路径。手动恢复不会自动删除启动记录，本轮最后删除的是源码模式 `$TMPDIR` 下的测试记录，未触碰打包模式历史数据。
- 另将真实记录的 `pending_restore` 受控改为 `4.0.18 / 4.0.18.174`，刷新后实际写入 `restore_state=restore_blocked_upgrade` 和 `restore_block`，并出现原生“Design 旧版本恢复已阻断”弹窗、完整运行日志及“旧版自动恢复已阻断”档案摘要，检测详情对话框可打开。当时“启动 MiniMax Design”仍可用，“恢复客户端”因 `original_ready` 且无备份而禁用；未点击启动，也未发起跨 Build 写入。删除模拟记录并重新检测后，粘性摘要和弹窗状态清除。此项是**受控模拟记录验证**，不是真实客户端升级，也不等于已经触发真实 4.0.20 的执行前写入阻断。
- 收尾通过界面停止代理并选择“停止并退出”，控制台 PID 41275、代理 PID 41333 均退出，8787 无监听；临时应用包装和截图已删除。本轮未重建或验证桌面包，未做 Windows、干净机器、正式签名/公证或真实 Design GUI 生成验收。

#### macOS 4.0.20 档案适配与真实补丁/启动/恢复（2026-12-08）

- 用户将本机 Design 升级至 **4.0.20 / Build 4.0.20.178**。真实 `main.js` 的 SHA-256 为 `d4ae9c6620334945e42193b63416b27336465c335922a5c935e29293585dae2d`；适配前的只读 `--inspect-gateway` 返回 `file_state=unsupported_build`、`backup_state=missing`、`profile_source=null`、`transform_id=null`，错误说明当前 Build 没有档案，当时可用 macOS 档案仅为 4.0.18.174 和 4.0.19.176。Windows 已有 4.0.20.178 档案，但当时不据此宣称 macOS 已完成适配或验证。
- 使用源码 revision `02572ca`、Python 3.12 临时环境和原生 Qt/QML 控制台复核：主界面显示同一版本、Build、`unsupported_build`、无匹配档案和 `backup=missing`，“启动 MiniMax Design”和“恢复客户端”均禁用；“检测详情”对话框完整展示上述字段及错误。未点击补丁、恢复、启动 Design 或备份写入，Design 未运行；收尾重新计算的网关哈希仍为 `d4ae9c66…5dae2d`，控制台已退出，8787 无监听，临时应用包装已删除。
- 本次没有取得可信的“4.0.19 `pending_restore` 经真实升级变为 4.0.20”启动记录：源码模式记录不存在，打包模式旧记录属于 2026-12-04 的历史进程，不能作为本次升级证据。因此，真实跨 Build 启动记录调和、升级提示和执行前写入阻断仍未核验。离线阶段未对真实 4.0.20 安装执行补丁、启动或恢复；同日经用户另行授权后已完成这些操作，见下条。该授权不包含 Design GUI 请求或真实生成。
- 用户选择仅继续离线适配后，核验真实文件中 `CLOUD_GATEWAY_ENV` 目标特征唯一，`cloud_gateway_env_v1` 替换结果的 SHA-256 为 `49e0e14c54d300a56ece02a075e735d329c2827d2e8de156643659c034aad9b1`，与 Windows 4.0.20 已登记值一致。当前未提交工作区已加入 macOS 4.0.20.178 精确档案及识别/哈希断言；使用真实 `Info.plist`、`main.js` 和可执行文件占位构造临时 App 副本，完整通过 `original_ready → 补丁写入与备份 → patched_ready → 恢复 → original_ready`，未触碰真实安装或真实备份目录。随后真实安装的只读检测为 `original_ready`、`profile_source=builtin`、`transform_id=cloud_gateway_env_v1`、`backup_state=missing`。65 个网关相关测试通过，Ruff 和全量 342 个 `unittest` 测试通过；这些离线结果与下条真实客户端生命周期分别计算，均不替代 Design GUI 请求或生成验收。
- 同日 19:59，在用户明确授权后通过当前源码临时控制台执行真实回归。启动前再次核对版本、原始哈希、无 Design 进程和 8787 空闲；点击“启动 MiniMax Design”后，在按原始哈希隔离的真实备份目录 `4.0.20-4.0.20.178/d4ae9c66…dae2d/` 创建 manifest 和原版 `main.js.original`，随后写入补丁并得到 `49e0e14c…d9b1`。Design 主进程 PID 为 **66883**，19:59:37 的源码启动记录包含该 PID、`process_start_token`、`proxy_url=http://127.0.0.1:8787`、`launch_source=console` 和 `pending_restore=4.0.20 / 4.0.20.178`；控制台显示“运行中 · 已由控制台接管”。代理 PID 66458 的启动健康与项目身份检查通过，独立健康请求返回 `status=ok`、`active_tasks=0`，ComfyUI `8000/8001/8002` 预检正常。Design 窗口完整加载已有项目，未见权限错误或升级阻断弹窗；未点击生成或提交任务，因此没有取得 4.0.20 真实 Design 业务请求经代理或生成成功的证据。
- 20:01 通过 Cmd+Q 和原生“退出”确认框退出 Design；20:02:51 控制台从上述备份恢复成功。最终真实 `main.js` 与备份 `main.js.original` 的 SHA-256 均为 `d4ae9c6620334945e42193b63416b27336465c335922a5c935e29293585dae2d`，manifest 保留版本、Build、Bundle ID 和双哈希，dist 目录无 `.main.js.*` 临时文件。恢复后检测为 `original_ready / builtin / backup=not_needed`；`not_needed` 表示原版状态下不选择恢复候选，备份目录和文件仍保留，并非备份已删除。启动记录按现有手动恢复语义保留，未据此声称已验证跨 Build 调和。
- 收尾通过“停止代理”停止 PID 66458，并确认 8787 无监听；临时控制台的 Cmd+Q 未使其退出，随后仅对明确的 PID 66414 发送 SIGTERM，确认进程退出并删除 `/tmp` 应用包装。未重建或验证桌面包，未执行真实 Design GUI 请求/生成、真实跨 Build 升级记录调和、Windows 新功能回归或正式签名/公证/净机验收。

#### macOS 4.0.20 真实 GUI 图片链路与受控跨 Build 复核（2026-12-08）

- 环境仍为真实 4.0.20.178 和上述未提交工作区，使用独立临时 Qt 控制台及隔离 `TMPDIR=/tmp/minimax-gui-cross-tmp`；代理监听 `127.0.0.1:8787`，任务写入源码模式 `data/proxy_state.sqlite3`。经用户另行授权，只在 Design GUI 提交一次本地 H3 Image 1K、1:1 文生图，没有视频、批量或云端付费生成。测试项目 `H3-4.0.20-GUI-20261208-A` 和输出图片保留，未通过 GUI 删除项目。
- GUI Agent 改写了提示词。最终任务 `comfy_5d23397233474d57adaa0db4a2e38ec7` 在数据库中为 `kind=image`、`provider=minimax`、`status=success`，ComfyUI prompt ID 为 `b6aca974-6714-4edb-bd72-8104bb0a0b1e`，实例为 `http://10.203.3.52:8000`。运行日志记录 `prepare`、`submit`、`queue_execute`、`output_download` 成功及图片任务查询 200；控制台显示接收 1、完成 1，Design 显示“生成 1 张图片（已完成）”和作品图片。未取得带 HTTP 状态码的 POST access log，因此不把该访问日志作为独立证据；任务创建、ComfyUI 提交和后续查询由持久记录、prompt ID 及执行日志交叉证实。
- ComfyUI `/history/{prompt_id}` 返回成功和一张输出图。输出文件 ID 为 `comfy_file_6f0ead43fd7c46739c3bc5919b26c88e`，库内 PNG 为 626,946 字节、1024×1024；文件下载返回 HTTP 200、`image/png`，下载内容与库内文件 SHA-256 一致。GUI 还显示查看模型能力、作品类型、读取文件和思考等规划阶段；未审计这些阶段的云端请求，因此结论只覆盖最终本地图片任务，不代表整个 GUI 会话没有云端调用。
- **受控旧 Build 记录**：先以当前 4.0.20.178 参数调用调和函数，返回 `changed=False`、无警告，真实控制台等待后也未改写同 Build 记录。随后仅把隔离启动记录的 `pending_restore` 改为 `4.0.19 / 4.0.19.176`，模拟旧版本身份；这不是真实旧版本运行后自然升级。20:39:23 真实控制台写入 `restore_state=restore_blocked_upgrade`、`restore_block.reason=client_upgraded` 和期望/当前版本字段，并显示“Design 旧版本恢复已阻断”弹窗及日志。关闭弹窗并手动“重新检测”后，记录逐字节不变，未重复弹窗或新增重复警告。
- 为核验磁盘持久性而重启临时控制台后，20:50:51 新进程从同一记录再次显示阻断弹窗和警告，记录仍逐字节不变。另用真实当前安装对象执行同 Build `_revalidate_installation`，复核通过；以 `dataclasses.replace` 构造旧 `4.0.19 / 4.0.19.176` 期望身份，并传入空的临时备份根调用真实 `design_gateway.restore()`，在任何备份写入前得到 `restore_blocked_upgrade`，当前 `main.js` 保持补丁 SHA-256 `49e0e14c…d9b1`。空备份根确保即使复核失效也不会覆盖真实安装，异常被明确断言为升级阻断而非备份缺失。
- Design 经 Cmd+Q 和原生“退出”确认框退出。当前命令行进程恢复 `/Applications` 文件时因权限返回 `Operation not permitted`，随后由具备宿主权限的同一临时控制台确认恢复成功；最终 `main.js` 恢复为原始 SHA-256 `d4ae9c66…dae2d`。本轮控制台、代理和 Design PID 均已退出，8787 无监听。验收后 Ruff 通过，全量 **342 项 unittest** 通过，`git diff --check` 通过。
- 本轮另观察到代理日志流的 `ValueError: I/O operation on closed log stream` 及 ASGI 异常栈，涉及 `proxy_logging.py`、请求限流/来源校验和 Uvicorn 访问日志；健康检查、任务查询和生成均成功。根因尚未定位，也不能仅凭出现时间归因于日志轮转，已列入开发计划。上述结果不包括真实 4.0.19→4.0.20 升级及自然产生的旧启动记录。

#### 代理日志大小治理（2026-12-04）

- 评估并放弃 Windows 下外部 copy-truncate 和文件 rename 方案：继承句柄的旧偏移会使 copy-truncate 后出现 NUL 空洞，rename 则受进程长期打开文件限制。最终由代理进程内部在下次写入超过 4 MiB 时复制当前 stdout/stderr 到同名 `.1`、覆盖旧备份并原地截断，每次写入前定位到文件末尾；单条超长记录不拆分。当前行为见 [README 第 5.1 节](README.md#51-桌面应用与源码入口)。
- `ProxyLogRotationTests` 3 项聚焦回归通过：以 128 字节测试阈值连续写入并多次轮转，当前文件和备份均无 NUL；桌面在日志流仍打开时读取，文件缩短后偏移复位且第二次读取不重复；真实 Windows 子进程配置标准输出后连续输出 30 行，退出码为 0，最后一行位于当前文件，当前文件和 `.1` 均无 NUL。启动环境、源码/打包路径以及一键清除删除当前日志和 `.1` 的既有测试同步更新。
- 实际执行 `.\.venv\Scripts\python.exe scripts\check_quality.py`：Ruff 报告 `All checks passed!`，`unittest discover -s tests` 共 **285 项全部通过**，退出码为 0。
- 使用 PyInstaller 重新完成隔离 Windows `onedir` 构建。先以源码 `pythonw.exe src/proxy_client.py --proxy-child`、再以打包 `MiniMaxDesignLocalProxy.exe --proxy-child` 和独立数据目录、配置及端口 `18787` 启动；两者 `/__proxy/health` 均返回 `status=ok`，打包健康 PID 与启动 EXE 一致、数据目录匹配。打包 stdout 记录健康请求 200，stderr 记录 Uvicorn 启动完成；停止测试进程后端口释放。
- 本轮未通过真实代理写满生产 4 MiB 日志，也未在打包 GUI 中点击诊断导出或一键清除；这些边界由上述阈值测试和自动化状态回归覆盖，不记为原生 GUI 操作或长期高写入验收。未访问真实 ComfyUI、MiniMax Design 或云端，未执行真实生成，也未做 macOS 日志轮转实机验证。

#### `/object_info` 重复拉取评估（2026-12-04）

- 使用本机实际合并配置中的 3 个 ComfyUI 实例，各执行一次只读 `GET /object_info`。响应约 2.25–2.67 MB、包含 1064 或 1311 个节点；单次 HTTP 获取约 0.958–1.140 秒，同一份响应重复解析 5 次的 JSON 耗时中位数为 13.08–16.84 ms，对全部 9 个生产模板执行 `compatibility_errors()` 3 次的总耗时中位数为 3.12–3.38 ms，当次响应下均未报告模板兼容性错误。该结果只是真实实例的只读信息与兼容性函数测量，不是真实生成验收。
- 在隔离 fake ComfyUI 上以 2 个实例、9 个模板和 54 个并发 `ensure` 请求计数：冷启动每实例仅 1 次 `/object_info`，并发请求无额外拉取；缓存有效期内再次执行相同请求仍为 0 次新增；将已有状态标记为正常 TTL 到期后，首轮 9 个模板只刷新 1 次，其余模板复用本轮结果，每实例总计 2 次。`test_preflight_single_flight_cache_and_health`、`test_preflight_partial_template_failure_does_not_block_other_specs` 和 `test_preflight_failure_backoff_limits_rechecks` 3 项聚焦回归通过。
- 结论：当前实例级单飞、模板结果缓存和一次检查内多模板复用已消除可复现的额外请求，**不实施**原始响应缓存，不改变模板键、缓存有效期、失败退避或重新预检语义；本轮无生产代码、配置和 README 行为变更。实际执行 `.\.venv\Scripts\python.exe scripts\check_quality.py`：Ruff 通过，**285 项 unittest 全部通过**，退出码为 0。临时测量脚本未纳入仓库，未执行真实生成、Design GUI、macOS 或打包验收。

#### 未知配置键提醒（2026-12-04）

- `WorkflowManager` 在深度合并前分别检查基础配置与用户覆盖，对固定配置段和工作流 spec 保留键中的未知项输出 WARNING；日志包含来源、文件和点分路径，不包含配置值。提醒不拒绝启动，未知键仍按原合并规则保留，已知键默认值、覆盖优先级和动态绑定语义未改。当前行为见 [README 第 5.4 节](README.md#54-运行路径与桌面改造状态)。
- `ConfigKeyWarningTests` 4 项聚焦回归通过，覆盖基础配置顶层/嵌套未知键、用户覆盖未知键及来源定位、凭据值不进入日志、深度合并结果不变，以及自定义 provider/mode、绑定、可选输入/节点、值映射和分辨率选项不误报；另核验生产 `config.yaml` 无未知键警告。
- 实际执行 `.\.venv\Scripts\python.exe scripts\check_quality.py`：Ruff 通过，**289 项 unittest 全部通过**，退出码为 0。本轮只做自动化配置读取与合并回归，未访问真实 ComfyUI 或执行真实生成，未做 macOS、打包或原生 GUI 验证。

#### macOS 全量测试门禁（2026-12-04）

- 在 macOS（aarch64）使用独立 Python 3.12.12 虚拟环境安装 `requirements-dev.txt`，执行 `python -m unittest discover -s tests`，**289 项全部通过**，耗时 22.006 秒，结果为 `OK`，无失败或跳过。测试包含 offscreen QML；字体和 `raise()` 平台提示未构成失败。
- 本轮只验证源码与临时目录中的自动化测试，未重建 macOS 包，未执行真实 Design 补丁、启动或恢复、真实生成、签名、公证或净机启动；相关限制保留在下方未验证清单。

#### macOS 打包网关权限、备份、启动与恢复（2026-12-04）

- 验收对象为 HEAD `07ec959` 的临时 PyInstaller `onedir` 包，位于 `/tmp/h3-macos-gateway-acceptance/`，仅作本机候选；签名为 ad hoc，`codesign --verify --deep --strict` 通过，不代表正式签名、公证或净机部署。真实客户端为 MiniMax Design `4.0.19`（build `4.0.19.176`，bundle `com.minimax.hub`）。启动前通过健康信息中的 `project_root`、控制台及代理进程路径确认其属于该临时包，后续接管和恢复也在同一控制台实例中完成，未混用仓库 `dist` 旧包。
- 权限拒绝按两个实际方向分别记录：2026-12-03 仓库打包控制台诊断记录了原始态启动时应用补丁失败，临时文件 `.main.js.hvf7yi7x` 创建返回 `Operation not permitted`，并报告“原始文件未改变”；2026-12-04 本隔离包在 09:50:01 将补丁态恢复为原始态时，于 `.main.js.721f23v1` 创建处被拒，随后确认 `main.js` 仍为补丁 SHA-256 `e0b7a67b7dc0c1837c8bc7ef288d509c32b590deafba59a7f720e5de77d45008`，无残留临时文件。两次失败均发生在 [gateway_common.py](src/gateway_common.py) 的同目录临时文件创建阶段，尚未执行 `os.replace`；其中 12 月 4 日直接核对了失败后的补丁哈希，未把该方向冒充为原始态补丁拒绝。
- 授予“App 管理”并重新打开宿主后，09:54:30 恢复成功。为验证新建备份，先将已有 `4.0.19-4.0.19.176` 备份目录移至临时位置保留；12 月 4 日 01:55:13 UTC 生成新 manifest，备份 `main.js.original` 为 18,468,870 字节，SHA-256 为 `e2f8e1b259fdc6c4fe563c5539078ae30443e33b12c84111d4461c02b02c1900`，manifest 的版本、bundle 和双哈希匹配。
- 09:55:13 控制台完成补丁并启动 Design，主进程 PID 8008；启动记录中的 PID、进程启动令牌和 `launch_source=console` 匹配，控制台显示“运行中 · 已由控制台接管”，真实 Design 窗口出现。启动时网关已变为上述补丁哈希 `e0b7a67b…45008`。09:59 通过 Cmd+Q 和原生确认框“退出”正常退出，09:59:56 控制台显示未运行，进程检查未再发现 Design 主进程。
- 10:00:48 通过当前打包控制台确认恢复，最终 `main.js` 与备份均为原始 SHA-256 `e2f8e1b2…c1900`，网关最终权限为 `0755`，目录中无 `.main.js.*` 临时文件。收尾时代理和控制台均已退出，8787 释放。
- 本次没有执行 Design GUI 经代理的真实生成：三个 ComfyUI 实例 `8000/8001/8002` 均不可达，只出现预检失败。另发现控制台停止/退出问题：09:59:38–39 曾连续两次健康探测 `Connection refused` 后恢复；10:04:03 和 10:05:57 两次“停止并退出”均在停止前健康探测报同一错误并取消退出，随后外部健康请求又可返回 200。10:07:24 改用“保留代理”正常关闭控制台，核对 PID 7824 的完整命令行为本次 `--proxy-child` 后发送 SIGTERM，代理退出且端口释放。因此当时本项不计为 macOS 打包控制台“停止并退出”成功；后续根因、修复与复验见下文“macOS 停止前回环探测与代理缓存修复”。

#### macOS 停止前回环探测与代理缓存修复（2026-12-04）

- **受控复现与根因**：在临时打包 App、隔离数据目录中设置 `HTTP_PROXY` / `HTTPS_PROXY=http://127.0.0.1:18787` 并移除 `NO_PROXY`。控制台 PID 30780、自有代理 PID 30798；点击“停止代理”后，监听 PID 仍为 30798，但第一次身份检查中的健康请求经失效代理返回 `Connection refused`，未进入第二次身份检查或信号阶段。外部无代理直连健康接口立即返回同一 PID、`active_tasks=0`。独立 Python 对照确认全局 `urllib.request._opener` 会缓存首次构建时的代理配置，之后即使环境中的代理设置消失仍可能继续使用失效代理；显式 `ProxyHandler({})` 可直连成功。10:04:03、10:05:57 的历史故障与该机制一致，但原进程当时的 opener 已无法直接取证，不宣称取得了那两次实例的直接缓存证据。
- **修复与自动化回归**：桌面探测的健康和最近任务请求改用独立的无代理 opener，停止流程原有的监听 PID、期望 PID、健康项目/实例身份、进程启动令牌、两次相同身份复核和活动任务为 0 的检查均未放宽。新增真实随机端口本机 HTTP 服务回归，在全局 opener 指向未监听代理且 `proxy_bypass=False` 时验证两个探测仍成功。最终清理诊断插桩后执行 `.venv/bin/python scripts/check_quality.py`，Ruff 通过，**292 项 unittest 全部通过**（8.387 秒），`git diff --check` 通过。
- **真实打包 QML 复验**：修复后的临时诊断包在隔离数据目录中完成 4 次自有代理停止，代理 PID 依次为 37025、40262、40345、43185；事件均包含第一次和第二次身份复核及发送停止信号阶段，未再因失效代理在信号前失败。最后一轮通过关闭窗口后的“停止并退出”结束，控制台 PID 37001 与代理 PID 43185 均退出，8787 释放；这不是仅以单元测试或 offscreen 结果替代的原生 GUI 验收。
- **外部实例保护**：另启动源码外部代理 PID 44036 和临时打包控制台 PID 44143，两者实例 ID 不同。分别点击“停止代理”和“停止并退出”均在发送信号前因实例身份不符被拒绝，外部代理保持健康；随后选择“保留代理”只退出控制台，外部代理仍存活。测试结束后按已核验的精确 PID 44036 发送 SIGTERM 清理，未将该外部实例作为本临时包自有代理停止。
- **边界**：上述 GUI 证据来自带临时诊断事件的修复后包；验证完成后仅移除诊断事件和调试变量，最终源码通过全量自动化检查，但当时未重新构建包或再次执行原生 GUI 冒烟。后续无诊断插桩的当前工作区候选包只重复了启动、自动启动代理和健康检查，未重复本节的停止按钮或“停止并退出”对话框复验，见下节。4 次停止也不构成所有代理环境变化或长期运行的稳定性保证；本轮未执行真实 ComfyUI 生成、Design 客户端链路、签名、公证或净机启动。

#### macOS 发布候选构建与隔离启动冒烟（2026-12-04）

- 使用 Python 3.14.10、PyInstaller 6.22.3 和当前工作区（HEAD `07ec959`，含未提交修改）成功构建临时 `onedir` / `.app`，产物位于 `/tmp/h3-release-20261204.2A29qL/`，仅作本机候选。构建日志有 1 条 PySide6 `Qt/labs/assetdownloader` 插件二进制不存在的 WARNING；当前 QML 未引用该模块，未将构建描述为零警告。
- `codesign --verify --deep --strict` 通过，但签名为 `Signature=adhoc`、`TeamIdentifier=not set`，`spctl -a -vvv -t exec` 返回 rejected（退出码 3）。本机代码签名身份数量为 0，且未取得已确认可用的 notarytool 凭据，因此未提交公证或 stapler；按用户决定暂不继续正式签名、公证，本包不是正式发行包。
- 冒烟由系统 `/usr/bin/python3` 驱动，App 与工作目录均在项目仓库外，使用独立 HOME、`H3_PROXY_DATA_DIR` 和仅含 `HOME`、`PATH`、`LANG`、`H3_PROXY_DATA_DIR` 的最小环境，不传入 `VIRTUAL_ENV`、`PYTHONPATH` 或 `PYTHONHOME`。ComfyUI 指向未使用的 `127.0.0.1:9`，未执行真实生成。
- `--proxy-child` 和正常启动的原生 QML 控制台均通过健康及最近任务请求；校验非法 Host 返回 400、9 个生产模板存在、`project_root` 位于 App 内、数据目录已隔离，`lsof` 未发现代理或控制台打开项目仓库文件。SQLite `PRAGMA integrity_check` 为 `ok`，内置 FFmpeg 可执行并报告 9.0，`--design-gateway --help` 返回 0；控制台进程存活，其自动启动的代理父 PID 与控制台 PID 一致。
- 收尾仅按本轮记录的精确 PID 发送 SIGTERM，并确认 8787 释放；这不是正常窗口关闭或“停止并退出”点击验收。本轮未执行真实 Design、ComfyUI 或云端链路。运行环境仍是同一台构建机，不是干净 Mac/VM，不能证明全新系统、隔离下载 quarantine、Gatekeeper 首次打开或无既有系统依赖条件下的部署；正式签名、公证和净机验收继续保留在开发计划。

#### 同步 SQLite 调用的事件循环阻塞评估（2026-12-03）

- 评估对象为 `TaskStore` 的单连接与 `RLock`：async 路由和事件循环上的 `process_task` 直接调用同步方法；写入事务只包含短 SQL，`complete()` 持锁期间仅逐个本地输出文件改名，文件删除在锁外执行。生产并发受 `server.max_active_tasks=3` 限制。
- 使用临时基准脚本（未纳入仓库）在 Windows Python 3.12 下测得：300 条任务库、3 个持续写入线程、健康检查 1 次/秒、任务提交 1 次/0.5 秒、状态查询每 0.25 秒 ×4，运行 5 秒；健康处理耗时中位数 `0.31 ms`、p99 `5.29 ms`（n=6），任务提交中位数 `0.10 ms`、p99 `0.26 ms`（n=11），状态查询中位数 `0.016 ms`、p99 `3.62 ms`（n=83）。事件循环 5 ms 定时器偏差中位数 `10.7 ms`，由 Windows 定时器粒度（约 15.6 ms）主导，不能作为亚毫秒阻塞证据。
- 额外压力场景（3 个无间隔写入线程加 12 个紧循环客户端，超过生产并发上限）下，状态查询 p99 `37 ms`、最大 `147 ms`，健康处理最大 `14.6 ms`。说明 GIL 饱和时会出现数十至百毫秒延迟，但该负载不可由当前配置的生产流量产生。
- 结论：未发现可由当前生产路径复现的事件循环阻塞，**不实施**将查询和状态更新整体下沉线程，保持现有同步调用、单连接和短事务，不增加异步包装或额外抽象。证据边界为合成基准、Windows 本机且未采集真实 Design 流量；若后续在慢速存储或高并发实测中出现阻塞，再针对具体持锁段评估。

## 未验证

截至 2026-12-08，当前清单只记录本机使用仍未通过或尚未核验的功能；Windows 4.0.20、macOS 4.0.19 的既有验收以及 macOS 4.0.20 的离线适配、真实补丁/启动/恢复、一次 GUI 图片链路和受控跨 Build 复核分别记录，正式发布签名/公证和干净机器部署尚未完成。以下项目不得由源码测试、静态检查、offscreen 测试或当前机器上的隔离运行替代：

- 回环请求防护尚未在真实 MiniMax Design、真实浏览器恶意页面或 DNS rebinding 环境中实测；ASGI 和 Uvicorn 结果只覆盖实际构造的 Host/Origin 与 API 场景。
- Windows 4.0.20 尚未通过打包 GUI 启动、真实 Design 请求/生成及客户端退出恢复；此前只完成真实安装文件的临时补丁与恢复、自动化测试和包重建。2026-12-08 的多版本档案、同步检测、启动记录升级阻断和备份目录变更尚未在真实 Windows 环境运行；Windows 适配器仅在 macOS 上通过临时目录和平台 mock 完成单元测试，未进行真实安装复核或原生目录打开验证。
- Windows 包重建、`--proxy-child` 健康检查和完整 GUI 自动启动子代理冒烟已有历史证据；macOS 隔离候选已重建并完成 4.0.19 真实 Design 补丁、启动、恢复及同机独立环境启动冒烟，但 Windows 正式发布签名/安装包、macOS Developer ID 签名与公证，以及干净 Windows/macOS 机器或 VM 启动仍未核验。macOS 4.0.20.178 只完成一次源码控制台中的本地 H3 Image 1K 文生图，其他生成类型、视频/音频、批量任务及打包控制台内的真实 GUI 链路未在本轮核验。
- 2026-12-08 已在 macOS 对多版本档案、设置页导入与目录管理、本地条目移除、哈希隔离备份、同步检测层、启动记录升级阻断、备份目录及全量源码执行 342 项自动化测试，但未重建包。尚未核验迁移后的 4.0.18/4.0.19 多哈希变体、设置页导入/删除的真实原生操作，以及 Windows 新功能的真实客户端回归。导入、删除及 QML 自动化用例使用临时文件、mock 和 offscreen/software 平台，Windows 适配器仍为 macOS 上的模拟测试。
- 真实 4.0.19（或更早版本）安装升级到 4.0.20、自然产生的旧 `pending_restore` 记录及升级后的自动调和/提示仍未核验。受控修改旧 Build 记录和模拟旧期望身份只覆盖持久化、提示、幂等、同 Build 对照及真实当前安装的执行前阻断，不等于真实跨 Build 升级；也未验证其他旧版本安装包。
- 托管代理日志流关闭后的 ASGI 异常根因尚未定位；现有业务成功证据不代表该日志稳定性问题已修复，排查与验收要求见 DEVELOPMENT_PLAN。

历史 macOS 包和真实客户端证据属于各节标明的 4.0.19 及历史 revision，4.0.19 源码证据对应 `02572ca`，4.0.20 适配及真实回归对应该 revision 之上的未提交工作区；真实 Design 客户端链路与真实生成的通过记录仅对应各节标明的版本、次数和环境。

模型效果、未接入能力、官方云端服务、外部服务自然出现的故障响应、其他客户端版本、未来客户端升级后的重新适配，以及压力、长稳和组合穷举仍不列为当前功能验收必验项；相应支持边界和证据限制见 README 及上文，不写成已经通过。
