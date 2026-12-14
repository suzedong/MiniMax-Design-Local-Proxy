> **状态**：`image.t2i` 首个切片及独立开关控制的 `image.edit` 第二切片均已完成代码和模拟协议、调度、取消/恢复、提交边界及下载回归，两个开关的代码缺省均为 `false`，桌面设置已提供两个开关、服务地址和模型标识入口，主控制台环境卡可查看各节点活动容量和缓存预检状态。Windows 已验证真实服务启动、模型预检、代理加载、1K/4MP/16MP 单次 GPU 文生图/下载、一组双任务并发调度及一次双图编辑；Ref2VA 局部重绘只保留少量直接 HTTP 历史探针，硬边单框样本的框外逐像素保持成立；`denoise=1.0` 的一个合成样本生成了目标盆栽但残留红色内沿。tela 明确不承担擦除，Ref2VA 擦除不列入接入计划，局部重绘也尚未接入生产代理。性能、画质和多图覆盖仍只有少量样本。其余能力仍为后续候选设计，不代表当前程序行为；当前使用规则以 [README](../README.md#可选-tela-文生图与参考图编辑执行器编辑单独关闭) 为准。
> **核对日期**：2026-12-14。
> **上游依据**：[sfumato-ai/tela](https://github.com/sfumato-ai/tela) `docs/cli.md`、`skills/tela/SKILL.md`、`skills/tela/tasks/serve.md`、`comfyui/tela_nodes.py`；[panxxpan/Tela-H3-Studio](https://github.com/panxxpan/Tela-H3-Studio) `README.zh-CN.md`。
> **能力调研**：上游固定版本、HTTP/素材边界和逐能力候选映射以[能力分析第四章](minimax-design-comfyui-capability-analysis.md#四tela-候选节点调研与普通图片接入)为准；本文保留首版及第二切片实现记录和后续目标设计，真实生成结论以 [Windows 核验记录](../VERIFICATION-WINDOWS.md) 为准。
> **目标**：在 Windows 本机运行 `tela serve`，把它作为与现有 ComfyUI 实例同池调度的另一类生成节点。

## 一、结论

- tela 是纯 C++/CUDA 引擎，仅支持 RTX 30/40/50（`sm_86`/`sm_89`/`sm_120`）、CUDA 12.8+（Windows 驱动 572+），通过安装脚本或压缩包部署，单进程串行使用 GPU。
- 它对外是 **OpenAI 风格 HTTP**，不是 ComfyUI `/prompt` 协议，因此不能直接填入 [config.yaml](../config.yaml) 的 `comfyui.base_urls`：现有实例池与任务执行都绑定 ComfyUI 的 `/upload/*`、`/prompt`、`/history` 和工作流模板。
- 可行做法是在调度层形成 ComfyUI 与 tela 的**逻辑统一候选池**，并为 tela 增加独立 `TelaClient`。首版不重写 ComfyUI 实例池，也不强行统一两种节点的内部实现。
- 首个实施切片接管**普通 minimax 文生图**，第二切片增加独立开关控制的**普通 minimax 1–16 图编辑**。tela 节点不读取或渲染 ComfyUI `workflows` 模板，分别映射为 `/v1/images/generations` 与 `/v1/images/edits`；局部 mask、专用图片工具、视频和 DAG 仍留待后续独立切片。当前资格、参数和限制以 [README 的 tela 章节](../README.md#可选-tela-文生图与参考图编辑执行器编辑单独关闭)为准。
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

资格分两层计算：`schedule_generation()` 只根据 `kind/provider/spec.mode/vibe_dag_id/workflow_provider/n/prompt` 和开关得到内存中的 `route_key`；worker 在发出请求前再通过共用尺寸解析确认能否构造 tela 参数，不能可靠构造时不发 tela 请求并回到 ComfyUI。`route_key` 只传给本次新建任务的 worker，不写入 payload、请求指纹或 `tasks` 主表；复用已有活动任务时沿用原 worker，不重新路由。重启恢复只凭 `task_executors` 中是否存在 tela 记录区分执行器，不从不完整的 `kind/provider` 反推原始模式。

以下能力即使没有参考图，也不得因“看起来像文生图”而进入首版：

- `provider=openai` 的全景请求；
- 带 `_storyboard` 的 Storyboard 总图请求；
- 带 `vibe_dag_id` 的多角度、重打光等 Vibe 请求；
- Seedream、Nano、高清、抠图、图层拆分等其他 provider 或专用路由。

首版不实现 `providers` 配置列表，t2i 资格由上述代码条件硬性限定。后续 edit 切片已引入独立的 `tela.image_edit_enabled`；erase、视频或 Vibe 等其他能力仍需各自显式能力键和配置，不能提前把配置示例中的未来能力当成已生效功能。

### 2.2 原有程序的代码保护红线

tela 开发不得以改变现有 ComfyUI / Design 代理行为为代价。以下是实现时必须满足的代码硬约束：

- **默认关闭且零网络行为**：`tela.enabled` 缺省或为 `false` 时，`schedule_generation()` 不产生 t2i/edit 路由键，worker 不构造 tela 请求，不执行 `/health`、`/v1/models` 或图片请求，也不进入 tela 候选池；总开关开启而 `image_edit_enabled=false` 时，编辑同样不产生任何 tela 请求。`process_task()` 必须在原 `_select_instance()` 之前完成“未处理即继续”的早返回判断，关闭时实际执行原有语句序列。
- **不改共享 ComfyUI 机制**：不修改 `ComfyUIInstancePool`、`_select_instance()`、`_wait_and_complete()`、ComfyUI 提交未知对账、`Fault failed: 2` 重试及原有取消/恢复策略。tela 使用独立客户端、活动计数和 `finally` 释放，不占用 ComfyUI 的 URL 计数。
- **不做顺手重构**：t2i/edit 分类、HTTP 协议和请求转换放在独立模块；`workflows._context()` 与 `render()` 默认不改，只新增只读复用包装。若确需抽取共享函数，只能做逐 payload 等价的机械调整，并通过调整前后对照测试。不得借接入 tela 改变比例、分辨率、seed、模板默认值或现有节点绑定。
- **主表零迁移**：执行器元数据只写入 `task_executors` 旁路表，**不给 `tasks` 主表加列、不重建或迁移主表、不回填历史任务**。没有 tela 记录的任务一律按 ComfyUI 处理；旧版本程序可以忽略该表，现有任务查询、文件登记和清除逻辑不依赖它。
- **恢复/取消按历史记录分流**：只要任务已有 tela 记录，即使当前 `tela.enabled=false`，恢复和取消也不得进入 ComfyUI queue/history、提交对账或重新调度；无记录任务才走原逻辑。
- **不扩大界面和配置影响**：不改变现有桌面开关、各能力默认接管状态和既有生产配置值；tela 桌面设置只管理 `enabled`、`image_edit_enabled`、`base_urls`、`model`，保存时保留 `api_key`、`quant` 等其他键，不重写或丢失其他配置段。
- **回归门禁**：必须通过全量 Ruff / 单元测试、旧数据库与旧任务恢复回归，以及 `tela.enabled=false` 的端到端文生图回归和编辑开关关闭时的 ComfyUI 回退回归。任何现有 ComfyUI 回归失败都必须先修复，不能以“默认关闭”为由跳过共享代码的回归。

### 2.3 后续首批候选范围

普通参考图 `image.edit` 已作为独立第二切片实施：保留与 t2i 相同的容量、提交后不回退和执行器恢复分流，另外处理参考图顺序、data URI、编辑尺寸语义及提交前请求大小校验。其实现状态和真实样本见 [10.2](#102-imageedit-第二切片已实施)；下列事项仍未实施，各自需要独立的请求映射、测试和恢复设计。

| 分类 | 端点 / 请求类型 |
| --- | --- |
| Seedream | `seedream_redraw` 仅完成 [8.2](#82-局部编辑与-vibe) 所述直接协议探针，未实施代理接管；`seedream_erase` 已明确排除，不进入 tela 接管计划 |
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

| 位置 | 首版实现 | 后续影响 |
| --- | --- | --- |
| [src/comfy.py](../src/comfy.py) `ComfyUIInstancePool` | 保持不变；tela 使用独立活动计数，不占用 ComfyUI URL 计数 | 后续能力增多后再决定是否抽象带类型、能力和上限的通用节点模型 |
| [src/comfy.py](../src/comfy.py) `ComfyUIClient` | 保持 `/upload/*` → `/prompt` → `/history` → `/view`；tela 在 `src/tela.py` 独立实现 `/v1/images/*` | 后续视频再增加 `/v1/videos` 客户端 |
| [src/proxy.py](../src/proxy.py) `CompatibilityPreflight` | ComfyUI `/object_info` 预检不变；tela 单独使用 `/health` + `/v1/models` | 不把两类协议混入同一预检缓存 |
| [src/proxy.py](../src/proxy.py) `schedule_generation()` | 对新任务计算并传递内存 `route_key`；请求指纹、provider 和任务去重规则不变 | 后续路由需独立能力键，不能从旧任务反推 |
| [src/proxy.py](../src/proxy.py) `process_task()` | 在 `manager.render` 和 `_select_instance()` 前进入 tela helper；未提交时返回 `False` 并继续原 ComfyUI 语句序列 | 编辑已复用同一提交与恢复边界；后续视频仍需单独设计 |
| [src/proxy.py](../src/proxy.py) `recover_task()`、取消处理 | 查询 `task_executors` 后分流；tela 图片任务不做 ComfyUI 对账，活动中断直接明确失败 | 后续视频若有 job id，再设计轮询恢复 |
| [src/workflows.py](../src/workflows.py) `spec_for()`、`_context()` | 新增只读 t2i/edit 判断和共用尺寸/seed 参数解析；现有转换与节点绑定不变 | 后续能力按各自 payload 增加映射 |
| [src/workflows.py](../src/workflows.py) 配置键白名单 | 已加入 `tela` 顶层段及 t2i/edit 子键校验 | 后续配置随对应切片加入 |
| [src/tasks.py](../src/tasks.py) | 已新建 `task_executors` 旁路表及读写方法；`tasks` 主表结构不变，无旁路记录按 ComfyUI 处理 | 后续可扩展执行器值，但不能改变旧任务语义 |
| [src/desktop_services.py](../src/desktop_services.py) | 已增加 tela 两个开关、URL 列表和模型的加载、校验与保存；高级键及其他配置段继续保留 | 主控制台环境卡已显示节点活动/容量与缓存预检状态，不展示历史趋势 |

## 四、调度、预检与节点状态

### 4.1 首版逻辑节点与负载选择

首版没有新增统一节点类；设计上的候选可表示为：

```text
Candidate = { executor: "comfyui" | "tela", base_url, active, capacity }
```

- `comfyui`：继续按生产模板执行 `/object_info` 兼容性预检，保持现有活动计数和平局轮转。
- `tela`：当前普通图片分支提供 `image.t2i` 和独立开关控制的 `image.edit`，每个 base URL 的活动容量固定为 **1**；已有同步生成或编辑请求时直接排除，不在代理内形成 tela 排队队列。
- 先排除满载 tela 节点，再按 tela 池既有顺序尝试空闲候选。首版不做跨池全局负载排序或轮转：在原 ComfyUI `_select_instance()` 前依次尝试 URL 有效、未满载的 tela 节点；全部在提交前不可用时，才进入原 ComfyUI 选择。ComfyUI 内部仍由现有 `candidates()` 按活动数升序排列，并在预检失败时尝试下一个实例，同数平局继续使用其轮转起点。实现不修改 `ComfyUIInstancePool`，不使用“活动数 / 无限的 ComfyUI 上限”这种不可比较的归一化负载；两个独立计数池之间也不存在跨池原子快照，实际占用分别由各自的锁保护。
- tela 满载、离线、模型不匹配、尺寸无法解析，或编辑参考图/请求体在提交前准备失败时，可在**提交前**跳过 tela 并回到原 ComfyUI 选择；首版不为反向回退改写 `_select_instance()`，ComfyUI 全部预检失败时保持现有错误语义。如果没有可用本地节点，则沿用现有任务失败语义。
- 选择时占用节点活动计数，请求和输出下载结束后释放。任务仍只在一个节点上执行。
- `instance_url` 继续保存 tela base URL；`task_executors` 中的 tela 记录负责恢复分流，不使用 `tela:<host:port>` 替代 URL，也不改变现有 `comfy_<uuid>` 任务 ID 前缀。

代码接入点保持固定：

1. `schedule_generation()` 在 `spec_for()` 后计算 `route_key`，经 `_run_scheduled_process()` 以独立关键字参数传给 `process_task()`；`_run_scheduled_recovery()` 不接收、也不重新推断该参数。
2. `process_task()` 在现有 `_select_instance()` 前调用独立的 tela 分支 helper。helper 返回 `False` 表示尚未发出 tela 请求且未接管任务，调用方继续执行下面原封不动的 ComfyUI 代码；成功完成并入库后返回 `True`，随后直接结束本次 worker。
3. 参数无法构造、tela 不可用或未被选中时，helper 必须先释放已取得的 tela 计数，再返回 `False`。一旦调用同步图片生成或编辑 HTTP，后续异常或取消直接交给 `process_task()` 现有外层异常处理，不得返回 `False` 后换 ComfyUI 重生成。
4. tela 分支自行维护 `try/finally`，覆盖生成/编辑、下载和 `store.complete()`，在正常、异常及 `CancelledError` 路径只释放一次自己的活动计数。原有 ComfyUI `selected` 仍为 `None`，外层 `finally` 不会误释放 tela 计数；任务终态和耗时指标继续复用外层逻辑。

后续若为 ComfyUI 引入明确并发上限或为不同 tela 模型增加容量规则，再扩展归一化负载和通用节点对象；不得在首版为了未来抽象重写全部恢复与健康检查。

### 4.2 预检

- ComfyUI 节点：行为不变，仍检查当前任务所需模板或现有生产模板兼容性。
- tela 节点：`GET /health` 确认进程可用，`GET /v1/models` 确认配置的 `tela.model` 可见；启用但未配置模型时，tela 候选不可用并记录明确配置错误。
- 预检使用独立短超时；成功和失败结果均按 `tela.preflight_cache_seconds` 缓存（默认 30 秒），避免每个任务都重复探测。
- 预检失败只影响 tela 候选，不得让整个实例池拒绝新任务，也不得改变 ComfyUI 原有可用性判断。
- 预检通过不代表真实 GPU 生成、模型切换成本或输出质量已验收。

## 五、配置设计

```yaml
tela:
  # 总开关默认关闭；开启后允许符合条件的普通 minimax 文生图。
  enabled: false
  # 普通参考图编辑的独立开关，缺省 false；不影响文生图。
  image_edit_enabled: false
  base_urls:
    - "http://127.0.0.1:8765"
  # 配置后发送 Authorization: Bearer；非回环地址必须配置。
  api_key: null
  # 启用时填写 GET /v1/models 中可见的精确模型标识，不硬编码文件名。
  model: null
  # 为 null 时不发送 quant，继承 tela serve 启动参数。
  quant: null
  preflight_cache_seconds: 30
```

首版校验与边界：

- `tela` 加入 [src/workflows.py](../src/workflows.py) 的顶层已知键集合；`enabled`、`image_edit_enabled`、`base_urls`、`api_key`、`model`、`quant`、`preflight_cache_seconds` 纳入子键校验，未知子键给出提醒而不是静默忽略。
- `base_urls` 仅接受 `http://`/`https://`，规则与 `comfyui.base_urls` 一致；非回环地址必须同时配置 `api_key`。
- 单个 tela 节点容量固定为 1，首版不提供调大并发的配置。
- 生成/编辑等待与下载继续使用当前图片任务的 900 秒预算，不新增第二套互相漂移的 `image_request_timeout_seconds`。
- 首版不加入 `pass_local_paths`、`providers`、`models.inpaint/video_*`、视频轮询间隔或任务 TTL 等后续配置；对应能力实施时再添加。
- 桌面设置管理 `tela.enabled`、`image_edit_enabled`、`base_urls` 和 `model`：URL 按每行一个节点解析、规范化并要求至少一个合法 HTTP(S) 地址，模型留空保存为 `null`。`api_key`、`quant`、`preflight_cache_seconds` 等高级键仍由配置文件维护并在保存时保留；tela 变更需重启代理。主控制台环境卡显示 tela 开关、各节点活动数/固定容量和缓存预检结果，健康刷新本身不发起新的节点探测。

## 六、图片请求与参数映射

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

- 优先在 [src/workflows.py](../src/workflows.py) 新增只读公开包装，复用现有 `_context()` 和 `_ratio_dimensions()`；若确需抽取共享函数，必须保持 `_context()`、`render()` 及最终节点值逐 payload 等价并通过对照测试。禁止另写一套近似比例算法，也不让 tela 参数构造修改原 `payload`、`spec` 或 ComfyUI workflow。
- `ratio` 优先；仅当 `ratio` 不存在时才用 `aspect_ratio` 补位。
- `resolution` 的 `1K/2K/4K` 继续分别映射约 `1/4/16 MP`；有比例但无分辨率时沿用该 spec 的 `ratio_dimensions.default_megapixels`，生产当前值以 `config.yaml` 为准。
- 显式 `size`、`width/height`、比例别名和 32 像素对齐必须与生产模板渲染结果一致，并用“tela 请求参数 ↔ 实际节点值”的回归测试锁定。
- 完全没有 `ratio/aspect_ratio/size/width/height` 时，不能省略 tela `size`，也不能误用默认 1 MP。已通过共享解析复用当前 H3 t2i 模板自身的 **16:9、4 MP** 默认值，生产配置对应 `2560×1440`；无法可靠取得宽高时，tela 不参与本次候选，请求仍可走 ComfyUI。
- 显式 `seed=0` 必须保留；缺失或为 `null` 时按现有规则随机生成一次。随机值可按现有展示参数处理，但不进入请求指纹，也不作为重启后重建请求的依据。
- prompt 直接使用已通过资格校验的非空白字符串；不继承 ComfyUI 参考模板中的示例 prompt。

### 6.3 普通参考图编辑第二切片（已实施）

- 独立开关 `image_edit_enabled` 缺省关闭；资格同时排除 Vibe/Storyboard、专用 `workflow_provider` 和擦除、扩图、全景等内部标记，只覆盖普通 minimax 1–16 图编辑。
- 使用 `POST /v1/images/edits` 和 JSON `images` data URI 数组，顺序沿用 `reference_sources()`；参考图下载复用 ComfyUI 素材 URL 安全校验，不增加 ComfyUI 上传计数。
- 编辑不套用 t2i 的默认 `16:9 / 4MP`。能确定有效宽高时发送 `size`；没有比例、显式尺寸或分辨率要求时省略；只有分辨率/百万像素要求而无法确定宽高时回退 ComfyUI。具体资格、固定请求大小限制和提交前准备顺序以 [README 当前行为](../README.md#可选-tela-文生图与参考图编辑执行器编辑单独关闭)为准。
- 一旦写入 submitting，编辑与 t2i 共用不回退、不跨节点重试、输出下载、执行器恢复和取消分流。模拟回归及一次双图真实样本见 [公共自动化记录](../VERIFICATION.md#tela-图片编辑资格协议与提交边界回归2026-12-13)和 [Windows 真实证据](../VERIFICATION-WINDOWS.md#tela-真实双图编辑与模拟回归2026-12-13)。

## 七、任务生命周期、输出与恢复

### 7.1 创建与执行

1. `schedule_generation()` 仍先调用 `manager.spec_for()`，再计算 `kind/provider/完整 payload` 的规范化 SHA-256 指纹；`executor` 和 `image.t2i`/`image.edit` 路由均不进入指纹；`route_key` 只存在于后台 worker 内存参数中。
2. 新任务继续保存 `provider=minimax`。不能因为实际执行器是 tela 就改写 provider，否则图片任务查询会被当成非 minimax 请求转发云端。
3. 活动任务去重、全局 `server.max_active_tasks`、prompt 和展示参数逻辑不变。复用活动任务时沿用该任务已有执行过程，不重新选择执行器。
4. worker 选择 tela 后，调用新增的 `mark_tela_submitting(task_id, instance_url)`：在同一把任务锁和一个事务内写入/确认 `task_executors` 记录，并更新既有 `tasks` 行的 `status='submitting'`、`instance_url`、`error=NULL` 和 `updated_at`，活动状态条件与现有 `mark_submitting()` 一致。该方法成功返回后才允许发出首个 tela HTTP 请求；ComfyUI 继续调用原 `mark_submitting()`。`tasks` 主表结构不变，`TaskRecord` 不增加执行器字段，恢复流程通过独立查询或只读 LEFT JOIN 获得执行器。没有旁路记录的旧任务和新任务一律按 ComfyUI 处理。
5. tela 请求成功并取得图片 ID 后，可把 `img_...` 作为 `provider_task_id` 保存；该 ID 是图片产物标识，不是可用于 history 对账的异步 job id。

### 7.2 失败与取消

- tela 请求超时、连接中断、4xx/5xx、响应畸形或图片下载失败时，任务进入现有失败状态并返回可读错误；不自动改投 ComfyUI，不盲目重发，也不套用 ComfyUI 特定 `Fault failed: 2` 的同实例重试。
- 对超时或断连等结果未知场景，错误语义应说明生成结果可能未知、未自动重试，请用户重新生成，避免暗示一定没有消耗 GPU 资源。
- `_handle_worker_cancellation()` 在通用 `prompt_id` 判断和 `_schedule_recovery(force=True)` 之前查询执行器记录。活动任务已有 tela 记录时，直接按“同步图片请求中断、结果未知且不可恢复”标记失败，不调度恢复、不做 ComfyUI submission reconciliation；尚无 tela 记录的 pending/提交前阶段继续沿用原取消语义。任务已到 success/failed 等终态时不得被取消处理覆盖。即使 `tela.enabled=false`，该历史记录分流仍生效。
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

`recover_task()` 必须在状态守卫之后、Storyboard 分支以及创建/探测任何 ComfyUI client、`_probe_recovery_prompt()`、`_find_prompt_id()` 之前完成 tela 短路。tela 的 `submitting/running/unknown` 直接复用现有失败更新和外层 `finally` 指标计数，不调用实例 `acquire()`，也不进入周期恢复重试；当前配置是否启用 tela 不影响该判断。启动时 pending 任务现有的直接失败路径本身不会查询 history，无需为它重新提交请求。

首版不保存完整原始 payload，也不增加 route 列。由于有 tela 记录的任务只可能是普通 t2i，上述规则足够；未来 tela 支持编辑或视频时，必须重新评估是否增加 `route_key`、请求快照或 job 恢复字段。

### 7.4 输出入库与 Design 查询

- 只接受与配置的 tela 源同源的内容 URL，或从已校验 URL 中提取图片 ID 后由 `TelaClient` 构造下载地址，避免把响应中的任意 URL 当作下载目标。
- `GET /v1/images/{id}/content` 流式下载到临时文件，复用现有单文件 512 MiB 和任务累计 1 GiB 的当前默认上限；本切片最多一张图片，不涉及最多 32 个输出文件的 ComfyUI 文件数限制。实际限额以 `comfyui` 图片实例配置为准。
- 从生成请求开始到下载完成共用现有图片任务 900 秒 deadline，不为生成和下载分别增加可叠加的无限等待。下载使用独立临时文件；调用 `store.complete()` 前发生异常或取消时由 tela helper 清理临时路径，移交 `store.complete()` 后由其负责移动和失败清理。
- 下载完成后通过 `asyncio.to_thread(store.complete, ...)` 移动并登记输出，按既有顺序生成 `file_ids`，并把图片 ID 作为 `provider_task_id` 传入。只有落盘和数据库登记完成，任务才标记成功；晚到的完成回调不能把已失败任务改回成功。
- 查询接口和响应结构不变：成功时按 `file_ids` 生成 `image_urls`，令 `image_url=urls[0]`，并返回已保存的 `provider_task_id`；`pending/submitting/running/unknown` 对 Design 仍表现为 `pending`，失败仍为 `failed`。

## 八、后续路由映射（普通编辑除外）

以下内容保留尚未实施的长期候选设计；普通 minimax `image.edit` 首片已在 6.3 和 10.2 记录。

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

### 8.2 局部编辑与 Vibe

| Design | tela 调用 | 关键字段 |
| --- | --- | --- |
| seedream_redraw | `POST /v1/images/edits` | Ref2VA 系候选权重；首项为原图、顶层 `mask`，额外参考图按确认后的 `images` 顺序传递；`denoise` 等参数实测后固化 |
| 多角度/重打光 H3 分支 | 多次 `POST /v1/images/edits` | 仅用于多角度显式 H3、重打光显式 H3 或灯光参考图分支，复用 DAG 编排和 H3 提示词转换，按顺序串行提交；默认 Qwen / Qwen-2509 路线不套用此映射 |

范围决策（2026-12-14）：**tela 不承担擦除**，`seedream_erase` 不进入候选接入、测试或优化；现有擦除仅使用 Qwen-Image-Edit-2511，关闭本地开关或未命中白名单时走云端。上表中的 `seedream_redraw` 仅保留历史候选调研，不表示已批准接入。

约束：H3-Image 为图像专用权重，不能带视频帧；局部 `canvas`/`mask` 编辑按 Ref2VA 系候选权重验证。普通编辑虽已接入，1–16 图稳定性和 `<Picture N>` 提示引用对应关系仍未验证，不能把资格上限当成质量或容量结论。

2026-12-13 的 `run-001` 已在本机 `v0.5.19` 确认：原图作为唯一 `images`、顶层传现有黑底白色矩形灰度 mask、不显式传 `canvas` 时，路由会把原图接线为 canvas，请求成功且输出保持 `1024×1024`；该硬边单框样本的 mask 外像素完全不变。上游固定版本源码的 mask 路径读取 RGB luminance：白色为重新生成、黑色为保留、灰色为软混合，灰色会启用 `diff-diffusion`；PNG Alpha 不是这条普通灰度路径的等效掩码。现有 Qwen 的框内涂黑画布和“只修改黑色方块”提示词没有用于这次请求，也不能直接视为 tela 的必要输入；多 bbox、灰度/羽化、RGBA Alpha、其他尺寸和额外参考图仍需专项验证。

`run-001` 的 `denoise=0.85` 样本未把红块替换为提示词要求的盆栽；2026-12-14（本地时间）追加的 `run-003` 保持其他输入不变，仅提高到 `denoise=1.0`，已在框内生成目标盆栽，但原 mask 内沿仍有明显红色残留。因此当前仍只确认协议接线和这些硬边单框样本的框外保持；一次合成图的语义变化不等于内容替换、边缘融合或画质通过，也不构成擦除接入依据。`run-002` 尝试的上游 Flex LoRA + LCM/knots 配方被当前 HTTP 策略以 `option 'lora' is not allowed over HTTP` 拒绝，完整官方配方尚未复现。2026-12-14 已明确 tela 不承担擦除，不再把 mask 扩张/羽化、残边优化或更多擦除样本列为后续工作；若未来另行批准局部重绘，需重新确定范围、参数假设和验收标准，不能把单次成功出图当成重绘能力可用。原始样本与数值见 [Windows 探针记录](../VERIFICATION-WINDOWS.md#tela-ref2va-局部重绘协议探针2026-12-13)。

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
- tela 单图下载沿用 `max_output_bytes` 与 `max_total_output_bytes`；`max_output_files` 只约束 ComfyUI 多输出任务，本切片最多一张 tela 图片。
- tela 的视频队列、job TTL 和图片 artifact 保留量由服务端配置；代理按自身输出清理策略管理已下载文件，不依赖固定的“最近 64/32”限制。

## 十、改动清单

### 10.1 `image.t2i` 首版（已实施）

| 文件 | 改动 |
| --- | --- |
| `src/tela.py`（新增） | t2i 资格与请求转换、`TelaClient` 健康/模型预检、同步生成、图片 ID 提取、同源下载、错误分类，以及独立活动计数/轮转；不提前实现视频或素材编辑 |
| [src/proxy.py](../src/proxy.py) | 只改 `schedule_generation()` 的路由参数传递、`process_task()` 的 ComfyUI 前早返回，以及 `recover_task()`、`_handle_worker_cancellation()` 的历史执行器分流；不重写 ComfyUI 主链路 |
| [src/workflows.py](../src/workflows.py) | 增加只读尺寸/seed 复用包装，加入 `tela` 顶层及首版子键校验；`_context()`、`render()` 和现有模板绑定行为不变 |
| [src/tasks.py](../src/tasks.py) | 新建 `task_executors` 表，提供 `mark_tela_submitting()` 和执行器查询；不改 `tasks` 主表、不回填旧任务，并验证级联删除 |
| [config.yaml](../config.yaml) | 增加上文默认关闭的首版 `tela` 段 |
| [src/comfy.py](../src/comfy.py) | 首版不改；不在 `ComfyUIInstancePool` 中混入 tela URL、容量或恢复逻辑 |
| [src/desktop_services.py](../src/desktop_services.py) | 首版未修改；保存路径已通过 `tela` 段保留回归，后续桌面设置切片见 10.3 |
| `tests/test_tela_client.py`、`tests/test_proxy_tela.py`（新增）、`tests/proxy_state_support.py` 及现有桌面设置测试 | 覆盖映射、资格、调度、指纹、旧库兼容、级联删除、失败、恢复、输出、文件下载和配置保留；各模块测试数量与质量门禁结果统一记入公共核验记录 |
| 文档 | 已同步 README 当前行为、AGENTS 文件职责、公共/Windows 核验记录、能力分析和本文；未实机验证项继续明确标注 |

### 10.2 `image.edit` 第二切片（已实施）

| 文件 | 改动 |
| --- | --- |
| [src/tela.py](../src/tela.py) | 增加普通编辑资格、`image_edit_enabled` 配置读取、`/v1/images/edits` 请求与本地请求体校验，保留统一响应、超时和下载语义 |
| [src/workflows.py](../src/workflows.py) | 公开既有参考图顺序读取，增加编辑尺寸/seed 参数解析和新配置键提醒 |
| [src/comfy.py](../src/comfy.py) | 增加返回 MIME 的安全素材下载包装；原 ComfyUI 上传和资产累计行为不变 |
| [src/proxy.py](../src/proxy.py) | 增加编辑路由、参考图预下载、data URI 构造、候选前准备及 submitting 后调用编辑接口；不改变任务主表和执行器恢复机制 |
| `tests/test_tela_client.py`、`tests/test_proxy_tela.py`、`tests/proxy_state_support.py` | 覆盖协议、资格、尺寸、顺序、开关、提交前回退、提交后不回退和执行器持久化；全量结果见公共核验记录 |
| 文档与证据 | 同步 README、AGENTS、能力分析和核验记录；真实双图预览、摘要和哈希归档到 `docs/assets/evidence/tela-edit-20261213/` |

### 10.3 桌面设置切片（2026-12-14，已实施）

- `DesktopSettings`、`SettingsDraft` 和 QML 增加 `enabled`、`image_edit_enabled`、`base_urls`、`model`；URL 复用 HTTP(S) 规范化校验，模型空字符串保存为 `null`，其他 tela 高级键原样保留。
- 四个字段变化均要求重启代理；十项云端接管开关仍对新任务即时生效。设置窗口新增独立 tela 面板，后续网关档案和导入预览编号顺延。
- 服务层往返与无效字段修复、Qt 属性通知和真实鼠标点击、QML 滚动布局、重启判定及全量质量门禁已通过模拟回归；未因此提交真实生成任务。

### 10.4 节点健康与负载展示（2026-12-14，已实施）

- `/__proxy/health` 新增 `tela` 快照：总开关、编辑开关及每个配置 URL 的活动数、固定容量、缓存预检状态和错误摘要。该接口只读取内存，不实例化客户端或请求 tela；没有有效缓存时为 `unknown`，不能解释为离线。
- 主控制台环境卡在 ComfyUI 预检摘要前显示 `tela 关闭`，或逐节点显示 `host:port 活动/容量·通过/失败/未知`。旧代理响应缺少 `tela` 字段时不显示该段，其余状态和指标不变。
- 代理测试覆盖通过、失败、未知、活动占用、禁用及零网络请求；桌面状态测试覆盖三种状态、禁用和旧响应缺省。实际质量门禁结果见 [公共核验记录](../VERIFICATION.md#tela-节点健康与负载展示回归2026-12-14)。

### 10.5 后续切片

通用节点对象、`providers` 能力列表、多模型配置、本地路径素材、视频轮询/删除均留给后续切片，不作为普通图片首片完成条件。

## 十一、测试计划

### 11.1 首版模拟验收

首版已执行资格与生产参数矩阵、HTTP MockTransport、Fake tela 调度、任务身份/指纹、旧库与级联删除、提交后失败不回退、取消/恢复、输出下载和桌面配置保留回归，并完成全量 Ruff 与单元测试。实际测试数量、范围和结果统一记录在 [公共核验记录](../VERIFICATION.md#tela-普通文生图首片模拟接入2026-12-13)，本文不重复保存核验明细。

按 [AGENTS.md 的验收口径](../AGENTS.md#35-验收口径)，上述模拟与生产配置渲染通过即可证明对应协议和状态链路，但不得描述为真实 GPU 生成或真实云端返回。

### 11.2 后续测试与 Windows 实机

- mask、本地路径素材、视频轮询和清理等测试在对应切片加入；普通编辑的协议、资格、回退和状态测试已随第二切片完成。
- Windows 实机已完成 `tela serve`、`/health`、`/v1/models`、生产配置预检、配置开启和代理重启，证据见 [VERIFICATION-WINDOWS.md](../VERIFICATION-WINDOWS.md#真实-tela-服务启动模型预检与代理重启2026-12-13)。此前 `tela doctor` 曾返回退出码 1，且未保留完整逐项输出，因此不记为通过；如需以 doctor 作为验收依据，应重新执行并保存完整输出。随后已完成普通文生图的真实代理提交、任务查询、输出下载和客户端文件下载，并记录实际尺寸、seed、耗时、GPU/主机内存和样本画质；不要求 Design 画布回写作为验收条件。
- 后续边界实测已覆盖 `2K/16:9`（实际 `2560×1440`）和 `4K/16:9`（实际 `5408×3040`）各一次，以及一组同时提交两个 1K 任务的调度：tela 执行其中一个，另一个在 tela 忙碌后由 ComfyUI 执行。完整任务 ID、阶段耗时、下载哈希和资源采样见 [4MP/16MP 与并发边界抽样](../VERIFICATION-WINDOWS.md#tela-4mp16mp-与并发边界抽样2026-12-13)。
- 普通编辑已完成一次两张 JPEG、seed 42、省略 `size` 的真实代理任务和输出下载，证据见 [Windows 双图编辑记录](../VERIFICATION-WINDOWS.md#tela-真实双图编辑与模拟回归2026-12-13)；这不覆盖其余图数、显式尺寸、恢复/取消或多节点。
- 少量真实出图/编辑只证明对应模型、提示词、seed、尺寸/输入和单组并发的样本链路，不得写成全部 GPU 兼容性、性能分布、并发容量或整体画质已验证；剩余范围以 [Windows 未验证项](../VERIFICATION-WINDOWS.md#未验证)为准。

## 十二、未验证项

- Windows 本机已完成 1K、4MP、16MP 普通文生图和输出下载，以及一组双 1K 并发调度；但 4MP、16MP 各只有单提示词、单 seed，其他输入组合、重复任务、并发长稳和耗时分布尚未取得真实证据。Design 画布显示不属于后续验收项。
- 16MP 仅验证 `16:9` 单次成功样本；其他比例、超过 16MP、连续高分辨率任务、调用方自身超时和失败表现仍未验证。本轮 79.797 秒的任务总耗时只说明该样本未接近代理 900 秒预算，不能作为普遍超时或性能结论。
- `host_ram_insufficient`、spill 和 heap parks 风险仍在；高负载下的恢复、取消、重启和未知提交对账未在本轮重新验证。
- 实际视频输出帧数与 `17k+5` 向上取整后的时长、fps，以及续片拼接影响。
- HTTP `upscaler` 的模型、目标尺寸、图片/视频输入输出和下载语义（决定 `enhance` 后续如何专项接管）。
- 普通编辑目前仅有一次双图、省略 `size` 的真实样本；1 图和 3–16 图、显式比例/尺寸、HTTP(S) 素材、请求大小边界、真实取消/恢复，以及 Design `<Picture N>` 与 tela 提示引用语法的对应关系仍未验证。
- Ref2VA 仅在未来另行批准 `seedream_redraw` 时才需评估多 bbox、灰度/羽化、RGBA Alpha、其他尺寸/比例、跨主体与 seed 的内容替换稳定性、边缘处理、采样配方、额外参考图顺序及真实代理提交/恢复/取消；这些不是当前待办。tela 擦除已明确排除，不设擦除专项验证；两次单框请求的基本 `canvas`/mask 接线和框外保持已验证，`denoise=1.0` 仅取得一个目标物体替换成功但有残边的合成样本。
- `first_frame`、`refs` 与音频混合时的实际字段优先级。
- H3-Image、Ref2VA、FL2VA 之间切换的权重卸载/重载成本与显存峰值。

首版的模拟协议、调度和状态链路可以写入当前行为及公共核验记录；真实 GPU、性能、画质和后续能力结论按实际证据范围表述，少量样本不得外推为整体兼容性、性能分布、并发容量或画质结论，后续验证后同步更新 README 与核验分册。
