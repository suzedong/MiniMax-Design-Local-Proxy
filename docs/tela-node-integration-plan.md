> **状态**：总体候选方案与首个 `image.t2i` 实施切片已确认，**尚未实现**，不代表当前程序行为。
> **核对日期**：2026-12-13。
> **上游依据**：[sfumato-ai/tela](https://github.com/sfumato-ai/tela) `docs/cli.md`、`skills/tela/SKILL.md`、`skills/tela/tasks/serve.md`、`comfyui/tela_nodes.py`；[panxxpan/Tela-H3-Studio](https://github.com/panxxpan/Tela-H3-Studio) `README.zh-CN.md`。
> **能力调研**：上游固定版本、HTTP/素材边界和逐能力候选映射以[能力分析第四章](minimax-design-comfyui-capability-analysis.md#四tela-候选节点调研尚未接入)为准；本文只保留目标实现设计，真实生成结论以 [Windows 核验记录](../VERIFICATION-WINDOWS.md) 为准。
> **目标**：在 Windows 本机运行 `tela serve`，把它作为与现有 ComfyUI 实例同池调度的另一类生成节点。

## 一、结论

- tela 是纯 C++/CUDA 引擎，仅支持 RTX 30/40/50（`sm_86`/`sm_89`/`sm_120`）、CUDA 12.8+（Windows 驱动 572+），通过安装脚本或压缩包部署，单进程串行使用 GPU。
- 它对外是 **OpenAI 风格 HTTP**，不是 ComfyUI `/prompt` 协议，因此不能直接填入 [config.yaml](../config.yaml) 的 `comfyui.base_urls`：现有实例池与任务执行都绑定 ComfyUI 的 `/upload/*`、`/prompt`、`/history` 和工作流模板。
- 可行做法是在调度层形成 ComfyUI 与 tela 的**逻辑统一候选池**，并为 tela 增加独立 `TelaClient`。首版不重写 ComfyUI 实例池，也不强行统一两种节点的内部实现。
- 首个实施切片只接管**普通 minimax 文生图**。tela 节点不读取 `workflows` 模板，直接把已校验的 Design 请求参数映射为 `/v1/images/generations`；图片编辑、局部 mask、视频和 DAG 均留待后续独立切片。
- Tela-H3-Studio 只是 tela 的第三方 Web GUI，不包含引擎，不参与本方案；仅参考其参数约束（32 倍数尺寸、`17k+5` 帧网格、显存档位）。
- 许可：tela 使用 Source-Available Community License v1.0；该版本要求个人非商业、学术/非营利，或满足包括 Total Finances 低于 100 万美元在内的使用条件，达到门槛后的商业授权与过渡期以 LICENSE 为准。接入前需确认使用场景。

## 二、范围与实施顺序

### 2.1 首个实施切片：`image.t2i`

首版只处理 `POST /api/v2/image/minimax/generate` 中的普通 minimax 文生图，并继续使用现有异步任务创建、轮询和文件下载协议。

| 条件 | 首版规则 |
| --- | --- |
| 路由 | `kind=image`、`provider=minimax`，且没有专用 `workflow_provider` 覆盖 |
| 模式 | `spec_for()` 与现有参考图判断明确属于 t2i，而不是 edit |
| 专用请求 | 排除 Storyboard、Vibe DAG、erase/inpaint/outpaint、全景及其他带内部标记的专用图片任务 |
| 数量 | `n` 缺省、为 `null` 或 `1`；`n>1` 不进入 tela |
| prompt | 必须是非空白字符串；缺失、`null` 或空白 prompt 留在 ComfyUI，不把 H3 模板示例 prompt 带到 tela |
| 尺寸 | 必须能通过共用解析逻辑得到可靠宽高；无法确定时排除 tela，继续走 ComfyUI |

资格分类在 `schedule_generation()` 创建任务时计算，并作为随后台 worker 传递的路由参数；不把该参数加入请求指纹。重启恢复时只凭 `task_executors` 中是否存在 tela 记录区分执行器，不从不完整的 `kind/provider` 反推原始模式。

以下能力即使没有参考图，也不得因“看起来像文生图”而进入首版：

- `provider=openai` 的全景请求；
- 带 `_storyboard` 的 Storyboard 总图请求；
- 带 `vibe_dag_id` 的多角度、重打光等 Vibe 请求；
- Seedream、Nano、高清、抠图、图层拆分等其他 provider 或专用路由。

首版不实现 `providers` 配置列表，t2i 资格由上述代码条件硬性限定。后续增加 edit、erase、视频或 Vibe 时，再为对应切片引入显式能力键和配置，不能提前把配置示例中的未来能力当成已生效功能。

### 2.2 原有程序保护红线

tela 开发不得以改变现有 ComfyUI / Design 代理行为为代价。以下是实施与合并的硬约束：

- 在独立分支 `feature/tela-image-t2i` 开发，不直接在 `main` 提交；提交只包含本切片及明确相关文档，不夹带工作树中的其他改动。当前 `main` 已存在大量未提交修改，创建分支或 worktree 前必须先确认基线并保护这些改动，禁止用 `reset`、`clean` 或丢弃式 stash 处理。
- `tela.enabled` 默认 `false`。配置缺失或为 `false` 时，不发起 tela 健康检查、不连接 tela、不进入 tela 分支；ComfyUI 的模板选择、参数渲染、实例选择、提交、恢复、取消和输出逻辑保持原行为。
- 新增客户端和 t2i 分类优先放在独立模块或早返回分支中。现有 `_context()` 只允许增加只读复用包装，或经过逐 payload 对照的等价抽取，不得借接入 tela 顺带调整比例、分辨率、seed 或模板默认值。
- 执行器元数据使用独立的 `task_executors` 旁路表，**不给 `tasks` 主表加列、不重建或迁移主表**。没有 tela 元数据的任务一律按 ComfyUI 处理；旧版本程序可以忽略该旁路表，现有任务查询、文件登记和清除逻辑不依赖它。
- 不修改 QML、现有桌面开关、各能力默认接管状态和既有配置值；桌面设置保存只能保留 `tela` 段，不能重写或丢失其他配置。
- 合并前必须通过全量 Ruff / 单元测试、旧数据库与旧任务恢复回归，以及 `tela.enabled=false` 的端到端文生图回归。任何现有 ComfyUI 回归失败都必须先修复，不能以“默认关闭”为由跳过共享代码的回归。

### 2.3 后续首批候选范围

下列事项仍属于已讨论的长期首批范围，但**不属于 `image.t2i` 首版改动**，各自需要独立的请求映射、测试和恢复设计。

| 分类 | 端点 / 请求类型 |
| --- | --- |
| 图片编辑 | 同一 `POST /api/v2/image/minimax/generate` 端点下的 1–16 图编辑 |
| Seedream | 同一 `POST /api/v1/image/seedream/generate` 端点下的 `seedream_redraw`、`seedream_erase` 分类 |
| 视频 | `t2v`、`i2v`、`r2v`（多图/多视频/参考音频）、`continuation`（续片） |
| Vibe DAG | 仅多角度显式 H3、重打光显式 H3 或灯光参考图分支的逐次图片编辑；默认 Qwen 路线不套用该 H3 映射 |

| 暂不接管 | 原因 |
| --- | --- |
| `enhance`（SeedVR2 放大） | 该版本 HTTP 已支持 job `upscaler` 选项，但代理的尺寸、模型和输入输出语义尚未专项适配 |
| `multiframe_reference`（固定 4 关键帧） | `first_frame`/`last_frame`/`pins` 不等于完整关键帧 DAG，`refs` 只能近似 |
| `control_video`（ControlNet 控制视频） | 需要 `model_patches` 权重与 `--controlnet`，且存在模型组合限制，未验证 |
| Storyboard、扩图、全景、抠图、图层拆分 | 各有排版、几何、Alpha、接缝或多层输出后处理，首版及后续通用能力过滤均需显式排除 |
| Music-3.0 音乐 | tela 无独立音频生成接口，不进入 tela 分支；现有 Music-3.0 ComfyUI 接管保持不变，未命中白名单的请求仍透传云端 |

以上未列出的现有专用工具同样不进入后续首批；未接管路由必须由明确的能力过滤排除，不能仅因属于通用图片/视频请求就路由到 tela。

## 三、现状与差距

| 位置 | 现状 | 接入 tela 的影响 |
| --- | --- | --- |
| [src/comfy.py](../src/comfy.py) `ComfyUIInstancePool` | 只保存 URL 字符串列表，按活动任务数排序 | 首版保留其实现；调度层增加 tela 活动计数与统一候选选择。后续能力增多后再决定是否抽象带类型、能力和上限的通用节点模型 |
| [src/comfy.py](../src/comfy.py) `ComfyUIClient` | `/upload/*` → `/prompt` → `/history` → `/view` | tela 走 `/v1/images/*`、后续走 `/v1/videos`，需要独立客户端 |
| [src/proxy.py](../src/proxy.py) `CompatibilityPreflight` | 用 `/object_info` 校验模板节点与 `class_type` | ComfyUI 预检不变；tela 单独使用 `/health` + `/v1/models` |
| [src/proxy.py](../src/proxy.py) `schedule_generation()` | `spec_for()` 后创建任务并启动后台 worker | 计算并传递 `image.t2i` 路由资格；请求指纹、provider 和任务去重规则不变 |
| [src/proxy.py](../src/proxy.py) `process_task()` | 固定 `manager.render` 生成工作流后提交 | 按路由和所选执行器分叉；tela t2i 分支不加载、不渲染也不提交 ComfyUI workflow |
| [src/proxy.py](../src/proxy.py) `recover_task()` | 用 `/queue`、`/history` 对账 `prompt_id` | 查询独立执行器记录后分流；tela 图片任务不做 ComfyUI 对账，直接明确失败；后续视频再按 job id 轮询 |
| [src/workflows.py](../src/workflows.py) `spec_for()`、`_context()` | 选择模板、区分参考来源并计算尺寸、seed 等上下文 | 暴露 t2i 模式判断和共用参数解析，避免为 tela 另写比例、分辨率或随机 seed 规则 |
| [src/workflows.py](../src/workflows.py) 配置键白名单 | 未包含 `tela` 顶层段 | 需要加入已知键，并对首版子键给出未知键提醒 |
| [src/tasks.py](../src/tasks.py) | `tasks` 主表没有执行器类型，只有 `instance_url` 和 `provider_task_id` | 新建 `task_executors` 旁路表及读写方法；不改 `tasks` 主表结构，无旁路记录按 ComfyUI 处理 |
| [src/desktop_services.py](../src/desktop_services.py) | 桌面设置只读写部分配置段 | 首版不增加界面；必须回归确认桌面设置保存不会丢弃 `tela` 段，必要时做最小保留修复 |

## 四、调度、预检与节点状态

### 4.1 首版逻辑节点与负载选择

统一候选在调度选择层表示为：

```text
Candidate = { executor: "comfyui" | "tela", base_url, active, capacity }
```

- `comfyui`：继续按生产模板执行 `/object_info` 兼容性预检，保持现有活动计数和平局轮转。
- `tela`：首版只提供 `image.t2i` 能力，每个 base URL 的活动容量固定为 **1**；已有同步生成请求时直接排除，不在代理内形成 tela 排队队列。
- 先过滤路由资格、预检失败和已满节点，再按当前活动任务数选择最少负载；活动数相同时沿用轮转策略。首版不使用“活动数 / 无限的 ComfyUI 上限”这种不可比较的归一化负载。
- tela 满载、离线、模型不匹配或尺寸无法解析时，可在**提交前**改选 ComfyUI；如果没有可用本地节点，则沿用现有任务失败语义。
- 选择时占用节点活动计数，请求和输出下载结束后释放。任务仍只在一个节点上执行。
- `instance_url` 继续保存 tela base URL；`task_executors` 中的 tela 记录负责恢复分流，不使用 `tela:<host:port>` 替代 URL，也不改变现有 `comfy_<uuid>` 任务 ID 前缀。

后续若为 ComfyUI 引入明确并发上限或为不同 tela 模型增加容量规则，再扩展归一化负载和通用节点对象；不得在首版为了未来抽象重写全部恢复与健康检查。

### 4.2 预检

- ComfyUI 节点：行为不变，仍检查当前任务所需模板或现有生产模板兼容性。
- tela 节点：`GET /health` 确认进程可用，`GET /v1/models` 确认配置的 `tela.model` 可见；启用但未配置模型时，tela 候选不可用并记录明确配置错误。
- 预检使用独立短超时；成功和失败结果可按 `tela.preflight_cache_seconds` 短暂缓存，避免每个任务都重复探测。
- 预检失败只影响 tela 候选，不得让整个实例池拒绝新任务，也不得改变 ComfyUI 原有可用性判断。
- 预检通过不代表真实 GPU 生成、模型切换成本或输出质量已验收。

## 五、首版配置设计

```yaml
tela:
  # 默认关闭；开启后仅允许符合条件的普通 minimax 文生图进入 tela。
  enabled: false
  base_urls:
    - "http://127.0.0.1:8765"
  # 配置后发送 Authorization: Bearer；非回环地址必须配置。
  api_key: null
  # 启用时填写 GET /v1/models 中可见的 H3-Image 模型标识，不硬编码文件名。
  model: null
  # 为 null 时不发送 quant，继承 tela serve 启动参数。
  quant: null
  preflight_cache_seconds: 30
```

首版校验与边界：

- `tela` 加入 [src/workflows.py](../src/workflows.py) 的顶层已知键集合；`enabled`、`base_urls`、`api_key`、`model`、`quant`、`preflight_cache_seconds` 纳入子键校验，未知子键给出提醒而不是静默忽略。
- `base_urls` 仅接受 `http://`/`https://`，规则与 `comfyui.base_urls` 一致；非回环地址必须同时配置 `api_key`。
- 单个 tela 节点容量固定为 1，首版不提供调大并发的配置。
- 生成等待与下载继续使用当前图片任务的 900 秒预算，不新增第二套互相漂移的 `image_request_timeout_seconds`。
- 首版不加入 `pass_local_paths`、`providers`、`models.inpaint/video_*`、视频轮询间隔或任务 TTL 等后续配置；对应能力实施时再添加。
- 桌面设置保存时必须原样保留 `tela` 段。实现后通过设置保存回归验证；若当前重建配置的方式会删除该段，则做最小修复。首版不增加 QML 地址、开关或负载展示。

## 六、首个切片的请求与参数映射

### 6.1 请求示例

对符合条件的 Design 请求，代理向选中的 tela 节点发送：

```http
POST /v1/images/generations
Content-Type: application/json
Authorization: Bearer <api_key（如配置）>
```

```json
{
  "model": "<tela.model>",
  "prompt": "一只在窗边读书的猫",
  "size": "1024x1024",
  "seed": 42,
  "response_format": "url",
  "output_format": "png"
}
```

不发送 `images`、`image`、`mask`、`frames`、参考素材路径或 ComfyUI workflow；`quant` 仅在非 `null` 时加入。`n=1` 是代理的资格约束，不依赖上游实现 `n` 参数。

固定版本的 url 响应包含 `created`、`data[0].url`、`output_format` 和实际 `size`，图片地址形如 `/v1/images/img_.../content`。首版要求恰好返回一项图片数据，并记录实际输出尺寸；不把 tela 的临时 URL 直接交给 Design。

### 6.2 尺寸、seed 与 prompt

- 从 [src/workflows.py](../src/workflows.py) 的现有比例、分辨率和尺寸逻辑抽出可复用的纯解析路径，供 ComfyUI 上下文与 tela 请求共同使用，禁止另写一套近似比例算法。
- `ratio` 优先；仅当 `ratio` 不存在时才用 `aspect_ratio` 补位。
- `resolution` 的 `1K/2K/4K` 继续分别映射约 `1/4/16 MP`；有比例但无分辨率时沿用 `ratio_dimensions.default_megapixels=1`。
- 显式 `size`、`width/height`、比例别名和 32 像素对齐必须与生产模板渲染结果一致，并用“tela 请求参数 ↔ 实际节点值”的回归测试锁定。
- 完全没有 `ratio/aspect_ratio/size/width/height` 时，不能省略 tela `size`，也不能误用默认 1 MP。目标语义与当前 H3 t2i 模板自身的 **16:9、4 MP** 默认值一致；实现时通过共享解析和生产渲染对照确定具体宽高。无法可靠取得该值时，tela 不参与本次候选，请求仍可走 ComfyUI。
- 显式 `seed=0` 必须保留；缺失或为 `null` 时按现有规则随机生成一次。随机值可按现有展示参数处理，但不进入请求指纹，也不作为重启后重建请求的依据。
- prompt 直接使用已通过资格校验的非空白字符串；不继承 ComfyUI 参考模板中的示例 prompt。

## 七、任务生命周期、输出与恢复

### 7.1 创建与执行

1. `schedule_generation()` 仍先调用 `manager.spec_for()`，再计算 `kind/provider/完整 payload` 的规范化 SHA-256 指纹；`executor` 和 `image.t2i` 路由均不进入指纹。
2. 新任务继续保存 `provider=minimax`。不能因为实际执行器是 tela 就改写 provider，否则图片任务查询会被当成非 minimax 请求转发云端。
3. 活动任务去重、全局 `server.max_active_tasks`、prompt 和展示参数逻辑不变。复用活动任务时沿用该任务已有执行过程，不重新选择执行器。
4. worker 选择 tela 后，在发出同步 HTTP 请求前写入 `task_executors` 记录，并保存 `instance_url` 和必要的提交状态。`tasks` 主表不变；`TaskRecord` 也不必增加执行器字段，恢复流程通过独立查询或只读 LEFT JOIN 获得执行器。没有旁路记录的旧任务和新任务一律按 ComfyUI 处理。
5. tela 请求成功并取得图片 ID 后，可把 `img_...` 作为 `provider_task_id` 保存；该 ID 是图片产物标识，不是可用于 history 对账的异步 job id。

### 7.2 失败与取消

- tela 请求超时、连接中断、4xx/5xx、响应畸形或图片下载失败时，任务进入现有失败状态并返回可读错误；不自动改投 ComfyUI，不盲目重发，也不套用 ComfyUI 特定 `Fault failed: 2` 的同实例重试。
- 对超时或断连等结果未知场景，错误语义应说明生成结果可能未知、未自动重试，请用户重新生成，避免暗示一定没有消耗 GPU 资源。
- 代理停止或 worker 被取消时，tela 分支单独处理。不能把空 `prompt_id` 误判为 ComfyUI 的“提交前取消”，也不能进入 ComfyUI submission reconciliation。
- 预检阶段的“不可用则跳过 tela”与请求发出后的“不跨节点故障转移”是两个不同边界。

### 7.3 重启恢复

数据库初始化只新增旁路表，不执行 `ALTER TABLE tasks`、不重建主表、不回填历史任务：

```sql
CREATE TABLE IF NOT EXISTS task_executors (
    task_id TEXT PRIMARY KEY,
    executor TEXT NOT NULL,
    FOREIGN KEY (task_id) REFERENCES tasks(id) ON DELETE CASCADE
);
```

首版只写 `executor='tela'`，ComfyUI 不写记录。现有 SQLite 连接已启用 `PRAGMA foreign_keys=ON`，任务过期清除删除 `tasks` 行时由外键级联清理对应旁路记录；该行为必须用测试锁定。旧版本程序可忽略此表，现有 `SELECT *` 和按字段构造的任务记录不依赖它。

| 记录 | 恢复行为 |
| --- | --- |
| 无 `task_executors` 记录 | 完全沿用现有 `recover_task()`、ComfyUI queue/history 对账和提交未知处理 |
| 有 tela 记录，状态为 `pending` | 沿用现有 pending 任务恢复失败语义，不重新执行原请求 |
| 有 tela 记录，状态为 `submitting/running/unknown` | 直接标记失败并提示 tela 图片任务已中断、无法恢复，请重新生成；不查询 ComfyUI history，不重新提交 tela，也不自动换节点 |

首版不保存完整原始 payload，也不增加 route 列。由于有 tela 记录的任务只可能是普通 t2i，上述规则足够；未来 tela 支持编辑或视频时，必须重新评估是否增加 `route_key`、请求快照或 job 恢复字段。

### 7.4 输出入库与 Design 查询

- 只接受与配置的 tela 源同源的内容 URL，或从已校验 URL 中提取图片 ID 后由 `TelaClient` 构造下载地址，避免把响应中的任意 URL 当作下载目标。
- `GET /v1/images/{id}/content` 流式下载到临时文件，继续执行现有单文件 512 MiB、最多 32 个、任务累计 1 GiB 的限制；本切片实际最多一张图片。
- 下载完成后调用现有 `store.complete()` 移动并登记输出，按既有顺序生成 `file_ids`。只有落盘和数据库登记完成，任务才标记成功。
- 查询接口和响应结构不变：成功时按 `file_ids` 生成 `image_urls`，令 `image_url=urls[0]`，并返回已保存的 `provider_task_id`；`pending/submitting/running/unknown` 对 Design 仍表现为 `pending`，失败仍为 `failed`。

## 八、后续路由映射（未实施）

以下内容保留长期候选设计，不构成首版配置或当前能力。

### 8.1 通用素材与模型规则

| 目标 | 规则 |
| --- | --- |
| 鉴权 | 配置 `api_key` 时带 `Authorization: Bearer`（或 `x-api-key`） |
| prompt | HTTP 接口只收字面量，不支持 `@file`；沿用对应路由已校验和转换后的 prompt |
| seed | 有值透传；缺失时沿用现有随机种子逻辑，随机值不作为重启重建依据 |
| size | 由现有宽高、比例和分辨率逻辑计算并对齐 32 倍数；不同能力必须分别与生产模板核对 |
| model | 后续按路由选择 `models.image` / `models.inpaint` / `models.video_ref2va` / `models.video_fl2va`，不能全部使用首版 `model` |
| quant | 仅在配置显式提供时发送；留空则继承 tela serve 启动参数 |
| 素材 | 仅在未来 `pass_local_paths=true`、tela 已启用 `--allow-local-paths` 且双方共享文件系统时传本地绝对路径；否则使用 `data:` URI，并同时受代理素材预算和 tela `--max-body-mb` 约束 |
| 输出 | 优先 `response_format=url` 后下载，避免大图 base64 常驻内存 |

### 8.2 图片编辑与 Vibe

| Design | tela 调用 | 关键字段 |
| --- | --- | --- |
| 编辑（1–16 图） | `POST /v1/images/edits` | H3-Image 权重；`images` 顺序对应 `<Picture 1..N>`，以及 `prompt`、`size`；提示引用语法不一致时由代理改写 |
| seedream_erase | `POST /v1/images/edits` | Ref2VA 系候选权重；首项为原图、顶层 `mask`=代理生成的 bbox PNG，由 tela 将首项转为 canvas；默认不强制传 `size`，并验证框外保持 |
| seedream_redraw | `POST /v1/images/edits` | Ref2VA 系候选权重；首项为原图、顶层 `mask`，额外参考图按确认后的 `images` 顺序传递；`denoise` 等参数实测后固化 |
| 多角度/重打光 H3 分支 | 多次 `POST /v1/images/edits` | 仅用于多角度显式 H3、重打光显式 H3 或灯光参考图分支，复用 DAG 编排和 H3 提示词转换，按顺序串行提交；默认 Qwen / Qwen-2509 路线不套用此映射 |

约束：H3-Image 为图像专用权重，不能带视频帧；局部 `canvas`/`mask` 编辑先按 Ref2VA 系候选权重做最小验证。编辑张数沿用现有路由的 `max_reference_images`，在未验证前不把 1–16 图稳定性视为 tela 已具备能力。代理现有 mask 为 RGB 白区编辑图，必须先用样本确认 tela 的 RGB/Alpha 与黑白区域语义。

### 8.3 视频

| Design | tela 调用 | 关键字段 |
| --- | --- | --- |
| t2v | `POST /v1/videos` | FL2VA 权重、`prompt`、`size`、`frames`、`seed`、`audio=generate` |
| i2v | `POST /v1/videos` | 首帧图放 `images`/`first_frame`，其余同上 |
| r2v | `POST /v1/videos` | `refs=[图片..., 音频...]`，保持 Design 参考顺序；含参考音频时 `audio=generate` |
| continuation | `POST /v1/videos` | 复用现有 FFmpeg 末帧抽取，落地为本地 PNG 后作为首帧 |

`frames` 先按 `duration × fps` 与 [src/workflows.py](../src/workflows.py) 的 `frames_offset` 规则计算并原样提交；该版 tela 会把显式 `frames>1` 向上取整到 `17k+5`，代理不重复实现网格对齐。任务完成后记录实际输出帧数、fps 和时长，供续片拼接与参数摘要使用。

视频提交返回 `202` 和 `vid_...` 后，才可将 job id 作为 `prompt_id` 落库并轮询 `GET /v1/videos/{id}`；下载 `GET /v1/videos/{id}/content` 后尽力 `DELETE /v1/videos/{id}`。重启时按 job id 继续轮询，遇到 404、TTL 过期或进程重启导致任务丢失则标记失败。停止服务时尽力删除在途视频 job。上述机制均不属于首版。

### 8.4 明确不映射

第二节列出的暂不接管能力，包括 enhance、multiframe_reference、control_video、Storyboard、扩图、全景、抠图、图层拆分和 Music3，均不进入 tela 分支；候选过滤阶段直接排除。

## 九、安全与边界

- 本地绝对路径只在未来显式开启 `pass_local_paths`、tela 已启用 `--allow-local-paths` 且为回环/共享文件系统时使用；其他部署使用 `data:` URI，并受 `max_total_asset_bytes` 与 tela `--max-body-mb` 约束。
- 素材 URL 继续走现有 `_validate_input_url` 校验（私网/回环需显式放行），不因接入 tela 放宽。
- `api_key` 不写日志；非回环地址缺少 `api_key` 时 tela 预检失败。
- 输出沿用 `max_output_bytes`、`max_output_files`、`max_total_output_bytes` 限制。
- tela 的视频队列、job TTL 和图片 artifact 保留量由服务端配置；代理按自身输出清理策略管理已下载文件，不依赖固定的“最近 64/32”限制。

## 十、改动清单

### 10.1 `image.t2i` 首版

| 文件 | 改动 |
| --- | --- |
| `src/tela.py`（新增） | `TelaClient`：健康/模型预检、同步 t2i、图片 ID 提取、同源内容下载、超时和 HTTP 错误分类；不提前实现视频或素材编辑 |
| [src/proxy.py](../src/proxy.py) | t2i 资格分类与参数传递、逻辑候选选择、tela worker、输出收尾、取消和恢复分支 |
| [src/workflows.py](../src/workflows.py) | 暴露 t2i 模式判断，抽取尺寸/seed 共用解析，加入 `tela` 配置键及首版子键校验 |
| [src/tasks.py](../src/tasks.py) | 新建 `task_executors` 表，提供 tela 执行器记录的写入和查询；不改 `tasks` 主表、不回填旧任务，并验证级联删除 |
| [config.yaml](../config.yaml) | 增加上文默认关闭的首版 `tela` 段 |
| [src/comfy.py](../src/comfy.py) | 首版原则上不改；若抽取少量公共选择逻辑，必须保证 `tela.enabled=false` 时现有选择、计数和恢复行为不变 |
| [src/desktop_services.py](../src/desktop_services.py) | 仅当设置保存会丢失 `tela` 段时做最小保留修复；不增加 QML |
| `tests/test_tela_client.py`、`tests/test_proxy_tela.py`（新增）及现有任务/工作流/桌面设置测试 | 映射、资格、调度、指纹、旧库兼容、级联删除、失败、恢复、输出和配置保留回归 |
| 文档 | 实现并完成模拟验收后，同步 README 当前行为、AGENTS 文件职责、Windows 核验记录；未实机验证项继续明确标注 |

### 10.2 后续切片

通用节点对象、`providers` 能力列表、多模型配置、素材上传、视频轮询/删除、QML 地址与负载展示均留给后续切片，不作为首版完成条件。

## 十一、测试计划

### 11.1 首版模拟验收

1. **资格矩阵**：普通 minimax t2i 进入；参考图 edit、Storyboard、Vibe、全景、Seedream、Nano、outpaint、erase、enhance、抠图、图层拆分及 `n>1`、缺失/空白 prompt 均按设计排除或留在 ComfyUI。
2. **生产参数对照**：覆盖 `ratio`/`aspect_ratio` 优先级、1K/2K/4K、显式尺寸、缺省 16:9/4MP、比例别名、32 对齐、`seed=0` 和随机 seed；将 tela 请求与同一 payload 的生产渲染节点值逐项比较。
3. **HTTP 协议**：使用 `httpx.MockTransport` 或 Fake tela 覆盖成功 url 响应、图片下载、400/401/429/500、超时、断连、畸形 `data`、非同源 URL 和下载大小限制；断言不发送 `images/mask/frames`。
4. **调度**：覆盖 tela 空闲、单任务满载、离线、模型不匹配、ComfyUI 不兼容、最少活动数与同数轮转；断言提交前可跳过 tela，选中后不跨节点重试，关闭 tela 时原行为不变。
5. **任务与去重**：断言 `provider` 仍为 `minimax`、任务 ID 前缀不变、指纹不含执行器、相同活动 payload 仍复用任务、tela 记录在请求前落库；使用没有 `task_executors` 表和记录的旧数据库验证 `tasks` 结构不被改写、旧任务仍走 ComfyUI，并验证删除任务时旁路记录级联清理。
6. **恢复与取消**：覆盖 tela `pending/submitting/running/unknown` 重启、代理停止和 worker cancellation；断言不调用 ComfyUI `/history`、不重新提交、不自动换节点，ComfyUI 原有恢复回归不变。
7. **端到端路由**：用 Fake tela、真实 SQLite 任务库和输出目录跑完创建任务、轮询 pending、下载、`store.complete()`、success 和 `/__proxy/files/{file_id}`；校验 `image_urls`、首图 `image_url` 与 `provider_task_id`。
8. **配置与桌面回归**：校验未知键提醒、非回环缺少 API key、非法 URL，以及桌面设置保存后 `tela` 段仍存在。最后执行 Ruff 和全量 `unittest`。

按 [AGENTS.md 的验收口径](../AGENTS.md#35-验收口径)，上述模拟与生产配置渲染通过即可证明对应协议和状态链路，但不得描述为真实 GPU 生成或真实云端返回。

### 11.2 后续测试与 Windows 实机

- 编辑、mask、素材路径/data URI、视频轮询和清理等测试在对应切片加入，不要求首版提前覆盖。
- Windows 实机在实现后执行：安装 tela → `tela doctor` → `tela serve` → 确认 `/v1/models` → 配置开启 → 普通文生图 → Design 查询与画布显示，并记录实际模型标识、尺寸、seed、耗时、显存和画质抽样。证据写入 [VERIFICATION-WINDOWS.md](../VERIFICATION-WINDOWS.md)。
- 真实 GPU 验收前，不得把 tela 文生图写成“已支持”“已出图”或“性能已验证”。

## 十二、未验证项

- Windows 本机尚未安装、启动或用 GPU 验证该版本；H3-Image 的实际模型标识、文生图请求兼容性、输出下载和 Design 画布显示均未取得真实证据。
- 同步出图在 16MP 下的客户端超时、显存峰值、耗时和失败表现尚未验证。
- 实际视频输出帧数与 `17k+5` 向上取整后的时长、fps，以及续片拼接影响。
- HTTP `upscaler` 的模型、目标尺寸、图片/视频输入输出和下载语义（决定 `enhance` 后续如何专项接管）。
- 16 参考图编辑在 H3-Image 上的稳定性、耗时，以及 Design `<Picture N>` 与 tela 提示引用语法的对应关系。
- Ref2VA `canvas`/`mask` 的 RGB/Alpha、黑白区域语义、框外保持和额外参考图顺序。
- `first_frame`、`refs` 与音频混合时的实际字段优先级。
- H3-Image、Ref2VA、FL2VA 之间切换的权重卸载/重载成本与显存峰值。

以上结论在实机验证前不得写入“当前行为”，验证通过后再更新 README 与核验分册。
