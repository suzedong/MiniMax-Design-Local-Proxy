# MiniMax Design 本地代理程序说明

> **适用范围**：当前目录中的 FastAPI 本地代理程序。
> **核对日期**：2026-11-29。
> **官方模板索引**：见 [_ref_官方模板/官方模板基准库总览.md](_ref_官方模板/官方模板基准库总览.md)；本文不重复模板清单。

## 一、程序职责

本程序默认监听 `127.0.0.1:8787`，作为 MiniMax Design 与官方云端、局域网 ComfyUI 之间的反向代理：

```text
MiniMax Design
  │
  ├─ 命中已接管的图像 / 视频生成路由
  │    → FastAPI 创建本地任务
  │    → 按 config.yaml 选择官方 API Format 工作流
  │    → 写入 prompt、比例、时长、seed 等绑定值
  │    → 按实例活动任务数选择 ComfyUI 实例（平局轮询），同一任务固定实例
  │    → 通过 /object_info 预检所选模板的节点和模型
  │    → 续片提取末帧并上传所需首帧 / 参考图片 / 控制视频
  │    → POST ComfyUI /prompt
  │    → 轮询 /history/{prompt_id}
  │    → 将 /view 输出流式下载到 generated_files/
  │
  └─ 其他请求
       → 转发到 https://design.minimax.cn
```

节点和模型预检、模拟协议回归不等于真实生成已经验收。H3 enhancement 等未接管请求仍会透传云端。

## 二、文件职责

| 文件 | 职责 |
| --- | --- |
| `proxy.py` | FastAPI 路由、官方云端转发、本地任务调度与文件下载 |
| `workflows.py` | 读取配置、选择模板、转换输入并写入节点绑定 |
| `comfy.py` | 三实例负载选择与活动计数、图片/控制视频上传、续片末帧提取、执行与输出下载 |
| `tasks.py` | SQLite 任务状态、活动请求指纹和本地输出文件索引 |
| `config.yaml` | ComfyUI、云端、监听地址、存储目录和工作流绑定配置 |
| `_ref_官方模板/H3/API/` | 当前生产配置直接读取的官方 H3 API Format JSON，不修改参考件 |
| `workflows/` | 早期 Wan/SD 示例，当前生产配置不再引用 |
| `start_proxy.ps1` | 创建虚拟环境、安装依赖并启动代理 |
| `proxy_client.py` | Tkinter 桌面控制台：启动/停止代理，显示运行状态、运行事件及筛选后的关键请求/ComfyUI/错误日志 |
| `start_design.ps1` | 应用内部网关本地地址兼容修改、设置网关环境变量并启动 MiniMax Design |
| `generated_files/` | 本地生成结果保存目录 |
| `proxy_state.sqlite3` | 任务、ComfyUI 提交信息和文件索引的持久化数据库 |

当前程序不使用 `resources/comfyui/workflows/manifest.json`，也没有 Electron 主进程工作流 loader；`config.yaml` 是工作流选择依据。

## 三、请求接管规则

| 请求 | 当前处理 |
| --- | --- |
| `POST /api/v1/video/minimax-v3/generate` | 本地接管，按请求内容选择 H3 T2V、I2V、R2V、多帧或控制视频模板 |
| `POST /api/v1/video/minimax-v3/continuation/generate` | 本地接管；先从 `video_url` 提取末帧，再使用官方续片模板 |
| `GET /api/v1/video/minimax-v3/tasks/{task_id}` | 本地存在该任务时返回本地状态；否则转发云端 |
| `GET /api/v1/video/minimax/files/{file_id}` | 本地存在该文件时返回本代理下载地址；否则转发云端 |
| `POST /api/v2/image/{provider}/generate` | `minimax`、`openai`、`qwen`、`seedream` 本地接管；`seedream` 的图层拆分模型请求透传云端；其余 provider 转发云端 |
| `GET /api/v2/image/{provider}/tasks/{task_id}` | 任务存在且 kind、provider 均匹配时返回本地状态；否则转发云端 |
| `GET /__proxy/files/{file_id}` | 返回本地文件；文件或持久化文件记录不存在时返回 404 |
| `GET /__proxy/health` | 返回配置地址、代理进程信息、持久化/活动任务数、指标计数及预检缓存摘要；不主动访问 ComfyUI |
| `GET /__proxy/tasks?limit=N` | 只读返回最近任务摘要，默认 10 条、上限 50 条；不触发 ComfyUI 请求 |
| 其他路径 | 通过兜底路由转发官方云端 |

`minimax` 是 H3 Image 路由；`openai`、`qwen`、`seedream` 是兼容接管路由，除 `seedream` 图层拆分模型透传外，当前同样映射到 H3 Image 官方模板，不能根据 URL 推断云端原始模型。

### 3.1 MiniMax Design 4.0.18 图片工具路由调研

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

- 重绘的原图已占一个参考图输入；若再附加一张参考图，总计两张，会超过当前 H3 Image Edit 的恰好一张限制并失败。
- 客户端包内还并存旧 `/api/edit/*-banana` 调用代码，但不属于本次截图对应的 V3 主链，不能与上述当前路由混为一谈。
- MiniMax Design 文生图提供 `1K`、`2K`、`4K`，Image Edit 相关工具提供 `1K`、`2K`，均不区分大小写；具体节点映射见第五节。

## 四、当前工作流

### 4.1 实际模板

| 配置项 | 执行文件 | 用途 |
| --- | --- | --- |
| `video.default.text_to_video` | `api_video_minimax_h3_t2v.json` | 文生视频 |
| `video.default.image_to_video` | `api_video_minimax_h3_i2v.json` | 首帧图生视频 |
| `video.default.reference_to_video` | `api_video_minimax_h3_r2v.json` | 1–2 张参考图生视频；单图时移除第二参考输入 |
| `video.default.multiframe_reference` | `api_video_minimax_h3_multiframe_reference.json` | 官方多时间点模板，固定 4 张参考图 |
| `video.default.control_video` | `api_video_minimax_h3_fun_controlnet_union.json` | 单个控制视频 |
| `video.continuation` | `api_video_minimax_h3_i2v_continuation.json` | 提取源视频末帧后续片 |
| `image.default.t2i` | `api_image_minimax_h3_image_t2i.json` | H3 Image 文生图 |
| `image.default.edit` | `api_image_minimax_h3_image_edit.json` | H3 Image 单参考图编辑 |

以上文件均位于 `_ref_官方模板/H3/API/`。三个实例优先选择活动任务最少的实例，负载相同时按 `8000 → 8001 → 8002 → 8000` 轮询；上传、提交、历史和结果下载始终使用同一实例。预检失败时会在任何上传和提交之前依次尝试其余实例，全部未通过才终止任务；提交后不做故障转移。

启动时为三个实例并行执行全部生产模板的后台预检，不阻塞云端透传和已提交任务恢复。任务选定实例后，必须在续片末帧提取、任何上传及 `/prompt` 前等待所选模板预检；预检失败时按轮询顺序尝试其余实例，全部未通过才终止当前任务，提交后不换实例。同一实例的并发检查共享一次 `/object_info` 请求，成功结果按 `comfyui.preflight_cache_seconds` 缓存（默认 300 秒），失败结果不作为成功缓存复用；失败退避按 `comfyui.preflight_failure_cache_seconds`（默认 10 秒）只作用于整实例预检失败（如 `/object_info` 不可达）或该模板自身失败，同实例其它已通过模板仍按成功缓存正常使用，缓存过期后会重新确认，不会被无关模板的失败连带拒绝。预检过程内部异常（如模板读取或兼容性计算失败）会统一记录为 `failed` 并返回明确错误，不会让实例状态停留在 `checking`。恢复任务不重新预检，也不会重新 POST。

### 4.2 选择规则

```text
kind=video，provider=minimax_v3
  ├─ 含 reference_videos
  │    → control_video（不支持同时提供首帧或参考图片）
  ├─ 含 1–2 张参考图
  │    → reference_to_video（不支持同时提供 first_frame_image）
  ├─ 含超过 2 张参考图
  │    → multiframe_reference（实际要求恰好 4 张）
  ├─ 含 first_frame_image
  │    → image_to_video
  └─ 其他
       → text_to_video

kind=video，provider=continuation
  → continuation

kind=image，provider=minimax / openai / qwen / seedream
  ├─ 含参考图 → edit（恰好 1 张）
  └─ 无参考图 → t2i
```

## 五、输入与节点绑定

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
| `reference_images` | 支持 `image_paths`、`image_urls`、`images`、`reference_image_urls`、`image` 别名，按模板限制数量 |
| `reference_videos` | 上传到选中实例并写入控制视频节点，当前配置支持 1 个 |
| `reference_audios` | 当前版本明确拒绝，本地任务失败 |

图片和控制视频来源支持 HTTP(S) URL、data URL，或包含 `url` / `download_url` 的对象；不支持直接填写本机文件路径，`asset://` 引用也尚不支持。

绑定路径格式为 `节点ID.inputs.字段`。字段名本身可以包含点号，例如 `136.inputs.ref_images.ref_image_0` 对应字面量输入键 `ref_images.ref_image_0`。节点不存在时会在渲染阶段报错；未配置绑定的请求字段不会自动写入节点。

执行模板必须为 ComfyUI **API Format**：节点 ID 位于顶层，节点包含 `class_type` 与 `inputs`。UI Format 不能直接作为执行模板。

## 六、启动与运行边界

### 6.1 启动顺序

```powershell
# 1. 启动代理；缺少 .venv 时会创建环境，每次都会核对依赖
.\start_proxy.ps1

# 已有 .venv 时，也可改用桌面控制台启动，或接管现有代理的监控与停止
.\.venv\Scripts\pythonw.exe .\proxy_client.py

# 2. 完全退出 MiniMax Design（含托盘），再在另一个 PowerShell 窗口运行
.\start_design.ps1
```

控制台状态分两行：第一行显示运行状态、代理地址、持久化任务数与活动任务数；第二行显示各实例、实例负载、预检通过/检查中/失败摘要和进程内指标（完成、失败、拒绝）。下方“最近任务”表格显示最近 8 条任务的时间、类型、提供方、状态与错误摘要，失败标红、成功标绿。运行日志区显示运行事件和筛选后的关键请求、ComfyUI、错误日志，并在指标变化时写出一行汇总（接收、复用、拒绝及请求体超限、完成、失败、实例切换）；预检详细错误进入运行日志，健康检查、任务轮询及普通 HTTP 请求默认隐藏。健康请求、进程/端口检查、启停等待和日志读取由 daemon worker 执行，Tk 主线程只通过 `after()` 消费队列并更新控件；按钮忙碌时禁止重复操作，过期动作和刷新结果会被丢弃。连续两次健康失败才显示离线，单次闪断保留上一状态。

由控制台启动的代理会将完整 stdout/stderr 写入 `%TEMP%\minimax_h3_proxy.stdout.log` 和 `%TEMP%\minimax_h3_proxy.stderr.log`，控制台事件写入 `%TEMP%\minimax_h3_proxy.client.log`；接管外部启动的代理时，不保证能读取该进程的实时日志。关闭控制台只取消界面调度并销毁窗口，不等待 worker、也不停止代理；“停止代理”可停止由当前控制台启动的进程树，也可停止当前监听 8787 端口的已接管代理。

`start_design.ps1` 启动前先请求 `{proxy}/__proxy/health`，代理未就绪时直接报错并提示先启动代理；随后将 `CLOUD_GATEWAY_BASE_URL` 和 `HILO_LOCAL_CLOUD_GATEWAY_BASE_URL` 设为 `http://127.0.0.1:8787`。MiniMax Design 已运行时脚本会提示先退出，否则环境变量不会生效。补丁首次写入前把 `resources/gateway/dist/main.js` 备份为 `main.js.bak`，写入后回读校验；已打过补丁时跳过，代码特征不匹配时停止；`.\start_design.ps1 -Restore` 可从备份恢复原始文件（同样要求 Design 已退出）。启动记录包含 PID、高精度 UTC `started_at` 和 `proxy_url`；控制台只有同时匹配 PID 与进程启动时间才确认接管配置，缺少启动时间或 PID 被复用时均不会误判。

当前 MiniMax Design 4.0.18 主进程会把内部网关子进程的 `CLOUD_GATEWAY_BASE_URL` 覆盖为官方地址。启动脚本因此会在 `resources/gateway/dist/main.js` 检查已知配置代码，并增加优先级更高的可选变量 `HILO_LOCAL_CLOUD_GATEWAY_BASE_URL`；正常启动且不设置该变量时仍使用原逻辑。客户端升级后若代码特征不匹配，脚本会停止而不会猜测替换位置，需重新核对兼容修改。

### 6.2 任务与产物

- 任务 ID 形如 `comfy_<uuid>`，ComfyUI 的 `prompt_id` 保存为 `provider_task_id`。
- `config.yaml` 的 `comfyui.base_urls` 每项必须是 `http://` 或 `https://` 地址；启动构造实例池时即校验，非法配置直接报错，不会拖到预检或首个任务才暴露。
- 图像任务返回全部识别到的图片 URL；视频任务只返回第一个识别到的视频文件。
- 结果下载只接受 `type=output` 的输出；`type=input` 和 `type=temp`（如 `PreviewImage` 预览）会被跳过，不再下载后再删除。
- `/view` 输出按块流式写入 `generated_files/` 内唯一的同卷 `.*.part` 临时文件，不整读响应；完成时先原子改名为以本地 `file_id` 命名的 `comfy_file_*`，再于同一 SQLite 事务登记文件和成功状态。下载失败、取消、未选中的视频输出或事务失败会清理本次临时/已改名文件，重复完成保持原 `file_id` 并清理重复临时文件。
- 官方云端透传响应使用 `StreamingResponse` 分块返回，结束、异常或客户端断开时关闭 upstream；流式中途失败不会再伪造成新的 502 响应。
- 任务状态、固定实例、`prompt_id` 和文件索引保存在 `proxy_state.sqlite3`；不保存完整请求 payload，避免重复存储大型 data URL。成功任务的文件映射在代理重启后仍可查询和下载。
- 每个本地任务以 `client_id=task_id` 提交 ComfyUI。`POST /prompt` 超时、响应中断、HTTP 5xx 或响应无效时只通过 `/queue`、`/history` 做限时只读对账，不盲目重投；默认窗口为 30 秒，未命中会失败并提示确认后重新生成。
- 重启后，已有 `prompt_id` 的 `running` 任务只在原实例续查 history 并下载结果，续查前先用 `_prompt_exists_with_grace` 确认该 prompt 仍在 `/queue` 或 `/history`；网络类错误在 `comfyui.poll_error_grace_seconds` 内重试，确认不存在才快速失败而不是等待超时；`submitting/unknown` 任务只读对账，均不会重新 POST。仍在 `pending` 的提交前任务因未保存完整 payload 而明确失败，不自动生成。
- 任务运行期间轮询 `/history` 和 `/queue` 时，短暂网络或 HTTP 失败不会立即判定任务失败：在 `comfyui.poll_error_grace_seconds`（默认 60 秒）内持续重试，恢复后继续轮询并记录恢复日志，超过宽限才以明确错误失败。若任务既不在 `/queue` 也不在 `/history` 持续 `comfyui.missing_prompt_seconds`（默认 30 秒），视为已被取消或实例重启，任务快速失败并提示确认后重新生成，不再等到 `max_wait_seconds`。
- 等待超时（`comfyui.max_wait_seconds`）时，代理会在报错前尽力对 `/queue` 发送 `{"delete": [prompt_id]}`，只移除仍在待执行的同一 prompt，不会中断运行中的任务，也不影响同实例其它任务；删除失败只记录警告，超时错误仍按原样返回。
- 恢复或提交后对账调用 `find_prompt_id` 时，每轮都查 `/queue`，全量 `/history` 只在首轮和之后每 3 轮查询一次，降低 history 较大时多实例轮询的开销；命中仍需 `client_id` 匹配。
- 恢复与对账的每次 `/queue`、`/history` 探测使用 `comfyui.reconcile_timeout_seconds`（默认 10 秒）作为单次请求超时，避免某个离线实例以 120 秒的单请求超时拖住 30 秒对账窗口；提交工作流和结果下载仍使用 `request_timeout_seconds`。
- `GET /__proxy/tasks?limit=N` 只读返回最近任务摘要（时间、类型、提供方、状态、错误、文件数），默认 10 条、上限 50 条；控制台每次刷新请求 8 条，在“最近任务”表格展示，按任务快照去重，未变化时不重建。
- 状态为 `pending/submitting/running/unknown` 时，相同规范化请求复用原任务；`success/failed` 后指纹释放，相同提示词可以再次生成。列表顺序、URL、data URL 和显式 seed 均参与指纹，云端透传请求不去重。
- 活动任务数量受 `server.max_active_tasks`（默认 `0`，即不限制）约束：`get_or_create` 在同一 `BEGIN IMMEDIATE` 事务内先按指纹复用已有活动任务，未命中且活动数已达到上限时不再插入，`schedule_generation` 返回 HTTP 503 与 `base_resp.status_code=503`，不创建任务也不占用后台执行；同指纹请求仍可复用，不受上限拒绝。
- 启动时若 `storage.retention_days` 大于 `0`，在 SQLite 中删除 `updated_at` 早于保留期的 `success/failed` 任务，并逐个删除其输出文件；活动任务不受影响，文件记录随任务级联删除。启用后由后台按 `storage.retention_check_interval_seconds`（默认 3600 秒）周期执行，设为 `0` 时只在启动清理一次。
- 启动时总是清理输出目录中的 `.*.part` 临时文件；未被 SQLite 索引的 `comfy_file_*` 默认只统计并告警，只有设置 `storage.cleanup_orphan_files=true` 才会删除，避免误删启用 SQLite 前的历史产物。
- 输入图片/视频通过 HTTP(S) 下载时，网络错误或 5xx 会按 `comfyui.input_download_retries`（默认 2 次）和 `comfyui.input_download_retry_backoff_seconds`（默认 0.5 秒，线性退避）重试；4xx 立即失败不重试，成功后才计入任务累计资产。
- 实例选择按 `ComfyUIInstancePool` 记录的活动任务数升序，负载相同时沿用轮询起点顺序；任务在预检通过并写入固定实例后 `acquire`，`process_task` 与 `recover_task` 结束时 `release`。释放采用向下取整，重复释放不会让计数低于 0。
- 最长等待时间支持按任务类型覆盖：`comfyui.video_max_wait_seconds`（默认 3600）与 `comfyui.image_max_wait_seconds`（默认 900）；未配置的类型回落到 `comfyui.max_wait_seconds`。该值在创建客户端时写入 `max_wait_seconds`，恢复任务也按其 `kind` 生效。
- 首次启用 SQLite 前的旧内存任务和文件映射无法自动迁移；只有启用后的新记录支持上述恢复。
- `/__proxy/health` 只读配置、进程/任务计数和内存预检缓存，不因健康请求触发 `/object_info`，并返回生效的请求体、活动任务、图片、视频、累计资产和输出限额摘要、各实例当前活动任务数 `instances`，以及进程内指标计数 `metrics`（`accepted`、`reused`、`rejected`、`request_rejected`、`completed`、`failed`、`instance_switches`）。`completed`/`failed` 在任务结束时按最终状态各计一次，重启恢复任务完成或失败同样计入。其中 `passed` 仅表示节点与字面量模型的静态兼容性预检通过，不是显存、权重加载或真实生成就绪证明。
- 任务标记为 `success` 但没有任何可用输出文件时按失败处理：`_wait_and_complete` 在下载结果为空时抛出明确错误，视频/图片查询接口遇到历史空文件记录返回 `status=failed`，而不是因索引缺失返回 500。

### 6.3 请求体与输入资产限制

| 配置项 | 默认值 | 限制对象 |
| --- | --- | --- |
| `server.max_request_body_bytes` | `268435456`（256 MiB） | 每个进入代理的 HTTP 请求体 |
| `comfyui.max_image_bytes` | `33554432`（32 MiB） | 单张输入图片，含续片提取的首帧 |
| `comfyui.max_video_bytes` | `134217728`（128 MiB） | 单个输入视频，含续片源视频 |
| `comfyui.max_total_asset_bytes` | `201326592`（192 MiB） | 单个本地任务全部输入图片、视频及续片首帧的解码后累计大小 |

- 请求体中间件同时检查声明的 `Content-Length` 和实际读取字节数，覆盖分块传输及声明长度不实的情况；超过限制时返回 HTTP 413，响应包含 `base_resp.status_code=413`，不会创建本地 SQLite 任务。恰好等于上限的请求体可通过。
- 图片和视频的 data URL 按 65,536 个 Base64 字符分块解码，HTTP(S) 资产使用流式读取，并同时检查声明长度和实际累计字节数；HTTP 错误详情最多读取 2,000 字节。各任务独立累计资产大小，比较均为 `>`，恰好等于单文件或累计上限时可通过。
- 输入资产超限时当前本地任务以明确错误进入 `failed`，超限资产不会上传，任务不会向 ComfyUI 发送 `/prompt`；不会自动重试或切换实例。累计限制在多个资产之间生效，不撤销此前已成功上传的资产。
- 续片源视频按视频限额读取一次，末帧由全局 `extract_last_frame(content)` 通过 FFmpeg stdin 从内存字节提取，不创建资产临时文件；源视频和随后上传的 PNG 首帧计入同一任务客户端的累计资产。控制视频继续使用现有 `/upload/image` multipart 协议，但通过独立的 `upload_video()` 应用视频限额。
- ComfyUI 输出按 `comfyui.max_output_bytes`（默认 `536870912`，即 512 MiB）逐个文件校验，同时检查声明长度和实际累计字节数；超限时任务失败并清理 `.part` 临时文件，不登记文件记录。
- 输入资产的 HTTP(S) 下载重试由 `comfyui.input_download_retries` 和 `comfyui.input_download_retry_backoff_seconds` 控制，属于下载容错而非大小限制；重试期间的半成品内容会被丢弃，只有最终成功的内容才计入累计资产。

## 七、接入或调整官方模板

官方模板清单及文件链接统一维护在 [官方模板基准库总览](_ref_官方模板/官方模板基准库总览.md)。调整当前程序时：

1. 不直接修改官方参考件；在 `config.yaml` 配置模板路径、provider、模式及真实节点绑定。
2. 核验目标 ComfyUI 的全部 `class_type`、UNet、CLIP、VAE、LoRA 和保存节点。
3. 使用代表性 payload 调用 `WorkflowManager.spec_for()` 与 `render()` 检查参数映射。
4. 先做模拟 `/prompt` 协议回归，再按需提交真实 ComfyUI 任务核验输出。
5. 新增路由或请求语义时同时修改代码与配置，不能只添加模板文件。

程序启动会自动执行后台 `object_info` 静态兼容性预检，并在每个新任务上传和提交前强制等待所选实例及模板通过检查；它不会主动加载权重或提交生成。JSON 可解析、节点存在和预检通过均不等于模板已完成真机验收。

## 八、核验记录

### 已核验

- 官方 H3 模板的 T2V、I2V、单/双图 R2V、四图多帧、控制视频、续片、H3 Image T2I/Edit 渲染与参数注入测试通过。
- H3 Image T2I 的 `1K`、`2K`、`4K` 和 Image Edit 的 `1K`、`2K`（含小写形式）均通过 `minimax`、`seedream` 路由渲染测试；T2I 写入节点 `14`，Edit 写入节点 `56`。
- 2026-11-29 图层拆分改为官方云端透传：模型 `seedream-5-layer-decompose`、`seedream-layer-decompose-small` 的大小写/下划线归一化透传测试通过；普通 Seedream 重绘、擦除仍创建本地任务。生产代理已重启加载该规则且健康检查正常；未提交真实云端图层拆分任务。
- 三实例轮询顺序、单图 R2V 第二输入裁剪，以及真实 FFmpeg 视频末帧提取测试通过。
- `10.203.3.52:8000`、`8001`、`8002` 的 `/object_info` 检查通过：所用 50 类节点均存在，模板引用的模型文件名均匹配。
- 使用生产配置和模拟 ComfyUI 完成视频、续片、H3 Image、图片编辑、任务轮询、文件下载、云端透传及连接错误回归。
- 2026-11-29 任务持久化与防重复提交的 12 项模拟回归通过：覆盖 SQLite 重启往返、文件下载、完成幂等、活动状态去重、终态释放、queue/history 对账、提交响应丢失后仅一次 POST、重启只续查、pending 中断处理、恢复协程取消、三类生成路由及云端透传；未消耗真实 GPU。
- 同日在旧代理任务数为 0、三个 ComfyUI 队列均为空时重启生产代理；新实例健康检查通过，`proxy_state.sqlite3` 完整性为 `ok`、WAL 已启用，启动日志无错误。此次部署未提交真实生成任务。
- 2026-11-29 本轮实例预检、流式下载与控制台改动完成 25 项 `unittest` 回归及全部改动 Python 文件的 `py_compile`：新增节点/模型缺失、动态 schema、单飞与 TTL、预检顺序、无故障转移、云端流式传输、分块下载、取消/失败清理、完成幂等、SQLite 回滚，以及控制台健康闪断、重复操作、乱序事件、旧退新启、PID 复用和日志截断测试；未消耗真实 GPU。
- 2026-11-29 在代理活动任务为 0、三个 ComfyUI 队列均为空时，使用真实 Tk 控制台完成旧代理接管、停止和新代理启动。三个实例各 8 个生产模板的真实 `/object_info` 预检均为 `passed`，健康接口返回进程 PID、启动时间、活动任务数及预检摘要；关窗后代理 PID 保持不变。重启后 SQLite 完整性为 `ok`、WAL 为 `wal`，三个队列仍为空，启动日志无错误，`generated_files/` 无 `.part` 残留；此次部署未提交真实生成任务。
- 使用生产配置实际启动本地代理成功，`/__proxy/health` 返回三个配置实例和官方云端地址。
- 2026-11-29 真实生成通过：三个实例按 `8000 → 8001 → 8002` 各完成一张 1024×1024 H3 Image T2I，图片内容符合提示，代理下载与本地文件一致且 FFmpeg 解码通过。
- 随后在 `8000` 完成一条真实 H3 T2V：约 1.63 秒、864×480、24 fps，包含 H.264 视频和 AAC 音频；完整解码、预览帧、任务查询和文件下载均通过。
- 使用真实 T2I 图片作为首帧，在 `8001` 完成 H3 I2V：约 1.63 秒、640×640、24 fps，保留首帧主体与场景并呈现闭眼动作；首帧上传、history 绑定、完整解码和下载均通过。
- 使用同一真实图片作为 `image_paths`，在 `8002` 完成 H3 Image Edit：输出 2048×2048 PNG，窗台成功改为白色大理石且主体与构图保持一致；参考图上传、history 绑定、解码和下载均通过。真实产物均保存在 `generated_files/`。
- 2026-11-29 使用真实 MiniMax Design 4.0.18 完成客户端端到端验证：通过 `start_design.ps1` 启动，在独立项目 `H3本地代理端到端验证-20261129` 的画布中选择 MiniMax H3 Image，以 `1:1、1k` 提交 T2I。内部网关请求进入本地代理，任务 `comfy_1af8611a47ae4fda8e492e6ed90a70dc` 固定由 `8000` 执行，ComfyUI `prompt_id=60497f5d-eca4-40a5-bf80-7bd640f7f7be`，history 中 `megapixels=1`、提示词与 `H3LOCAL1K-20261129` 标识匹配。
- 客户端成功收集并展示 1024×1024 图片，项目保存文件、代理下载与 `generated_files/comfy_file_a0a39745b9e944d7bedbd9cd2b6d3ea6.png` 的 SHA-256 均为 `c241299e6cde83d82a89ede2320dce01f152bcfd6353c95070956cb1d0f939c9`。真实客户端同时暴露了小写 `1k` 未识别的问题，归一化修复后已通过上述真实生成复测。
- 2026-11-29 使用 `proxy_client.py` 实际启动并监控代理，控制台同时显示运行事件、内存任务数与请求/ComfyUI 日志。随后在同一真实项目的新对话中仅选择 MiniMax H3，提交一次 `6 秒、16:9` 的 H3 T2V。任务 `comfy_c4c4f9fb6e9a41a9b02608a96175cff5` 固定由 `8000` 执行，ComfyUI `prompt_id=2f931cc7-4f43-42af-8ba0-9bc801b75a80`，history 中时长输入为 `6.0`、比例为 `16:9 (Widescreen)`、`fps=24`，生成状态为成功。
- 客户端成功收集并展示红色纸船视频。输出为 864×480、24 fps、158 帧，约 6.583 秒，包含 H.264 视频和 AAC 音频；实际帧数由官方模板的 17 帧对齐公式得到，并非严格 6.000 秒。客户端参数控件虽显示 `2k`，当时的 T2V 模板使用 `ResolutionSelector megapixels=0.4`，实际输出不是 2K。完整 FFmpeg 解码通过；项目资产、项目版本文件、代理下载与 `generated_files/comfy_file_8ea1c86c084a41b9a32d69ad61aa03eb.mp4` 的 SHA-256 均为 `0354da66b725c6866cc556fcf402d04a015e2b21d5330fa12676f94bff1de1d3`。

- 2026-11-29 请求体与输入资产限制改动完成全部 34 项 `unittest` 回归，以及 `proxy.py`、`comfy.py`、`workflows.py`、`tests/test_proxy_state.py` 的 `py_compile`。新增覆盖声明/分块/虚假长度与恰好边界、413 协议和零 SQLite 副作用、增量 data URL、单文件/累计资产限制、中断读取、控制视频上传、续片源视频与首帧共同计量，以及拒绝后零上传和零 `/prompt`；Seedream 图层拆分请求体重读与云端二进制流式透传保持通过。另用既有真实纸船 MP4 验证 FFmpeg 内存 stdin 末帧提取，得到 355,147 字节且签名有效的 PNG，未创建资产临时文件；模拟测试未消耗真实 GPU。
- 2026-11-29 在严格串行、每项前代理活动任务为 0 且三个 ComfyUI 队列均为空的条件下，使用唯一提示词和 seed 完成九项真实验收，未自动重试或切换实例：

| 模式 | 本地任务 | 实例 | 实际输出与关键 history 绑定 |
| --- | --- | --- | --- |
| R2V 单图 | `comfy_0c17c1bec5ed4fa697497ff5f04cc137` | `8000` | 1024×1024、39 帧、24 fps、约 1.63 秒；1 MP、1:1、1 秒，恰好 1 张参考图 |
| R2V 双图 | `comfy_1d94a568aa984d20b727f1b2bb1a63be` | `8001` | 1024×1024、39 帧、24 fps、约 1.63 秒；1 MP、1:1、1 秒，恰好 2 张参考图 |
| 控制视频 | `comfy_7014d6e827c348a0a41c162b77aa5273` | `8002` | 1024×1024、39 帧、24 fps、约 1.63 秒；1 MP、1:1、1 秒，绑定控制视频且无参考图片输入 |
| 续片 | `comfy_cdfccbfe3e7e421b938a1dd5476f421a` | `8001` | 864×480、39 帧、24 fps、约 1.63 秒；源视频末帧自动提取并绑定为首帧 |
| Image Edit `1K` | `comfy_938b365915f2443f9b80ce1574a1d7e2` | `8002` | 1024×1024 PNG；`megapixels=1`，恰好 1 张参考图 |
| Image Edit `2K` | `comfy_bf76a7e6a7eb459b849e2375c2734dfe` | `8000` | 2048×2048 PNG；`megapixels=4`，恰好 1 张参考图 |
| Image T2I `2K` | `comfy_a4a5bdf26a6041caaf928dc2329a9d10` | `8001` | 2048×2048 PNG；`megapixels=4`、1:1 |
| 四图多帧 | `comfy_fc30672c050141b48196d6c0a4da4dce` | `8002` | 1024×1024、124 帧、24 fps、约 5.17 秒；1 MP、1:1、5 秒，恰好 4 张参考图 |
| Image T2I `4K` | `comfy_ecaabab1f541433cb3a629f7213fa59e` | `8000` | 4096×4096 PNG；`megapixels=16`、1:1 |

  上述九项均通过提示词/seed、history 绑定、任务查询、代理下载与本地文件 SHA-256 一致性及完整解码检查；视频首/中/末帧和图片内容均已人工查看，主体、构图及要求的动作或编辑效果符合对应用例。真实产物均保存在 `generated_files/`。
- 2026-11-29 请求体与资产限制部署使用真实 Tk 控制台完成旧代理停止和新代理启动，PID 从 `34980` 变为 `37172`；部署前活动任务为 0、三个队列均为空。启动后三个实例各 8 个生产模板的真实 `/object_info` 预检均为 `passed`，健康接口返回 `console_owned=true`，启动日志无错误。
- 部署后完成两项严格串行的真实短回归。R2V 单图任务 `comfy_1cf6793a329641829e2123e9d9b7fdab` 的 `prompt_id=85612ec0-1cef-4b3b-896e-3847b4c3e971`，由 `8000` 执行，输出 `comfy_file_fcc408fb59984df4b226020aae8a8a96.mp4`，SHA-256 为 `39974e6bbfa157ce1d99b2a55efbaaa0b7a27ecfd7022cfedec10a8f28d27f36`；1024×1024、39 帧、24 fps、约 1.63 秒，history 确认提示词、seed、1 MP、1:1、1 秒和单参考图，橘猫、红围巾及雪景窗台保持一致并有明确转头动作。控制视频任务 `comfy_f78206b50ef24463a55fb813f9d91b73` 的 `prompt_id=7f8c84de-4152-489f-9592-e192bfc3b95a`，由 `8001` 执行，输出 `comfy_file_a6b2a2b29d724f71accf743920cec0a0.mp4`，SHA-256 为 `0bd0f1cf53aeca57edbe887664b1a8e10f25d53c26af138be58cb5ebb616ba1e`；规格相同，history 确认 seed `930012`、1 MP、1:1、1 秒和控制视频上传，红色纸船主体保持稳定并呈现视角变化与水波运动。两项均通过完整 FFmpeg 解码、SQLite 记录、代理下载和本地 SHA-256 复核。
- 两项短回归结束后再次检查：代理 PID 保持 `37172`，活动任务为 0，三个 ComfyUI 队列均为空，SQLite 完整性为 `ok`、WAL 为 `wal`，当前 stdout/stderr 未发现错误，`generated_files/` 无 `.part` 残留。
- 2026-11-30 完成两项可靠性改进并通过 36 项 `unittest` 及 `py_compile`：预检失败时按同一轮询顺序改用其余实例，全部未通过才失败，切换只发生在任何上传和 `/prompt` 之前，提交后仍不做故障转移；结果下载新增 `comfyui.max_output_bytes` 逐文件上限，声明长度或实际累计超限时失败并清理临时文件。新增实例切换、全部实例失败和输出声明/实际/恰好边界用例，原有预检与下载用例保持通过；未提交真实生成任务。
- 2026-11-30 继续完成后三项可靠性/可观测改动并通过 38 项 `unittest` 及 `py_compile`：重启恢复 `running` 任务先查 `/queue` 与 `/history/{prompt_id}`，不存在则立即失败而不是等满 `max_wait_seconds`；预检失败状态按 `comfyui.preflight_failure_cache_seconds`（默认 10 秒）退避，期间不重复请求 `/object_info`；`/__proxy/health` 新增五类生效限额摘要，413 响应带 `Connection: close`。新增恢复快速失败、失败退避和健康限额/413 头断言；未提交真实生成任务。
- 2026-11-30 将上述 38 项改动部署到生产代理：部署前活动任务为 0、三个队列为空，使用真实 Tk 控制台接管并重启，PID 从 `37172` 变为 `35732`，`console_owned=true`；新实例健康接口返回五项 `limits`（请求体 256 MiB、单图 32 MiB、视频 128 MiB、累计资产 192 MiB、输出 512 MiB），三实例各 8 个生产模板的真实 `/object_info` 预检均为 `passed`。
- 部署后完成一次严格串行的真实 R2V 单图短回归：唯一提示词标识 `H3OPT-REL-20261130-A`、seed `940001`，本地任务 `comfy_f5dabcb9db79490fbc6f8e5fcfaec065` 的 `prompt_id=4b3c2a9c-8a15-4127-9bbd-8a3b7589a00b`，由 `8000` 执行，输出 `comfy_file_23cdb5be5e824d579b76772d882319d9.mp4`，SHA-256 为 `5a82d4d329d0044ccc47af26eb3b9547065e22d5cc34721b5af194f0cd368c4f`；1024×1024、39 帧、24 fps、约 1.63 秒，history 确认 1 MP、`1:1 (Square)`、1 秒、fps 24 和恰好 1 张参考图，提示词与 seed 绑定正确。完整 FFmpeg 解码、代理下载与本地 SHA-256 复核通过；抽帧显示橘猫、红围巾和雪景窗台主体与构图稳定，末帧有明确转头动作，仅参考图木牌文字 `H3LOCAL1K-20261129` 在生成末帧漂移为 `H3LOCAL1K-20261130`，属模型牌面文字轻微漂移，不影响主体一致性。
- 回归后复核：代理 PID 保持 `35732`，活动任务为 0，三个 ComfyUI 队列均为空，SQLite 完整性为 `ok`、WAL 为 `wal`，stdout/stderr 未发现 ERROR/CRITICAL/Traceback，`generated_files/` 无 `.part` 残留。
- 2026-11-30 完成轮询容错与存活检测改动并通过 42 项 `unittest` 及 `py_compile`：任务轮询期间 `/history` 或 `/queue` 的短暂失败在 `comfyui.poll_error_grace_seconds`（默认 60 秒）内持续重试，恢复后继续并记录恢复日志；任务既不在队列也不在历史持续 `comfyui.missing_prompt_seconds`（默认 30 秒）时快速失败，避免 ComfyUI 被取消或重启后空等 `max_wait_seconds`。新增瞬时错误恢复、持续错误宽限失败、任务消失快速失败和队列存在时继续轮询四类用例，原有 38 项保持通过；`prompt_exists` 复用 `_prompt_in_queue`，行为不变。
- 2026-11-30 将轮询容错改动部署到生产代理：部署前活动任务为 0、三个队列为空，真实 Tk 控制台重启后 PID 从 `35732` 变为 `30632`，`console_owned=true`，健康接口限额摘要与三实例各 8 模板预检均正常。
- 部署后完成一次严格串行的真实 R2V 单图短回归：唯一提示词标识 `H3OPT-POLL-20261130-B`、seed `940002`，本地任务 `comfy_cb3b06c3db4d4f748181512e4f4f185f` 的 `prompt_id=e88328ba-abdf-44d0-a69b-9ba24ff1c4be`，由 `8000` 执行，输出 `comfy_file_c991d5edb6184fe38f372a66fbd6ad7a.mp4`，SHA-256 为 `09814964240aac564747d1222929829919dc4a18207aa0a4fb4912925e0957b6`；1024×1024、39 帧、24 fps、约 1.63 秒，history 确认 1 MP、`1:1 (Square)`、1 秒、fps 24 和恰好 1 张参考图，提示词与 seed 绑定正确。完整 FFmpeg 解码、代理下载与本地 SHA-256 复核通过；抽帧显示橘猫、红围巾和雪景窗台主体稳定，末帧有明确转头动作，木牌文字与参考图一致。
- 回归后复核：代理 PID 保持 `30632`，活动任务为 0，三个 ComfyUI 队列均为空，SQLite 完整性为 `ok`、WAL 为 `wal`，stdout/stderr 未发现 ERROR/CRITICAL/Traceback，`generated_files/` 无 `.part` 残留。
- 2026-11-30 完成三项加固并通过 45 项 `unittest` 及 `py_compile`：结果下载只接受 `type=output`，跳过 `type=input` 与 `type=temp` 预览（控制视频模板含 `PreviewImage`，此前会多余下载一张临时图）；预检内部异常统一记为 `failed`，避免实例状态停留在 `checking`；视频任务查询增加 `kind=video` 校验，与图片查询语义一致。新增临时预览过滤、预检内部错误、非视频任务透传三类用例，原有 42 项保持通过。
- 2026-11-30 将上述加固部署到生产代理：部署前活动任务为 0、三个队列为空，真实 Tk 控制台重启后 PID 从 `30632` 变为 `26132`，`console_owned=true`，限额摘要与三实例各 8 模板预检正常。
- 部署后完成一次严格串行的真实控制视频短回归：唯一提示词标识 `H3OPT-P1-20261130-C`、seed `940003`，本地任务 `comfy_75bf54744f5046b08cf61d111bd9144f` 的 `prompt_id=b07a4008-65f4-4daf-8e53-15e1bb5e3a68`，由 `8000` 执行，输出 `comfy_file_7852e78282cf4232991a677a7ac7082e.mp4`，SHA-256 为 `27644981dbdcffd0d7bc49ad14249fae94e2d1c45246e9918475209a6c7cba6a`；1024×1024、39 帧、24 fps、约 1.63 秒，history 确认 1 MP、`1:1 (Square)`、1 秒、fps 24 和控制视频绑定，提示词与 seed 正确。仅登记 1 个 MP4 输出，预览图未下载或入库；完整解码、代理下载与本地 SHA-256 复核通过，抽帧显示红色纸船主体稳定、水面波纹自然。
- 回归后复核：代理 PID 保持 `26132`，活动任务为 0，三个 ComfyUI 队列均为空，SQLite 完整性为 `ok`、WAL 为 `wal`，stdout/stderr 未发现 ERROR/CRITICAL/Traceback，`generated_files/` 无 `.part` 残留。
- 2026-11-30 完成 P2 三项（任务准入控制、保留清理策略、输入下载重试）并通过 49 项 `unittest` 及 `py_compile`：`server.max_active_tasks` 达到上限时拒绝新指纹并返回 503、同指纹仍复用；`storage.retention_days` 启动时清理终态任务及其输出文件、活动任务保留；HTTP(S) 输入下载对网络错误与 5xx 线性退避重试、4xx 不重试，成功后才计入累计资产。新增准入上限与复用、保留清理、瞬时失败重试和 4xx 不重试四类用例，原有 45 项保持通过。
- 2026-11-30 将 P2 改动部署到生产代理：部署前活动任务为 0、三个队列为空，真实 Tk 控制台重启后 PID 从 `26132` 变为 `36096`，`console_owned=true`，健康接口 `limits` 新增 `max_active_tasks: 0`，其余限额与三实例各 8 模板预检均正常。
- 部署后完成一次严格串行的真实 R2V 单图短回归：唯一提示词标识 `H3OPT-P2-20261130-D`、seed `940004`，本地任务 `comfy_af7a84e89edb441ba8c0b91bfbbc481e` 的 `prompt_id=fc7f96d0-0868-4cf6-93a0-4f3e4aab8648`，由 `8000` 执行，输出 `comfy_file_033b9851509943928e83bf00820bae44.mp4`，SHA-256 为 `f05f03fae21ff5b57939909f30fa0b43510f28575930b9d25a16857141943c92`；1024×1024、39 帧、24 fps、约 1.63 秒，history 确认 1 MP、`1:1 (Square)`、1 秒、fps 24 和恰好 1 张参考图，提示词与 seed 绑定正确。完整 FFmpeg 解码、代理下载与本地 SHA-256 复核通过；抽帧显示橘猫、红围巾和雪景窗台主体稳定，末帧有明确转头动作。
- 回归后复核：代理 PID 保持 `36096`，活动任务为 0，三个 ComfyUI 队列均为空，SQLite 完整性为 `ok`、WAL 为 `wal`，stdout/stderr 未发现 ERROR/CRITICAL/Traceback，`generated_files/` 无 `.part` 残留。
- 2026-11-30 完成 P1 三项（恢复宽限、启动清理、定时保留）并通过 52 项 `unittest` 及 `py_compile`：重启恢复 `running` 任务时 `prompt_exists` 的网络类错误在 `poll_error_grace_seconds` 内重试、确认缺失才失败；启动总是清理 `.part`，未登记 `comfy_file_*` 默认只统计告警；保留清理可按间隔在后台重复执行。新增恢复宽限、启动清理与周期清理三类用例，原有 49 项保持通过。
- 2026-11-30 将 P1 改动首次部署到生产代理（PID `36096` → `16648`）。该版本启动时默认删除了 5 个未被 SQLite 索引的历史产物（4 张参考 PNG 与 1 个源 MP4），包括 `comfy_file_a0a39745b9e944d7bedbd9cd2b6d3ea6.png` 等；这些文件属于启用 SQLite 前的历史产物，已无法从客户端缓存或临时证据中检索到，确认不可恢复。随后将孤儿删除改为默认关闭，只有 `storage.cleanup_orphan_files=true` 才删除，避免再次误删。
- 2026-11-30 用放置文件方式复测启动清理：在 `generated_files/` 放入 1 个 `.part` 和 1 个未登记 `comfy_file_*` 后重启（PID `16648` → `33276`），日志确认“清理输出目录遗留临时文件 1 个、未登记文件 1 个”，两文件均被按预期处理。
- 2026-11-30 修复版再次部署（PID `33276` → `26172`），`console_owned=true`，三实例各 8 模板预检 passed；启动未再删除任何已索引文件。
- 部署后完成一次严格串行的真实 R2V 单图短回归：因上述历史参考图丢失，改用已索引的 `comfy_file_327da64538654bd284f2d89e42d36f60.png` 作为参考图；唯一提示词标识 `H3OPT-P1-20261130-E`、seed `940005`，本地任务 `comfy_2c391edda9614d6396dfc180158fca26` 的 `prompt_id=1fbe33d6-bddf-4800-94d4-10842768ce34`，由 `8000` 执行，输出 `comfy_file_c340c12fd5b14906ae76c1c49af9addb.mp4`，SHA-256 为 `322485db1642526a05931ea2aa731da1f5122bd31db4c218cde034f7966a2490`；1024×1024、39 帧、24 fps、约 1.63 秒，history 确认 1 MP、`1:1 (Square)`、1 秒、fps 24 和恰好 1 张参考图，提示词与 seed 绑定正确。完整 FFmpeg 解码、代理下载与本地 SHA-256 复核通过；抽帧显示橘猫、红围巾和雪景窗台主体稳定，末帧有明确转头动作，木牌文字存在模型牌面漂移。
- 回归后复核：代理 PID 保持 `26172`，活动任务为 0，三个 ComfyUI 队列均为空，SQLite 完整性为 `ok`、WAL 为 `wal`，stdout/stderr 未发现 ERROR/CRITICAL/Traceback，`generated_files/` 无 `.part` 残留。定时保留清理因生产配置 `retention_days=0` 未启用，仅由单元测试覆盖。
- 2026-11-30 完成 P2 三项（按实例负载选择、按 kind 分级超时、health 指标计数）并通过 56 项 `unittest` 及 `py_compile`：`ComfyUIInstancePool` 增加线程锁、活动计数、`acquire` 与向下取整的 `release`，`candidates()` 按活动数升序且平局沿用轮询起点；`_instance_settings` 支持 `video_max_wait_seconds`（3600）与 `image_max_wait_seconds`（900）覆盖，缺失回落 `max_wait_seconds`；新增 `metrics` 计数 `accepted/reused/rejected/completed/failed/instance_switches` 并由 health 返回。新增负载排序、重复释放不为负、分级超时、指标计数与实例切换五类用例，原有 52 项保持通过；未消耗真实 GPU。
- 2026-11-30 将 P2 改动部署到生产代理：部署前活动任务为 0、三个队列为空，真实 Tk 控制台重启后 PID 从 `26172` 变为 `9964`，`console_owned=true`，健康接口返回 `metrics` 与原有限额摘要，三实例各 8 模板预检均 `passed`。
- 部署后完成一次严格串行的真实 R2V 单图短回归：参考图 `comfy_file_327da64538654bd284f2d89e42d36f60.png`，唯一提示词标识 `H3OPT-P2B-20261130-F`、seed `940006`，本地任务 `comfy_fee8eb4ed7384f88bfcb4e3c589c098c` 的 `prompt_id=cde9c242-df13-45dc-bef5-832646860533`，由 `8000` 执行，输出 `comfy_file_7bde30316aeb49ad9038067abd28edfe.mp4`，SHA-256 为 `bd01789cb306236cdcf59dee167425f2ecb970e999765a2fdcce658076a6d297`；1024×1024、39 帧、24 fps、约 1.63 秒，history 确认 1 MP、`1:1 (Square)`、1 秒、fps 24 和恰好 1 张参考图，提示词与 seed 绑定正确。完整 FFmpeg 解码、代理下载与本地 SHA-256 复核通过；抽帧显示橘猫、红围巾和雪景窗台主体稳定，末帧有明显转头动作，木牌文字与提示词标识一致。回归后 health 指标为 `accepted=1`、`completed=1`。
- 回归后复核：代理 PID 保持 `9964`，活动任务为 0，三个 ComfyUI 队列均为空，SQLite 完整性为 `ok`、WAL 为 `wal`，stdout/stderr 未发现 ERROR/CRITICAL/Traceback（控制台日志仅记录重启期间的健康探测超时），`generated_files/` 无 `.part` 残留。
- 2026-11-30 完成 P3 三项（指标补全、实例负载可观测、空输出结果保护）并通过 57 项 `unittest` 及 `py_compile`：413 请求体拒绝计入 `metrics.request_rejected`；恢复任务在 finally 按最终状态计入 `completed/failed`，指标读取异常不覆盖原始任务错误；`ComfyUIInstancePool.active_counts()` 与 health `instances` 暴露各实例活动任务数；`_select_instance` 在 `set_instance` 失败时关闭客户端；`_wait_and_complete` 对空输出直接失败，视频/图片查询接口对空文件记录返回 `failed` 而非 500。新增空输出任务与空记录查询用例，扩展 413、恢复和指标用例，原有 52 项保持通过；未消耗真实 GPU。
- 2026-11-30 将 P3 改动部署到生产代理：部署前活动任务为 0、三个队列为空，真实 Tk 控制台重启后 PID 从 `9964` 变为 `9472`，`console_owned=true`，健康接口返回 `instances`（三实例均为 0）与 `metrics`，三实例各 8 模板预检均 `passed`。
- 部署后完成一次严格串行的真实 R2V 单图 `2K` 别名短回归：参考图 `comfy_file_327da64538654bd284f2d89e42d36f60.png`，唯一提示词标识 `H3OPT-P3-20261130-G`、seed `940007`、`resolution=2K`，本地任务 `comfy_272c43d59f7c4a5a909180963eccb06b` 的 `prompt_id=72ae8148-aa99-4bf1-9267-633a5ea55232`，由 `8000` 执行，输出 `comfy_file_9959c256dcf444278e1284746043caee.mp4`，SHA-256 为 `4cfc322b72ad089cbdb716311ccb27dc4f7a3736860edd6ac1385c372fd1624d`；1024×1024、39 帧、24 fps、约 1.63 秒，history 确认 `megapixels=1`、`1:1 (Square)`、1 秒、fps 24 和恰好 1 张参考图，提示词与 seed 绑定正确，验证视频 `2K` 别名当前映射 1 MP。完整 FFmpeg 解码、代理下载与本地 SHA-256 复核通过；抽帧显示橘猫、红围巾和雪景窗台主体稳定，末帧有明显转头动作，木牌文字存在模型牌面漂移。回归后 health 指标为 `accepted=1`、`completed=1`，`instances` 全部回到 0。
- 回归后复核：代理 PID 保持 `9472`，活动任务为 0，三个 ComfyUI 队列均为空，SQLite 完整性为 `ok`、WAL 为 `wal`，stdout/stderr 未发现 ERROR/CRITICAL/Traceback（控制台日志仅记录重启期间的健康探测超时），`generated_files/` 无 `.part` 残留。
- 2026-11-30 完成 P4 两项（预检失败缓存修复、控制台指标展示）并通过 60 项 `unittest` 及 `py_compile`：`CompatibilityPreflight.ensure()` 的失败退避改为只在整实例预检失败（`specs` 为空）或该模板自身失败时快速失败，同实例其它模板失败不再连带拒绝本模板，缓存过期后会重新确认；控制台状态行增加各实例活动任务数与完成/失败/拒绝计数，指标变化写入运行日志，新增 `_metric_counts()` 归一化缺失或非法值。新增部分模板失败不阻塞其它模板、指标归一化和状态行展示三类用例，原有 57 项保持通过；未消耗真实 GPU。
- 2026-11-30 将 P4 改动部署到生产代理：部署前活动任务为 0、三个队列为空，真实 Tk 控制台重启后 PID 从 `9472` 变为 `7836`，`console_owned=true`，控制台实际写入指标行“接收 0 · 复用 0 · 拒绝 0（请求体 0） · 完成 0 · 失败 0 · 实例切换 0”，三实例各 8 模板预检均 `passed`。
- 部署后完成一次严格串行的真实 R2V 单图短回归：参考图 `comfy_file_327da64538654bd284f2d89e42d36f60.png`，唯一提示词标识 `H3OPT-P4-20261130-H`、seed `940008`，本地任务 `comfy_3765f708e4424e6bb89b89f0456b5c13` 的 `prompt_id=b744f461-7440-413c-95fc-153b836dcee6`，由 `8000` 执行，输出 `comfy_file_4ddb5b925b13475e8cdd004f11e12749.mp4`，SHA-256 为 `dd8c53e780c4fb22247da6bd6caa859f870cf7426ee62fd8fdd673f9ae41f9bd`；1024×1024、39 帧、24 fps、约 1.63 秒，history 确认 1 MP、`1:1 (Square)`、1 秒、fps 24 和恰好 1 张参考图，提示词与 seed 绑定正确。完整 FFmpeg 解码、代理下载与本地 SHA-256 复核通过；抽帧显示橘猫、红围巾和雪景窗台主体稳定，末帧有明显转头动作，木牌文字存在模型牌面漂移。回归后 health 指标为 `accepted=1`、`completed=1`，`instances` 全部回到 0。
- 回归后复核：代理 PID 保持 `7836`，活动任务为 0，三个 ComfyUI 队列均为空，SQLite 完整性为 `ok`、WAL 为 `wal`，stdout/stderr 未发现 ERROR/CRITICAL/Traceback（控制台日志仅记录重启期间的健康探测超时），`generated_files/` 无 `.part` 残留。
- 2026-11-30 完成 P5 两项（超时清理待执行任务、恢复对账 history 降频）并通过 63 项 `unittest` 及 `py_compile`：`ComfyUIClient.cancel_pending()` 在 `wait_for_result` 超时前尽力向 `/queue` 发送 `{"delete": [prompt_id]}`，只移除待执行项且失败不覆盖超时错误；`find_prompt_id()` 增加 `include_history` 参数，`_find_prompt_id` 每轮查 `/queue`、全量 `/history` 仅首轮和每 3 轮查询。新增超时删除、跳过 history、降频查询三类用例，原有 60 项保持通过；未消耗真实 GPU。
- 2026-11-30 将 P5 改动部署到生产代理：部署前活动任务为 0、三个队列为空，真实 Tk 控制台重启后 PID 从 `7836` 变为 `34616`，`console_owned=true`，三实例各 8 模板预检均 `passed`。
- 部署后完成一次严格串行的真实 R2V 单图短回归：参考图 `comfy_file_327da64538654bd284f2d89e42d36f60.png`，唯一提示词标识 `H3OPT-P5-20261130-I`、seed `940009`，本地任务 `comfy_0a77af589a4f4eecb07542c432c5799c` 的 `prompt_id=d628c97d-621c-4808-98f7-d34f976aabae`，由 `8000` 执行，输出 `comfy_file_7e1cfad099b94239a0faf20a3830c02a.mp4`，SHA-256 为 `e0f5d3a93b63322d909fa8872aa9637da2e6895548b2c376eb84c7b521bec651`；1024×1024、39 帧、24 fps、约 1.63 秒，history 确认 1 MP、`1:1 (Square)`、1 秒、fps 24 和恰好 1 张参考图，提示词与 seed 绑定正确。完整 FFmpeg 解码、代理下载与本地 SHA-256 复核通过；抽帧显示橘猫、红围巾和雪景窗台主体稳定，末帧有明显转头动作，木牌文字存在模型牌面漂移。回归后 health 指标为 `accepted=1`、`completed=1`，`instances` 全部回到 0。
- 回归后复核：代理 PID 保持 `34616`，活动任务为 0，三个 ComfyUI 队列均为空，SQLite 完整性为 `ok`、WAL 为 `wal`，stdout/stderr 未发现 ERROR/CRITICAL/Traceback（控制台日志仅记录重启期间的健康探测超时），`generated_files/` 无 `.part` 残留。
- 2026-11-30 完成 P6 三项（客户端启动前代理探测、网关补丁备份/恢复、控制台状态行拆分）并通过 63 项 `unittest`、改动 Python 文件 `py_compile` 和 `start_design.ps1` 语法解析（0 错误，保留 UTF-8 BOM）：`start_design.ps1` 先请求 `/__proxy/health`，未就绪时以明确错误退出；新增 `-Restore`，首次补丁前备份 `main.js.bak`，补丁后回读校验，已补丁时跳过；控制台拆为运行状态与详情两行，避免窄窗口截断。
- 使用临时副本将代理地址改为不可达端口并移除运行中进程检查，实际执行脚本得到退出码 `1` 与“本地代理未响应”提示，确认探测分支在任何补丁和启动之前终止；未修改真实客户端文件。
- 2026-11-30 将控制台改动部署到生产代理：部署前活动任务为 0、三个队列为空，真实 Tk 控制台重启后 PID 从 `34616` 变为 `22536`，`console_owned=true`，两行状态正常刷新，三实例各 8 模板预检均 `passed`。
- 部署后完成一次严格串行的真实 R2V 单图短回归：参考图 `comfy_file_327da64538654bd284f2d89e42d36f60.png`，唯一提示词标识 `H3OPT-P6-20261130-J`、seed `940010`，本地任务 `comfy_4a8132eae39044cca34e4a7ff0802537` 的 `prompt_id=f6801e87-3422-46b5-8848-d79dbc74ec91`，由 `8000` 执行，输出 `comfy_file_f56a317e63594ba495379160f752265a.mp4`，SHA-256 为 `39d7c47e569d30276601a90c2c06eb5389bc0e4c9e0b9aa0082fcf8c01b8cb9b`；1024×1024、39 帧、24 fps、约 1.63 秒，history 确认 1 MP、`1:1 (Square)`、1 秒、fps 24 和恰好 1 张参考图，提示词与 seed 绑定正确。完整 FFmpeg 解码、代理下载与本地 SHA-256 复核通过；本轮末帧为明显近景推进，橘猫、红围巾和木牌文字一致，属模型运动差异，未作为构图一致性判定依据。回归后 health 指标为 `accepted=1`、`completed=1`，`instances` 全部回到 0。
- 回归后复核：代理 PID 保持 `22536`，活动任务为 0，三个 ComfyUI 队列均为空，SQLite 完整性为 `ok`、WAL 为 `wal`，stdout/stderr 未发现 ERROR/CRITICAL/Traceback（控制台日志仅记录重启期间的健康探测超时），`generated_files/` 无 `.part` 残留。
- 2026-11-30 完成 P7 两项（对账短超时、最近任务面板）并通过 66 项 `unittest` 及 `py_compile`：`ComfyUIClient._request` 支持按调用覆盖超时，`prompt_exists`/`find_prompt_id` 透传 `timeout`；恢复与对账使用 `comfyui.reconcile_timeout_seconds`（默认 10 秒），提交与下载仍用 120 秒。新增 `GET /__proxy/tasks?limit=N` 与 `TaskStore.recent()`；控制台新增“最近任务”表格并按快照去重。新增短超时传递、任务摘要接口与限流、控制台表格去重三类用例，原有 63 项保持通过；未消耗真实 GPU。
- 2026-11-30 将 P7 改动部署到生产代理：部署前活动任务为 0、三个队列为空，真实 Tk 控制台重启后 PID 从 `22536` 变为 `6608`，`console_owned=true`，三实例各 8 模板预检均 `passed`，`/__proxy/tasks?limit=3` 正常返回最近三条成功任务。
- 部署后完成一次严格串行的真实 R2V 单图短回归：参考图 `comfy_file_327da64538654bd284f2d89e42d36f60.png`，唯一提示词标识 `H3OPT-P7-20261130-K`、seed `940011`，本地任务 `comfy_559dde4547b24d98803d9b21b5ea6919` 的 `prompt_id=bbd697fe-9c52-48cf-afb6-b75aa2c878ff`，由 `8000` 执行，输出 `comfy_file_845e0fb108af4612b62825f7a85cebe1.mp4`，SHA-256 为 `68f1f7c0065c70279276ed8ec468f951c6091aa283fa165d3f33b8f63493af32`；1024×1024、39 帧、24 fps、约 1.63 秒，history 确认 1 MP、`1:1 (Square)`、1 秒、fps 24 和恰好 1 张参考图，提示词与 seed 绑定正确。完整 FFmpeg 解码、代理下载与本地 SHA-256 复核通过；末帧为全身构图，橘猫、红围巾与窗台主体稳定并有明确转头，木牌文字为模型牌面漂移。回归后 `/__proxy/tasks?limit=1` 返回该任务、状态 `success`、文件数 1，health 指标 `accepted=1`、`completed=1`。
- 回归后复核：代理 PID 保持 `6608`，活动任务为 0，三个 ComfyUI 队列均为空，SQLite 完整性为 `ok`、WAL 为 `wal`，stdout/stderr 未发现 ERROR/CRITICAL/Traceback（控制台日志仅记录重启期间的健康探测超时），`generated_files/` 无 `.part` 残留。
- 2026-11-30 完成 P8 两项（实例地址启动校验、三实例并发验证）并通过 67 项 `unittest` 及 `py_compile`：`ComfyUIInstancePool` 构造时校验每个 `base_urls` 项必须以 `http://` 或 `https://` 开头，非法配置立即抛出带配置键的错误；新增对应用例，原有 66 项保持通过。
- 2026-11-30 将 P8 改动部署到生产代理：部署前活动任务为 0、三个队列为空，真实 Tk 控制台重启后 PID 从 `6608` 变为 `35560`，三实例各 8 模板预检均 `passed`。
- 部署后完成一次 3 并发 T2I 验证：同时提交 `H3OPT-CONC-20261130-D/E/F`（seed `941004/941005/941006`，1:1、1K），任务 `comfy_906d45b83ac940949fe96c57cbee8012`、`comfy_88df02ca2f964289ae824095f29b667e`、`comfy_281c85697e10451b904b29cdb25f91f3` 分别固定到 `8001`、`8002`、`8000`，三个实例在采样中同时各有 1 条运行、无排队积压；三个输出均为 1024×1024 PNG，SHA-256 分别为 `68f7ede2…76b9`、`a4c31746…ffe3`、`84d2286a…06f5`，代理下载、PNG 头解析与内容检查均通过（红纸船、星夜帐篷、白瓷茶壶三张内容符合提示）。整批约 43 秒完成，health 指标 `accepted=6`、`completed=6`（含上一批同配置探测任务）。
- 回归后复核：代理 PID 保持 `35560`，活动任务为 0，实例负载全为 0，三个 ComfyUI 队列均为空，SQLite 完整性为 `ok`、WAL 为 `wal`，stdout/stderr 未发现 ERROR/CRITICAL/Traceback（控制台日志仅记录重启期间的健康探测超时），`generated_files/` 无 `.part` 残留。

### 未验证

- 请求体和资产超限边界主要由模拟回归覆盖；部署后的真实任务仅使用正常大小输入做 R2V 单图和控制视频短回归，未真实传输超限大文件。
- 并发方面只验证了 3 个 T2I 任务同时提交并分别落到三个实例各 1 条；未做更高并发、同实例排队、显存峰值或长时间压力测试。
- 超时后从 ComfyUI 队列删除待执行任务、恢复对账 history 降频仅由模拟回归和单元测试覆盖，未在真实超时或大 history 场景验证。
- `start_design.ps1 -Restore` 与客户端升级后的重新补丁未在真实升级场景执行；目前只验证了语法解析、代理未就绪分支和既有补丁的幂等跳过逻辑。
- 对账短超时只验证了参数传递与正常路径；未在真实离线实例上测量恢复耗时，也未在真实 ComfyUI 上验证 `/queue` 删除行为。
- 真实 MiniMax Design 客户端端到端仍只验证 H3 Image T2I 和 H3 T2V；其他图片工具分类属于静态调研，尚未逐一提交真实工具任务，也未验证所有兼容 provider 的客户端入口。
- 视频 `768P` 与 `2K` 别名均已在真实视频任务中按 history 的 1 MP 和实际输出核验（两者当前都映射 1 MP）；未采集显存峰值或进行并发压测。
- `asset://` 引用和 H3 参考音频尚未支持。
- H3 enhancement、Music3 及其他未接管能力仍走官方云端，不属于本地 ComfyUI 接管范围。

因此，当前状态是“当前生产配置中的 H3 T2V、I2V、R2V 单/双图、四图多帧、控制视频、续片及 H3 Image T2I/Edit 均已完成真实生成验收，T2I 的 1K/2K/4K 和 Image Edit 的 1K/2K 已核验真实输出尺寸；真实 MiniMax Design 客户端端到端仍仅覆盖 H3 Image T2I 和 H3 T2V”。这不代表所有客户端工具、provider 入口、并发场景或未接管云端能力均已真机验收。
