# Windows 本机 tela 节点接入方案

> **状态**：方案评审稿，**尚未实现**，不代表当前程序行为。
> **核对日期**：2026-12-12。
> **上游依据**：[sfumato-ai/tela](https://github.com/sfumato-ai/tela) `docs/cli.md`、`skills/tela/SKILL.md`、`skills/tela/tasks/serve.md`、`comfyui/tela_nodes.py`；[panxxpan/Tela-H3-Studio](https://github.com/panxxpan/Tela-H3-Studio) `README.zh-CN.md`。
> **目标**：在 Windows 本机运行 `tela serve`，把它作为与现有 ComfyUI 实例同池的第三类节点参与 Design 任务调度。

## 一、结论

- tela 是纯 C++/CUDA 引擎，仅支持 RTX 30/40/50（`sm_86`/`sm_89`/`sm_120`）、CUDA 12.8+（Windows 驱动 572+），通过安装脚本或压缩包部署，单进程串行使用 GPU。
- 它对外是 **OpenAI 风格 HTTP**，不是 ComfyUI `/prompt` 协议，因此不能直接填入 [config.yaml](../config.yaml) 的 `comfyui.base_urls`：现有实例池与任务执行都绑定 ComfyUI 的 `/upload/*`、`/prompt`、`/history` 和工作流模板。
- 可行做法是给实例池引入**节点类型**（`comfyui` / `tela`）与独立适配器 `TelaClient`；tela 节点不读取 `workflows` 模板，直接把 Design payload 映射为 tela 请求。
- Tela-H3-Studio 只是 tela 的第三方 Web GUI，不包含引擎，不参与本方案；仅参考其参数约束（32 倍数尺寸、`17k+5` 帧网格、显存档位）。
- 许可：tela 使用 Source-Available Community License v1.0，个人非商业免费；年营收或累计融资达到 100 万美元的组织需商业授权。接入前需确认使用场景。

## 二、首批接管范围

| 接管 | 对应 Design 路由 |
| --- | --- |
| 图片基础 | `/api/v2/image/minimax/generate` 的 t2i 与 1–16 图编辑 |
| Seedream | `seedream_redraw`、`seedream_erase` |
| 视频 | `t2v`、`i2v`、`r2v`（多图/多视频/参考音频）、`continuation`（续片） |
| Vibe DAG | 多角度（multi-shot）与重打光（relight）的逐次图片编辑 |

| 暂不接管 | 原因 |
| --- | --- |
| `enhance`（SeedVR2 放大） | HTTP `options` 是否透传 `upscaler` 未验证 |
| `multiframe_reference`（固定 4 关键帧） | tela 无专用关键帧字段，`refs` 只能近似 |
| `control_video`（ControlNet 控制视频） | 需要 `model_patches` 权重与 `--controlnet`，未验证 |
| Music3 音乐 | tela 无独立音频生成接口，继续云端透传 |

以上未接管路由必须由节点能力过滤排除，不能路由到 tela 节点。

## 三、现状与差距

| 位置 | 现状 | 接入 tela 的影响 |
| --- | --- | --- |
| [src/comfy.py](../src/comfy.py) `ComfyUIInstancePool` | 只保存 URL 字符串列表，按活动任务数排序 | 需要带类型、能力与并发上限的节点模型 |
| [src/comfy.py](../src/comfy.py) `ComfyUIClient` | `/upload/*` → `/prompt` → `/history` → `/view` | tela 走 `/v1/images/*`、`/v1/videos`，需要独立客户端 |
| [src/proxy.py](../src/proxy.py) `CompatibilityPreflight` | 用 `/object_info` 校验模板节点与 `class_type` | tela 无模板，预检改为 `/health` + `/v1/models` |
| [src/proxy.py](../src/proxy.py) `process_task` | 固定 `manager.render` 生成工作流后提交 | 需要按节点类型分叉，tela 分支不生成工作流 |
| [src/proxy.py](../src/proxy.py) `recover_task` | 用 `/queue`、`/history` 对账 `prompt_id` | tela 图片任务无法对账，视频任务按 job id 轮询 |
| [src/workflows.py](../src/workflows.py) 配置键白名单 | 未包含 `tela` 顶层段 | 需要加入已知键，避免“未知固定键”提醒 |
| [src/desktop_services.py](../src/desktop_services.py) | 桌面设置只读写 `comfyui`/`storage`/`desktop` | 可选：设置页增加 tela 地址与开关（第二阶段） |

## 四、目标架构

### 4.1 节点模型

实例池元素从 `str` 改为节点对象：

```text
Node = { type: "comfyui" | "tela", base_url, capabilities, max_active }
```

- `comfyui` 节点：能力由工作流模板决定，保持现有模板预检；`max_active` 不限制。
- `tela` 节点：能力来自配置白名单与 `/v1/models` 实测权重；`max_active` 默认 1（单卡串行）。

### 4.2 调度

- 候选先按 `kind/provider` 过滤：节点必须声明支持该路由（ComfyUI 继续按模板预检结果判定）。
- 再剔除已达 `max_active` 的节点，最后按“活动数 / 上限”升序、平局沿用轮询顺序，保持现有平局策略。
- tela 满载时不排队堆积，直接回落到 ComfyUI 实例，避免视频/图片互相阻塞。
- 任务仍只在一个节点上执行，`store.set_instance` 记录 `tela:<host:port>`，便于最近任务与健康页展示。

### 4.3 预检

- `comfyui` 节点：行为不变，仍检查全部生产模板。
- `tela` 节点：`GET /health` 返回 `status=ok`；`GET /v1/models` 中存在 `tela.models.*` 配置的权重；按 `tela.preflight_cache_seconds` 缓存，失败短缓存。
- 预检失败只影响 tela 节点，不得让整个实例池拒绝新任务。

## 五、配置设计

```yaml
# 默认关闭；开启后与 comfyui.base_urls 组成同一实例池。
tela:
  enabled: false
  base_urls:
    - "http://127.0.0.1:8765"
  # 非回环监听时必须配置；tela serve 支持 Authorization: Bearer 或 x-api-key。
  api_key: null
  # 权重文件名必须与 tela serve 的模型根一致（tela doctor / GET /v1/models 可查）。
  models:
    image: "minimax_h3_image_pruned_int8_convrot.safetensors"
    video_ref2va: "minimax_h3_ref2va_pruned_int8_convrot.safetensors"
    video_fl2va: "minimax_h3_fl2va_pruned_int8_convrot.safetensors"
  # 允许接管的 Design 路由；不在列表内的任务不会路由到 tela。
  providers:
    - image.t2i
    - image.edit
    - image.seedream_erase
    - image.seedream_redraw
    - video.t2v
    - video.i2v
    - video.r2v
    - video.continuation
    - vibe.multi_shot
    - vibe.relight
  quant: "dit=int8,text=int8"
  max_active_tasks: 1
  submit_timeout_seconds: 30
  image_request_timeout_seconds: 900
  poll_interval_seconds: 1.0
  preflight_cache_seconds: 300
  preflight_failure_cache_seconds: 30
  # 0 表示帧数按 duration×fps 原样提交；实测确认需要网格时再启用。
  frames_grid: 0
```

校验要点：

- `tela` 加入 [src/workflows.py](../src/workflows.py) 的顶层已知键集合，未知子键给出提醒而不是静默忽略。
- `base_urls` 仅接受 `http://`/`https://`，规则与 `comfyui.base_urls` 一致；非回环地址必须同时配置 `api_key`。
- 桌面设置保存时只重建 `comfyui`/`storage`/`desktop` 三节，`tela` 段会被原样保留；第二阶段再在设置页暴露地址与开关。

## 六、请求映射

### 6.1 通用规则

| 目标 | 规则 |
| --- | --- |
| 端点 | `http://<host>:<port>`，默认 `127.0.0.1:8765` |
| 鉴权 | 配置 `api_key` 时带 `Authorization: Bearer`（或 `x-api-key`） |
| prompt | HTTP 接口只收字面量，不支持 `@file`；沿用 `payload.prompt` |
| seed | 有值透传；缺失时沿用现有随机种子逻辑并回写任务参数 |
| size | 由宽高或 `aspect_ratio + resolution` 计算，**对齐 32 倍数**；分辨率档位 1K≈1MP、2K≈4MP、4K≈16MP |
| model | 按路由选 `models.image` / `models.video_ref2va` / `models.video_fl2va` |
| quant | 省略时用 `tela.quant`，由 tela serve 起始参数继承 |
| 素材 | tela 与代理同机（回环）时传**本地绝对路径**，避开 64 MiB 请求体限制；跨机才用 `data:` URI 并受 `max_total_asset_bytes` 约束 |
| 输出 | 优先 `response_format=url` 后 `GET /v1/images/{id}/content` 下载，避免大图 base64 常驻内存 |

### 6.2 图片

| Design | tela 调用 | 关键字段 |
| --- | --- | --- |
| t2i | `POST /v1/images/generations` | `prompt`、`size`、`seed`、`model`、`quant` |
| 编辑（1–16 图） | `POST /v1/images/edits` | `images`/`refs` 顺序对应 `<Picture 1..N>`，`prompt`、`size` |
| seedream_erase | `POST /v1/images/edits` | `image`=原图、`mask`=代理生成的 bbox PNG；不传 `size`，保持画布原尺寸 |
| seedream_redraw | `POST /v1/images/edits` | `options` 内 `canvas=<原图>`、`mask=<mask>`，第二张作为参考图；`denoise` 实测后固化 |
| 多角度/重打光 | 多次 `POST /v1/images/edits` | 复用 `design_vibe` 已生成的提示词与首图，按 DAG 顺序串行提交 |

约束：H3-Image 为图像专用权重，不能带视频帧；编辑张数受模板 `max_reference_images` 约束，tela 侧维持同样的 1–16 上限。

### 6.3 视频

| Design | tela 调用 | 关键字段 |
| --- | --- | --- |
| t2v | `POST /v1/videos` | `model=video_fl2va`、`prompt`、`size`、`frames`、`seed`、`audio=generate` |
| i2v | `POST /v1/videos` | 首帧图放 `images`/`first_frame`，其余同上 |
| r2v | `POST /v1/videos` | `refs=[图片..., 音频...]`，保持 Design 参考顺序；含参考音频时 `audio=generate` |
| continuation | `POST /v1/videos` | 复用现有 FFmpeg 末帧抽取，落地为本地 PNG 后作为首帧 |

`frames` 按 `duration × fps` 计算（与 [src/workflows.py](../src/workflows.py) 的 `frames_offset` 规则一致）；`frames_grid` 非 0 时对齐到该网格，默认原样提交，实测后再定。

### 6.4 明确不映射

`enhance`、`multiframe_reference`、`control_video`、Music3 不进入 tela 分支，候选过滤阶段直接排除。

## 七、生命周期与恢复

| 场景 | 处理 |
| --- | --- |
| 图片提交 | 同步阻塞；`provider_task_id` 记录 `img:<uuid>`；请求超时按失败处理，不进入未知对账（tela 无历史查询接口） |
| 视频提交 | `202` 返回 `vid_...`，作为 `prompt_id` 落库；轮询 `GET /v1/videos/{id}` 直到 `completed`/`failed` |
| 视频下载 | `GET /v1/videos/{id}/content` 写入输出目录，完成后 `DELETE` 释放 tela 临时文件 |
| 提交结果未知 | 超时/5xx 无法查找已完成 job；默认**不重试**，标记失败并给出可读原因，避免重复出片 |
| 重启恢复 | 视频按 job id 继续轮询；tela 返回 404（进程重启或超过 64 个 job）时标记失败；图片任务直接失败提示重试 |
| 停止服务 | 尽力 `DELETE` 在途视频 job；失败只记日志，不影响代理停止 |

## 八、安全与边界

- 本地绝对路径只在 tela 为回环地址时使用；跨机部署一律 `data:` URI，并受 `max_total_asset_bytes` 与 tela 64 MiB 请求体上限约束。
- 素材 URL 继续走现有 `_validate_input_url` 校验（私网/回环需显式放行），不因接入 tela 放宽。
- `api_key` 不写日志；非回环地址缺少 `api_key` 时预检直接失败。
- 输出沿用 `max_output_bytes`、`max_output_files`、`max_total_output_bytes` 限制。
- tela 保留最近 64 个视频 job 与 32 个图片 artifact，下载后立即删除，避免长期占用磁盘。

## 九、改动清单

| 文件 | 改动 |
| --- | --- |
| `src/tela.py`（新增） | `TelaClient`：健康/模型预检、素材落地、图片出图、视频提交/轮询/下载/删除、错误分类 |
| `src/comfy.py` | 实例池改为带类型节点模型，保持 ComfyUI 行为与排序规则不变 |
| `src/proxy.py` | 预检分派、能力过滤、`process_task`/`recover_task` tela 分支、`health()` 与指标 |
| `src/workflows.py` | 顶层已知键加入 `tela` 并校验子键 |
| `config.yaml` | 增加默认关闭的 `tela` 段（上文样例） |
| `src/desktop_services.py`、QML | 第二阶段：设置页 tela 地址/开关，状态栏显示 tela 负载 |
| `tests/test_tela_client.py`、`tests/test_proxy_tela.py`（新增） | 映射、能力过滤、错误与恢复的单测 |
| 文档 | 实现后同步 README、AGENTS 文件职责、VERIFICATION-WINDOWS |

## 十、测试计划

1. 单测（`httpx.MockTransport`）：尺寸对齐、帧数计算、model/quant 选择、素材路径与 data URI 分支、mask 传递、能力过滤、401/500/超时分类、视频轮询到完成与失败、DELETE 清理。
2. 协议回归：模拟 `/v1/*` 响应跑完整 `process_task`，断言任务库状态与输出文件。
3. Windows 实机（实现后执行，证据写入 [VERIFICATION-WINDOWS.md](../VERIFICATION-WINDOWS.md)）：安装 tela → `tela doctor` → `tela serve` → 配置开启 → 逐路由生成 → 比对画质/耗时/显存，并记录未验证项结论。

## 十一、未验证项

- `frames` 是否必须贴合 `17k+5` 网格。
- HTTP `options` 能否透传 `upscaler`（决定 `enhance` 能否接管）。
- 16 参考图编辑在 H3-Image 上的稳定性与耗时。
- `first_frame`、`refs` 与音频混合时的实际字段优先级。
- 同步出图在 16MP 下的客户端超时与显存峰值。

以上结论在实机验证前不得写入“当前行为”，验证通过后再更新 README 与核验分册。
