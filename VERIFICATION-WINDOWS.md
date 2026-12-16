# Windows 核验记录

> **所属平台**：Windows。
> **核对日期**：2026-12-16（2026-12-13 已按当前工作树重跑 Windows 质量门禁、冻结包构建与冒烟，复验 windowed 冻结代理的本地关闭与退出码，完成真实 4.0.22 网关替换、启动、恢复及入口异常核验，并完成 4K 三图超时根因复现及 Qwen 降采样修复后的直接 ComfyUI 真实 GPU 回归；未提交新的 Design GUI 生成；2026-12-14 复核并追加 Ref2VA `denoise=1.0` 单变量探针，完成 tela 显式尺寸、真实 HTTPS 素材双图编辑及一次 `submitting` 中断恢复抽样，并完成一次直接 HTTP 最小 t2v 协议/GPU 探针及 T2V、首末帧和普通 R2V 生产接入的 Windows 模拟质量门禁；2026-12-15 完成一次代理重启使 tela 生效，并取得一次经生产代理的标准 H3 无参考 T2V 真实 tela 样本，另取得两次经生产代理的 FL2VA 首末帧/I2V 真实样本（合成输入下出现中段黑场）；并取得一次经生产代理的 Ref2VA 图音 R2V 最小真实样本，完成降级状态下的模型切换成本单样本取样；另完成 tela 与代理的 256 MiB 请求体边界实测（恰好等于上限通过、超 1 字节返回 413，无挂起）；随后先补齐取消/恢复/错误分支模拟断言（全量 660 项通过），再取得 4 个经生产代理的小尺寸视频真实样本：远端 job 被删按失败不重提、优雅关停短任务排空完成、代理强杀后重启恢复成功、客户端 RST 断连不取消任务）；另临时开启 `image_edit_enabled` 后取得一次 1 图和一次 3 图经生产代理的真实编辑样本，随后已恢复开关为 `false` 并重启代理；本轮又取得一次 4 图编辑样本、容量跨类型共用与满载跳过、多 base URL 失效节点回落、图片无远端 ID 强杀重启按失败收尾三组真实样本；随后再次临时开启 `image_edit_enabled`，对 N=5–16 每个参考图数各取得 1 个经生产代理的真实编辑样本（共 12 个，全部成功且 `<Picture 1>`/`<Picture ⌈N/2⌉>`/`<Picture N>` 三锚点落位），完成后已恢复开关为 `false` 并重启代理，`base_urls` 与开关配置均已恢复；2026-12-16 追加 tela 本地服务托管真机抽样并同步 Windows 开发计划，另取得真实图片/视频任务触发托管 tela 按需启动与空闲停止样本并修复就绪探测和视频默认模型回退缺陷）。
> **返回入口**：[公共/跨平台核验记录](VERIFICATION.md) · [Windows 开发计划](DEVELOPMENT_PLAN-WINDOWS.md)。
> **证据边界**：本文件只保存 Windows 专属的真实客户端、桌面控制台、打包、诊断和平台测试记录；未注明平台的代理协议、工作流、故障恢复及双平台网关自动化证据见 [公共核验记录](VERIFICATION.md#已核验)。静态检查、mock、临时目录、离屏测试和合成指针模拟按[验收口径](AGENTS.md#25-验收口径)均可作为验收证据；Windows 真实客户端操作只用于获取平台专属协议、安装信息或执行网关安装/替换/启动/恢复，不通过 Design 发起生成或代理请求作为功能验收。历史真实生成记录只证明对应日期、模板和样本范围，不代表当前全部模型链路或画质分布。

## 未验证

以下只列 Windows 专属功能与运行边界；共同回环防护以及效果、性能与组合覆盖边界见[公共记录](VERIFICATION.md#未验证)，本机确实需要继续处理的事项跟踪在 [Windows 开发计划](DEVELOPMENT_PLAN-WINDOWS.md)。冻结包条目仅在使用该可选运行方式时相关，不作为发布前补证要求。

- **`Fault failed: 2` 根因**：历史故障缺少本机 native traceback，根因仍未确认，不能直接认定为 OOM 或套用上游 Blackwell/WDDM 结论。只有取得新的复现和 native 证据才能继续定性；在此之前不盲目调整超时、重试或显存策略。
- **冻结包运行边界**：2026-12-13 的真实冻结复验仅覆盖空闲代理关闭、打包资源和 offscreen QML，未在冻结包内执行 4K、图片工具或可选 tela 的真实生成，也未实测活动生成请求期间退出和排空。
- **网关真机路径（按需）**：4.0.22 的替换和首次档案登记未在本轮 QML 原生确认路径复验；该路径可用当前版本执行，但不设主动待办，仅在修改网关、档案或排查实际故障时复验。真实低版本 Design 的 inspect、启动和恢复拒绝、自然跨 Build 升级及升级并发没有旧版或安装包可供主动安排；未来自动升级时可顺带观察，不能用受控修改的版本或启动记录冒充真实升级。多版本并存、多 App 共存和多开不属于验收场景。
- **tela 视频已有样本**：已取得一次直接 HTTP 最小探针、一次经生产代理的标准 T2V（见[下文](#tela-标准-t2v-经生产代理的真实样本2026-12-15)）、两次经生产代理的首末帧/I2V（合成输入下出现中段黑场，见[首末帧记录](#tela-fl2va-首末帧真实样本与黑场观察2026-12-15)）与一次 2 图 1 音 Ref2VA 图音 R2V（见 [R2V 记录](#tela-ref2va-图音-r2v-经生产代理的真实样本2026-12-15)）样本，以及远端 job 被删、代理强杀重启、优雅关停排空、客户端 RST 断连 4 个小尺寸样本（见[恢复抽样记录](#tela-视频远端取消重启恢复与客户端断连真实抽样2026-12-15)）。
- **tela 视频未验证边界**：其他尺寸/时长/帧数、真实轮询/下载失败、真实 `unknown` 中间状态持久化、真实客户端取消、tela 自身取消、多节点与长时运行均未验证。普通 R2V 没有独立直接 tela GPU 样本，其他参考数量/顺序与提示引用语义未验证；首末帧在真实照片输入下的连续性、曝光稳定性，以及画质、音画同步、两后端同请求输出尺寸差异（1536×864 对 1376×768）的 Design 侧影响未评估。
- **tela 文生图与调度**：已取得 1K、4MP、16MP 单次出图及双 1K 并发调度样本，并取得单节点容量跨类型共用、多 base URL 失效节点回落与图片无远端 ID 强杀重启按失败收尾样本（见[本轮记录](#tela-单节点容量跨类型共用满载跳过与多-base-url-失效节点回落2026-12-15)）；其他比例、超过 16MP、连续高分辨率任务、真正的多节点分配或更高并发、长稳以及高负载下的恢复/取消/重启均未验证。`host_ram_insufficient` 资源降级风险尚未排除，仅有的一次降级状态下模型切换成本单样本（见[切换成本记录](#tela-降级状态下模型切换成本单样本2026-12-15)）不代表降级风险已排除。
- **tela 请求体边界**：默认 256 MiB 请求体上限只在 HTTP 层实测（恰好等于上限通过、超 1 字节返回 413、无挂起，见[边界记录](#tela-与代理-256-mib-请求体边界实测2026-12-15)）；未覆盖真实大素材端到端请求或节点调小 `--max-body-mb`。
- **tela 参考图编辑**：已取得双图（含显式尺寸与真实 HTTPS 参考图）、1 图、3 图、4 图及 N=5–16 每个数量各一次的经生产代理真实样本（见[编辑数量记录](#tela-参考图编辑-1-至-16-图经生产代理的真实样本2026-12-15)），以及一次低负载 `submitting` 阶段强杀后的重启失败分流；其中 1 图的位置约束遵循有限。乱序/重复/越界引用与其他排列、`<Picture N>` 语义泛化、其他比例/尺寸组合、真实大参考图及 48 MiB 累计参考图/64 MiB 请求体边界、真实在途请求下的正常关闭与客户端断连取消、远端任务取消，以及 `running`/`unknown`、多节点、高负载和长稳恢复均未取得真实证据。
- **tela 提示引用语义**：`<Picture N>`/`<Audio N>` 只在一次 R2V 2 图 1 音样本中核对过原样透传，其他编号、数量与语义泛化未验证。
- **仅模拟证据的 tela 分支**：精确 Storyboard 转换图、独立 upscaler 高清、无参考全景 T2I，以及 Nano Banana 扩图 H3 形态、Multi-shot / Relight 的 H3 版本（带灯光参考图直接使用，或模板不适用 / 预检失败改出）目前只有模拟回归，尚无经生产代理的真实 tela GPU 样本。
- **tela 本地服务托管**：已取得真实 Windows 代理与 `tela.exe serve` 的启停、就绪、端口互斥模拟、空闲停止、优雅关闭和强杀残留清理样本（见[托管真机抽样](#tela-本地服务托管真机抽样2026-12-16)）；尚未在真实 Tela-H3-Studio 应用窗口上验证启动让出/退出恢复，未通过真实图片/视频任务兜底触发按需启动（本轮用管理端点直接 start），控制台按钮与风险弹窗仍只有 offscreen QML 证据。
- **明确排除、不再列为待验证的项**：Ref2VA 局部编辑仅保留两次 `1024×1024` 单硬框成功请求和一次 HTTP 拒绝的历史探针记录，其他尺寸/比例、灰度或羽化 mask、RGBA Alpha、额外参考图与采样配方不再列为待验收项；tela 不代理重绘、擦除、带参考画布的 360° 全景及其 H3 版本、Nano Banana 扩图的 Qwen 分支、去背景、图层拆分、Multi-shot 的 Qwen 分支和 Relight 的 Qwen-2509 分支，相关提示词、mask/几何/Alpha/接缝/多层后处理及提交/恢复/取消不再列为待验证事项；Nano Banana 扩图的 H3 形态（未进入 Qwen 分支，含 Qwen 分支改出 H3 版本）按普通参考图编辑进入 tela，Multi-shot 与 Relight 的 H3 版本（带灯光参考图直接使用，或模板不适用 / 预检失败改出）同样按普通参考图编辑进入 tela（见上一项“仅模拟证据”，对应 Qwen 分支不进入且非 H3 分支实例全忙直接失败）；固定四关键帧、控制/参考视频和续片不接入 tela，继续使用现有 ComfyUI 路径。
- **效果问题与通用边界**：多角度、重打光、Storyboard、重绘/擦除、扩图、高清、去背景、图层、全景、tela 和 4K 的真实样本范围及已暴露效果问题保留下文与[公共历史记录](VERIFICATION.md#已核验)；画质、成功率、输入与尺寸组合、其他实例、并发、资源占用、耗时和长稳统一适用[公共非普遍保证](VERIFICATION.md#未验证)，不再逐项列为待办。

## 已核验

### 真实生成、图片工具与客户端链路

#### H3 在真实 MiniMax Design 中的结果

- 2026-11-29，MiniMax Design 4.0.18 经 `start_design.ps1` 启动，完成 H3 Image T2I。`8000` 执行任务的 history 与提示词标记和 `megapixels=1` 匹配；客户端展示 1024×1024 图片，项目文件与代理下载的 SHA-256 一致。该轮暴露的小写 `1k` 未识别问题已在归一化修复后经真实生成复测。
- 同项目随后完成 `6 秒、16:9` H3 T2V：history 为 `duration=6.0`、`16:9 (Widescreen)`、24 fps；客户端收集并展示视频，实际输出 864×480、158 帧、约 6.583 秒、H.264/AAC，项目资产、版本文件与代理下载哈希一致。158 帧来自官方模板的 17 帧对齐公式；控件虽显示 `2k`，当时模板实际为 `megapixels=0.4`，不是 2K。

#### Windows 多图真实生成、GUI 实时日志与打包链路（2026-12-09）

- 同日先以直接 HTTP API 完成 2 图真实编辑，随后完成 3–16 图共 14 档真实生成。请求均发往 `127.0.0.1:8787` 的源码代理，使用对应编号的 320×320 合成参考 PNG、`1:1`、`1K` 和每档独立种子；每档提交前等待 `active_tasks=0` 及三实例队列空闲，严格串行且不自动重试。因此本节记录不是并发或长稳测试。
- 每档任务查询均为 `success`，代理任务行保存本次 `<Picture 1>` 至 `<Picture N>` 提示词、prompt ID 和实际实例。每档 history 节点 `32`/`34` 均恰好保留 N 个图像槽位，尾部未用槽位和节点已删除；N 路独立 `LoadImage` 的实际上传图逐张下载并与原输入 SHA-256 匹配，conditioning 与文本来源一致。ComfyUI 输出与代理下载文件字节数和 SHA-256 一致，Pillow 完整验证及重新加载均通过，全部为 1024×1024。

- 独立审计脚本检查了 14 条记录的任务/prompt 唯一性、成功响应、提示词图位、输入逐槽哈希、双路来源、尾部清理、输出一致性及完整解码，退出码为 0；这些结果只对应该轮串行样本，不是耗时或并发基准。
- 人工查看上述联系表，只能确认主要颜色和部分数字大体可见；多档出现漏数字、数字变形或拼贴分区不完整，例如 7 图接近单一绿色、13 图接近单一橙色。因此这些记录只证明请求、节点绑定和输出文件完整，**不证明语义一致性、数字保留率、画质或模型质量通过**，也不覆盖多次生成的质量分布。

- 源码控制台安全接管已运行的源码代理。逐档真实生成期间，请求接收、逐路上传、提交与查询、输出下载和任务完成日志按同一任务增量出现；日志视图持续自动滚动到底部，任务状态、活动数和实例负载同步更新。该证据覆盖真实 Windows 源码 QML 控制台，不覆盖 MiniMax Design GUI 发起请求。
- 使用当前工作区源码实际完成干净 PyInstaller `onedir` 构建，退出码为 0。包内 `config.yaml`、`workflows/api_image_minimax_h3_image_edit_16.json` 和 `src/qml/Main.qml` 与当前源码的 SHA-256 均一致；随包 `imageio_ffmpeg` 可执行文件实际运行 `-version`，输出 9.0.2。构建产物位于本轮临时验收目录。
- 打包完整 GUI 使用隔离数据目录启动。首次设置保存三台 ComfyUI 和隔离输出目录后，GUI 自动启动打包子代理，健康与进程身份检查通过；health 的资源根、实例和数据目录均指向候选包及隔离目录，启动令牌匹配，三实例预检通过，任务结束后活动任务和三实例活动数均为 0。
- 外部验收脚本直接请求该打包代理的 `POST /api/v2/image/minimax/generate`，完成一次独立提示词和种子的 16 图任务。任务查询 `success`，history 16 个槽位、16 路输入哈希、双路来源和尾部清理均通过独立审计；ComfyUI、代理隔离输出目录及 HTTP 下载文件一致，图片为 1024×1024 且完整解码通过。隔离 SQLite `integrity_check=ok`，任务状态、prompt ID 和实例一致。
- 打包 GUI 实时显示上传、提交、队列执行、输出下载和任务完成，日志持续滚动，指标与任务表显示成功。该证据覆盖打包 GUI/其子代理和直接 HTTP 请求，不覆盖真实 MiniMax Design GUI 经该包发起的多图操作。该张输出人工查看同样接近单一绿色且仅有少量白色笔画，不记为多图质量通过。

#### 真实 Design GUI 图片生成与打包网关闭环（2026-12-09）

- 以提交 `7715ebf8cf932d3405ac6825ebe3332fd14c94d5` 对应的临时 Windows `onedir` 包验收。打包 GUI 自动启动并可重启子代理，健康接口的资源根、实例、启动令牌和隔离数据目录匹配；三台 ComfyUI 地址及输出目录等用户配置跨重启保留，未复用源码 SQLite 或输出目录。
- 补丁后的真实 MiniMax Design `4.0.20`、Build `4.0.20.178` 完成一次 `1:1`、`1K` 单图 H3 文生图。代理接管 `POST /api/v2/image/minimax/generate` 并由 `8000` 执行，日志未见云端图片生成 POST；任务成功且输出完整，Design 查询同一任务后经 `/__proxy/files/...` 下载并在画布显示。
- 同一真实 GUI 会话中，`GET /api/v1/credit/balance` 和 `POST /api/v1/credit/calculate-cost` 均按 `no_local_route` 云端透传并返回 200。
- 完成后经打包控制台“恢复客户端”恢复 Design，状态回到 `original_ready`、`profile_source=builtin`、`backup_state=not_needed`，恢复按钮禁用；实际 `main.js` 与原版 SHA-256 `d4ae9c6620334945e42193b63416b27336465c335922a5c935e29293585dae2d` 一致。停止并退出后 GUI 与代理进程均退出，8787 无监听。
- 启动前 Design 曾报 `No free port found from 8001 to 8100`；当时无监听进程，而 Windows TCP 动态端口排除范围覆盖该区间。经用户授权临时停止并恢复 WinNAT 后服务保持 `Running`，Design 恢复本地端口监听。该环境处置不是应用代码修复。另一次新 Design 进程未被启动来源记录识别，控制台提示“启动来源未确认”；仅记录该现象，尚未完成根因定性，不影响后续真实请求经过本地代理的日志事实。
- 最终 health 仅确认 `8000` 的 9 个生产工作流预检全部 `passed`；`8001`、`8002` 仍为 `failed` 且 `specs={}`，不能记为三台实例在生成时均通过完整工作流预检。

#### 生产日志中的图片执行失败与连接异常（2026-12-12）

- 只读检查打包数据目录中的代理日志和 `proxy_state.sqlite3`。2026-12-11 四次 H3 Image T2I 失败均为 `ComfyUI 执行失败：节点 23:5: Fault failed: 2`，涉及 `3:4 · 2K` 与 `3:4 · 1K` 以及三个实例。

- 数据库中相同提示词均有之后的成功记录，包括同实例稍后成功或其他实例成功，说明该提示词或比例并非在所有运行中必然失败，并支持做一次有界重试；但这些任务的 seed、排队和实例状态可能不同，不能仅凭现有记录断定根因就是实例本身。当前再查询这些 `/history/{prompt_id}` 已无法取得完整异常，不能确认 `Fault failed: 2` 在 ComfyUI 内部的确切含义，也不能断言实例重启或 history 清空发生的时间。
- 2026-12-12 早上预检和直连 `/system_stats` 曾出现三台实例不可达，底层包含 `WinError 10060`；随后有界复查时三台均已恢复响应。现有证据不能确定当时是 VPN、局域网、主机还是 ComfyUI 服务环节异常。`/__proxy/health` 只返回进程内预检缓存，不主动请求 ComfyUI，因此缓存失败不能单独证明当前仍离线。旧日志中部分网络错误冒号后为空，是异常消息为空导致的显示问题，本轮已补充异常类型。
- 另有两次 `3:4 · 4K · 3 图` 任务因 900 秒图片总预算超时而失败，以及两条早期 `aspect_ratio` 枚举不匹配错误；它们与上述执行错误不是同一原因。比例枚举已在后续配置和代码中修正，本轮未调整 4K 超时或重试策略。
- 本轮源码修复和 459 项全量测试见 [公共核验记录](VERIFICATION.md#图片执行错误诊断与有界重试回归2026-12-12)。本轮未重建或重启 Windows 打包程序，因此这些修复尚未在当前打包版本生效，真实打包自动重试也未验收。

#### 4K 三图超时定位与 Qwen 输入降采样修复（2026-12-13）

- 对历史 4K 三图 prompt `4b8bf5c3-b75f-40b0-925f-2ddde361cd56` 的只读复核确认：客户端在约 960 秒停止等待后并未取消 ComfyUI 任务，该 prompt 最终成功，`execution_start` 到 success 约 1111.7 秒；长时间进度停留在节点 `34` 的 Qwen `TextGenerateV2`，之后才进入 H3/VAE。同输入 `1K` 对照约 81.5 秒成功。由此确认这两次 900 秒超时的主要执行因素是高分辨率多参考图下 Qwen 文本扩写极慢，而不是代理提前起算 deadline、实例排队或输出下载；本次没有调大 `image_max_wait_seconds`，也没有把“总等待超时”误记为 ComfyUI 执行失败。现有证据未量化具体注意力/KV 机制，也不能据此断言发生了显存 swap 或三实例争用。
- 单变量诊断保持 4K 输出链、H3 三图参考链和 seed 不变，仅把送入 Qwen 的三图改接低分辨率支路。诊断 prompt `e690fbba-896c-4dac-8a5a-add037b76d73` 成功，history 耗时 128.58 秒、客户端总耗时 132.88 秒，远端日志为 `Prompt executed in 126.31 seconds`，与原 4K 的约 1111.7 秒形成对照。
- 生产模板随后为每张图增加固定 `1 MP` 的 Qwen 专用缩放节点 `200`–`215`，H3 节点 `32` 和输出链保持原分辨率。使用当前 `WorkflowManager` 与生产配置渲染同一真实 4K 三图请求并直连 `8000` `/prompt`，prompt `121a954c-87cf-4728-b6c0-9f56e343c1a4` 成功：history 耗时 135.73 秒、客户端总耗时 139.95 秒，`execution_start` 到 success 为 133.228 秒，远端日志为 `Prompt executed in 133.24 seconds`。history 中节点 `34` 的 `image1`–`image3` 分别指向 `200`/`201`/`202`，三者均为 `1 MP` 且输入来自 `48`/`102`/`105` 之后的缩放链；节点 `32` 仍直接使用 `48`/`102`/`105`。输出 PNG 为 16,969,341 字节，HTTP 下载后经 Pillow 完整验证，尺寸 `3456×4608`。
- 该回归只覆盖 `8000`、单任务、这组输入和固定 seed，且直接提交 ComfyUI，不经过 `8787` 代理 HTTP 路由或 Design GUI；它不是三实例并发、耗时分布、显存峰值、所有图数/比例或画质验收，也不保证任意输入都能在 900 秒内完成。自动化渲染与裁剪回归见 [公共记录](VERIFICATION.md#h3-多参考-qwen-输入独立降采样回归2026-12-13)。
- `Fault failed: 2` 与上述超时不能合并为同一已证实机制：四次历史故障均为零参考 T2I，分布在三个实例和 `1K`/`2K`，当时没有 native traceback，对应 history 现在也无法提供完整异常。静态代码只能确认 AIMDO `VBAR_FAULT_ERROR=2` 不是 `VBAR_FAULT_OOM=1`，可对应非 OOM 的 VRAM 分配失败、`vbars_free` 失败或 `three_stooges` 失败。上游 Blackwell/5060 Ti 的 `cuMemSetAccess: device not ready` 与 Windows/WDDM 修复没有本机 4090 的 native 证据，不能作为本机根因；该问题仍为 `INCONCLUSIVE`。

#### 多角度 Vibe Multi-Shot 协议与链路核对（2026-12-12）

- 对 Design `4.0.22.184` 的 `app.asar` 和网关 `main.js` 做只读静态调用链核对，确认单图输入、角度范围、九个预设、固定 DAG `522773312714575872`、提交/查询字段及 `image_1` 输出解析；完整结构和参数表见[能力调研及代理对照](docs/topic-minimax-design-capability.md#2026-12-12-多角度-multi-shot-协议与代理链路)。本轮未修改客户端安装或代理代码。
- `%APPDATA%\@hilo\desktop\logs\gateway\gateway-2026-12-12.log` 记录了一次真实云端多角度任务：北京时间约 12:26:31 收到 `/api/v3/execute`，素材经 `8787` 上传，12:26:32 提交官方 Vibe DAG，随后直接轮询 `https://hailuoai.com/vibe/dag/run/{run_id}`，约 12:27:16 完成。日志中的参数长度和 SHA-256 与 `horizontal_angle="0"`、`vertical_angle="60"`、`zoom="0"` 一致，但没有明文预设 ID、完整请求体或 `asset_outputs` 响应体。
- 上述日志中的素材 CDN URL 已实际下载并目视核对，确为整张 `2560×1440` 四格接触表。用户后续补充的该次正确结果为 `1672×936` PNG，与日志记录的输出尺寸一致；画面是高位斜俯视并伴随明显方位变化，不是严格垂直俯视或平面图。
- 同一时段本地代理日志没有 `/vibe/dag/` 或 `/api/v3/execute`，与独立 `vibe.baseUrl` 的静态代码一致，证明这次 DAG 提交和查询未经过 `8787`。完整 `/api/v3/execute` 外层 JSON 当时尚未还原，多角度 DAG 协议适配和实际接管当时尚未实现；后续程序接入及模拟回归见[公共记录](VERIFICATION.md#多角度-vibe-h3-接管自动化回归2026-12-12)。
- 同日通过 `POST /api/v2/image/minimax/generate` 及任务查询直接测试 H3 Image Edit，未经过 Design 多角度 GUI 或 Vibe DAG。输入为用户四格原图和裁出的左上 `1280×720` 单格，均使用 `resolution="2K"`、`seed=20261212`。三组任务均成功并下载为 `2720×1536` PNG；ComfyUI `/history/{prompt_id}` 均确认节点 `43` 是对应提示词、节点 `38` 的 seed 为 `20261212`，节点 `45` 已加载参考图。

- 整张四格加房间保持/防拼图长提示，末尾包含 `front view high-angle shot wide shot`，与官方任务同输入：生成单张高角度内景而非四宫格；与官方正确结果一样将窗户和书桌转到左侧，但床、门、柜体的组合及空间结构不同，未复现官方布局。是否混合其他分格未证实。
- 左上 `1280×720` 单格加相同高角度提示，属于非官方同输入对照：保留左侧床铺、窗下书桌和右侧门等主要关系，但家具比例与细节变化；窗户仍在后方，视角和方位不同于官方整图结果。
- 左上同一单格额外明确“正上方垂直向下 / top-down overhead”：俯视角度更陡，但仍可见墙面、门板和床架侧面；这是额外提示词探针，不用于判定官方 `(0,60,0)` 的等价性。

- 官方输入副本和 H3 测试产物位于 `%TEMP%\multiangle-h3-test\official-input.png`、`result-whole.png`、`result-single-top-left.png` 和 `result-single-overhead.png`；官方正确结果由用户补充。本次复用正在运行的现有打包代理，未重建或重启程序；这些结果不包含上一任务尚未打包的图像执行重试修复。
- 2026-12-12 后续固定同一张 `2560×1440` 原始整图，从已执行 history 恢复同一 H3 Image Edit workflow，只改变提示词、seed、上传图片名和每任务输出前缀；全部有效任务固定在 `8000` 串行执行，`resolution="2K"`，输出均为 `2720×1536`。矩阵为 P0 房间保持/防拼图长提示、P1 纯视角短语、P2“四格是同一房间”说明加 P0、P3“同一物体只能出现一次”说明加 P2，分别使用 seed `20261212/20261213/20261214`。12 个 PNG 均完整可解码且 SHA-256 互不相同；逐项 history 审计确认节点 `43` 的提示词和节点 `38` 的 seed 与 `results.json` 一致。
- 目视对照中，seed 明显改变床位、方位、家具数量和材质，提示词也改变构图与重复物体表现。P0 在三个 seed 下均出现重复床或明显空间重构；P1 的部分样本减少重复床，但丢失柜体或后方床等内容；P2 未稳定消除重复；P3/`20261212` 为一床、一组柜和一门，是该组较干净样本，但 P3 其他 seed 仍出现重复床或门，且该样本未复现官方空间关系。所有结果仍是高位斜俯视并可见墙面、门或家具侧面，不能据此认定 `vertical=60` 的精确几何位姿。本轮未得到跨 seed 稳定的结构保持方案，生产 `camera_prompt()` 未修改。P2/P3 的四格、房间和物体计数措辞仅用于当前诊断，不得视为通用提示；本轮没有测试非四格、非室内或其他主体图片，不能外推到任意输入。实验 seed 未固化，生产多角度未指定 seed 时仍按通用工作流规则随机生成，普通图片 API 的显式 seed 继续有效。该结论只适用于当前图片、模板、实例和轮次，不是成功率或角度误差统计。
- 证据当时保存在 `generated_files/multiangle-prompt-seed-20261212/`：`contact-matrix.jpg` 为 4 行提示词 × 3 列 seed 联系表，另含原始整图、12 张完整 PNG、`manifest.json`、`results.json` 和 12 份 history。临时原始目录为 `%TEMP%\multiangle-h3-test\matrix-direct\`。
- 首轮经代理提交的 3 个矩阵探针中，`p0-long`/seed `20261212` 与 `p2-sheet-clarify`/seed `20261212` 的 history 均指向 `image_minimax_h3_image_edit_00140_.png`，下载文件字节相同且无法完整解码，因此这两个样本不计入上述 12 个有效结果。实际观察仅限不同实例/端口返回同名、同字节输出；共享输出目录或命名空间是待查可能原因，尚未直接检查服务器文件系统。后续改用唯一 `filename_prefix` 并重新生成全部有效样本。
- 2026-12-12 继续非四格小样本验证：从公开 Unsplash 图片选取客厅、人物肖像、手表产品和山景各 1 张，均为完整单图而非宫格；来源 URL、原始尺寸与 SHA-256 见当时的 `manifest.json`。直接使用当前 `config.yaml` 的 Image Edit 配置经 `WorkflowManager` 渲染单参考图工作流，在 `8000` 串行执行；所有样本均为 `front view high-angle shot wide shot`，seed 分别为 `20261212/20261213/20261214`，未显式设置比例或分辨率，history 节点 `56` 为 `4.0 MP`，每任务使用唯一 SaveImage 前缀。12/12 成功并完整解码：客厅 `2720×1536`，肖像和山景 `1664×2496`，手表 `2400×1728`；12 个输出 SHA-256 互不相同。独立审计还核对了输入回读哈希、history 中提示词、seed、单图节点、前缀及输出文件，见当时的 `audit.json`。这是直接 ComfyUI 研究，不是代理 API 或 Design GUI/Vibe DAG 验收。
- 逐张视觉检查结果：客厅三张均呈更高俯视，但家具、挂饰、门窗和空间关系被重绘；人物保留深发、红衣和笑容等总体特征，但面部、背景、姿态和景别随 seed 改变，不能认定为同一身份的一致新视角；原图中的两块或正背两只手表在三张结果中都只剩一只；山景保留层叠山峦和暖调天空，但山脊、雾层、植被与色调被重绘，且缺少可核验的相机几何参照。因此“不假设图片内容”只成立于输入接收和通用提示生成，不能外推为任意图片的视角、身份、数量或空间一致性通过。seed 提供候选变化而非稳定保持；生产 `camera_prompt()` 和缺省随机 seed 规则未修改。本轮只覆盖一个视角短语、4 张图和 3 个固定 seed，未测其他角度、zoom、提示词策略或更多主体，不是成功率和角度误差统计。联系表 `contact-matrix.jpg`、逐类视觉记录 `review.json`、完整 PNG、results 和 history 当时均保存在 `generated_files/multiangle-nongrid-20261212/`。本轮未修改生产代码；文档更新前实际运行 `python scripts/check_quality.py`，Ruff 通过，478 项 unittest 全部通过（33.672 秒）。上述 `multiangle-prompt-seed-20261212` 与 `multiangle-nongrid-20261212` 目录在同日后续检查时均已不在当前工作树，原始文件现无法打开复核；以上数值和视觉结论仅保留当时记录。
- 2026-12-12 程序接入时再次只读检查同一安装版 `main.js`：`VibeDagService` 仅要求 `data.run_id` 为非空字符串，随后 encodeURIComponent 拼接查询路径，没有 UUID 格式校验；轮询从 `asset_outputs` 查找 `image_1`，直接采用其中的 `url`。因此 `comfy_<hex>` 本地任务 ID 和 `/__proxy/files/` 绝对 URL 未发现客户端格式障碍。该结论只是静态代码复核，未验证 Node 实际下载、画布显示或任何真实 DAG 响应。

#### 多角度 H3 与 Qwen 同输入 A/B（2026-12-13）

- 该 A/B 是历史选型依据；当前多角度默认使用 `image.multi_shot_qwen`，H3 仍可作为引擎选项。样本输入为 `docs/assets/evidence/qwen-gui-verify-20261213/room-input.png`（1280×720），seed 固定 `20261213`，两组角度为 `(225, 60, 10)` 与 `(90, 15, 5)`。两侧均由生产模板渲染：H3 走 `image.default.edit`（`resolution=2K`，提示词不带 LoRA 触发词），Qwen 走 `image.multi_shot_qwen`（提示词带 `<sks>`）。
- `(225, 60, 10)` / `back-left quarter view high-angle shot close-up`：H3 输出 2720×1536，俯视抬升但保留左侧床栏、中部书桌与右侧门，取景没有收紧；Qwen 输出 1392×752，高角度近景更明显，书桌移到画面左侧、床只剩右下角栏杆，景别贴合 close-up，但空间和物体被重绘。
- `(90, 15, 5)` / `right side view elevated shot medium shot`：H3 输出 2720×1536，几乎沿用输入的正视机位，仅轻微抬高，没有转向右侧；Qwen 输出 1392×752，转为明显右上俯视，出现衣柜和新的窗口位置，床位、窗形态与家具比例被重构。
- 本样本结论：H3 结构保持更好但角度与景别跟随弱，Qwen 角度与景别跟随强但会重写空间和物体，两者都不提供精确位姿；这组 H3 未出现此前矩阵里的重复床。输出尺寸和单次样本不构成统计，也未测试其他角度、zoom 或主体。该探针直接调用 ComfyUI，不经过代理 HTTP 路由。

#### Seedream 重绘与 Nano 扩图协议核对（2026-12-12）

- 对 Windows Design `4.0.22.184` 的 `resources/gateway/dist/main.js` 只读核对 Seedream body 构造和 Nano Banana V1 扩图同步响应；该文件 SHA-256 为 `521ea2850c887442001dc52f2cc58a40ec1606333b18cbe455de353d66b2362b`，与同日其他协议核对一致。字段、提示词哈希和 H3 语义边界见[能力调研及代理对照](docs/topic-minimax-design-capability.md#2026-12-12-重绘擦除与扩图协议及本地边界)。
- `%APPDATA%\@hilo\desktop\logs\gateway\gateway-2026-12-12.log` 的一次 `generate_image:redraw` 记录与 `%LOCALAPPDATA%\MiniMaxDesignLocalProxy\proxy_state.sqlite3` 相互印证：该请求使用 Seedream 5.0 Pro、一张原图和 bbox 提示词，V2 路由曾创建本地任务。这只证明当时请求进入旧的通用本地链路及用于还原协议，不证明生成成功或区域保持。
- 2026-12-12 继续只读追踪 Nano 扩图静态调用链：`app.asar` 内 `out/renderer/assets/connector-reference-kgywtqKY.js` 的 `rectToPixelParams()`、`compositeOutpaintCanvas()` 和确认逻辑将归一化画布矩形转换为目标宽高及原图偏移，生成白色画布后按偏移绘制原图；`CanvasAreaV3-B0KAYvdu.js` 将导出的 `outpaint-input.png` 放在引用首位并保留原版本引用。网关 `main.js` 的 `submitCloud()` 最终发送 `prompt`、`model_name=nano_banana_2`、仅含烘焙画布图的 `image_paths`、可选 `org_input`、`aspect_ratio` 和 `resolution`；`org_input` 准备失败只记录日志并省略，`aspect_ratio` 由 `snapAspectRatio()` 吸附到最近预设。`PROMPT_OUTPAINT` 的 SHA-256 为 `2df5cecd0f2b7e620f2bc2d17128b34528fa07c74ea2266395c72eb151ec3e9d`，与代理白名单一致。本轮 `main.js`、`CanvasAreaV3-B0KAYvdu.js`、`connector-reference-kgywtqKY.js` 的 SHA-256 分别为 `521ea2850c887442001dc52f2cc58a40ec1606333b18cbe455de353d66b2362b`、`96b7de963349030cfe4f2216bc6ecc1b7a8cd7775d6176a7e29b21d9864257f3`、`8f64327c8bc7303a204594c21252327fa46ff161b8c0d6d53e162e7787e18fb3`。该证据只确认静态请求构造，不代表运行时 HAR、实际压缩结果或生成效果。
- 本轮没有提交真实擦除或 Nano 扩图任务，也没有取得这两类请求的完整 HAR；未修改 Design 安装。新路由的自动化测试和共同未验证边界见公共核验记录。

#### 重绘/擦除 Qwen 局部重绘直连 GPU 抽验（2026-12-13）

- 范围：2026-12-13 使用当前 `config.yaml` 与生产模板 [workflows/api_image_qwen_edit_2511_inpaint.json](workflows/api_image_qwen_edit_2511_inpaint.json) 渲染请求，直连 ComfyUI 抽验；重绘和擦除 spec 的 `/object_info` 兼容性检查均为空。未经过 8787 代理路由，因此只证明模板与生成质量，不替代代理完整链路回归。
- 输入与参数：`docs/assets/evidence/qwen-gui-verify-20261213/room-input.png`（1280×720），bbox 为 `<bbox>508 542 633 868</bbox>`，seed `20261212`；重绘指令“把椅子替换成一盆绿色盆栽，盆栽放在地毯上”。下表擦除结果对应提示词更新前的通用指令；指标为输出与原图逐像素 RGB 最大通道差，mask 由同一 bbox 生成。

  ![重绘/擦除直连抽验输入 1280×720](docs/assets/evidence/qwen-gui-verify-20261213/room-input.png)

| 场景 | 输出 | 框内平均差 / >16 占比 | 框外平均差 / >16 占比 | 目视结论 |
| --- | --- | ---: | ---: | --- |
| 重绘：椅子换盆栽 | 1280×720 | 57.65 / 77.8% | 0.00 / 0% | 椅子被完整替换为盆栽，框外逐像素一致，未见方形接缝 |
| 擦除：移除椅子（旧通用指令） | 1280×720 | 69.52 / 94.4% | 0.00 / 0% | 框外逐像素一致；该 seed 下框内被填成整块浅色平面，原椅子不可见但不是自然背景 |

- 擦除稳定性：同一输入另测 20 余组提示词、seed 与画布方案。提示词点名被擦对象（如“椅子”）时可自然移除；旧通用指令缺少对象语义，仅在部分 seed 下移除目标，其余出现目标残留或整块平面伪影；灰色画布、把原图作为第二参考图和 inpainting/英文指令均未改善。指令更新后的新旧对照见[下文](#擦除提示词-ab2026-12-13)。
- 同日真实 Design 矩形框选提交还确认了 `<bbox>` 请求形态和成功画布回写；擦除工具没有涂抹画笔。该操作记录不作为验收门槛，当前 bbox/mask、涂黑画布与区域约束由 `image_erase` 和代理模拟回归覆盖。
- 边界：仅 1 张输入、单实例、固定 bbox，未覆盖多框、第二参考图或真实压缩图片，不能据此得出成功率；擦除质量仍不足以认为可替代官方擦除。

#### 360 全景 Design 4.0.22 GUI 端到端（2026-12-13）

- 2026-12-13 真实 Windows Design 4.0.22、源码代理与 ComfyUI 的单图全景链路成功并回写画布：输出 2880×1440，项目资产与代理下载文件的 SHA-256 一致，首末列平均色差 0.00。请求转换、生产模板、模拟回归和接缝后处理统一见[公共核验记录](VERIFICATION.md#360-全景本地接管安装模拟回归与真实渲染2026-12-13)。
- 边界：仅单张室内照片、单次任务、单实例和一个客户端版本；不代表其他图片、并发/长稳或画质分布。

#### 擦除提示词 A/B（2026-12-13）

- 范围：2026-12-13 使用当前 `seedream_erase` spec、`render()` 与 `prepare_inpaint_payload()` 渲染生产模板并直连 ComfyUI；不经代理路由或 Design GUI。输入为 `docs/assets/evidence/qwen-gui-verify-20261213/room-input.png`（1280×720），单框 `<bbox>524 509 649 864</bbox>`。
- 对照只替换代理注入的擦除指令，mask、框内涂黑画布、bbox 和 seed 保持一致；新旧指令各测 `20261212`、`20261213`、`777` 三个 seed。指标为输出与源图逐像素 RGB 最大通道差，框内像素由同一 bbox 换算；纹理水平用每通道标准差和 `FIND_EDGES` 均值衡量，源图框内通道标准差为 `74.49/67.47/50.69`。6 个样本均成功，输出均为 1280×720。

| 指令 | seed | 框内平均差 / >16 占比 | 框内通道标准差 | 框内边沿均值 | 框外平均差 / >16 占比 | 目视结论 |
| --- | ---: | ---: | --- | ---: | ---: | --- |
| 旧 | `20261212` | 61.44 / 90.9% | 24.43/24.02/25.76 | 6.36 | 0.00 / 0% | 座椅移除后框内为整块无纹理浅色竖板 |
| 旧 | `20261213` | 57.45 / 87.5% | 21.11/23.21/27.11 | 6.54 | 0.00 / 0% | 同上前述平面伪影，边缘可见方形接缝 |
| 旧 | `777` | 58.60 / 87.8% | 21.80/23.94/28.45 | 6.48 | 0.00 / 0% | 同上前述平面伪影 |
| 新 | `20261212` | 33.21 / 47.6% | 78.54/74.43/54.46 | 10.81 | 0.00 / 0% | 座椅完整移除，框内由桌柜前脸和地面纹理延续，未见方形边界 |
| 新 | `20261213` | 35.02 / 56.4% | 75.43/71.86/54.58 | 13.65 | 0.00 / 0% | 座椅完整移除，桌柜抽屉与阴影衔接自然 |
| 新 | `777` | 33.98 / 52.1% | 82.09/75.00/55.88 | 10.83 | 0.00 / 0% | 座椅完整移除，桌柜长度与腿部结构与原场景略有差异 |

- 目视与指标一致：旧指令 3/3 的框内标准差仅 21–28，远低于源图 50–74，对应整块低纹理平面；新指令 3/3 的框内标准差回到 54–82，边沿均值由约 6.4 升至 10.8–13.7，框内出现可辨纹理与结构。两种指令的框外差值均为 0，说明区域合成链路未变。
- 新指令的补全内容仍由模型生成，三次的桌柜长度、抽屉和阴影细节不同，不能视为真实背景恢复；也不能据此认为新指令已解决目标残留（本轮 3 个 seed 均未见残余座椅轮廓，但样本仅 1 张图、1 个 bbox）。
- 模拟链路检查（不启动 Design）：10 项擦除相关测试通过，覆盖 bbox 解析、原图尺寸 mask 与黑块画布生成、`prepare_inpaint_payload()` 注入、`process_task()` 在渲染前注入且不改写原请求，以及生产配置的提示词和节点绑定。该检查只验证请求构造与工作流装配，不验证真实模型效果。
- 边界：单图单框、3 个 seed、单张房间图；未覆盖多框、第二参考图、真实压缩图或开关关闭后的官方回退，多框另见[下文](#擦除多框直连-gpu-抽样2026-12-13)。结论仅说明指令更新改善了本次样本的整块平面伪影，不代表成功率或跨图片泛化能力。

#### 擦除多框直连 GPU 抽样（2026-12-13）

- 范围：使用与[擦除提示词 A/B](#擦除提示词-ab2026-12-13)相同的生产 `seedream_erase` spec、`prepare_inpaint_payload()` 和新擦除指令直连 ComfyUI。输入为同一张 `docs/assets/evidence/qwen-gui-verify-20261213/room-input.png`（1280×720），标签 `1K`、4-step Lightning。
- 框：椅子 `(670,366)-(831,623)`、床下纸箱 `(189,77)-(376,219)`、桌面书本 `(578,378)-(625,435)`，由客户端 `0..1000` 归一化 bbox 换算。“椅子+纸箱”和“椅子+书本”两种双框组合各 3 个 seed，全部成功，输出均为 1280×720。
- 指标同 A/B：框内每通道标准差与源图比较（椅子源图 `74.49/67.47/50.69`，纸箱源图 `44.49/37.90/35.61`，书本源图 `47.33/36.06/32.50`），框外为 mask 合成后的逐像素差。

| 组合 | seed | 椅子标准差 | 第二个框标准差（源图） | 框外平均差 | 目视结论 |
| --- | ---: | --- | --- | ---: | --- |
| 椅子+纸箱 | `20261213` | 75.5/72.1/54.9 | 43.7/39.7/38.9（44.5/37.9/35.6） | 0.00 | 椅子完整移除并由柜体和地面纹理补全；纸箱基本移除，但补全偏暗、框边可见接缝 |
| 椅子+纸箱 | `777` | 81.1/73.9/55.9 | 45.3/40.3/38.9（44.5/37.9/35.6） | 0.00 | 椅子完整移除；纸箱区基本移除，补全偏暗 |
| 椅子+书本 | `20261213` | 75.8/71.8/54.0 | 33.3/29.8/30.2（47.3/36.1/32.5） | 0.00 | 椅子完整移除；书本区被填成平色块，等同新增物体 |
| 椅子+书本 | `1234` | 76.4/70.4/51.6 | 30.9/25.8/22.9（47.3/36.1/32.5） | 0.00 | 椅子完整移除；书本区为灰块，右侧带亮边，未延续桌面或墙面纹理 |
| 椅子+书本 | `5678` | 75.2/72.6/54.8 | 41.0/36.8/34.5（47.3/36.1/32.5） | 0.00 | 椅子完整移除；书本区为平色块，边界可见 |
| 椅子+纸箱 | `999` | 81.4/75.0/55.8 | 45.8/41.4/40.1（44.5/37.9/35.6） | 0.00 | 椅子完整移除；纸箱基本移除，框内仍残留箱状块 |

- 结论：椅子这类被地面、柜体和墙面纹理包围的大面积目标 6/6 移除后仍保留与原图接近的纹理（标准差 75–81，源图 74.5）；床下纸箱 3 次中 2 次基本移除但补全偏暗并可见框边接缝，1 次残留箱状块；桌面书本 3 次均未自然补全（2 次平色块、1 次灰块带亮边）。6/6 样本“两框以外”像素差恒为 0，同一底图不同组合下椅子指标保持一致，未观察到多框之间的相互干扰。样本仅 1 张房间图、每类 3 次，几何、材质和背景对比度差异有限，不能外推为目标移除率或泛化成功率；小物体贴高对比边界仍是已知缺口。

#### 擦除质量多图多种子抽样（2026-12-13）

- 范围：用当前工作树代码以隔离配置启动代理，经真实 `POST /api/v2/image/seedream/generate` 接管路由提交 13 个擦除任务；不是直连 `/prompt`，也未启动 Design GUI。输入为 `docs/assets/evidence/qwen-gui-verify-20261213/room-input.png`（1280×720 实拍卧室）和两张程序生成的合成场景：`1152×768` 墙面/踢脚线/木地板与绿色垃圾桶、`1024×1024` 双色瓷砖地面与红色圆柱/蓝色立方体；合成场景另存无物体干净底图用于逐像素对照。
- 指标：框外为 mask 合成后与源图逐像素差；合成场景框内与干净底图比较（MAE、最大通道差、>16 占比），并给出通道标准差、`flat_share`（框内落在通道中位数 ±8 内的像素占比，越高越接近整块平面）和 `seam_contrast`（框边界两侧相邻像素平均差，干净底图同位置基线 0.02–0.06）。
- 13 个任务全部成功，输出尺寸与输入一致，框外最大像素差 13/13 为 0。

| 场景 | seed | 框内指标 | 目视结论 |
| --- | ---: | --- | --- |
| 实拍椅子 | `1201` | MAE 28.08，std 76.7/72.1/54.4，flat 0.18 | 椅子移除，纹理延续，有轻微竖向抹痕 |
| 实拍椅子 | `1202` | MAE 32.33，std 83.5/77.9/60.7，flat 0.08 | 椅子移除，桌面、地面与踢脚线衔接自然 |
| 实拍椅子 | `1203` | MAE 32.80，std 82.2/76.8/57.3，flat 0.09 | 同上，未见明显方形接缝 |
| 实拍椅子+纸箱 | `1301` | 椅子 std 81.3/77.5/60.4；纸箱 std 49.6/44.5/42.6（源图 44.5/37.9/35.6） | 椅子移除；纸箱基本移除，补全偏暗 |
| 实拍椅子+纸箱 | `1302` | 椅子 std 80.7/76.3/56.2；纸箱 std 45.3/40.6/38.9 | 同上，纸箱区结构延续但偏暗 |
| 墙面合成：垃圾桶 | `1601` | 与干净图 MAE 5.53，seam 5.19，flat 0.48 | 垃圾桶移除，墙/地大体延续，框内有一块偏亮平面补丁 |
| 墙面合成：垃圾桶 | `1602` | MAE 4.89，seam 4.93 | 同上，踢脚线在框内不连续 |
| 墙面合成：垃圾桶 | `1603` | MAE 9.96，seam 9.48 | 补丁更明显，木地板纹理未接续 |
| 瓷砖合成：红圆柱 | `1401` | MAE 23.94，std 11.0/11.8/13.3，flat 0.38，seam 45.2 | 圆柱消失但填成平色块，未见瓷砖格线 |
| 瓷砖合成：红圆柱 | `1402` | MAE 23.53，std 28.4/28.4/26.7，flat 0.31，seam 61.5 | 平色块，边界可见 |
| 瓷砖合成：红圆柱 | `1403` | MAE 82.38，std 40.6/40.9/40.4，flat 0.61，seam 84.9 | 平色块并带斜向白色楔形伪影 |
| 瓷砖合成：双框 | `1501` | 圆柱 MAE 203.54、flat 0.99（近黑）；立方体 MAE 30.24 | 圆柱框内整块黑色未覆盖；立方体区平色块 |
| 瓷砖合成：双框 | `1502` | 圆柱 MAE 196.16、flat 0.93；立方体 MAE 3.08 | 圆柱区大面积平色；立方体区接近干净底图 |

- 结论：实拍照片中被地面、桌面和柜体包围的椅子类目标 5/5 稳定移除，框内通道标准差 76–83 与原图 74.5 相当；合成墙面 3/3 移除垃圾桶但留下偏亮平面补丁（MAE 4.9–10.0）；瓷砖地面单框 3/3 只得到平色块且无格线延续（MAE 23.5–82.4，seam 45–85）；双框时红色圆柱 2/2 出现整框黑色未覆盖或大面积平色（MAE 196–204，flat 0.93–0.99）。高对比几何纹理、小物体和多框组合仍是主要失败面，不能外推为目标移除率或画质分布。其中“整框仍是涂黑画布”已由框内未重绘自检与一次换 seed 重试兜底，见[公共核验](VERIFICATION.md#擦除框内未重绘自检与一次重试2026-12-13)。
- 环境问题（影响抽样方法，不改变代理行为）：三台 ComfyUI 实例曾共享同一输出目录，`SaveImage` 计数器按实例各自计算，并发提交时同名文件互相覆盖；首轮并发样本因此出现重复或尺寸不符的输出，改为串行后恢复正常。代理侧随后为带 `filename_prefix` 的保存节点追加任务级唯一前缀，修复与并发复核见[公共核验](VERIFICATION.md#saveimage-输出文件名按任务隔离2026-12-13)。
- 边界：合成场景为程序生成，纹理、光照和物体形状不代表真实照片；仅覆盖当时的 Qwen-Image-Edit-2511 + Lightning 4-step 配置、单图提交和串行抽样。抽样结果不得写成真实云端返回或成功率结论。

#### 高清增强 enhance 协议静态核对（2026-12-12）

- 对真实安装的 Windows Design `4.0.22.184` 渲染层和 `resources/gateway/dist/main.js` 做只读静态调用链核对，确认 enhance 提交、目标宽高/倍数输入及查询后读取单数 `image_url` 的结构；协议结论见[能力调研及代理对照](docs/topic-minimax-design-capability.md#2026-12-12-高清增强-enhance-协议与代理链路)。本轮未修改客户端安装，也未从普通高清面板或宫格 HD 子动作提交真实任务。
- 代理侧的目标优先渲染、云端兜底、模拟 `/prompt` 和查询回归，以及全量 462 项测试，见[公共核验记录](VERIFICATION.md#seedvr2-高清增强模拟接入2026-12-12)；这些不替代真实 GPU 生成验收。

#### 重打光 relight 协议静态核对（2026-12-12）

- 对 Windows Design `4.0.22.184` 只读核对重打光渲染层、Agent connector 和网关提交服务，确认双参考图、三路 JSON 灯参数、DAG ID 及输出键；结论见[能力调研及代理对照](docs/topic-minimax-design-capability.md#2026-12-12-重打光-vibe-dag-输入协议静态核对)。
- 核验文件 SHA-256：`resources/gateway/dist/main.js` 为 `521ea2850c887442001dc52f2cc58a40ec1606333b18cbe455de353d66b2362b`，`out/renderer/v3/assets/CanvasPage-CPjUMVMe.js` 为 `0b5843d3b8f6c0607fbacc49c570ebef2a6307d99b071f88f3af63a1dfced37e`（后者取自既有同版本 ASAR 解包目录）。未修改客户端安装；该静态核对阶段未提交真实重打光任务，也未取得运行时请求样本。后续 H3 探针生成见下。
- 2026-12-12 新增 H3 近似探针 `scripts/probe_h3_relight.py` 及 5 个聚焦单元测试，覆盖 Design 请求解析、必填灯参数校验、本地图片 data URL、生产双参考 Edit 模板渲染和下载临时文件改名。验证命令和输出边界见 [README](README.md#h3-重打光近似探针)；当时 Ruff 与全量测试通过。
- 同日使用同一房间原图、seed `20261212`、`1K`、`background=default` 完成 3 次真实 ComfyUI 生成；请求由独立探针直接提交到单个实例，未经过生产 relight 路由，也未提交官方云端。
- 暖光单图使用聚光灯、强度 8.0、方位角 90、仰角 45、3200 K；冷光单图使用平行光、强度 6.0、方位角 -90、仰角 30、9000 K；双参考场景把同一原图和上述暖光结果作为第二参考，灯参数同暖光单图。

- 人工目视仅作定性观察：暖光和冷光结果均出现明显的整体色温、墙面/地面受光和阴影变化，说明灯参数与意图提示能显著影响画面；但右侧或左侧方位并不等同于精确物理方向，原图书桌台灯的暖光仍有残留，冷光图存在混合色温和左上区域过曝。三张图大体保留房间视角与布局，同时可见家具、门窗、床品、纹理或椅子细节被重绘，不能视为逐像素结构保持。双参考结果接近暖光风格并仍有细节变化；第二张是同场景生成图而非真正的 3D 灯光参考，因此不能据此认定模型理解了参考图的灯光语义。以上为每场景单次样本，不代表成功率、角度误差或质量分布。
- 前两次下载受 `ComfyFile.path` 指向隐藏 `.part` 临时文件影响，人工改为上述 PNG 文件名并同步各自 `result.json`；随后探针新增 `finalize_outputs()`，第三次运行自动保留原始 PNG 文件名并写入结果 JSON，对应改名回归已包含在上述全量测试中。

#### 重打光 H3 与 Qwen 同输入 A/B（2026-12-13）

- 这是历史选型记录；当前重打光默认引擎为 `qwen2509`，带 `reference_img` 的两图请求因 2509 模板只有一个图片槽而固定回落 H3，见下条。
- 输入沿用 `docs/assets/evidence/qwen-gui-verify-20261213/room-input.png`（1280×720），seed `20261212`，单参考图、`background=default`、`effect=default`、意图 `Relight`，提示词由生产 `design_vibe.relight_prompt()` 生成。H3 侧走生产 `image.default.edit`（`resolution=1K`，输出 1344×768）；Qwen 2511 侧当时没有生产重打光模板，用多角度模板去掉 LoRA 后执行同一提示词，分别跑 Lightning 4 步（输出 1392×752）与基础模型 20 步 CFG 4。
- `warm-right`（聚光灯、强度 8.0、方位 90、仰角 45、3200 K）：H3 右墙与门出现明显金色侧光、地面和床产生投影，房间结构与物品保持；Qwen 2511 4 步几乎不改变原图冷调照明，20 步也只有轻微右墙暖调偏移。
- `cool-left`（平行光、强度 6.0、方位 -90、仰角 30、9000 K）：H3 整屋转冷蓝、窗光与右侧投影明显、台灯暖光被压掉；Qwen 2511 4 步与暖光版本几乎相同，20 步仍以原图光照为主。
- 结论：在当时可用权重和同一提示词下，H3 的重打光响应明显强于 Qwen-Image-Edit-2511 通用编辑；2509 专用模板的后续抽验见下条。H3 方向仍只是提示词近似：暖光下右墙与门偏过曝、冷暖都是整体色调主导，不是精确物理布光；每组仅单样本，不构成成功率或光源方向误差统计。探针直接调用 ComfyUI，不经过代理重打光路由。

#### 重打光 Qwen-Image-Edit-2509 官方模板直连抽验（2026-12-13）

- 模板 `image_qwen_image_edit_2509_relight` 原为 UI 图格式，主体在子图 `Image Edit (Qwen 2509 with LoRA)`；当时展开为 15 节点 API 工作流，后续形成当前生产模板 [workflows/api_image_qwen_edit_2509_relight.json](workflows/api_image_qwen_edit_2509_relight.json)。链路为 LoadImage → FluxKontextImageScale → VAEEncode，`qwen_image_edit_2509_fp8_e4m3fn` → 2509 Lightning 4 步 LoRA → 2509 Relight LoRA → ModelSamplingAuraFlow（shift 3.0）→ CFGNorm → KSampler（4 步、CFG 1.0、euler/simple）。
- 依赖与就位核对：`qwen_image_edit_2509_fp8_e4m3fn.safetensors`（20,430,698,424 B，SHA-256 `318568F6…CFAA2B2B4`）、`Qwen-Image-Edit-2509-Lightning-4steps-V1.0-bf16.safetensors`（849,608,296 B，`2A32CE93…CBE8E1377`）、`Qwen-Image-Edit-2509-Relight.safetensors`（236,117,032 B，`2A11C2B7…D0AAB86C`）放入实例模型根 `C:\Users\Lenovo\Documents\ComfyUI\models` 下的 `diffusion_models` 与 `loras`，本地下载值与远端落盘值哈希一致；三台实例 `8000`/`8001`/`8002` 的 `/object_info` 均识别这三项。放入前提交同一工作流返回 400，`node_errors` 只有这三个 `Value not in list`，可确认此前唯一缺口是权重。
- 输入、seed、灯参数与上一条 A/B 一致（`room-input.png`，seed `20261212`），输出 1392×752。四组对照的冷暖差（暖版减冷版的逐像素平均绝对差）与整图色温偏移（R 均值减 B 均值）：
  - 生产参数式提示（`design_vibe.relight_prompt()` 同一条）：暖 warmth +5.3、冷 -0.6，暖冷差 MAD 3.7；对照 H3 为 +68.7 / -75.3、MAD 70.0。
  - 同上提示前补官方 `StringConcatenate` 的触发词 `重新照明,`：暖 +5.2、冷 -3.7，MAD 5.0，仅冷向略有增强。
  - 换用模板自带描述式措辞（twilight warm / moonlight cool）：暖 +80.9、冷 -79.4，MAD 59.3，相对原图 MAD 37.7 / 39.8，出现明确的夕照暖调与冷蓝月光、阴影软硬随之变化。
- 结论：2509 Relight LoRA 本身有效，但对**描述式光照语言**响应强、对代理原来的参数清单提示几乎不响应；因此重打光默认引擎已切到 2509，并在 `design_vibe.relight_qwen_prompt()` 中把灯参数翻译成描述式措辞（色温→暖/冷、方位→八方向、仰角→高度、灯型→阴影软硬），前置官方触发词 `重新照明,`。
- 生产链路复核：`WorkflowManager.spec_for("image", "relight_qwen2509", …)` 读取当前配置和生产模板并渲染提示词、seed 与参考图；一次真实提交返回右向暖光结果（右墙出现暖色投影、台灯点亮、结构与物品保持），提示词首行为 `重新照明, relight the image using warm spotlight from the right at mid height with crisp shadows.`。带 `reference_img` 的两图请求由路由回落到 H3 `image.default.edit`，因为 2509 模板只有一个图片输入槽；该回落与引擎切换由单元测试覆盖。提交、查询与开关回退由模拟回归覆盖，每组单样本，不构成成功率统计。

#### 多宫格 Storyboard 协议静态核对（2026-12-12）

- 对 Windows Design `4.0.22.184` 只读检查 `resources/gateway/dist/main.js` 和 `resources/app.asar` 渲染层，确认 `generate_image:storyboard` 的默认网格、参数白名单、最终 DAG 输入、`508770976364388360` 提交路径、`storyboard_image` 输出及 `data.outputs.image` 兜底。`main.js` SHA-256 为 `521ea2850c887442001dc52f2cc58a40ec1606333b18cbe455de353d66b2362b`，与同日重打光静态核对的文件一致。完整协议和 ComfyUI 方案边界见[能力调研及代理对照](docs/topic-minimax-design-capability.md#2026-12-12-多宫格-storyboard-vibe-dag-协议静态核对)。
- 同步只读检查本仓库通用 Vibe 路由：未识别 DAG 的新提交转发官方，未知 run 查询在本地无任务时回官方。该结论是代码路径核对，不是真实 GUI 云端链路验收。该静态核对阶段未修改客户端或代理代码，未提交官方 Storyboard 或其他 GPU 生成任务；同日稍后的 H3 直接生成探针单独记录如下。
- 首轮 H3 整图探针于 2026-12-12 完成，直接调用 ComfyUI，未经过本地代理或官方 Storyboard DAG。三组均使用同一 `reference.jpg` 房间单图、相同角色文字设定、seed `20261212`、`resolution=2K` 和当时的 H3 Image Edit 模板，均成功；输入与三张结果图已归档到下方证据目录。

| 变体 | 输出实际尺寸 |
| --- | --- |
| `3x3-16x9` | `2560×1440` |
| `2rowsx3cols-16x9` | `2560×1440` |
| `3rowsx2cols-4x3` | `2304×1728` |

![故事板输入参考图](docs/assets/evidence/storyboard-probe/20261212T101338Z-seed20261212/reference.jpg)

![3×3 · 16:9 结果 2560×1440](docs/assets/evidence/storyboard-probe/20261212T101338Z-seed20261212/3x3-16x9/image_minimax_h3_image_edit_00144_.png)

![2 行 3 列 · 16:9 结果 2560×1440](docs/assets/evidence/storyboard-probe/20261212T101338Z-seed20261212/2rowsx3cols-16x9/image_minimax_h3_image_edit_00146_.png)

![3 行 2 列 · 4:3 结果 2304×1728](docs/assets/evidence/storyboard-probe/20261212T101338Z-seed20261212/3rowsx2cols-4x3/image_minimax_h3_image_edit_00145_.png)

- 目视检查：三张图分别形成 9、6、6 个面板，行列排列正确，无编号、字幕或额外面板；同一房间、黑色齐肩发、米色／深色服装的人物基调大体连续。`3×3` 的动作和视角较丰富，但部分书写镜头相近；`2×3` 前两格进入房间／停下的动作近似重复，后续有近景、窗边和离开等镜头；`3×2` 的人物上衣颜色和视角受光线影响，仍有细节漂移。该结论仅来自上述单 seed 样本的整图目视检查，不是身份相似度、手部细节或镜头语义的量化验收。
- 使用 Pillow 对灰度列／行均值做边界检查：`3×3` 的白色分隔线峰值位于 `x=852/1704`、`y=478/958`，`2×3` 位于 `x=851/1702`、`y=717`，与等分边界相差约 1–5 px；`3×2` 未检测到高亮白槽，目视可见深色细分界；其等分坐标为 `x=1152`、`y=576/1152`，未对深色分界做亚像素定位。这证明输出在几何上接近等大网格，但未实际调用 Design 普通切分，不能确认客户端的裁切、去边和保存结果。
- 本轮没有补跑第二 seed，也没有测试多人物、多参考图、复杂产品或任意分镜；没有修改生产路由、配置或模板。非默认布局的单格像素比例与提示词几何冲突只在上述样本中观察，不能外推为所有行列组合的结论。
- 同日新增 `scripts/probe_storyboard_shots.py` 和 `tests/test_storyboard_shots_probe.py`，覆盖清单默认值、相对参考图、非法输入与提示词长度边界、首 N 镜选择、T2I/Edit 工作流离线渲染，以及真实 FFmpeg 三图归一和叠加。两镜带固定房间参考图的 CLI `--dry-run` 成功；合成图测试核对了 `324×184` 画布、镜头顺序、间距、末行空白及 `contain` 补边。该轮未连接 ComfyUI、未提交 GPU、未调用官方云端，使用方式和产物边界见 [README](README.md#storyboard-逐镜生成与本地拼版原型)。
- 2026-12-13 对照当前代码与测试：`desktop.storyboard_local` 默认开启；Storyboard 请求支持 1–5 行、1–5 列且总格数 ≥ 2，按最大边长选择 1K/2K/4K，校验与转换由 `tests/test_storyboard_dag.py` 等覆盖。真实 GPU 抽样仅覆盖上述 3×3、2×3、3×2，其他合法组合不因此被记为已完成真实生成验收。

#### Windows QML 状态详情断言时序修复（2026-12-13）

- `test_status_panel_keeps_gateway_detail_lines_at_supported_sizes` 曾在 1440 px 宽下因状态单元可见性变化后仅处理一次事件而出现次要文本高度 `12 != 18`；基线 QML 下也可复现。后续改为等待布局稳定后通过。该记录仅涉及 offscreen 测试时序，不是已确认的生产界面显示缺陷；当前十项接管开关的默认值、布局和测试统一以 [README](README.md) 与[公共核验记录](VERIFICATION.md)为准。

#### 统一能力目录与 H3 提交协议静态复核（2026-12-12）

- 本机安装版本仍为 Windows `4.0.22.184`，未发现或安装更高版本客户端。从运行中 Design 的 `GET /api/v3/capabilities` 只读取得 HTTP 200 快照，并静态核对安装版网关及同版本 ASAR 中的 H3/H3 Max payload 字段；能力分类、参数限制和新旧提交入口边界见[能力调研及代理对照](docs/topic-minimax-design-capability.md#2026-12-12-统一能力注册表与提交协议复核)。
- 本轮未修改客户端安装。目录中的 Design 内置本地工作流全部为 missing，不能据此记为已安装、可选择或已接入外部 ComfyUI。

#### Design 图片工具入口结构与出站请求取证（2026-12-12）

- 目的：确认 4.0.22 图片工具条的入口结构，并补抓扩图、多宫格、全景图的真实出站请求。做法是用 CDP `Input.dispatchMouseEvent` 投递真实指针事件操作画布（脚本对 `[data-action-ui-id="canvas.image-node"]` 的 `.click()` 无效），并把 `HILO_LOCAL_CLOUD_GATEWAY_BASE_URL` 与 `HILO_VIBE_BASE_URL` 同时指向本地记录代理 `generated_files/design-request-capture-20261212/record_proxy.py`（监听 `127.0.0.1:8899`，扩图和多宫格逐请求写 `capture.jsonl`，全景图写 `capture-panorama.jsonl`；非目标请求转发 `8787`）。记录代理是验收工具且为 **Mock 下游**：目标请求只记录不转发，返回合成任务标识。
- 取得扩图真实请求 `POST /api/v1/image/nano_banana/generate`。原始捕获共有同一 `X-Client-Task-Id=tsk_d4e291a410c7` 的 `:generate:0:1` 与 `:generate:0:2` 两个 POST，`Content-Length` 均为 `8,925,539`；第一条被旧记录器截断在 4 MiB，第二条完整，现有证据不能区分自动重试与再次提交。以下字段来自完整的 `:2` 样本：体键 `prompt`/`model_name`/`image_paths`/`org_input`/`aspect_ratio`/`resolution`，`model_name=nano_banana_2`、`aspect_ratio=16:9`、`resolution=2K`；`prompt` 1304 字符、SHA-256 `2df5cecd0f2b7e620f2bc2d17128b34528fa07c74ea2266395c72eb151ec3e9d`（与静态记录一致）；`image_paths` 为 1 张 `data:image/webp` 烘焙画布图（895,676 字节），`org_input` 为 5,797,371 字节原图 data URL，请求体 8.9 MB。脱敏归档 `outpaint-request-20261212.json`。
- 取得多宫格真实请求 `POST /vibe/dag/508770976364388360/run` 两次：`inputs.grid_setting` 分别为 `{"rows":3,"cols":3,"cell_ratio":"16:9"}` 与 `{"rows":2,"cols":2,"cell_ratio":"16:9"}`，`aspect_ratio` 均为 `16:9`，`reference_image_2..4` 为空字符串，`reference_image_1` 来自前置 `POST /api/v1/files/upload`（体键 `file_data`、`file_prefix`）返回的 CDN 地址。脱敏归档 `storyboard-requests-20261212.json`。
- 全景图改用一张已成功加载的普通 PNG 节点后，取得一次真实 `POST /api/v2/image/openai/generate`：`model=gpt-image-2`、`size=2880x1440`、`quality=low`、`n=1`，带 1 张完整未截断的 PNG data URL；随后观察到任务轮询。生成与轮询均被 Mock 拦截；当时的脱敏临时归档现已随 `generated_files/` 清理，本文不再链接该文件。早期两次未出现生成 POST 的现象及 `referenceNotReady` 静态解释见[能力调研及代理对照](docs/topic-minimax-design-capability.md#2026-12-12-本地网关与图片工具入口结构cdp-真实指针取证)，不能据此排除其他模型或输入分支。
- 排障记录：以 `HILO_BODY_DEBUG=1` 启动时，网关在 `formatBodyDebugLine` 抛 `TypeError: Cannot read properties of undefined (reading 'length')`，扩图提交等 POST 被吞掉且客户端无提示；去掉该变量后同一操作才产生上述请求。
- 边界：上述三类目标生成/DAG 请求均已取得真实 Design GUI 提交，请求体是真实客户端发出的出站请求；已观察的生成/DAG 轮询同样被 Mock 拦截，**没有**真实云端计费、生成结果、Design 画布回写或质量验收。全景 `openai` 请求也未实际穿过 `8787`，不能记为通用透传已到达官方云端；本轮未修改客户端安装、代理路由或生产配置。
- 2026-12-12 对本轮文档和取证执行验收复核：`scripts/check_quality.py` 实际运行 Ruff 与全量 unittest，**524 项全部通过**；临时只读脚本重新解析两个原始 JSONL，核对全景图片 SHA-256、UTF-8 请求体长度与 `Content-Length`、扩图两条 POST 的关系，以及多宫格 `3×3`/`2×2` 提交和轮询计数；三份脱敏 JSON 均可解析，README、能力调研和本记录的 143 个相对文件链接目标均存在（未逐一验证 Markdown 锚点 slug），`git diff --check` 通过。测试作用于整个当前工作树，不只覆盖本轮文档；这些结果不扩展真实云端、GPU、Design 回写或冻结包验收范围。

#### 扩图真实 GPU 验收（2026-12-12）

- 2026-12-12 后续确定采用 Qwen 路径，`nano_outpaint` 切换为当前生产模板 [workflows/api_image_qwen_edit_2511_outpaint.json](workflows/api_image_qwen_edit_2511_outpaint.json)。同日同一 1680×720 画布的真实 `/prompt` 抽验中，输出还原为 1680×720，白边填满、接缝自然，原图区重采样差值均值 `10.13`、整图 `54.51`。原生 2.1 MP 直采会在画布外画出“相框”，因此当时模板保留 `FluxKontextImageScale` 的约 1 MP 归一。
- 以上数值和视觉结论只对应该日模板与单张样本；当前扩图的画布几何估计、不可靠时回退云端及模拟回归以 [README](README.md) 和[公共核验记录](VERIFICATION.md)为准，本次文档清理未重新执行 GPU 生成。

### 网关多版本兼容与客户端启动/恢复

#### 网关公共逻辑收敛（2026-12-04）

- 新增 `src/gateway_common.py`，统一 `GatewayError`、`sha256`、原子写入、网关哈希/代码特征校验、外部备份与 manifest 校验、补丁/恢复流程、启动记录格式和代理健康请求；`src/design_gateway.py` 与 `src/windows_gateway.py` 改为调用共享实现，保留安装识别、进程识别、启动方式、平台健康身份字段和 manifest 身份键差异。macOS 的 `patch.multiple` 哈希注入与 `_backup_paths` 测试入口继续可用；测试补丁目标同步改为 `gateway_common.atomic_write` 和 `gateway_common.read_gateway`。
- 实际执行 `.\.venv\Scripts\python.exe scripts\check_quality.py`：Ruff 报告 `All checks passed!`，`unittest discover -s tests` 共 **282 项全部通过**，进程退出码为 0。
- 使用 PyInstaller 6.22.3 重新构建 Windows `onedir` 包；`--proxy-child` 隔离冒烟健康检查通过：`status=ok`、PID 匹配、实例 ID 与资源根匹配、数据目录匹配、任务与活动任务为 0、启动令牌存在、临时 SQLite `PRAGMA integrity_check=ok`，停止后 8787 已释放。另以 `desktop.auto_start=true` 启动完整桌面 EXE，GUI 拉起独立子代理，健康身份和临时 SQLite 再次通过。
- 本轮未在 macOS 上运行测试，也未使用真实 MiniMax Design 执行补丁、启动或恢复；共享实现不替代第一节保留的 macOS 实机验收。

#### Windows MiniMax Design 4.0.20 适配（2026-12-08）

- 本机 `MiniMax Design.exe` 版本资源为 **4.0.20.178**，`resources/gateway/dist/main.js` 原始 SHA-256 为 `d4ae9c6620334945e42193b63416b27336465c335922a5c935e29293585dae2d`；原有云端网关代码特征仍唯一匹配，无需改变替换内容。Windows 支持版本及原始/补丁哈希已更新，macOS 4.0.19 的哈希常量保留在 `design_gateway.py`，不再与 Windows 共用版本哈希。
- 先在真实文件临时副本完成补丁、重复补丁幂等和恢复；随后在客户端完全未运行时对真实安装目录执行补丁写入、补丁 SHA-256 回读及恢复，并逐字节确认回到原始文件。源码模式备份写入 `design-gateway-backup/4.0.20-4.0.20.178/`。本轮未启动 4.0.20 客户端。
- 网关聚焦测试 33 项通过；实际执行 `.\.venv\Scripts\python.exe scripts\check_quality.py`：Ruff 通过，全量 **289 项 unittest 全部通过**，退出码为 0。使用 PyInstaller 6.22.3 重建 Windows `onedir` 包成功；本轮未重新执行打包子代理/GUI 冒烟、真实 Design 请求、生成或客户端退出恢复，也未在 macOS 上执行变更后测试。

#### 真实 Windows 4.0.20 控制台与客户端启动/恢复（2026-12-09）

- 在源码控制台对真实安装的 MiniMax Design `4.0.20`、Build `4.0.20.178` 完成只读检测详情核验：初始为 `patched_ready`、`profile_source=builtin`、`transform_id=cloud_gateway_env_v1`、`backup_state=available`。通过控制台打开原生备份目录，实际看到 `4.0.19-4.0.19.176` 和 `4.0.20-4.0.20.178`；档案目录显示“内置 6 · 本地 0 · 生效 6”，未导入、刷新或删除档案。
- 10:50:22 经控制台“启动 MiniMax Design”启动真实客户端 PID `20140`，状态为“已由控制台接管”。`%TEMP%\minimax_h3_proxy.design.json` 记录的 PID、`launch_source=console`、代理 URL 和待恢复版本与之匹配。代理日志记录 `/api/v1/skills/market`、`/api/v1/skills/market/whitelist` 等 GET 的 `no_local_route`、200 云端透传，控制台显示其中一次 GET 200、125 ms；这些证据不覆盖生成请求。
- 为避免修改既有项目，新建独立 V3 项目 `H3代理验收-20261209`（`C:\Users\SZD\Movies\Hub\Projects\H3代理验收-20261209`），保持“加载用户记忆”关闭，并添加独立 H3 Image 节点。未输入提示词、未上传参考图、未点击生成；参数从 `1:1 · 4K` 改为 `1:1 · 1k` 时，界面数值由 35 变为 30。经用户选择“停止提交并恢复”，未提交任务，代理任务总数保持 `51`、活动任务为 `0`，新项目保留且未通过 GUI 删除。
- 11:30:33 通过客户端关闭确认框的“退出”正常结束 Design；11:31:23 经控制台“恢复客户端”并确认恢复，日志显示已按外部备份恢复并复核，检测结果为 `original_ready`、`backup_state=not_needed`。独立执行 `.\.venv\Scripts\python.exe src\windows_gateway.py --inspect-gateway` 得到相同状态；实际 `main.js` 为 `C:\Users\SZD\AppData\Local\Programs\MiniMax Design\current\resources\gateway\dist\main.js`，SHA-256 为 `d4ae9c6620334945e42193b63416b27336465c335922a5c935e29293585dae2d`，与内置 4.0.20 原版档案一致。恢复后的顶部摘要在点击“重新检测”后显示“原版就绪 / 无需备份”；仅观察到恢复日志先更新、顶部摘要需重新检测刷新，未据此认定额外功能修复。
- 截至该次记录，源码控制台 PID `29484` 和已核验的代理 PID `29036` 保留运行，`/__proxy/health` 为 `status=ok`、`tasks=51`、`active_tasks=0`，Design 已退出。该轮仅覆盖客户端启动与 GET 云端透传，未提交生成；后续真实 GUI 图片生成和打包网关闭环见下节。
- 本轮收尾执行 `.\.venv\Scripts\python.exe scripts\check_quality.py`：Ruff 通过，全量 **354 项** unittest 中 **1 项失败**，结果为 `FAILED (failures=1)`。唯一失败是 `QmlIntegrationTests.test_settings_gateway_profile_catalog_refresh_and_remove_dialog` 的 `assertGreater(flickable.property("contentY"), 0)`，实际为 `-0.0`；单独复跑同一用例仍稳定失败。临时离屏几何诊断显示，档案目录展开后 `contentHeight` 从 493 增至 829、滚动视口高度为 544、`panel.y=505`，但 `contentY` 持续为 `-0.0`；布局稳定后由测试侧直接设置 `contentY=493` 可正常保持。随后的一次性回调插桩确认：两层 `Qt.callLater` 均执行，但回调内 `panel.y=0`、`contentHeight=493`，小于滚动视口高度 544，因此计算并写入 `contentY=0`；回调后布局才更新为 `panel.y=505`、`contentHeight=829`，之后没有再次自动赋值。直接原因是自动滚动读取了展开前的旧几何，且当时尚无滚动范围，不是目录未展开、刷新中断、对象查找错误或 ScrollView 不能滚动。该结论仅针对当前 PySide6/Qt 6.12.1 的 offscreen 软件后端，不能据此断言真实窗口必现或属于 Qt 版本回归。诊断阶段仅临时加入并随后移除日志，未通过修改测试断言掩盖失败；首次失败不记为全量通过，同日早些时候的 354 项全量通过记录保留在上节，作为不同轮次的历史结果。
- 随后已按上述根因调整 [SettingsWindow.qml](src/qml/SettingsWindow.qml)：展开时设置一次性待滚动状态，由面板 `y` 或内容高度变化触发，在面板底部已纳入内容高度后计算并执行滚动。目标用例单独复跑通过；随后实际执行 `.\.venv\Scripts\python.exe scripts\check_quality.py`，Ruff 通过，全量 **354 项**测试在 21.702 秒内全部通过（`OK`，退出码 0）。该证据来自 offscreen 软件后端，可见窗口的自动滚动表现以离屏用例为准。

#### Windows 显式补丁生成与替换当前安装（2026-12-09）

- 以提交 `7715ebf8cf932d3405ac6825ebe3332fd14c94d5` 对应的打包程序再次启动，使用全新隔离数据目录 `C:\Users\SZD\AppData\Local\Temp\h3-patch-export-20261209-2305\data`。打包 GUI 弹出“首次设置”窗口，网关检测为 `original_ready`、`profile_source=builtin`、`backup_state=not_needed`，实际 `main.js` 为原版 SHA-256 `d4ae9c6620334945e42193b63416b27336465c335922a5c935e29293585dae2d`。本轮未成功启动代理（健康检查持续超时）、未启动 Design、未提交生成。
- 在设置窗口点击“生成补丁文件”，弹出真实 Windows 原生保存对话框“保存完整已补丁 main.js”，默认文件名为 `main-4.0.20.178-patched`、类型为 `JavaScript 文件 (*.js)`。保存后控制台记录“完整已补丁 main.js 已保存并回读校验”及版本、原版/补丁哈希；实际文件由对话框当前目录写出为 `C:\Users\SZD\Documents\main-4.0.20.178-patched.js`，大小 18,469,503 字节，SHA-256 为 `49e0e14c54d300a56ece02a075e735d329c2827d2e8de156643659c034aad9b1`，与内置 4.0.20 补丁哈希一致。核验后人工将该文件移入上述证据目录，供后续比对。
- 随后点击“替换当前安装”，预览面板显示平台发现的真实安装路径、`version=4.0.20`、`build=4.0.20.178` 及“差异统计：一致/重复 1；新增 0；覆盖内置 0”，并提示“写入后本地档案：0 项”。点击“登记并替换”后弹出“Design 网关已替换”；控制台记录“现有一致档案已生效，无需写入。当前安装的 main.js 已补丁并完成回读校验”，随后检测为 `patched_ready`、`档案=builtin`、`备份=available`。实际网关哈希变为上述 `49e0e14c…`，隔离数据目录下生成 `design-gateway-backup/4.0.20-4.0.20.178/d4ae9c…/main.js.original`（18,469,456 字节）及 `manifest.json`，清单字段为 `schema=1`、`platform=win32`、版本、构建和原版/补丁哈希。
- 最后在主控制台点击“恢复客户端”并确认，23:13:20 记录“MiniMax Design 网关已按外部备份恢复并复核”，23:13:23 检测回到 `original_ready`、`备份=not_needed`，实际网关哈希恢复为 `d4ae9c…`。通过“停止并退出”关闭控制台后，GUI PID `16368` 已退出，8787 无监听。
- 本轮覆盖 4.0.20 内置档案下的原生保存、替换确认、原子替换与回读、备份生成及恢复；未覆盖“新增本地档案”的实际写入分支（候选与内置完全一致，计划为 `unchanged`），也未覆盖其他未知 Build、多版本共存、恶意/错误档案、旧 manifest、跨 Build 备份隔离和升级并发。原生保存对话框收到完整路径时按当前目录与文件名保存，该行为属于系统对话框，不作为应用缺陷。证据文件（导出补丁、备份清单、客户端日志）保留在上述隔离数据目录。

#### 网关档案导入校验与多构建备份共存（2026-12-09）

- 使用同一打包程序的默认数据目录 `C:\Users\SZD\AppData\Local\MiniMaxDesignLocalProxy` 启动控制台。该目录已有 4.0.18、4.0.19、4.0.20 三个构建的平铺备份（各自 `main.js.original` 与 `schema=1` 清单）；网关为原版时检测仍为 `original_ready`、`profile_source=builtin`、`backup_state=not_needed`，其他构建的备份未影响当前档案匹配。代理按设置自动启动，PID `33880` 通过健康与进程身份检查，三台 ComfyUI 均可连接。
- 通过设置页“导入网关档案…”的真实 Windows 原生打开对话框依次导入 4 个构造档案，全部未写入用户档案：非 64 位十六进制的原版哈希被拒绝为“profiles[0] 无效：original_sha256 必须是 64 位十六进制 SHA-256”；`transform_id=inject_arbitrary_code` 被拒绝为“未在当前版本注册”；附带 `postinstall` 字段的条目被拒绝为“profiles[0] 含未知字段：postinstall”；版本 9.9.9、构建 9.9.9.999 的合法结构与内置转换器条目可生成预览，统计为“新增 1、写入后本地档案 1 项”。
- 对上述未知 Build 预览点击“取消预览”，未执行“确认写入”；随后默认数据目录中不存在 `gateway-profiles.user.json`。该结果只证明预览与取消不落盘，以及非法结构在写入前被拒绝；不证明真实未知 Build 的档案登记、打补丁、启动或恢复。
- 完成后通过“停止并退出”关闭控制台，GUI PID `35832` 与代理 PID `33880` 均退出，8787 无监听；网关保持原版 `d4ae9c…`，Design 未启动，本轮未提交生成。构造档案与说明保留在 `C:\Users\SZD\AppData\Local\Temp\h3-gateway-boundary-20261209`。
- 本轮仍未覆盖：合法未知 Build 的确认写入分支、未知 Build 的真实补丁与启动、实际多版本安装共存、旧格式清单、跨 Build 备份被覆盖的隔离写保护及升级并发。

#### 合法未知 Build 档案确认写入与本地条目移除（2026-12-10）

- 使用提交 `7715ebf8cf932d3405ac6825ebe3332fd14c94d5` 对应的打包程序（EXE SHA-256 `A81351A486763D5C4630E04C8359925C62CFFB1836D883F281DAF651B287E9EF`）和全新隔离数据目录 `C:\Users\SZD\AppData\Local\Temp\h3-gateway-confirm-20261210` 启动控制台，弹出“首次设置”窗口；网关为原版 `d4ae9c…`，未启动 Design，8787 无监听。导入对象为构造档案 `h3-gateway-boundary-20261209\profile-unknown-build-valid.json`（`win32`、9.9.9 / 9.9.9.999、`transform_id=cloud_gateway_env_v1`、原版/补丁哈希为全 1/全 2 的 64 位十六进制），不是真实未知 Build 安装的网关。
- 通过真实 Windows 原生打开对话框选择该档案后，预览显示“差异统计：一致/重复 0；新增 1；更新 0；覆盖内置 0；移除本地覆盖 0”“写入后本地档案：1 项”，条目为 `[新增] win32 / 9.9.9 / build 9.9.9.999`。点击“确认写入”后弹出“网关档案导入完成”，实际写出 `gateway-profiles.user.json`（370 字节），内容与构造档案逐字段一致；未生成 `config.user.yaml`，网关哈希保持 `d4ae9c…`，安装目录无 `main.js.bak`。
- 通过“停止并退出”关闭控制台后以同一隔离目录重启，首次设置再次出现；展开“档案目录”显示“内置 6 · 本地 1 · 生效 7”，列表含 `Windows / 9.9.9 Build 9.9.9.999`、来源“本地导入”，证明重启后本地档案仍被读取。启动检测日志为 `version=4.0.20, build=4.0.20.178, original_ready, 档案=builtin, 备份=not_needed`，即该本地条目未匹配当前安装、未激活任何补丁或备份。
- 在同一目录对 9.9.9 行点击“删除”，确认对话框列出平台、版本、转换器和原版/补丁哈希；点击“移除条目”后弹出“本地档案条目已移除”，摘要回到“内置 6 · 本地 0 · 生效 6”，文件被重写为 `{"schema_version": 1, "profiles": []}`（44 字节），内置档案与本轮其他文件未被修改。随后通过“停止并退出”关闭控制台，GUI 进程退出、8787 无监听，网关复核仍为原版 `d4ae9c…`。
- 本轮覆盖构造档案的“确认写入”、重启读取和本地条目移除；不证明真实未知 Build 的打补丁、替换、启动或恢复，也不覆盖实际多版本安装共存、旧格式清单、跨 Build 备份隔离写保护和升级并发，未提交真实生成。

#### 旧格式清单与跨 Build 备份隔离写保护（2026-12-10）

- 使用上一节同一打包程序（EXE SHA-256 `A81351A486763D5C4630E04C8359925C62CFFB1836D883F281DAF651B287E9EF`）和三个全新隔离数据目录，对真实 MiniMax Design 4.0.20 / Build 4.0.20.178（网关原版 `d4ae9c66…`）执行真实 GUI 替换与恢复；Design 全程未启动，未提交生成。
- 有效旧平铺复用（`C:\Users\SZD\AppData\Local\Temp\h3-gateway-legacy-20261210`）：预置与默认数据目录一致的旧格式平铺备份 `design-gateway-backup/4.0.20-4.0.20.178/main.js.original`（18,469,456 字节）及清单，另放 4.0.19 平铺备份作为其他 Build 哨兵，并记录 4 个文件的 SHA-256 与 mtime。主控制台“备份目录”经 `os.startfile` 打开真实文件资源管理器到该隔离 `design-gateway-backup`，恰含上述 2 个目录，日志记录“已打开 Design 备份目录：…”。设置页“替换当前安装”→“登记并替换”后网关变为补丁哈希 `49e0e14c…`；旧平铺备份被直接复用，未生成哈希子目录，4 个预置备份文件（含 4.0.19 哨兵）的哈希、长度和 mtime ticks 均不变，检测为 `patched_ready`、`备份=available`；随后“确认恢复”使网关回到 `d4ae9c66…`，4 个文件仍不变。
- 同 Build 另一原版哈希隔离（`…\h3-gateway-variant-20261210`）：在 `4.0.20-4.0.20.178` 平铺目录放入 4.0.19 原版网关字节（18,468,870 字节，`e2f8e1b2…`），并构造 version/build 为 4.0.20 / 4.0.20.178、原版/补丁哈希为 4.0.19 对应值的清单，另放 4.0.19 哨兵。替换后自动生成 `4.0.20-4.0.20.178/d4ae9c66…/main.js.original`（`d4ae9c66…`）与匹配清单，旧平铺和哨兵 4 个文件哈希与 mtime ticks 不变，检测为 `patched_ready`、`备份=available`；恢复从该哈希子目录回到原版，全部备份文件再次保持不变。
- 缺字段旧清单拒绝写入（`…\h3-gateway-invalid-20261210`）：`4.0.20-4.0.20.178` 平铺清单仅保留 `schema`、`platform`、`version`、`build`。点击“登记并替换”后弹出“Design 网关替换未完成”，日志为“客户端替换未完成：备份元数据缺少必要字段 original_sha256, patched_sha256：…\design-gateway-backup\4.0.20-4.0.20.178\manifest.json”；网关保持 `d4ae9c66…`，4 个 fixture 文件不变，未生成哈希子目录或新备份。该结果只证明缺字段旧清单不被覆盖，不代表任意损坏清单的全部情形。
- 三轮均通过“停止并退出”关闭控制台；最终无 MiniMax 进程、8787 无监听、网关复核为原版。三个目录内的 `sentinel-baseline.json`、`baseline.json`、`after-replace.json`、`after-restore.json` 记录了替换/恢复前后的文件哈希与 mtime 基线。本轮只有一台真实安装，实际多版本安装共存、真实未知 Build 的补丁/启动和真实升级并发仍未覆盖；原版就绪时备份状态固定为“无需备份”，无效旧清单因此通过替换拒绝而非检测摘要暴露。

#### 真实 4.0.22 未知 Build 替换、启动、恢复与入口异常（2026-12-13）

- 真实安装为 Windows Design `4.0.22` / Build `4.0.22.184`，网关路径位于 `%LOCALAPPDATA%\Programs\MiniMax Design\current\resources\gateway\dist\main.js`。内置档案当时只到 4.0.20，因此该版本相对内置库属于未知 Build；打包数据目录已有匹配的本地档案和原版备份。原版 SHA-256 为 `0b568b7af3f09db0a09b6021e9798254337e14cde8cf493960e14b0b302b9452`，补丁 SHA-256 为 `521ea2850c887442001dc52f2cc58a40ec1606333b18cbe455de353d66b2362b`。先用生产 `patch_original_bytes()` 转换备份中的原版字节，结果与当时当前补丁网关逐字节一致，确认可回退后才执行写入。
- 源码数据目录没有该本地档案时，普通 inspect 输出 `unsupported_build`（CLI 仍按检测 JSON 返回退出码 0），真实 launch 和 restore 均退出 1 并在动作前拒绝。`-Restore -InspectGateway` 退出 1，提示二者不能同时使用；`-LaunchSource bogus` 被 PowerShell `ValidateSet` 拒绝，只允许 `console`、`command_line`。
- 通过进程级 `LOCALAPPDATA` 和临时数据目录隔离异常安装 fixture：无安装时 inspect 为 `not_installed`、restore 退出 1；缺少 `resources/gateway/dist/main.js` 时 inspect 为 `check_failed` 并明确报告网关文件不存在、restore 退出 1；无效 PE 的版本资源读取失败，inspect 为 `check_failed`（Windows 错误 1812）、restore 退出 1。上述检测 JSON 的 CLI 退出码为 0，实际恢复动作失败为 1。复制 Python EXE 得到的 3.12 版本资源样本只属于不受支持版本/Build fixture，不是真实低版本 Design 证据。
- 使用已有匹配档案和备份完成真实恢复，退出码 0；显式导出的补丁候选写入 `%TEMP%\minimax-entry-verify-20261213\main-4.0.22.184-patched.js`，回读哈希为 `521ea285…`，真实替换返回 changed 并复核该哈希。随后 `scripts/start_design.ps1 -LaunchSource console` 与 `-LaunchSource command_line` 均实际启动成功、退出码 0，启动记录分别对应 PID `32816`、`1660` 及进程创建时间；两次均经客户端退出对话框正常关闭，最终无残留 Design 根进程。
- 在空的临时 `H3_PROXY_DATA_DIR` 中，另用生产 `plan_automatic_profile()` 和 `commit_import_plan(confirmed=True)` 完成首次登记：计划唯一动作为 `add`，写出的本地档案只含上述 4.0.22 条目；真实替换生成按原版哈希隔离的新备份和匹配 manifest，检测为 `patched_ready`、`profile_source=local`、`backup_state=available`。随后真实恢复返回 changed、退出码 0，状态回到 `original_ready / not_needed`。本轮这些调用走适配器和生产档案函数，未点击 QML 的登记或替换确认框，也未提交新的生成请求。
- 收尾时真实网关与 `0b568b7a…` 原版基线一致，Design 进程为空；默认打包数据目录中的既有档案和备份保留，首次登记测试产生的档案与备份仅在上述临时目录。本轮不覆盖实际多版本安装共存、真实跨 Build 自然升级、安装器更新与控制台操作并发或真实低版本客户端。

### 桌面控制台、日志与运行生命周期

#### Windows 控制台、外部接管与测试限制

- 2026-11-30，Windows PowerShell 实际执行 `start_console.ps1`，分别在复用现有 `.venv` 和临时项目全新创建 `.venv` 两条路径完成依赖检查、真实 `pythonw.exe` Tk 控制台启动；全新环境首次联网安装未修改工作区环境。实机发现旧 stderr 警告实际为 GBK 字节，子进程补充 `PYTHONIOENCODING=utf-8`、控制台只解码完整 UTF-8 日志行后，GUI 中文及原始日志解码正常。三台 ComfyUI 当时预检均连接失败，不作为启动失败，本轮未生成。
- `start_proxy.ps1` 外部启动后，真实 Tk 控制台完成接管、停止和再启动，health、项目根目录和模板预检正确，未提交生成。项目 `logs/` 内的客户端事件、stdout/stderr 均实际生成，旧临时日志停止增长；启动来源修复后，脚本外部启动记录 `command_line`，控制台启动记录 `console`，启动记录与真实进程 FILETIME 身份匹配。
- 对 GUI、启动器和代理做 60 秒空闲采样，未见句柄或线程增长；该短期结果不能排除长期内存泄漏，也不验证日志轮转。
- 2026-12-01，Windows 使用项目 `.venv` 运行 `python -m unittest discover -s tests -v`，共 146 项，145 项通过；唯一失败为 `DesignGatewayTests.test_patch_is_idempotent_and_never_overwrites_original_backup`，预期 `0o640`、实际 `0o666`。早期 Windows 轮次亦有同类权限位失败；不同轮次的测试数量不累计，本结果不记为全部通过。
- 同日确认上述失败是 Windows 不模拟 POSIX mode 位的测试平台语义，未改生产原子权限逻辑，仅在非 Windows 平台断言 `0o640`。随后实际执行 `.venv\Scripts\python.exe -m unittest discover -s tests -p "test_*.py"`，含新增桌面路径用例共 **150 项全部通过**。本轮未生成或运行桌面包，也未验证真实安装目录只读、免 Python 运行、真实生成或 FFmpeg。
- `start_design.ps1` 的代理未就绪探测和补丁幂等逻辑仅有语法、模拟及临时副本证据；不可达端口真实退出码为 1，在补丁和启动前终止且未修改真实客户端。真实补丁后恢复见下述记录。
- 同日首次确认真实 Windows MiniMax Design `4.0.18.174` 未运行，网关具有补丁签名，SHA-256 为 `B757BE048854E7933DC8CAE20794C83AB1EE4A5FD9EE0BBF3355EC3AAB9AB00B`，安装目录没有 `main.js.bak`。实际执行 `start_design.ps1 -Restore` 的退出码为 1，提示未找到备份，执行前后网关哈希相同且未生成备份；这只是缺失备份时拒绝恢复的证据。
- 同日随后完成有效原始备份恢复：当前补丁签名唯一，逆向移除该签名所得原文 SHA-256 为 `39C21F67579C8AAB7E43E585A6FD9E9B402735A6ECAA6DB9EF4F1A370C3118F8`，与同版本已核验的 macOS 原始网关哈希完全一致；重新应用补丁的往返哈希与上述 Windows 补丁文件一致。将该原文写入 `main.js.bak` 并再次确认客户端退出后，实际执行 `start_design.ps1 -Restore` 的退出码为 0；真实网关和保留备份均为上述原始哈希，原始签名各 1 处、补丁签名均为 0。本轮未启动 Design，不记为恢复后的 GUI 或云端链路验收。

#### PySide6 + QML 控制台迁移与 Windows 打包（2026-12-02）

- 同日修复 Windows QML 窗口及任务栏缺少应用图标：`proxy_client.py` 在创建 `QGuiApplication` 后设置随包 H3 PNG 为默认窗口图标，spec 同时保留 EXE 的 ICO 嵌入并收集 PNG 运行资源。使用 PyInstaller 6.22.3 实际重建 `dist/MiniMaxDesignLocalProxy`，确认 EXE 可提取内嵌图标、包内 PNG 与源文件逐字节一致且 Qt 能加载并设为默认窗口图标。全量 217 项测试中 215 项通过；失败项为 `test_desktop_qt.QmlIntegrationTests.test_settings_browse_uses_folder_dialog_and_updates_draft` 的 Windows 路径分隔符断言，以及 `test_proxy_state.DarwinCompatibilityTests.test_design_gateway_child_forwards_arguments_and_exit_code` 在 Windows 上返回 0 而非测试期待的 7。两项在 4.0.19 常量修改前的基线运行中同样失败，本次未修改相关逻辑。本项未做 Windows 原生窗口或任务栏视觉验收。
- 同日完成 Windows 真实 MiniMax Design 4.0.19（build `4.0.19.176`）适配：`windows_gateway.py` 对 18,468,870 字节网关确认原始特征 1 处、补丁特征 0 处，原始/补丁 SHA-256 分别为 `e2f8e1b259fdc6c4fe563c5539078ae30443e33b12c84111d4461c02b02c1900` / `e0b7a67b7dc0c1837c8bc7ef288d509c32b590deafba59a7f720e5de77d45008`。已在应用目录外创建 `design-gateway-backup/4.0.19-4.0.19.176/main.js.original` 及 manifest，完成原子补丁、补丁后复核和真实启动；启动记录为 `%TEMP%/minimax_h3_proxy.design.json`，PID 为 15088。代理日志确认 4.0.19 客户端的 `/api/v1/credit/wallet`、`/api/v1/models/config` 和 `/api/v1/client_config` 经本地代理返回 HTTP 200。通过客户端“退出”对话框正常关闭后，恢复原网关并复核原始哈希，无残留 Design 进程。这里只证明启动和 GET 云端透传，不证明 GUI 本地生成或云端生成。
- 同日再次重建最新 Windows `onedir` 包，包含 4.0.19 适配和上述图标修复。将已校验原始备份及 manifest 复制到打包运行时备份目录后，内部 `--design-gateway --restore` 在客户端原始状态下退出码为 0、stderr 为空，原始哈希保持不变；该项仅覆盖 frozen 适配器精确识别与幂等恢复，未由打包 GUI 重新补丁或启动客户端。
- 同日晚些时候，实际显示并操作上述最新 Windows 包的原生 QML 主窗口和设置窗口。21:19:46 保存桌面设置；21:22:25 经确认停止复核后的自有代理 PID 18536，21:22:27 启动 PID 18592，启动后的健康与进程身份检查通过。本项证明当前包的设置保存和安全重启路径。
- 23:14:15 通过打包 GUI 导出 `logs/diagnostic-20261202-231415.json`，JSON 可解析，包含 `schema`、`created_at`、`health`、`recent_tasks` 和 `logs`，任务列表仅保留约定状态字段。但内容复核未通过：`user_config_path` 和 `health.data_dir` 仍含 `C:\Users\SZD`，`health.comfyui`、`instances` 和 `preflight` 仍含内网主机 `10.203.3.52`。因此只能记为导出动作成功，不能按界面提示将整个报告记为完全脱敏。
- 打包 GUI 的“启动 MiniMax Design”两次记录已启动 PID 596、17772，但客户端随即退出，状态分别立即或约 1 秒后回到“未运行”，实际进程检查也为 0；该按钮入口未通过。独立调用同一个冻结 EXE 的 `--design-gateway --launch-source console` 曾成功启动 PID 27352，仅证明独立适配器入口可用，不替代 GUI 按钮验收。23:35:08 和 23:40:31 两次通过 GUI“恢复客户端”并确认，均按外部备份恢复并复核；最终网关 SHA-256 回到 `e2f8e1b259fdc6c4fe563c5539078ae30443e33b12c84111d4461c02b02c1900`，无真实客户端残留进程。
- 通过独立冻结适配器启动真实 MiniMax Design 4.0.19 后，在既有项目 `H3本地代理端到端验证-20261129` 的 GUI 中提交标识 `H3GUI4019-20261202`，明确使用 MiniMax H3 Image 单张生成 1K、1:1 图片。GUI 显示生成完成且画布新增带该标识的图片；任务固定到 `http://10.203.3.52:8000`，ComfyUI history 为 `success/completed`。文件 `comfy_file_e541648171254f3bb19bdb66549be60d` 经当前打包内部代理下载返回 200，PNG 解码及 1024×1024 尺寸检查通过。本项证明真实 4.0.19 GUI 经本地代理生成，不改变上述 GUI 启动按钮未通过的结论。
- 通过当前打包内部代理直接提交标识 `MUSICPKG-20261202` 的 Music-3.0 任务在实例 `http://10.203.3.52:8002` 的 history 成功。文件 `comfy_file_c87959cf34874ab79af40816a10db95f` 的代理下载与本地文件均为 961,978 字节，SHA-256 均为 `961b51ec40407e160f6633d2b4da63e5c22d5dac778d6f6bd0c09fc57968409f`；随包 FFmpeg 解码通过，媒体为 MP3、44.1 kHz、双声道、约 31.11 秒。
- 通过当前打包内部代理直接提交标识 `H3PKGVIDEO-20261202` 的 H3 T2V 任务在实例 `http://10.203.3.52:8001` 的 history 为 `success/completed`。文件 `comfy_file_5bfe4fa70ec04eeea4d15f514c2b5680` 的代理下载与本地文件均为 3,973,111 字节，SHA-256 均为 `00e46ae71913feac5f25a1a3b159e660d507f65009463a54c8b35d03a3705897`；随包 FFmpeg 完整解码返回 0，媒体为 H.264/AAC、1376×768、24 fps、158 帧、约 6.58 秒。
- 将上述视频的同代理文件 URL 作为 `video_url` 提交标识 `H3PKGCONT-20261202` 的真实续片，任务固定到 `http://10.203.3.52:8000`，history 为 `success/completed`。运行中 prompt 的 `LoadImage` 绑定上传文件 `520396e29df14750941f8760a6700dd7_image.png`；该文件为 503,827 字节，SHA-256 为 `4478385350f6bc0f965ff3f1c2b29287c2c52031fb20d707b2b53d8d5dac0434`，与使用包内 `ffmpeg-win-x86_64-v9.0.2.exe` 从源视频提取的末帧逐字节一致。续片文件 `comfy_file_133064d44cb34b0c94f65a4d8f49a09d` 的代理下载与本地文件均为 3,988,503 字节，SHA-256 均为 `7b6e65c8fa0fdc34362782fc235eebedd2d80aa95097f19cc90d22addfae4320`；随包 FFmpeg 完整解码返回 0，媒体为 H.264/AAC、1376×768、24 fps、158 帧、约 6.58 秒。本项验证实际末帧提取和生成链路，不只是随包资源存在性。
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

#### Windows P0 启动状态修复（2026-12-03）

- **Windows GUI 启动状态**：`windows_gateway.launch` 在 `Popen` 后按有界稳定性窗口确认进程持续存活，并复核进程列表中 PID 与启动 FILETIME 一致；提前退出会报告退出码并触发安全恢复，身份复核失败或恢复失败都有明确错误。新增/更新回归覆盖存活、提前退出、身份不一致和恢复失败；GUI 与独立适配器共用同一 `launch`，环境和工作目录一致。本轮未执行真实打包 GUI 启动、生成和恢复。
- 实际执行 `.venv\Scripts\python.exe -m unittest discover -s tests`，共 **246 项，244 项通过**，耗时约 16 秒；两项仍为既有失败：`QmlIntegrationTests.test_settings_browse_uses_folder_dialog_and_updates_draft` 的 Windows 路径分隔符比较，以及 `DarwinCompatibilityTests.test_design_gateway_child_forwards_arguments_and_exit_code` 在 Windows 返回 0 而非预期 7。Python `compileall` 通过。PyInstaller `--noconfirm --clean packaging/MiniMaxDesignLocalProxy.spec` 成功重建 `dist/MiniMaxDesignLocalProxy/MiniMaxDesignLocalProxy.exe`。本轮未发起真实生成、未修改真实客户端网关、未消耗云端额度，也未运行重建包执行 GUI 启动或诊断导出。

#### P1 桌面探测隔离与损坏配置恢复（2026-12-03）

- 健康、最近任务、Design 进程、启动记录和日志探测已逐项隔离并增加独立超时；任务失败保留上次成功结果，Design 进程失败显示未知并阻止启动，启动记录失败保留进程运行结论但不判断接管来源。无效 YAML、非法 UTF-8、顶层结构或桌面字段可在设置中恢复，保存前备份无效原文并保留可解析的高级配置。当前行为见 [README 第 5.1 节](README.md#51-桌面应用与源码入口)。
- 新增回归覆盖探测异常与超时、其他探针结果保留、任务旧行及恢复提示、Design 进程和记录异常、非首启取消阻塞与修复后自动启动，以及无效配置备份、高级值保留、不可解析 YAML 重建、新设置无效时不备份不覆盖和备份失败拒绝写入。两个离屏 QML 用例还实际检查默认草稿、警告、可编辑 URL、保存后错误清除，以及任务提示、空表文本和启动按钮状态恢复。
- 实际执行 `.venv\Scripts\python.exe -m compileall -q src tests` 通过；`.venv\Scripts\python.exe -m unittest tests.test_desktop_services tests.test_desktop_runtime tests.test_proxy_state.ConsoleStateTests` 共 **54 项通过**。上述两个新增 QML 用例单独执行共 **2 项通过**。全量 `unittest discover -s tests` 共 **270 项，2 项失败**，失败仍为 `QmlIntegrationTests.test_settings_browse_uses_folder_dialog_and_updates_draft` 的 Windows 路径分隔符断言，以及 `DarwinCompatibilityTests.test_design_gateway_child_forwards_arguments_and_exit_code` 在 Windows 返回 0 而非预期 7；本轮未修改这两个既有平台问题，也未将全量结果记为通过。
- 上述证据均为临时目录中的单元、会话状态和 offscreen QML 测试，界面行为按[验收口径](AGENTS.md#25-验收口径)由离屏用例覆盖；未重建 Windows `onedir`，现有 `dist/MiniMaxDesignLocalProxy` 仍是 P0 阶段构建、不含本轮修改；未执行真实 Design 补丁、启动或恢复、ComfyUI 生成及云端任务，未清除真实用户数据。

#### Windows 打包诊断导出与路径脱敏复核（2026-12-03）

- 真实 Windows `onedir` 控制台首次导出失败，暴露失败响应漏传 `process` 参数；源码复现进一步确认，日志中紧贴中文标点的畸形 URL 会在读取 `parsed.port` 时抛出 `ValueError`，并被上述次级异常掩盖。现已修复无效 URL 的主机/端口解析和导出失败响应，并补充回归。
- 重建后成功导出 `diagnostic-20261203-194533.json`，但递归扫描发现 `user_config_path`、`health.data_dir` 和日志仍保留隔离数据目录的完整名称；当时仅隐藏了用户主目录，因此该次不能记为通过。随后将运行时数据目录、用户配置父目录和日志目录加入精确路径别名，覆盖正斜杠、反斜杠及 JSON 转义形式，并新增独立回归；诊断脱敏与导出相关聚焦测试通过。
- 最终 Windows 包再次重建成功，使用同一隔离配置、数据库和日志目录启动，并在预置用户名、临时目录、内网地址及合成 API Key/Bearer 标记后，由真实 GUI 导出 `diagnostic-20261203-195611.json`（9,190 字节，`schema=1`、`packaged=true`、`platform=win32`）。递归遍历 **143 个字典键、列表项和标量节点**并检查原始 JSON 文本，上述用户名、用户目录、隔离目录名、`10.203.3.52`、两个合成凭据均为 0 命中；其他非回环私网 IPv4、未脱敏敏感键值和任务错误详情字段也为 0。报告中的运行时路径和主机分别使用 `<path-N>`、`<host-N>` 别名，任务列表仅含约定状态字段。该结论只覆盖本次样本和检查规则，不证明任意未知秘密都能被识别。
- 通过真实窗口“关闭 → 停止并退出”结束最终实例，控制台 PID 21244、内部代理 PID 27912 均退出，`127.0.0.1:8787` 无监听。最终代码的 `compileall -q src tests`、`git diff --check` 通过；全量 `unittest discover -s tests -p "test_*.py"` 共 **272 项全部通过**，耗时 20.536 秒。本轮未执行 macOS 全量测试，未发起真实生成或云端任务，也未补丁、启动或恢复真实 MiniMax Design 网关。

#### 桌面运行时探测模块拆分（2026-12-04）

- 将平台进程探测、健康/最近任务 HTTP 探测、代理监听进程识别、Design 启动记录匹配和有界探测线程池从 `src/desktop_runtime.py` 拆到 `src/desktop_probes.py`；`ProxyWorker`、`ConsoleSession`、健康状态归约、指标与任务行格式化仍保留在 `desktop_runtime`。探测符号继续按原名称导出，测试对 `desktop_runtime` 的 `patch.object` 语义不变。
- 同日全量质量门禁结果同为 282 项通过，见[网关公共逻辑收敛](#网关公共逻辑收敛2026-12-04)；本轮未重建 Windows/macOS 包，未执行打包启动与健康检查、真实生成或 macOS 验收。

#### “停止并退出”的已退出子进程识别修复（2026-12-10）

- 根据真实打包控制台日志定位：停止请求已发送，`Popen.wait()` 也确认自有子进程退出，但保留的 `Popen` 句柄使已退出进程的创建时间仍可查询，停止复核将其误判为原进程仍存活并取消 `close_after_stop`；后续重试还可能对已退出 PID 执行信号操作并得到 `WinError 5`。受控 Windows 子进程复现了该句柄和令牌行为。
- `process_identity.py` 现在同时检查 `GetProcessTimes` 的退出时间，非零即抛出 `ProcessLookupError`，从而沿用既有“监听消失且原令牌进程退出即停止成功”和 `close_finished()` 退出链路；活动任务拦截、停止失败、“保留代理”和“取消”逻辑未改。新增 `test_windows_token_detects_exited_child_while_popen_is_retained` 回归。
- 实际执行 `.\.venv\Scripts\python.exe scripts\check_quality.py`：Ruff 通过，**446 项 unittest 全部通过**。重新执行 PyInstaller `onedir` 构建，EXE SHA-256 为 `F77644A9D3716D7712E0199B2D2186B1E802C6E9A669B6958F23D0D36A39A8F7`；`scripts\smoke_frozen.py` 退出码为 0，健康/资源/停止和 offscreen QML 冒烟通过。该冒烟仍出现既有 CTRL_BREAK 未生效并回退 `terminate()` 的警告，不证明信号式优雅停止。
- 随后在默认 `8787` 探测端口的隔离配置中启动上述新包，启动后的健康与进程身份检查通过。真实操作原生窗口“关闭 → 停止并退出”后，控制台 PID `27412` 与代理 PID `34428` 均退出，`8787` 无监听；客户端日志依次记录 `wait` 确认子进程退出、监听释放且原代理进程确认退出、控制台已关闭。该测试未覆盖活动任务拦截、“保留代理”和“取消”的真实点击，也未提交生成任务。

#### 代理日志大小治理（2026-12-04）

- 评估并放弃 Windows 下外部 copy-truncate 和文件 rename 方案：继承句柄的旧偏移会使 copy-truncate 后出现 NUL 空洞，rename 则受进程长期打开文件限制。最终由代理进程内部在下次写入超过 4 MiB 时复制当前 stdout/stderr 到同名 `.1`、覆盖旧备份并原地截断，每次写入前定位到文件末尾；单条超长记录不拆分。当前行为见 [README 第 5.1 节](README.md#51-桌面应用与源码入口)。
- `ProxyLogRotationTests` 3 项聚焦回归通过：以 128 字节测试阈值连续写入并多次轮转，当前文件和备份均无 NUL；桌面在日志流仍打开时读取，文件缩短后偏移复位且第二次读取不重复；真实 Windows 子进程配置标准输出后连续输出 30 行，退出码为 0，最后一行位于当前文件，当前文件和 `.1` 均无 NUL。启动环境、源码/打包路径以及一键清除删除当前日志和 `.1` 的既有测试同步更新。
- 实际执行 `.\.venv\Scripts\python.exe scripts\check_quality.py`：Ruff 报告 `All checks passed!`，`unittest discover -s tests` 共 **285 项全部通过**，退出码为 0。
- 使用 PyInstaller 重新完成隔离 Windows `onedir` 构建。先以源码 `pythonw.exe src/proxy_client.py --proxy-child`、再以打包 `MiniMaxDesignLocalProxy.exe --proxy-child` 和独立数据目录、配置及端口 `18787` 启动；两者 `/__proxy/health` 均返回 `status=ok`，打包健康 PID 与启动 EXE 一致、数据目录匹配。打包 stdout 记录健康请求 200，stderr 记录 Uvicorn 启动完成；停止测试进程后端口释放。
- 本轮未通过真实代理写满生产 4 MiB 日志，也未在打包 GUI 中点击诊断导出或一键清除；这些边界由上述阈值测试和自动化状态回归覆盖，不记为原生 GUI 操作或长期高写入验收。未访问真实 ComfyUI、MiniMax Design 或云端，未执行真实生成，也未做 macOS 日志轮转实机验证。

#### tela 本地服务托管真机抽样（2026-12-16）

- 在当前 Windows 工作树以 `.venv` 真实启动 `src/proxy.py`：自动探测到 `D:\Tela-H3-Studio-v0.4.11`，从 `studio_config.json` 读取 `models_dir=D:\Tela_Models`，实际执行 `bin\tela.exe serve --models D:\Tela_Models --checkpoint minimax-h3-image-int4.safetensors --listen 127.0.0.1:8765`；`tela/tela-serve.log` 记录 tela v0.5.21 在 RTX 4060 加载模型并约 6.7 秒就绪，`tela/tela-serve.pid` 写入真实 PID。
- 带 `X-Proxy-Process-Token` 调用 `POST /__proxy/tela/action`：`check` 返回 `ok=true`（健康且模型 `minimax-h3-image-int4.safetensors` 可见）；`stop` 后 8765 关闭、pid 文件删除；`start` 与 `restart` 均回到 `ready`，restart 后旧 PID 退出、pid 文件指向新进程。
- 用户覆盖配置为常驻模式时，用 `127.0.0.1:17860` 本地监听模拟 Studio 端口占用：一个轮询周期内状态转 `conflict`、停止 tela serve 并关闭 8765，`start` 请求返回 409“Tela-H3-Studio 正在运行……”；关闭占用后自动恢复 `ready`。该项是端口占用模拟，不是真实 Tela-H3-Studio 应用窗口。
- 临时将用户覆盖改为 `mode: on_demand`、`idle_stop_seconds: 4` 后重启代理（验收后已还原原配置）：启动时为 `stopped` 且不监听 8765；未就绪时 `check` 返回 `ok=false`（`tela serve 未就绪：ConnectTimeout`）；`start` 约 4.1 秒就绪，随后在 4 秒空闲阈值和停止等待后自动停止，8765 与 pid 文件消失。
- `POST /__proxy/shutdown` 优雅关闭代理时同时停止 tela serve（8765 无监听、pid 文件删除）；用 `taskkill /F` 强杀代理后 8765 仍监听且 pid 文件保留，重新启动代理后 `startup_cleanup` 终止残留 tela 进程并删除 pid 文件。
- 本轮未通过真实生成任务触发 tela 兜底按需启动，未操作真实 Tela-H3-Studio 应用，也未在真实窗口点击控制台按钮或风险弹窗（仍为 offscreen QML 证据）；`tela/` 运行目录已加入 `.gitignore`。

#### 真实任务触发 tela 按需启动与空闲停止（2026-12-16）

- 环境与触发：以当前工作树代码、隔离配置真实启动 `src/proxy.py`，隔离配置仅将 3 个 ComfyUI 地址改为本机不可达端口 `18000–18002` 以强制进入 tela 兜底、`tela.enabled=true`、`mode=on_demand`、`idle_stop_seconds=12`、代理监听 `8788`、输出目录与任务库指向临时目录，数据目录下的 `tela/` 同样隔离；未改动生产配置与真实数据目录。初始 `/__proxy/health` 的 `tela.service.state=stopped`、8765 无监听。经该代理提交 `POST /api/v1/video/minimax-v3/generate`（`minimax-h3`、512×288、16:9、1 秒、无音频、seed 20261217，任务 `comfy_dc5dff1eb78c476086da2c70ced7b5d2`）与 `POST /api/v2/image/minimax/generate`（16:9、1K、seed 20261216，任务 `comfy_a6d90ae6768740ce961113035698ba82`）；请求、结果、代理与 tela 日志、输出与 ffprobe 归档在 [tela-ondemand-task-20261216](docs/assets/evidence/tela-ondemand-task-20261216/)（`run_sample.py` 可复跑；配置差异见 `config.diff`）。
- 首轮暴露并修复两处真实缺陷：① tela v0.5.21 加载权重期间 `GET /health` 已返回 HTTP 200 与 `ok=true`，但同时为 `ready=false`、`status=loading`；原探测把 `ok` 当就绪，代理在约 2 秒内标记 ready 并提交，tela 返回 HTTP 503 `server is still loading weights`，任务以 `executor=tela` 失败（[首次失败](docs/assets/evidence/tela-ondemand-task-20261216/first-run-image-loading-503.json)，[当时代理日志](docs/assets/evidence/tela-ondemand-task-20261216/discovery-proxy.log)）。现 `_probe_tela_health` 在存在 `ready` 时严格要求 `ready=true`、存在 `status` 时严格要求 `ok`/`ready`，仅旧版缺省字段时回退 `ok=true`；`src/tela.py` 预检同样拒绝 `ready=false`、`ok=false` 或非 `ok`/`ready` 状态。② `config.yaml` 移除 `video_model`/`video_ref_model` 后，代理请求体构造仍从原始设置取模型名，视频请求构造报“tela 视频模型未配置”并回退 ComfyUI 最终失败（[首次视频失败](docs/assets/evidence/tela-ondemand-task-20261216/discovery-video-model-missing.json)）；现图片编辑与视频/R2V 请求体直接使用 `TelaClient` 已带内置默认值的 `model`/`video_model`/`video_ref_model`。新增 `test_probe_tela_health_requires_ready_flag_during_weight_load`、`test_preflight_rejects_health_loading_weights`、`test_edit_video_and_r2v_fall_back_to_client_default_models` 回归。
- 修复后结果（`root_dir: auto` 自动探测到 `D:\Tela-H3-Studio-v0.4.11` 与 `D:\Tela_Models`，tela v0.5.21 真实加载并在 RTX 4060 上生成）：视频任务提交 0.297 秒受理，2.9 秒服务转 `starting`（PID 15948）、4.9 秒 8765 开始监听但仍为 `starting`、12.3 秒 `ready`、34.75 秒任务 `success`、48.1 秒空闲超时转 `stopped`（8765 关闭、pid 文件删除）；`executor=tela`、`instance_url=http://127.0.0.1:8765`、`provider_task_id=vid_00000010_6758d8a3`，产物 `output-video.mp4` 56,169 字节 SHA-256 `1803a8f6693e7a7ea9ec0208875ff278f51c05396bde745e411351474d6066d0`，ffprobe 为 512×288、H.264、39 帧、24 fps、1.625 秒无音轨。图片任务提交 0.406 秒受理，9.5 秒服务转 `starting`（PID 22212）、11.5 秒 8765 监听但仍为 `starting`、18.9 秒 `ready`、27.4 秒任务 `success`、42.0 秒空闲超时转 `stopped`（8765 关闭、pid 文件删除）；`executor=tela`、`instance_url=http://127.0.0.1:8765`、`provider_task_id=img_00000010_b789b305`，产物 `output-image.png` 2,047,314 字节 SHA-256 `2e28712acee0994c349d302b930a3ecfa5f63624445dc3ffb0b8cb68e9a99ef4`，1536×864 PNG。两任务均无 ComfyUI `/prompt` 提交、无回退或云端请求，`tela_instances` 活动计数从 1 回到 0 后才触发空闲停止。
- 范围限制：本轮是全部 ComfyUI 不可达的隔离配置，只验证真实任务触发的按需启动、等待真实就绪、空闲停止与两处缺省修复；未覆盖真实 Tela-H3-Studio 应用启动让出/退出恢复、真实控制台窗口按钮与常驻风险弹窗，也未验证多任务并发或长时间运行。回归后全量 unittest 为 717 项通过，Ruff 与 `scripts/check_docs.py` 通过（见 [VERIFICATION.md](VERIFICATION.md) 当日补充）。

### 代理协议、任务存储与故障恢复

#### 任务数据库目录迁移（2026-12-02）

- 迁移前确认 8787 无监听、无 `src/proxy.py` 进程，对根目录 `proxy_state.sqlite3` 执行 `PRAGMA wal_checkpoint(TRUNCATE)`，`integrity_check=ok`，含 34 条任务和 36 条文件索引。原 WAL/SHM 已随检查点合并，仅移走主文件到 `data/proxy_state.sqlite3`；迁移后再次校验 `integrity_check=ok`，任务数、文件索引和 45056 字节大小均保持一致，根目录不再生成数据库。数据库原被 Git 跟踪，本次已移出版本索引并新增 `data/` 忽略规则，未提交。
- 源码模式默认数据库路径改为 `data/proxy_state.sqlite3`，打包模式仍为平台用户数据目录下的 `proxy_state.sqlite3`，不新增嵌套目录，也不自动迁移旧打包数据；`storage.state_db` 仍可覆盖。目录职责见 [文件职责索引](docs/file-map.md)，当前行为见 [README 第 5.2 节](README.md#52-任务与产物)。
- 完整 unittest 回归 195 项全部通过：仓库内 13.396 秒，从仓库外工作目录再次运行 13.729 秒；新增断言覆盖源码默认路径、打包模式默认文件名及真实 `config.yaml` 不再覆盖数据库路径。本轮未重新构建或重新执行打包冒烟，打包布局结论来自上述单测断言，不替代隔离 EXE 验收。

#### 回环请求防护、下载合并写盘与开发质量门禁（2026-12-03）

- `design-gateway-backup/` 已加入 `.gitignore`，仅取消跟踪两个已有文件并保留本地原件；未重写历史、删除备份或改变网关备份、补丁和恢复路径。`git ls-files design-gateway-backup` 无输出，忽略规则和原件存在性检查通过。
- 回环 Host/Origin 防护新增中间件单元及路由前集成回归，覆盖无 Origin、本机和显式信任来源，缺失、重复、畸形及越权 Host，跨站、`null`、后缀混淆、畸形和重复 Origin，以及健康检查、任务、文件下载和云端透传路径。另以真实 Uvicorn、隔离配置和端口 `18787` 复核：原生无 Origin、localhost 和 `https://design.minimax.cn` 来源健康检查均为 200，非法 Host 为 400，跨站 Origin 为 403。当前规则见 [README 第 5.1 节](README.md#51-桌面应用与源码入口)；这些结果不等于真实浏览器攻击链验收。
- `/view` 下载新增有界缓冲合并写入的内容一致性和写盘分片回归；测试将缓冲阈值缩小为 8 字节，输入分片最终写为 `[8, 2]` 字节、内容为 `abcdefghij`，且无残留 `.part`。既有下载限额、重试、取消和清理相关测试随全量套件通过，本轮未提交真实 ComfyUI 生成。
- 桌面控制台的五项状态探测改由单个有界 daemon 线程池（最多 5 个线程）复用执行，替代每次探测新建线程；单项 4 秒等待上限、异常传播到对应探测项、其余探测不受阻断及刷新事件内容保持不变。新增用例覆盖连续提交只复用不超过上限的线程、多项探测挂起时线程数不增长、线程池关闭不等待挂起探测，以及 Worker 收到 `close` 后拒绝再提交。当前行为见 [README 第 5.1 节](README.md#51-桌面应用与源码入口)。
- 将回环请求来源校验与来源规范化从 `src/proxy.py` 拆到 `src/proxy_guards.py`，中间件顺序、400/403 响应结构和 `app.add_middleware` 注册保持不变；Ruff 通过，全量测试仍为 **282 项通过**。
- 实际执行 `.\.venv\Scripts\python.exe scripts\check_quality.py`：Ruff 报告 `All checks passed!`，`unittest discover -s tests` 共 **282 项全部通过**，进程退出码为 0。检查范围和未覆盖项见 [开发质量检查](README.md#开发质量检查)。本轮未重建 Windows/macOS 包，未执行真实云端任务或 macOS 验收，也未清理真实用户数据。

#### `/object_info` 重复拉取评估（2026-12-04）

- 使用本机实际合并配置中的 3 个 ComfyUI 实例，各执行一次只读 `GET /object_info`。响应约 2.25–2.67 MB、包含 1064 或 1311 个节点；单次 HTTP 获取约 0.958–1.140 秒，同一份响应重复解析 5 次的 JSON 耗时中位数为 13.08–16.84 ms，对全部 9 个生产模板执行 `compatibility_errors()` 3 次的总耗时中位数为 3.12–3.38 ms，当次响应下均未报告模板兼容性错误。该结果只是真实实例的只读信息与兼容性函数测量，不是真实生成验收。
- 在隔离 fake ComfyUI 上以 2 个实例、9 个模板和 54 个并发 `ensure` 请求计数：冷启动每实例仅 1 次 `/object_info`，并发请求无额外拉取；缓存有效期内再次执行相同请求仍为 0 次新增；将已有状态标记为正常 TTL 到期后，首轮 9 个模板只刷新 1 次，其余模板复用本轮结果，每实例总计 2 次。`test_preflight_single_flight_cache_and_health`、`test_preflight_partial_template_failure_does_not_block_other_specs` 和 `test_preflight_failure_backoff_limits_rechecks` 3 项聚焦回归通过。
- 结论：当前实例级单飞、模板结果缓存和一次检查内多模板复用已消除可复现的额外请求，**不实施**原始响应缓存，不改变模板键、缓存有效期、失败退避或重新预检语义；本轮无生产代码、配置和 README 行为变更。实际执行 `.\.venv\Scripts\python.exe scripts\check_quality.py`：Ruff 通过，**285 项 unittest 全部通过**，退出码为 0。临时测量脚本未纳入仓库，未执行真实生成、macOS 或打包验收。

#### 未知配置键提醒（2026-12-04）

- `WorkflowManager` 在深度合并前分别检查基础配置与用户覆盖，对固定配置段和工作流 spec 保留键中的未知项输出 WARNING；日志包含来源、文件和点分路径，不包含配置值。提醒不拒绝启动，未知键仍按原合并规则保留，已知键默认值、覆盖优先级和动态绑定语义未改。当前行为见 [README 第 5.4 节](README.md#54-运行路径与配置覆盖)。
- `ConfigKeyWarningTests` 4 项聚焦回归通过，覆盖基础配置顶层/嵌套未知键、用户覆盖未知键及来源定位、凭据值不进入日志、深度合并结果不变，以及自定义 provider/mode、绑定、可选输入/节点、值映射和分辨率选项不误报；另核验生产 `config.yaml` 无未知键警告。
- 实际执行 `.\.venv\Scripts\python.exe scripts\check_quality.py`：Ruff 通过，**289 项 unittest 全部通过**，退出码为 0。本轮只做自动化配置读取与合并回归，未访问真实 ComfyUI 或执行真实生成，未做 macOS、打包或原生 GUI 验证。

#### 同步 SQLite 调用的事件循环阻塞评估（2026-12-03）

- 评估对象为 `TaskStore` 的单连接与 `RLock`：async 路由和事件循环上的 `process_task` 直接调用同步方法；写入事务只包含短 SQL，`complete()` 持锁期间仅逐个本地输出文件改名，文件删除在锁外执行。生产并发受 `server.max_active_tasks=3` 限制。
- 使用临时基准脚本（未纳入仓库）在 Windows Python 3.12 下测得：300 条任务库、3 个持续写入线程、健康检查 1 次/秒、任务提交 1 次/0.5 秒、状态查询每 0.25 秒 ×4，运行 5 秒；健康处理耗时中位数 `0.31 ms`、p99 `5.29 ms`（n=6），任务提交中位数 `0.10 ms`、p99 `0.26 ms`（n=11），状态查询中位数 `0.016 ms`、p99 `3.62 ms`（n=83）。事件循环 5 ms 定时器偏差中位数 `10.7 ms`，由 Windows 定时器粒度（约 15.6 ms）主导，不能作为亚毫秒阻塞证据。
- 额外压力场景（3 个无间隔写入线程加 12 个紧循环客户端，超过生产并发上限）下，状态查询 p99 `37 ms`、最大 `147 ms`，健康处理最大 `14.6 ms`。说明 GIL 饱和时会出现数十至百毫秒延迟，但该负载不可由当前配置的生产流量产生。
- 结论：未发现可由当前生产路径复现的事件循环阻塞，**不实施**将查询和状态更新整体下沉线程，保持现有同步调用、单连接和短事务，不增加异步包装或额外抽象。证据边界为合成基准、Windows 本机且未采集真实 Design 流量；若后续在慢速存储或高并发实测中出现阻塞，再针对具体持锁段评估。

### 构建、打包与质量门禁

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

- 十个生产 Python 模块移至 `src/`，`MiniMaxDesignLocalProxy.spec` 移至 `packaging/`；未创建 `src/__init__.py`，保留顶层模块导入。当前文件职责见 [文件职责索引](docs/file-map.md)，启动和构建入口见 [README 第 5.1 节](README.md#51-桌面应用与源码入口)。
- 整理后完整 unittest 回归为 **195 项全部通过**：仓库内运行耗时 14.965 秒；从仓库外临时工作目录、清除 `PYTHONPATH` 后再次运行，195 项全部通过，耗时 15.266 秒。3 个 PowerShell 脚本通过无执行语法解析，两个 Python 网关的直接 `--help` 入口通过；3 个 macOS `.command` 未在 macOS 实机执行。
- 源码隔离冒烟使用端口 1838，实际读取全部 9 份生产模板；health 的资源根和实例 ID 均为仓库根，SQLite 与输出位于独立临时数据目录，既有源码数据未变化。PID 32192 经启动令牌复核后停止，端口无残留。结构化结果保存在 `C:\Users\SZD\AppData\Local\Temp\h3-src-layout-76eb4fb02d54436dba7e78510d22f6e7\source-smoke-result.json`。
- 使用项目虚拟环境从 `packaging/MiniMaxDesignLocalProxy.spec` 在同一证据目录的 `package-build/` 中实际完成干净 `onedir` 重建，构建返回码为 0；出现非阻断警告 `Hidden import "tzdata" not found!`，不据此单独判定运行验收。新包仅写入临时目录，未覆盖仓库 `dist/`。
- 新包共 1033 个文件；配置、图标和 9 份模板与源文件一致，指定开发数据未进入包，包内 FFmpeg 实际执行 `-version` 返回 9.0.2。复制到含中文和空格的源码外目录后，独立 `--proxy-child` 使用端口 32915，资源根、实例 ID、隔离数据目录、SQLite/输出及 PID/启动令牌均通过核验并正常停止。完整 GUI 使用 8787，自动启动子代理、第二实例退出码 0、激活已有窗口、单主窗口及双方进程身份均通过；通过真实 `WM_CLOSE` 和关闭确认“是”停止自有代理并关闭 GUI，8787 释放且实例记录删除。源码既有数据和复制后的包均未变化；未触发真实 Design 或生成。结构化结果及日志保存在上述证据目录的 `package-smoke-result.json` 和 `package smoke 中文 空格/`。
- 完成后重新计算仓库旧 `dist/MiniMaxDesignLocalProxy/` 清单，与整理前基线逐路径比较：1033 个文件、总字节 148423812，缺失、额外、大小或 SHA-256 内容差异均为 0，确认旧候选包未被本轮构建覆盖。其余正式发行和真实客户端/生成限制仍以上文“未验证”为准。

#### 平台相关测试断言修复（2026-12-03）

- `QmlIntegrationTests.test_settings_browse_uses_folder_dialog_and_updates_draft` 的失败原因是 Windows `QUrl.toLocalFile()` 返回正斜杠路径，而断言直接比较 `tempfile` 提供的反斜杠路径。现改为两侧经 `Path` 归一后比较，实际选择目录行为不变。
- `DarwinCompatibilityTests.test_design_gateway_child_forwards_arguments_and_exit_code` 的失败原因是测试只假设 `--design-gateway` 子进程分派到 `design_gateway`，而 Windows 实际分派到 `windows_gateway`。现分别固定 `sys.platform` 为 `darwin` 和 `win32` 覆盖两条分支；`windows_gateway` 只在 Windows 分支内导入，因为其依赖的 `ctypes.wintypes` 仅在该平台可导入。
- 实际执行上述两项聚焦测试，共 **2 项通过**；全量 `unittest discover -s tests -p "test_*.py"` 共 **270 项全部通过**，耗时 16.043 秒；`compileall -q src tests` 和 `git diff --check` 通过。本轮为测试断言适配，未修改生产代码，也未运行 macOS 全量测试；双平台门禁仍需在 macOS 上实际执行。

#### Windows 真实打包链路只读预检（2026-12-03）

- 仅读取安装结构、版本、文件哈希、进程、配置、备份和既有产物，未修改网关，未启动真实 Design 或代理，未上传素材、提交 `/prompt` 或发起云端任务。真实 MiniMax Design 为 `4.0.19`（build `4.0.19.176`），网关当前为原始 SHA-256 `e2f8e1b259fdc6c4fe563c5539078ae30443e33b12c84111d4461c02b02c1900`；无相关客户端/代理进程，`127.0.0.1:8787` 无监听。打包默认数据目录中的原始备份及 manifest 存在，`schema=1`、`platform=win32`、版本、构建、原始/补丁哈希均与当前支持版本一致，备份文件哈希等于上述原始值。
- 当前 Windows 包内 `config.yaml` 与仓库 `config.yaml` 的 SHA-256 一致，且存在打包用户覆盖配置；生效的 ComfyUI 仍为 `10.203.3.52:8000/8001/8002`。三个地址的 `GET /system_stats`、`GET /queue`、`GET /object_info` 均超时；在沙箱外对 `8000/system_stats` 以 8 秒超时复核仍超时。当前未配置 HTTP(S) 代理，到该主机的路由经 WLAN 默认网关。因此当时只能确认**从本机当前网络不可达**，不能据此判断远端服务是否离线，也未取得当时的队列、节点和模型兼容性证据；网络恢复后的复查结果见下条。
- 打包输出目录已有 4 个媒体文件：`comfy_file_e541648171254f3bb19bdb66549be60d.png` 为 1024×1024 PNG；`comfy_file_133064d44cb34b0c94f65a4d8f49a09d.mp4` 和 `comfy_file_5bfe4fa70ec04eeea4d15f514c2b5680.mp4` 均为 1376×768、24 fps、6.58 秒 H.264/AAC；`comfy_file_c87959cf34874ab79af40816a10db95f.mp3` 为 31.11 秒 MP3。它们可作为后续首帧图生视频、续片或参考音频候选，本轮未重新生成、上传或在 Design 中选用。
- 同日网络恢复后复查：三个实例均返回 ComfyUI `0.45.3` 和 RTX 4090 设备信息，`/queue` 均为 `running=0`、`pending=0`；`/object_info` 分别返回 1311、1064、1064 个节点定义。使用当前包内配置和 9 个生产 spec 逐项检查节点、模型选项及输出节点，三台均为 `failed_specs=0`、`total_errors=0`。该结果只证明复查时在线、队列为空且静态兼容检查通过，不等于真实生成已成功。
- 结论：客户端版本、原始备份、本地测试素材以及 ComfyUI 可达性、队列、节点/模型预检均已通过，可进入真实打包 GUI 链路验收。预检当时尚未执行真实打包 GUI 的“启动→保持运行→本地生成→退出→恢复原始网关”，该限制只描述预检阶段；后续修复与完整链路结果见下条。

#### Windows 真实打包 GUI 完整链路与启动环境修复（2026-12-03）

- 首次通过真实打包控制台按钮启动时，Design 提前退出，控制台于 21:04:20 报告“客户端启动后立即退出（退出码 0），未保持运行”，并自动恢复原始网关；该次没有提交生成。只读环境检查发现旧控制台进程带有 `ELECTRON_RUN_AS_NODE=1`。随后仅在 `windows_gateway.launch` 构造的 Design 子进程环境中移除该变量，保留两个本地网关地址变量，不修改控制台自身环境；未做单变量 A/B 实验，因此不将其表述为所有机器上的唯一根因。
- 更新后的启动回归断言会从继承环境中剔除 `ELECTRON_RUN_AS_NODE`。实际执行全量 `unittest discover -s tests -p "test_*.py"`，共 **272 项通过**；PyInstaller `--noconfirm --clean packaging/MiniMaxDesignLocalProxy.spec` 成功重建 Windows `onedir`。修复后的验收控制台自身仍故意保留 `ELECTRON_RUN_AS_NODE=1`，通过真实“启动 MiniMax Design”按钮启动的 Design PID 15636 于 21:28:17 被记录为已启动并由控制台接管，随后保持运行；没有以独立 CLI 或离屏测试替代该按钮入口。
- 在 Design 中只发送一次本地 H3 图片生成。打包 SQLite 的任务总数由 4 增至 5，唯一新任务为 `kind=image`、`provider=minimax`、`status=success`、`error=None`，实际执行实例为 `http://10.203.3.52:8000`；最终活动任务为 0，控制台指标为接收 1、完成 1、失败 0、拒绝 0、实例切换 0。
- ComfyUI history 为 `status_str=success`、`completed=true`，SaveImage 输出 `minimax_h3_image_t2i_00039_.png`。代理文件记录指向 `%LOCALAPPDATA%\MiniMaxDesignLocalProxy\generated_files\comfy_file_fb01c83a919a4b90a5bcf1205f96045a.png`；文件实际存在，大小 1,445,007 字节，PNG 签名有效，尺寸 1024×1024，`media_type=image/png`。Design 当前回复和画布显示该图片已完成并保存至作品“深蓝背景卡片台灯产品摄影”。没有再次发送、重试、修改或从该结果重新生成，也没有视频、音频或云端生成。
- 退出 Design 并选择“退出”后，其根进程及全部相关进程均确认结束；控制台于 21:39:32 记录网关已按外部备份恢复并复核，独立 SHA-256 检查等于原始值 `e2f8e1b259fdc6c4fe563c5539078ae30443e33b12c84111d4461c02b02c1900`。随后通过真实“关闭控制台 → 停止并退出”结束控制台，日志于 21:40:25 确认控制台 PID 556、内部代理 PID 30396 退出，代理进程已停止。最终复核确认两个 PID 均未运行、`127.0.0.1:8787` 无监听、无 `MiniMax Design` 或 `MiniMaxDesignLocalProxy` 进程，网关 SHA-256 仍为原始值。
- 本证据仅覆盖本机 Windows 4.0.19（build 4.0.19.176）、当前打包实例、一次 H3 图片生成及上述退出路径，不扩展为 macOS、其他客户端版本、其他生成类型或所有环境的长稳验收。本轮未提交云端任务、未清理真实用户数据，也未删除生成图片、任务数据库、备份或启动记录。

#### 测试模块拆分（2026-12-04）

- 将 `tests/test_proxy_state.py` 的共享临时配置、`H3_PROXY_CONFIG` 设置、模块导入、`compatible_object_info`、`make_comfy_file`、`AsyncChunks`、`FakeComfyUIClient` 和 `ProxyStateTestCase` 迁到不参与测试发现的 `tests/proxy_state_support.py`；共享 `proxy.store` 改由 `atexit` 在进程退出时关闭，避免多个测试模块重复关闭。
- 原文件保留 `RequestGuardTests`、`ProxyStateTests`、`ReferenceAudioWorkflowTests`、`ProxyLimitTests`、`ProxyP2Tests`、`ProxyP1Tests`；`ConsoleStateTests`、`DesktopRuntimePathTests`、`DarwinCompatibilityTests` 移到 `tests/test_desktop_state.py`，`DesignGatewayTests` 移到 `tests/test_design_gateway.py`。类名、测试方法和断言未改动。
- 两个新测试模块先导入共享支持模块，再由其完成 `src` 路径与临时配置初始化，因此可独立发现运行：`test_proxy_state.py` 138 项、`test_desktop_state.py` 64 项、`test_design_gateway.py` 9 项，均通过。
- 实际执行 `.\.venv\Scripts\python.exe scripts\check_quality.py`：Ruff 报告 `All checks passed!`，`unittest discover -s tests` 共 **282 项全部通过**，进程退出码为 0。本轮未重建 Windows/macOS 包，未执行打包启动与健康检查、真实生成或 macOS 验收。

#### Windows 打包重建与启动健康检查（2026-12-04）

- 使用 Python 3.12.10、PyInstaller 6.22.3 和 `packaging/MiniMaxDesignLocalProxy.spec` 实际执行 `--noconfirm --clean` 构建，`dist/MiniMaxDesignLocalProxy` 为 `onedir` 主程序。产物包含 `config.yaml`、生产配置引用的 9 个模板、QML 主窗口资源和 `imageio-ffmpeg` 的 Windows FFmpeg 9.0.2；包内 FFmpeg 实际执行 `-version` 返回 `9.0.2`。
- 在临时目录 `C:\Users\SZD\AppData\Local\Temp\h3-onedir-smoke-20261204-4b287b29` 写入独立用户配置，将 ComfyUI 指向 `http://127.0.0.1:9`，仅设置 `H3_PROXY_DATA_DIR` 启动打包 EXE 的 `--proxy-child`。健康检查通过：`status=ok`、`project_id` 匹配、PID 与启动进程一致、实例 ID 为外层 EXE 目录、资源根为包内 `_internal`、数据目录匹配、任务及活动任务均为 0、进程启动令牌存在，临时 SQLite `PRAGMA integrity_check=ok`；停止后 8787 已释放。
- 另在 `C:\Users\SZD\AppData\Local\Temp\h3-onedir-gui-20261204-7fe4f21c` 以 `desktop.auto_start=true` 实际启动完整桌面 EXE，GUI 拉起了另一 PID 的打包子代理；健康身份、资源根、数据目录和临时 SQLite 再次通过。测试结束终止本次 GUI 与子代理，8787 已释放；未点击设置、诊断、恢复或关闭确认按钮，进程清理不写成这些 GUI 操作的验收。
- 本轮未访问真实 ComfyUI 或真实 MiniMax Design，也未执行真实生成、续片或 Design 补丁/恢复。

#### Windows 全量门禁中的 H3 多参考图回归（2026-12-08）

- 实际执行 `.\.venv\Scripts\python.exe scripts\check_quality.py`：Ruff 报告 `All checks passed!`；`unittest discover -s tests` 共运行 **348 项**，结果为 `FAILED (errors=1)`。唯一错误为 `tests.test_design_gateway.DesignGatewayTests.test_inspect_cli_prints_stable_json` 在 Windows 调用 macOS 适配器时触发 `parser.error("此适配器仅支持 macOS；Windows 请使用 .\\scripts\\start_design.ps1。")` 并以 `SystemExit: 2` 退出。本次未修改 Design 网关；单独复跑该测试仍稳定出现同一错误，未做基线版本复跑，因此不将其归因于本次多图改动，亦不把本轮记为全量测试通过。后续修复与全量复跑见下节。

#### macOS 网关 CLI 测试的 Windows 平台前提修复（2026-12-09）

- 原因是 `test_inspect_cli_prints_stable_json` 直接调用 macOS 适配器 `main()`，但未像 Windows 网关测试一样固定 `sys.platform`；Windows 上因此先触发仅支持 macOS 的参数解析退出，并未执行待测 JSON 输出逻辑。修复仅在该测试的上下文管理器中模拟 `darwin`，未跳过测试、未修改生产代码或网关平台识别行为，macOS CLI 的稳定 JSON 契约继续由跨平台单元测试覆盖。
- 实际执行 `python -m unittest discover -s tests -p test_design_gateway.py`：整个 macOS 网关测试模块通过。随后执行 `.\.venv\Scripts\python.exe scripts\check_quality.py`：Ruff 报告 `All checks passed!`，全量 **354 项** `unittest` 结果为 `OK`、进程退出码为 0。本次仅验证自动化协议与平台分支，未启动真实 Design 客户端或执行真实安装、补丁、恢复。

#### 锁定依赖下的最终 Windows 构建与冻结包冒烟（2026-12-10）

- 在 Windows 11、Python 3.12.10 下安装并对齐 `requirements-build.txt` 与 `requirements-dev.lock`，实际使用 PyInstaller 6.22.3、`pyinstaller-hooks-contrib` 2026.11 执行 `python -m PyInstaller --noconfirm --clean --log-level WARN packaging\MiniMaxDesignLocalProxy.spec`，退出码为 0。最终 `onedir` 程序为 `dist\MiniMaxDesignLocalProxy\MiniMaxDesignLocalProxy.exe`，构建对应本轮当前代码。
- 随后执行 `.\.venv\Scripts\python.exe scripts\smoke_frozen.py`，退出码为 0 并输出 `Frozen smoke passed`。冒烟使用临时配置、用户配置路径和数据目录及空闲端口，核对代理健康状态、统一版本、数据目录、打包配置/工作流/QML/图标资源，并以 `--qml-smoke` 和 offscreen 模式加载 QML；未访问真实 ComfyUI、MiniMax Design 或原生 GUI。
- 停止阶段 `CTRL_BREAK_EVENT` 未使 windowed 代理在 15 秒内退出，脚本随后调用 `process.terminate()` 并等待退出，因此本结果只证明受控强制清理和进程退出，不证明信号式优雅停止、排空或退出码 0。PyInstaller 另输出 `qmlassetdownloaderprivateplugin.dll does not exist!` 和 `Hidden import "tzdata" not found!` 警告；本次构建、资源检查和 QML 冒烟通过，但未专项验证这些警告涉及的可选功能。
- 全量质量门禁首次运行时，`test_settings_gateway_profile_catalog_refresh_and_remove_dialog` 在固定 50 ms 等待后出现 `contentY == -0.0` 断言失败；单独运行整个 `test_desktop_qt.py` 35 项通过。测试随后改为最多约 1 秒的内容滚动条件等待，未修改生产滚动逻辑，最终全量 438 项连续通过；没有证据证明真实用户可见滚动故障，本项不记为原生 GUI 缺陷复现或修复。公共测试范围见 [2026-12-10 公共核验](VERIFICATION.md#2026-12-10-可靠性安全与发布工程回归)。

#### 当前工作树质量门禁、Windows 构建与冻结包复验（2026-12-13）

- 在 Windows 11、Python 3.12.10 的现有 `.venv` 中按 `requirements-build.txt` 对齐构建依赖，使用 PyInstaller 6.22.3 执行 `python -m PyInstaller --noconfirm --clean packaging/MiniMaxDesignLocalProxy.spec`，退出码为 0，生成当前 `dist/MiniMaxDesignLocalProxy/MiniMaxDesignLocalProxy.exe`。
- 构建依赖对齐后执行 `.\.venv\Scripts\python.exe scripts\check_quality.py`：Ruff 报告 `All checks passed!`，全量 **556 项 unittest** 在 29.716 秒内全部通过，结果为 `OK`。
- 执行 `.\.venv\Scripts\python.exe scripts\smoke_frozen.py --keep-temp`，脚本退出码为 0。隔离配置、用户配置路径、数据目录和空闲端口下，代理健康与版本、数据目录及打包资源检查通过，`--qml-smoke` 的 offscreen QML 加载通过；停止阶段最终经强制终止完成清理，详见下条。未访问真实 ComfyUI、MiniMax Design 或原生 GUI。
- 另以 SHA-256 对照源码与包内副本，共检查 32 个文件，包括 `config.yaml`、配置中的 17 个唯一模板引用及全部 QML 文件，缺失和内容不一致均为 0。该结果确认本轮新增配置、模板和设置界面资源进入冻结包，但不代替真实生成或原生窗口操作。
- 停止阶段复现 2026-12-10 的限制：`CTRL_BREAK_EVENT` 未使 windowed 代理在 15 秒内退出，脚本随后调用 `process.terminate()` 并等待退出。因此该轮只证明强制清理和进程退出，不证明信号到达、优雅停止、任务排空或退出码 0；后续修复与最终复验见下节。

#### windowed 冻结代理本地关闭通道修复与复验（2026-12-13）

- 新增仅允许回环客户端且校验进程启动令牌的 `POST /__proxy/shutdown`；Windows 桌面在复核代理身份后优先请求该入口，旧代理返回 404/405/503 时保留原终止回退，403 等其他拒绝不强制结束。当前行为及排空边界以 [README 的代理关闭排空说明](README.md#设置退出与诊断)为准。
- 修复后实际执行 `.\.venv\Scripts\python.exe scripts\check_quality.py`：Ruff 报告 `All checks passed!`，全量 **558 项 unittest** 在 29.352 秒内通过，结果为 `OK`。随后使用 PyInstaller 6.22.3 重新完成 Windows `onedir` 构建，退出码为 0；`dist/MiniMaxDesignLocalProxy/MiniMaxDesignLocalProxy.exe` 的 SHA-256 为 `82E12C5906E82CB124937DBFFCF14B4EDD3A27055EFAB0E1169F34D88F1147FC`。
- 执行 `.\.venv\Scripts\python.exe scripts\smoke_frozen.py --keep-temp`，退出码为 0，输出 `Frozen smoke passed: proxy health/version, temporary data/config, bundled resources, proxy shutdown, and offscreen QML.`。冒烟现在要求关闭请求后进程自行退出且退出码为 0，不再接受强制终止后的成功结果。保留的隔离日志 `%TEMP%\minimax-frozen-smoke-uypj8_j8\logs\minimax_h3_proxy.stderr.log` 记录了 `Shutting down`、`Waiting for application shutdown.`、`Application shutdown complete.` 和 `Finished server process [26172]`。
- 本次真实冻结复验只覆盖空闲代理的 ASGI 正常关闭、打包资源和 offscreen QML，不覆盖真实活动生成请求期间的冻结进程排空、Design GUI 或 GPU 生成；请求生命周期和超时分支由公共单元测试覆盖。另观察到直接源码控制台进程接收 CTRL_BREAK 后完成 ASGI 清理但退出码为 3，本轮未修改该独立的信号重抛现象，不将其记为所有启动方式的信号退出码 0。

#### Essentials 依赖收窄后的隔离构建与冻结冒烟（2026-12-13）

- 在 Windows 11、Python 3.12.10 下新建临时 venv，仅安装 `requirements-build.txt` 及其锁定依赖。`importlib.metadata` 复核确认未安装完整 `PySide6`、`PySide6-Addons`，实际 Qt 依赖为 `PySide6-Essentials==6.12.1` 与 `shiboken6==6.12.1`；这避免了既有 `.venv` 中完整 PySide6 对缺件判断的干扰。
- 使用 PyInstaller 6.22.3 和当前 `packaging/MiniMaxDesignLocalProxy.spec` 完成干净 `onedir` 构建，退出码为 0。随后以该隔离环境执行 `scripts/smoke_frozen.py --executable <临时包>\MiniMaxDesignLocalProxy.exe`，退出码为 0，输出 `Frozen smoke passed: proxy health/version, temporary data/config, bundled resources, proxy shutdown, and offscreen QML.`。本次覆盖临时配置/数据、健康与版本、资源完整性、空闲代理正常关闭及 offscreen QML，未访问真实 ComfyUI、MiniMax Design、原生窗口或 GPU 生成。
- 构建仍出现既有的可选 QML 插件 `qmlassetdownloaderprivateplugin.dll` 不存在及 `Hidden import "tzdata" not found!` 警告；本次使用的 QML 模块和冒烟路径通过，但不证明警告涉及的可选功能。该临时环境验证不等于其他 Windows 版本、净机环境或公开发布验收。

#### 真实 tela 服务启动、模型预检与代理重启（2026-12-13）

- 在 Windows 11、RTX 4060 8 GB 本机，使用 `D:\Tela-H3-Studio-v0.4.11\bin\tela.exe`（`v0.5.19`）加载 `D:\Tela_Models` 中的 `minimax-h3-image-int4.safetensors`，监听 `127.0.0.1:8765`。`GET /health` 返回 `ok=true`、`ready=true`、`status=ok`，`GET /v1/models` 包含配置的精确模型 ID，生产配置对应的 tela 预检通过。该阶段只覆盖进程启动、模型列表和提交前健康/模型检查，未发送真实图片生成请求；后续真实生成见下节。
- 工作树 `config.yaml` 已显式设为 `tela.enabled: true`、上述模型 ID 和 `quant: null`；这是本次本机部署配置，不改变代码缺省的 `enabled: false`、`model: null`。重启源码代理后 `/__proxy/health` 返回 `status=ok`，活动任务和 worker 均为 0；启动日志无配置或数据库错误，SQLite `task_executors` 表已创建。tela 健康响应同时报告 `residency.degraded_reason=host_ram_insufficient`；下方单样本生成成功，但该降级状态对成功率、资源换出和耗时的普遍影响仍不能据此排除。

#### tela 真实出图、下载与性能画质抽样（2026-12-13）

- 通过生产 `WorkflowManager` 将 `16:9`、`1K`、seed `20261213` 映射为 `1536×864`，经真实源码代理 HTTP 提交 1 张窗边橘猫文生图。任务 `comfy_0c3e7bfa249d4712a05455b2eda39936` 成功，tela 图片 ID 为 `img_00000015_5b10e523`；SQLite `task_executors.executor=tela`、`instance_url=http://127.0.0.1:8765`，确认没有回退 ComfyUI。
- tela → 代理输出下载和客户端经 `/__proxy/files/comfy_file_b7dc57699d2a4052af214aa81b3214ab` 的再次下载均成功。代理存储文件与客户端下载文件均为 `2,115,428` 字节，SHA-256 均为 `f77ffd0422c95e0f1ef75511924369651bdca14619671caad349167f9655f998`；Pillow 校验为完整可解码的 RGB PNG，尺寸 `1536×864`。原始响应、阶段计时和 GPU 采样见 [acceptance-result.json](docs/assets/evidence/tela-real-t2i-20261213/acceptance-result.json)。
- 任务 `created_at → updated_at` 为 `18.94` 秒；客户端从提交返回后轮询观察到 `success` 为 `20.25` 秒，包含文件下载的客户端总耗时为 `20.281` 秒。代理累计 `prepare=109 ms`、`submit=18,797 ms`（本次即 tela 生成 HTTP 等待）、`output_download=31 ms`，客户端经代理下载为 `31 ms`。轮询间隔为 2 秒，因此观察到任务完成的时间包含轮询粒度；这些数字仅为该任务单次样本，不是耗时分布、并发容量或其他分辨率的性能结论。
- 生成前 GPU 基线为已用 `6,779 / 8,188 MiB`、利用率 `54%`；10 次采样峰值为 `7,303 MiB`、`74%`，相对基线显存增量 `524 MiB`。本机已有其他 GPU 负载，且 WDDM 下无法取得可靠的逐进程显存，不能把全部占用或增量归因于 tela。tela `residency.spill_bytes` 从 `241,916,928` 增至 `2,297,125,888`，`aux_evictions=1`、`heap_parks=2`；本次未失败，但主机内存降级和换出对性能的影响仍需更多样本。
- 已实际查看下图：橘猫、木桌、白纱帘、热茶和绿植均符合提示，毛发与叶片细节较清晰，整图范围未见明显肢体或器物结构错误、文字或水印；不足是浅景深不明显、纱帘高光略溢出，右侧猫尾贴近画幅边缘。该目视评价只覆盖此提示词和 seed，不代表跨提示词稳定性、模型整体画质或 Design 画布显示。

![tela 单张文生图样本：窗边橘猫，1536×864](docs/assets/evidence/tela-real-t2i-20261213/tela-t2i-cat-seed20261213.png)

#### tela 4MP、16MP 与并发边界抽样（2026-12-13）

- 为收口普通 `image.t2i` 的尺寸、容量和资源边界，直接请求生产配置代理，不经过 Design；4MP 档使用 `2K/16:9`，16MP 档使用 `4K/16:9`，均为同一窗边橘猫提示词、seed `20261213`。两案及并发案全部成功，没有 GPU OOM、健康检查中断、超时或下载哈希不一致。任务总耗时取 SQLite `tasks.updated_at - tasks.created_at`，包含准备、生成/排队和输出下载。

| 个案 | 执行器 | 任务总耗时 | 原始 PNG |
| --- | --- | ---: | --- |
| 4MP，`2K/16:9` | tela `127.0.0.1:8765` | 18.045 s | `2560×1440`，5,442,940 B |
| 16MP，`4K/16:9` | tela `127.0.0.1:8765` | 79.797 s | `5408×3040`，26,084,822 B |
| 并发 A，`1K/16:9` | tela | 13.044 s | `1536×864`，2,115,428 B |
| 并发 B，`1K/16:9` | ComfyUI `10.203.3.52:8000` | 40.284 s | `1376×768`，1,470,820 B |

- 四个输出经代理下载均完整，字节数和 SHA-256 与库存记录一致；完整任务/provider ID、阶段耗时、哈希和逐次资源样本汇总见 [boundary-result.json](docs/assets/evidence/tela-boundary-20261213/boundary-result.json)。并发时 tela 容量固定为 1，先占用节点的任务进入 tela，另一任务在提交前发现节点忙碌并回退远程 ComfyUI，符合现有调度设计；这只验证一组双 1K 任务，不代表更高并发或多节点容量。
- 4MP 的代理 `submit=17,844 ms`，tela 渲染 `17.82 s`（DiT `16.08 s`、VAE `0.92 s`），自身日志 `peak_mib=6666`。16MP 的代理 `submit=79,578 ms`，tela 渲染 `79.47 s`（DiT `75.86 s`、VAE `3.03 s`），`peak_mib=6617`、`streamed_blocks=28/50`。两案均远未达到图片任务 900 秒等待预算，但不能据此推导其他比例、连续任务或更高负载的耗时上限。
- 4MP/16MP 采样期间，整卡显存基线/峰值分别为 `7218/7512 MiB`、`7232/7462 MiB`；Windows 最低可用物理内存分别约 `10.755/10.787 GiB`，最高内存负载均为 66%。`nvidia-smi` 包含桌面和其他应用负载，不能全部归因于 tela；`peak_mib` 则来自 tela 自身性能日志，两种口径不可混用。tela 的 `degraded_reason` 在成功后仍持续为 `host_ram_insufficient`，单案采样期间 `spill_bytes` 未继续增长，但这不能排除主机内存降级、换出和长稳风险。
- 本轮未发现必须修复的失败，因此未新增 16MP 硬性上限、主机内存门禁或并发配置，也未修改生产代码。4MP 和 16MP 输出已实际查看，主体结构完整，未见明显崩坏；评价只覆盖该提示词与 seed，不代表画质分布。

![4MP tela 文生图预览，原始输出 2560×1440](docs/assets/evidence/tela-boundary-20261213/tela-t2i-2560x1440-preview.jpg)

![16MP tela 文生图预览，原始输出 5408×3040](docs/assets/evidence/tela-boundary-20261213/tela-t2i-5408x3040-preview.jpg)

#### tela 真实双图编辑与模拟回归（2026-12-13）

- 使用当前工作树在 `127.0.0.1:8799` 启动隔离代理，仅在该进程内存中把 `tela.image_edit_enabled` 覆盖为 `true`；`config.yaml` 仍保持 `false`。请求直接发往本地代理的普通图片生成 HTTP API，不经过 Design 客户端。两张 JPEG 参考图按请求顺序编码为 data URI，`n=1`、`seed=42`，请求未包含 `size`；固定提示词要求以第一张图为主转换为柔和水彩插画，第二张仅作同场景辅助参考。
- 本机 tela `v0.5.19` 接受 `POST /v1/images/edits`。代理任务 `comfy_9c48898951d4473e82f999f0ac0c8bcc` 最终 `success`，图片 ID 为 `img_00000119_33406f7a`，`task_executors` 记录为 `tela`，没有 ComfyUI `/prompt` 提交。任务查询和输出文件 HTTP 下载成功；下载文件 `comfy_file_87b338ed20ee4924a97630038841c026` 为 `22,912,025` 字节 PNG，SHA-256 `7da0cea89af10ee0265e64f28a10a1a23514114c7ff66a366fd3a4b1d5d0813c`，Pillow 识别尺寸 `5472×3072`。该尺寸只是本次省略 `size` 的实际结果，不代表 tela 会严格跟随第一张参考图或固定输出 16:9。
- 客户端总耗时约 `140.547` 秒；代理日志记录参考图准备 `281 ms`、编辑提交至返回 `139110 ms`、输出下载 `79 ms`。这是单次本机样本，不是平均延迟、排队、显存峰值或性能分布结论。原始 PNG 约 22.9 MB，未复制到文档证据目录；下方归档 1600 像素宽预览，完整元数据、提示词和哈希见 [acceptance-result.json](docs/assets/evidence/tela-edit-20261213/acceptance-result.json)。

![tela 双图编辑真实输出预览](docs/assets/evidence/tela-edit-20261213/tela-edit-20261213-preview.jpg)

- 资格、顺序、尺寸/seed、禁用、提交前回退、提交后不回退、协议解析和请求体校验的模拟覆盖，以及全量 592 项测试结果，见 [公共核验记录](VERIFICATION.md#tela-图片编辑资格协议与提交边界回归2026-12-13)。模拟中的恢复、取消和故障注入不等于真实 tela 服务上的取消、重启或断连验收；2026-12-13 该次也没有评估多图语义保持、画质分布或 16 图上限。
- **2026-12-14 追加：显式尺寸、真实 HTTPS 素材与中断恢复。** 使用 HEAD `457bdfcf04b88aa84cdb39730d2591ab40404e51` 的源码另起 `127.0.0.1:8791` 隔离代理、独立 SQLite 和输出目录，仅在临时配置中开启编辑，并把 ComfyUI 设为不可达的 `http://127.0.0.1:1`；运行时未修改 `src/`。两张 `640×480` JPEG 分别从 `https://picsum.photos/id/237/640/480` 和 `https://picsum.photos/id/1025/640/480` 经真实 HTTPS 重定向下载，原始大小为 `50,098` 和 `54,441` 字节。代理实际发往 tela 的两张 data URL 解码结果与公网原始文件逐张 SHA-256、顺序和字节数一致；请求显式发送 `size="1536x864"`、`seed=20261214` 和两张参考图，未经过 Design。
- 任务 `comfy_53bd26e0e62b4a378b4757af5085e043` 的 `task_executor=tela`，最终 `success`，tela 图片 ID 为 `img_00000167_0bd5d89e`，返回实际尺寸 `1536x864`。编辑请求耗时 `40.891` 秒，从提交到查询到 success 约 `45.938` 秒；单次耗时不代表性能分布。代理下载文件 `comfy_file_86705ed7d15643babc62e59e928111d8` 为 `2,641,693` 字节 PNG，SHA-256 `a3ad21de15347877923d429deede559b9f25ef537630fdf302c2a292d3f2a157`，Pillow 识别为 `1536×864`。完整请求、素材哈希、状态变化和源码基线见 [成功样本记录](docs/assets/evidence/tela-edit-20261214-explicit-size/acceptance-result.json)。

![2026-12-14 tela 双图编辑第一参考图](docs/assets/evidence/tela-edit-20261214-explicit-size/reference-1.jpg)

![2026-12-14 tela 双图编辑第二参考图](docs/assets/evidence/tela-edit-20261214-explicit-size/reference-2.jpg)

![2026-12-14 tela 双图编辑真实输出，1536×864](docs/assets/evidence/tela-edit-20261214-explicit-size/output.png)

- 第二个相同素材、尺寸和顺序、`seed=20261215` 的真实编辑任务 `comfy_f113f9f6e18e499a87dff1b1f8ee7c8a`，在探针确认新的 tela 请求已在途且任务仍为 `submitting` 时强制结束隔离代理进程。重启后任务最终为 `failed`，错误为“tela 同步生成任务在代理重启或状态未知后不可自动恢复；请检查 tela 节点并重新提交”，`provider_task_id=null`，执行器记录仍为 tela，未进入 ComfyUI。详见 [中断恢复记录](docs/assets/evidence/tela-edit-20261214-explicit-size/interrupt-recovery-result.json)。该样本只覆盖一次低负载 `submitting` 强制中断后的重启分流；没有检查或显式取消远端 tela 任务，也没有验证正常关闭时的在途取消、客户端断连、`running`/`unknown`、高负载或长稳恢复。

### tela Ref2VA 局部重绘协议探针（2026-12-13）

- 探针直接请求本机 `http://127.0.0.1:8765` 的 `POST /v1/images/edits`，不经过 Design 或生产代理路由；本轮未修改生产代码、模板和 `config.yaml`，也未打开 `image_edit_enabled`。tela 版本为 `v0.5.19`，请求模型为 `/v1/models` 中存在的 `minimax-h3-ref2va-int4.safetensors`；服务日志确认本次从 H3 Image 切换到 Ref2VA，只证明这一次切换成功。
- `run-001` 使用一张程序生成的 `1024×1024` 合成图和现有 `_box_pixels`、`_build_mask` 生成的单框灰度 mask，归一化 bbox 为 `(360, 300, 640, 620)`，白色矩形对应排他像素区域 `[368,307)-[656,635)`。请求只把原图放入 `images`，并在顶层传入 `mask`，没有另传 `canvas`，也没有使用 Qwen 链路的框内涂黑画布。提示词要求生成绿色盆栽，固定 `seed=20261213`，选项为 `denoise=0.85`、`euler`、`steps=25`、`shift=3/3`、`cfg=1.0`。完整字段形状、素材哈希和原始响应分别见 [request-shapes.json](docs/assets/evidence/tela-ref2va-inpaint-20261213/request-shapes.json)、[request-metadata.json](docs/assets/evidence/tela-ref2va-inpaint-20261213/run-001-request-metadata.json) 和 [response.json](docs/assets/evidence/tela-ref2va-inpaint-20261213/run-001-response.json)。
- 请求返回 HTTP 200，输出图片 ID 为 `img_00000133_a3798e8e`，下载得到 `105,913` 字节 PNG，SHA-256 `9b9e7b10acb4a27a6c861e531d4d76a2f58383a740264a9a00fbe82c53394550`，Pillow 识别为 `1024×1024` RGB。从健康检查前到 POST 返回为 `46.156` 秒，不含输出下载；服务端记录本次 render 约 `42.5 s`、DiT `35.6 s`、文本编码 `5.7 s`、VAE 解码约 `0.3 s`，性能数字仅来自这一次请求，见[服务日志摘录](docs/assets/evidence/tela-ref2va-inpaint-20261213/run-001-server-log-excerpt.txt)。
- 逐像素比较确认：mask 外 `954,112` 个像素中任何通道发生变化的数量为 **0**，最大通道差为 **0**；排除 bbox 外扩 32 px 后的 `910,592` 个核心外部像素也全部不变。mask 内 `94,464` 个像素中有 `92,978` 个的最大通道差大于 8，但平均绝对通道差只有 `7.3298`，目视红块仍然存在，并未生成提示词要求的绿色盆栽。详细数值见 [analysis.json](docs/assets/evidence/tela-ref2va-inpaint-20261213/run-001-analysis.json)。因此该样本只能证明请求被接受、原图 canvas 与灰度白框 mask 接线成立，以及此硬边单框样本的框外锁定；**不能认定局部内容替换、擦除语义或画质通过**，也不能仅凭该样本确定原因在提示词、采样配方、模型复制倾向或其他因素。

![run-001 原图与 Ref2VA 输出对比：红块仍在](docs/assets/evidence/tela-ref2va-inpaint-20261213/run-001-comparison.jpg)

- `run-002` 保持原图、mask、提示词和 seed 不变，尝试改用本机已有的 `pika_h3_flex_ref2va_v1_bf16.safetensors`，并使用上游示例的 `lcm`、固定 knots、`diff-diffusion=auto` 配方。请求在生成前返回 HTTP 400（`0.156 s`），错误为 `option 'lora' is not allowed over HTTP`，没有产生 GPU 生成或输出，也没有重试。见 [run-002 请求元数据](docs/assets/evidence/tela-ref2va-inpaint-20261213/run-002-request-metadata.json)和[响应](docs/assets/evidence/tela-ref2va-inpaint-20261213/run-002-response.json)。本轮因此未通过 HTTP 复现包含该 LoRA 的完整官方示例；该错误只说明此请求的 `options` 字段被当前服务策略拒绝，不说明 LoRA 文件缺失或 Ref2VA 不支持局部编辑。

#### 2026-12-14 追加：`denoise=1.0` 单变量样本

- `run-003` 复用 `run-001` 的合成原图、mask、提示词、`seed=20261213`、`1024×1024` 尺寸和 `euler`、25 步、`shift=3/3`、`cfg=1.0`，唯一变化是 `denoise` 从 `0.85` 提高到 `1.0`。请求仍直接发往本机 tela，未经过 Design 或生产代理；服务健康检查仍为 `v0.5.19`、无排队或进行中任务。见 [请求元数据](docs/assets/evidence/tela-ref2va-inpaint-20261213/run-003-request-metadata.json)、[请求字段形状](docs/assets/evidence/tela-ref2va-inpaint-20261213/request-shapes.json)和 [健康检查](docs/assets/evidence/tela-ref2va-inpaint-20261213/run-003-health.json)。
- 请求返回 HTTP 200，耗时 `43.016` 秒（不含输出下载），输出图片 ID 为 `img_00000152_3eae5d6f`，下载得到 `182,517` 字节 PNG，SHA-256 `f5f6d080d41f9b704b7f18c3b9f01de6c408d4d6a2630efc16454486cb7ab374`，尺寸仍为 `1024×1024`。见 [响应](docs/assets/evidence/tela-ref2va-inpaint-20261213/run-003-response.json)和 [结果](docs/assets/evidence/tela-ref2va-inpaint-20261213/run-003-result.json)。
- 框外 `954,112` 个像素仍全部零变化，最大通道差为 0；框内 `94,464` 个像素中有 `94,232` 个最大通道差大于 8，平均绝对通道差为 `75.2271`。与 `run-001` 不同，本次框内主体已变为绿色盆栽，说明该合成样本在 `denoise=1.0` 下出现了预期的内容替换；但 bbox 内沿仍残留明显红边。按“输出 R>140 且 R>1.8×G、R>1.8×B”的红色近似统计，距边缘 `0–3 px` 的 3,660 个像素中有 3,292 个（89.95%）符合，`4–7 px` 的 3,564 个像素中有 2,863 个（80.33%）符合；该阈值只用于描述本样本残边，不是通用擦除质量指标。见 [像素分析](docs/assets/evidence/tela-ref2va-inpaint-20261213/run-003-analysis.json)和 [边缘分析](docs/assets/evidence/tela-ref2va-inpaint-20261213/run-003-border-analysis.json)。

![run-003 原图与 Ref2VA denoise=1.0 输出对比：盆栽生成但 bbox 内沿残留红边](docs/assets/evidence/tela-ref2va-inpaint-20261213/run-003-comparison.jpg)

- 本样本只证明提高去噪强度后，这一张合成图和固定 seed 可以产生目标内容，同时保持硬边 mask 外像素不变；**不代表擦除、泛化主体、多 bbox、边缘融合或画质已通过**，也不证明 `denoise=1.0` 是其他请求的合适默认值。本轮未接入生产路由、未修改模板或配置。2026-12-14 已明确 tela 不承担重绘或擦除，后续不再安排相关提示词、mask 扩张/羽化、残边优化或更多重绘/擦除样本；这些能力继续使用既有 Qwen/ComfyUI 或云端路径。

#### tela 最小 T2V 视频协议/GPU 探针（2026-12-14）

- 直接请求本机 `http://127.0.0.1:8765`，不经过 Design 或生产代理，未修改代理代码、配置，也未停止或重启旧 tela。提交前 `/health` 为 `ok=true`、`ready=true`、`version=0.5.19`、`jobs_queued=0`、`jobs_in_progress=0`。目标模型为 `minimax-h3-fl2va-int4.safetensors`；成功请求只含 `model`、`prompt`、`size=512x288`、`frames=72`、`seed=20261214` 和 `audio=generate`，见[请求 JSON](docs/assets/evidence/tela-t2v-20261214/run-002-request.json)。
- 首次 `run-001` 额外传入 `sampler=euler`、`cfg=1.0` 和含 `lora` 的 `options`，`POST /v1/videos` 在创建任务前返回 HTTP 400：`option 'lora' is not allowed over HTTP`。没有 `vid_...`、排队或 GPU 生成。[首次请求](docs/assets/evidence/tela-t2v-20261214/run-001-request.json)和[400 错误](docs/assets/evidence/tela-t2v-20261214/run-001-error.json)已保留。该结果只证明此版本禁止经 HTTP 设置 LoRA，不证明视频接口或 FL2VA 不支持，也不代表同次请求的其他字段已通过完整校验。
- 修正后的 `run-002` 删除 `sampler`、`cfg` 和 `options`，只发送一次 POST，HTTP 202 返回 `vid_00000188_2fa821b6` / `queued`；这是修正已知协议错误后的唯一入队尝试，未因轮询、下载或处理问题重复提交。任务约 40 秒完成，最终状态 `completed`、`progress=100`，`elapsed_s=35.276`；客户端从提交到完成及下载的总墙钟时间为 40.297 秒，下载耗时 0.015 秒。时间仅为这一台机器的单样本，不是性能分布或并发容量结论。见[运行摘要](docs/assets/evidence/tela-t2v-20261214/run-002-summary.json)和[最终任务 JSON](docs/assets/evidence/tela-t2v-20261214/run-002-final-job.json)。
- ffprobe 确认输出为 **512×288、73 帧、24 fps、3.041667 秒**的 H.264 / `yuv420p` 视频，以及 32 kHz、双声道 AAC 音轨；请求的 72 帧按 H3 网格对齐为 73 帧。MP4 为 327,259 字节，SHA-256 `6a1b3cb872045b7d03848188ff5e3f889bcd9445b5268402893d4be90ffa09ad`，FFmpeg 完整解码以退出码 0 结束且无错误输出。可直接查看[输出 MP4](docs/assets/evidence/tela-t2v-20261214/output.mp4)，核验记录见[解码结果](docs/assets/evidence/tela-t2v-20261214/decode-result.json)。未做画面美观、运动合理性、音频内容或音画同步的主观质量评价。
- 服务日志确认本次未加载 Turbo LoRA，使用 `schedule source=default steps=6 shift=12/3` 和音频 VAE；渲染阶段 30.5 秒，其中 DiT 16.6 秒、编码 5.9 秒、VAE 解码 7.2 秒，记录峰值 6643 MiB。见[服务日志摘录](docs/assets/evidence/tela-t2v-20261214/run-002-server-log-excerpt.txt)。结束健康状态仍为 `degraded_reason=host_ram_insufficient`，`spill_bytes` 从 2,466,250,752 增至 2,708,167,680，`heap_parks` 从 13 增至 15；这不能证明长稳或更大视频的资源可行性。
- 随后 `DELETE /v1/videos/vid_00000188_2fa821b6` 返回 200 和 `deleted=true`，见[删除结果](docs/assets/evidence/tela-t2v-20261214/run-002-delete-result.json)；下载的 MP4 和上述摘要保留在证据目录。该样本只覆盖一次最小 t2v 的提交、轮询、下载、解码和删除，不覆盖 i2v、R2V、续片、参考素材、其他尺寸/时长、并发、取消、服务重启恢复或生产代理调度。

#### tela 标准 T2V 经生产代理的真实样本（2026-12-15）

- 前置问题：运行中的旧代理进程（PID 37900，启动于 2026-12-13 21:14:38）加载的是修改前配置，`/__proxy/health` 的 `instances` 只有三台 ComfyUI、无 tela 实例，因此此前经 `8787` 提交的 T2V 实际落在 `10.203.3.52:8001`、不是 tela。本轮用 `POST /__proxy/shutdown`（回环地址 + `x-proxy-process-token`）优雅关闭，旧进程退出且 8787 释放；再以当前 `config.yaml` 重启（PID 29048，2026-12-15 00:35:02），`/__proxy/health` 出现 `tela.enabled=true`、实例 `http://127.0.0.1:8765`（capacity 1）。本轮只重启进程，未改代码、配置或模板。
- 提交与路由：经生产代理 `POST /api/v1/video/minimax-v3/generate` 提交 `model=minimax-h3`、`resolution=768p`、`ratio=16:9`、`duration=4`、`generate_audio=true`、`seed=20261215`，无参考素材、无首末帧，命中无参考 T2V 路由；请求见[请求 JSON](docs/assets/evidence/tela-proxy-t2v-20261215/request.json)。任务库与执行器记录一致：`executor=tela`、`instance_url=http://127.0.0.1:8765`、`provider_task_id=vid_00000243_071b0946`，最终 `success`、无错误，见[任务摘要](docs/assets/evidence/tela-proxy-t2v-20261215/task-summary.json)；任务查询通过 `/api/v1/video/minimax-v3/tasks/{id}` 轮询完成。
- 阶段耗时：prepare 266 ms、submit 0 ms、queue_execute 330,406 ms、output_download 16 ms，全部 `success`，见[代理日志摘录](docs/assets/evidence/tela-proxy-t2v-20261215/proxy-log-excerpt.txt)。执行期间 tela `jobs_in_progress=1`、`vram_free_mb` 在 667–1005 之间；本机同时有桌面、浏览器和 NVIDIA Overlay 等 WDDM 进程占用显存（完成后 `memory.used` 约 7.1 GiB / 8.2 GiB），未逐一排除这些进程对耗时的影响。330 秒是 `host_ram_insufficient` 降级状态下的单样本耗时，不是性能基线。
- 产物：`tela-vid_00000243_071b0946.mp4`，2,809,897 字节，SHA-256 `4d79a8f230565b16e6ffb42d2491ef1a40eda5534cd92ad393e6e938df9ae880`；ffprobe 为 **1536×864、107 帧、24 fps、4.458 秒**的 H.264 加 32 kHz 双声道 AAC，见[ffprobe 结果](docs/assets/evidence/tela-proxy-t2v-20261215/ffprobe.json)与[输出 MP4](docs/assets/evidence/tela-proxy-t2v-20261215/output.mp4)。FFmpeg 完整解码退出码 0 且无错误输出，[解码 stderr](docs/assets/evidence/tela-proxy-t2v-20261215/decode-stderr.txt) 为空。未做画面美观、运动合理性或音画同步的主观评价。
- 下载后远端删除：`GET /v1/videos/vid_00000243_071b0946` 返回 404 `video job not found`，确认生产链路完成远端 job 删除；全过程未见回退 ComfyUI 或重复提交。
- 尺寸差异（本轮只记录、未处理）：同一请求此前经 ComfyUI `8001` 产出 **1376×768**（[对照 probe](docs/assets/evidence/tela-proxy-t2v-20261215/comfyui-reference-ffprobe.json)，同为 107 帧 / 24 fps），本次 tela 为 **1536×864**。tela 尺寸由代理主机侧按 [`_ratio_dimensions`](src/workflows.py) 的 32 倍数、优先精确比例规则计算（`16:9` + 1 MP 得 1536×864），ComfyUI 则由模板节点按 megapixels 自行取整；两者像素面积相差约 25.6%。本轮未统一映射，也未评估 Design 侧裁切或缩放影响。
- 边界：单次、单样本、单实例，只覆盖 768P/16:9/4 秒/带音频的无参考 T2V；不覆盖首末帧、R2V、其他尺寸与时长、并发、取消、unknown 与重启恢复，不构成画质、性能、容量或长稳结论。

#### tela FL2VA 首末帧真实样本与黑场观察（2026-12-15）

- 提交：经生产代理 `POST /api/v1/video/minimax-v3/generate`，`model=minimax-h3`、`resolution=768p`、`ratio=16:9`、`duration=4`、`generate_audio=true`、`seed=20261215`，同时带 `first_frame_image` 与 `last_frame_image`（两张 1536×864 PNG data URL，文件与 SHA-256 见[请求](docs/assets/evidence/tela-proxy-keyframes-20261215/request.json)及 [`inputs/`](docs/assets/evidence/tela-proxy-keyframes-20261215/inputs)）。任务 `comfy_bc631e5709ad4d798cc716fe884f7553` 的 `executor=tela`、`instance_url=http://127.0.0.1:8765`、`provider_task_id=vid_00000442_3d745ed9`，最终 `success`，见[任务摘要](docs/assets/evidence/tela-proxy-keyframes-20261215/task-summary.json)。
- 阶段耗时：prepare 453 ms、submit 0 ms、queue_execute 392,625 ms、output_download 0 ms（[日志摘录](docs/assets/evidence/tela-proxy-keyframes-20261215/proxy-log-excerpt.txt)）。产物 `output-keyframes.mp4` 为 1,283,308 字节、SHA-256 `8acbaac722d626c1eea0a8bdb3167dce0a0f43b93a5d09fca2cef617e9dc0f13`，ffprobe 为 **1536×864、107 帧、24 fps、4.458 秒**、H.264 + AAC（[ffprobe](docs/assets/evidence/tela-proxy-keyframes-20261215/ffprobe.json)）；下载后 `GET /v1/videos/vid_00000442_3d745ed9` 返回 404，确认远端 job 已删除。
- 首末帧保持（像素级）：白球质心横坐标输入为 `0.2194W` / `0.7598W`，视频首/末帧为 `0.2196W` / `0.7602W`，偏差 **0.3 / 0.6 像素**；球区（260 px 方框）MAE 为 2.99 / 3.00。逐帧亮度（`signalstats` YAVG，[CSV](docs/assets/evidence/tela-proxy-keyframes-20261215/frame-luma.csv)）显示**中段 1.04–2.42 秒共 34 帧低于 40**（最低 31.98，首帧 211.15），即**整段黑场**，中间帧见[黑场帧](docs/assets/evidence/tela-proxy-keyframes-20261215/mid-frame-blackout.png)；画面连续性不合格。
- 差分对照：同一首帧、只给 `first_frame_image` 的 [I2V 请求](docs/assets/evidence/tela-proxy-keyframes-20261215/request-i2v-only.json)任务 `vid_00000673_1e770838` 同为 `success`、1,474,612 字节、[ffprobe](docs/assets/evidence/tela-proxy-keyframes-20261215/i2v-only-ffprobe.json) 1536×864 / 107 帧，**无黑场**（YAVG 最低 100.88，[CSV](docs/assets/evidence/tela-proxy-keyframes-20261215/i2v-only-luma.csv)），但中段出现幻觉云/山体并整体变暗，末帧亮度 119 未回到首帧的 211。两次均为合成纯色帧，因此**不能区分模型行为与输入分布的影响**，也不能据此认定末帧字段本身有问题。
- 结论与边界：链路正确（资格命中关键帧路由、首末帧 data URL 被接受、帧数/尺寸/音轨一致、下载与远端删除完成、无回退 ComfyUI、无重复提交）；**合成输入下首末帧保持极好，但画面连续性不达标**。各 1 个样本、固定 seed、768P/16:9/4 秒、单实例，不外推到真实照片输入、其他尺寸/时长/seed、连续任务、画质或音画同步结论。

#### tela Ref2VA 图音 R2V 经生产代理的真实样本（2026-12-15）

- 提交：经生产代理 `POST /api/v1/video/minimax-v3/generate`，`model=minimax-h3`、`resolution=768p`、`ratio=16:9`、`duration=4`、`generate_audio=true`、`seed=20261215`，`reference_images` 为 2 张 1536×864 PNG data URL（白底红圆、深蓝底黄三角，见 [`inputs/`](docs/assets/evidence/tela-proxy-r2v-20261215/inputs)），`reference_audios` 为 1 段 4 秒 24 kHz 单声道 WAV（0–2 秒 440 Hz、2–4 秒 880 Hz）；文件与 SHA-256 见[请求 JSON](docs/assets/evidence/tela-proxy-r2v-20261215/request.json)。任务 `comfy_644f7fdc0693426dbb1d12b8b8830330` 的 `executor=tela`、`instance_url=http://127.0.0.1:8765`、`provider_task_id=vid_00000865_8a405cc5`，最终 `success`；运行中 job 返回 `model=minimax-h3-ref2va-int4.safetensors`、`size=1536x864`，见[任务摘要](docs/assets/evidence/tela-proxy-r2v-20261215/task-summary.json)。
- 阶段耗时：prepare 375 ms、submit 16 ms、queue_execute 404,437 ms、output_download 16 ms（[代理日志摘录](docs/assets/evidence/tela-proxy-r2v-20261215/proxy-log-excerpt.txt)）。产物 `output.mp4` 为 1,091,761 字节、SHA-256 `f893e138adf51afc92d4a505e193042e604a1fa850dd69a9041044bf0f4c1049`，ffprobe 为 **1536×864、107 帧、24 fps、4.458 秒**的 H.264 加 32 kHz 双声道 AAC（4.45 秒、191 kbps），FFmpeg 完整解码退出码 0 且无错误输出（[ffprobe](docs/assets/evidence/tela-proxy-r2v-20261215/ffprobe.json)）；下载后 `GET /v1/videos/vid_00000865_8a405cc5` 返回 404，确认远端 job 已删除，无回退 ComfyUI、无重复提交。
- `refs` 顺序与提示词：代理按图片在前、音频在后写入顶层 `refs`（2 个 `image/png` data URI 后接 1 个 `audio/wav` data URI），`<Picture 1>`、`<Picture 2>`、`<Audio 1>` 原样透传未改写；tela 接受该组合并出片。输出首/中/末帧（[首帧](docs/assets/evidence/tela-proxy-r2v-20261215/frames/video-first.png)、[中帧](docs/assets/evidence/tela-proxy-r2v-20261215/frames/video-mid.png)、[末帧](docs/assets/evidence/tela-proxy-r2v-20261215/frames/video-last.png)）均为深蓝背景加红色球体：深蓝对应 `<Picture 2>` 底色、红球对应 `<Picture 1>`，`<Picture 2>` 的黄色三角形未出现（提示词只要求其 dark blue scene），球体位移很小、运动表现弱。

![R2V 样本首帧：深蓝背景上的红色球体](docs/assets/evidence/tela-proxy-r2v-20261215/frames/video-first.png)

- 音频观察：输出音轨存在且频谱主峰为 **440 Hz 与 880 Hz**，与 `<Audio 1>` 参考一致（参考为 0–2 秒 440 Hz、2–4 秒 880 Hz）；但输出 RMS 仅 0.0103 / 0.0056（参考 0.0884），且 0–2 秒段同时含 440/880 Hz，参考的分段时序未保留，说明参考音频进入了条件但语义遵循有限。抽取的 [输出音轨 WAV](docs/assets/evidence/tela-proxy-r2v-20261215/audio-out-24k.wav) 与输入同目录可复核。
- 节点 `--max-body-mb` 核对：本机运行中的 tela（`v0.5.19`，PID 42400）命令行只含 `tela.exe serve --models <tela 模型目录> --checkpoint minimax-h3-image-int4.safetensors --listen 127.0.0.1:8765`，**未显式设置 `--max-body-mb`**；该版本默认 HTTP body 上限为 256 MiB，与代理提交前 256 MiB 检查一致（本次请求体约 270 KB，远低于上限）；256 MiB 边界实测见[下文](#tela-与代理-256-mib-请求体边界实测2026-12-15)。
- 边界：单次、单样本、固定 seed、768P/16:9/4 秒、2 图 1 音；不覆盖 1 图或 3–9 图、0–3 音频组合、其他尺寸/时长、其他种子与提示词、提示引用编号语义泛化、连续任务、并发、取消/unknown/重启恢复；不外推画质、音质或音画同步结论。

#### tela 与代理 256 MiB 请求体边界实测（2026-12-15）

- 环境与方式：生产代理 PID 29048（`127.0.0.1:8787`，`limits.max_request_body_bytes=268435456`）与 tela PID 42400（`v0.5.19`，`127.0.0.1:8765`，未显式设置 `--max-body-mb`），全程 `degraded_reason=host_ram_insufficient`。使用[探测脚本](docs/assets/evidence/tela-body-limit-20261215/probe_body_limit.py)以原始 socket 发送固定长度或 chunked 请求体（客户端仅复用 1 MiB 空格块流式写入，不持有完整大对象），结果见 [result.json](docs/assets/evidence/tela-body-limit-20261215/result.json)。tela 侧使用不存在的 `model` 触发校验失败，代理侧使用非 JSON 请求体，均不创建生成任务。
- tela 直接请求 `POST /v1/videos`：仅发送头部时，`Content-Length=268435456`（恰好 256 MiB）与 `268435457`（超 1 字节）在 3 秒内均无响应（`read_note=timeout`），说明 tela 不按 `Content-Length` 提前拒绝，而是等待完整请求体。发送完整 `Content-Length=268435457` 请求体后返回 **HTTP 413** `payload_too_large`，总耗时 1.547 秒（发送 1.541 秒）；chunked 发送 257 MiB 同样返回 **413** `payload_too_large`，总耗时 1.284 秒。发送恰好 **268435456 字节**的合法 JSON（不存在 model + 尾部空格）返回 **HTTP 404** `model_not_found`，总耗时 2.317 秒（接收 1.267 秒，解析与校验约 1.05 秒）——即边界值本身被 HTTP 层接收，未挂起。
- 代理直接请求 `POST /api/v1/video/minimax-v3/generate`：仅发送 `Content-Length=268435457` 头部时 **0.001 秒**返回 **HTTP 413**（`base_resp.status_code=413`、`请求体超过 268435456 字节上限`、`Connection: close`），不等待请求体；发送恰好 268435456 字节请求体返回 **HTTP 400**（`生成请求不是有效的 JSON`，总耗时 1.040 秒），证明边界值通过中间件而非 413；chunked 发送 257 MiB 在 0.674 秒返回 **413**。与 [README](README.md#53-请求体与输入资产限制) 所述“恰好等于上限可通过”一致。
- 序列化长度核对：`build_video_body` 的构造前检查使用 `json.dumps(..., ensure_ascii=False, separators=(",", ":"), allow_nan=False)`，项目使用的 HTTPX `encode_json` 采用同一组参数与 UTF-8 编码；对含中文 prompt 与图片/音频 data URI 的样本，两者字节数一致（199 字节）。因此代理检查的字节数与实际发送的 `Content-Length` 相同，不存在检查用紧凑 JSON、发送时变长的边界错位。另在 `tests/test_tela_client.py` 增加视频请求体“恰好等于上限通过、少 1 字节拒绝”的回归断言。
- 健康与副作用：探测前后 tela `/health` 均为 `ok=true`、`renders=17`、`jobs_in_progress=0`、`jobs_queued=0`、`host_resident_bytes=3969122304`；代理 `/__proxy/health` 均为 `tasks=87`、`active_tasks=0`、`accepting_new=true`。无新任务、job 或渲染产生。
- 结论与边界：代理预检与 tela 默认 256 MiB 上限在边界语义上一致（恰好 256 MiB 接收，256 MiB+1 返回 413），全程无挂起。需注意 tela 的超限拒绝发生在**读完整个已声明或分块请求体之后**：若客户端声明超限却不发送请求体并等待响应，会一直等待（正常客户端会先发送完整请求体）；代理已在进入 tela 前按紧凑 JSON 长度拦截超限视频请求，且代理自身对 `Content-Length` 超限的请求在收到头部后立即 413。本轮只是 HTTP 层合成请求体边界探测，不含 192 MiB 级真实素材经生产代理到 tela 的端到端请求，也不覆盖节点显式调小 `--max-body-mb`、其他端点、并发或内存峰值测量。

#### tela 降级状态下模型切换成本单样本（2026-12-15）

- 条件：tela 全程 `degraded_reason=host_ram_insufficient`（三次测量期间的全部健康采样均带该标记）；整卡显存约 7.1–7.5 GiB / 8.2 GiB，含桌面等其它 WDDM 进程占用。脚本 [`measure_switch.py`](docs/assets/evidence/tela-degrade-switch-20261215/measure_switch.py) 经生产代理依次提交 3 个任务，运行期间约每 1.3–1.5 秒采样 tela `/health` 与 `nvidia-smi`；汇总见 [summary.json](docs/assets/evidence/tela-degrade-switch-20261215/summary.json)，逐次采样见同目录 `result-*.json`。
- 冷切到 H3-Image：`POST /api/v2/image/minimax/generate`（`ratio=16:9`、`resolution=1K`、`seed=20261215`）→ 任务 `comfy_69e5e7965ea345dbab15d9639eb4a7f0`、`img_00001105_2eb55a4e`、`executor=tela`、`success`；提交前 GPU 常驻的是上一任务的 Ref2VA 视频模型。submit 阶段 **20,438 ms**、prepare 265 ms、output_download 125 ms，任务墙钟约 20.7 秒；输出 1536×864 PNG 2,227,605 字节（SHA-256 `4fe5a9f9e44de46d4a4de223ba150124864a57b143cc66b05860294b17e9f99d`）。采样显示 t≈3.6 秒旧视频模型卸载（vram_free 982→7082 MiB、整卡 7228→1208 MiB），t≈4.7–7.0 秒加载 H3-Image（vram_free→1316），t≈7.0–8.1 秒前一任务遗留 `spill_bytes` 2156→0 MiB，t≈12.5 秒起 GPU 满载推理；完成时 `heap_parks` 20→22、`aux_evictions` 10→11、`host_resident_bytes` 1708→899 MB。
- 热态 H3-Image：同参数再次提交 → 任务 `comfy_18b5fdfb934d4356afc426566170a1f4`、`img_00001131_fbbd573a`、`success`；submit **11,828 ms**、任务墙钟约 12.1 秒，输出与冷切完全一致（同 SHA-256，固定 seed）。无卸载/加载段（t≈3.6 秒即 7210 MiB / 100%），`heap_parks` 22→23。冷热差 **8,610 ms**（≈8.6 秒），与采样观测的卸载加加载窗口同量级。
- 切回视频（H3-Image → FL2VA 标准 T2V，768P/16:9/4 秒/带音频，seed 同）：任务 `comfy_2f34b09dfd1e493f883409d6b43dc0b2`、`vid_00001151_94838dc5`、`success`；`queue_execute` **330,766 ms**，与 2026-12-15 00:35 那次 T2V 的 330,406 ms 接近（相差 360 ms，处于单样本噪声范围）；产物 2,874,439 字节、SHA-256 `025dd9d118fe50f211ce18fdab4eb4ec7ca2a1099d2ddd6b67045e6b2bd11308`、1536×864 / 107 帧 / 24 fps / 4.458 秒 H.264+AAC。采样显示 t≈3.6 秒卸载 H3-Image（vram_free 1086→7086），t≈4.7–9.3 秒加载 FL2VA（vram_free→763、整卡 7464 MiB、`host_resident_bytes` 899→257 MB），t≈10.4 秒起持续 100%，切换窗约 6.5 秒，约占 `queue_execute` 的 2%；结束 `heap_parks` 23→25、`host_resident_bytes` 3969 MB、`spill_bytes` 全程 0。视频推理期间 248 次 `/health` 采样中 11 次未在 2 秒超时内返回（非任务失败）。
- 结论与边界：降级状态下卸载旧模型并加载新模型的切换成本，本组样本为 **Image 冷切约 8.6 秒**（submit 差直接测量）、**切回视频约 6.5 秒**（1.3–1.5 秒采样窗口估算）；每次仅 1 个样本、固定 seed、单提示词、单实例，不是性能基线或容量/长稳结论，也不代表 `host_ram_insufficient` 降级风险已排除（高分辨率、连续任务与多次切换仍未验证）。

#### tela 视频远端取消、重启恢复与客户端断连真实抽样（2026-12-15）

- 前置模拟补强：先按缺口补齐 Fake tela/ASGI 对取消、下载/删除/提交错误、等待超时与跨数据库重开恢复的断言，执行 `.\.venv\Scripts\python.exe scripts\check_quality.py` 得到 Ruff 通过、全量 **660** 项通过（此前基线 653 项），详见[公共补充回归](VERIFICATION.md#tela-取消恢复与错误分支补充回归2026-12-15)，随后在同一环境执行以下 4 个抽样。环境为生产代理 `127.0.0.1:8787` 与 tela `v0.5.19`（PID 42400，`127.0.0.1:8765`，未显式设置 `--max-body-mb`），全程 `degraded_reason=host_ram_insufficient`；统一请求 `POST /api/v1/video/minimax-v3/generate`、`model=minimax-h3`、`width=512`、`height=288`、`ratio=16:9`、`duration=1`、`generate_audio=false`、固定 prompt，seed 依次 20261215–20261218，以缩短单次渲染时间。证据文件均在 [tela-video-recovery-20261215](docs/assets/evidence/tela-video-recovery-20261215/)（请求见 `request-*.json`）。
- 样本 A 远端 job 被删：任务 `comfy_ba8aed21d2384250b8018a850f3dd11f`、`executor=tela`、`provider_task_id=vid_00001579_0a3d7fbc`；提交 0.547 秒返回，0.601 秒观测到 job ID（tela job `in_progress`、progress 15），1.173 秒 `DELETE /v1/videos/vid_00001579_0a3d7fbc` 返回 200 `deleted=true`；约 2.6 秒任务转 **`failed`**，错误为 `tela 视频任务 vid_00001579_0a3d7fbc 不存在或已过期`，保留 `provider_task_id`、无产物文件；代理任务查询返回 `status=failed`、`base_resp.status_code=500` 及同一错误。无 ComfyUI 提交、无重提，tela `renders` 保持 17、代理 `tasks` 仅 87→88（[result-cancel.json](docs/assets/evidence/tela-video-recovery-20261215/result-cancel.json)）。该样本覆盖“job 消失/过期/被删按失败处理且不自动重提”。
- 样本 B1 优雅关停排空：任务 `comfy_1f9b762ed760468fa9b816273d5b1432`、`vid_00001588_0b19b2b0`；提交后 1.159 秒调用 `POST /__proxy/shutdown`（回环 + `x-proxy-process-token`）返回 `{"ok":true,"stopping":true}`，1.738 秒时 8787 已停止监听，但观测到 uvicorn 停止接收新连接后仍等待已进入请求及其后台任务完成才执行 lifespan 关闭：关停后数据库快照仍为 `running`（**非 `unknown`**），tela job 仍 `in_progress`（progress 26）；随后该后台 worker 继续轮询、下载并删除远端 job，任务最终 **`success`**（墙钟 18.278 秒），产物 57,250 字节、SHA-256 `4dd7129d0fb363d3428da2257ca1468eb73f409c8f21020493806a4d7dd09453`、512×288/39 帧/1.625 秒，远端 job 404，tela `renders` 17→18，随后代理进程退出（[result-shutdown-drain.json](docs/assets/evidence/tela-video-recovery-20261215/result-shutdown-drain.json)）。当前实现下优雅关停对短任务表现为**排空完成**，不会进入 `unknown` 或触发重启恢复。
- 样本 B2 强杀后重启恢复：重启代理（PID 35688）后提交任务 `comfy_308ba9c23e3f45689973449d05b547b4`、`vid_00001611_15538eab`，在 job `in_progress`（progress 15）时 `Stop-Process -Force` 结束代理；强杀后数据库记录仍 `running`、`executor=tela`，tela job 仍 `in_progress`（progress 58，[强杀后快照](docs/assets/evidence/tela-video-recovery-20261215/recovery-state-2-after-kill.json)）。再次启动代理（PID 30792，`tasks=90`）后启动流程自动恢复该任务：库中未新增任务或 `provider_task_id`，任务进入 **`success`**（`updated_at` 对应墙钟 18.173 秒），产物 `tela-vid_00001611_15538eab.mp4` 72,738 字节、SHA-256 `a6859b36a94cbfc38bc79f93add8fee9096827cfc04afc5c18f6b45ea5e5a9d2`、512×288/39 帧/1.625 秒、FFmpeg 全解码退出码 0，代理查询返回 `success` 与 `file_id`，远端 job 404（恢复路径完成下载与删除），`tela renders=19`、`jobs_in_progress=0`（[result-recovery.json](docs/assets/evidence/tela-video-recovery-20261215/result-recovery.json)、[代理进程日志](docs/assets/evidence/tela-video-recovery-20261215/proxy-process.log) 与 [重启日志](docs/assets/evidence/tela-video-recovery-20261215/proxy-process-restart.log)）。强杀后到重新启动前未查询库，启动后直接观测到 `success`，因此真实 `unknown` 中间状态持久化仍无直接样本。
- 样本 C 客户端 RST 断连：提交后 0.021 秒以 `SO_LINGER=(1,0)` 关闭连接模拟客户端在响应返回前断连。代理仍创建并执行任务 `comfy_c0e9dcae10f04ec0a4f7cc511a288404`（0.537 秒后出现在库中；`pending`→0.406 秒 `running` 并带 `provider_task_id=vid_00001630_18aa9b77`→16.385 秒 `success`），产物 69,628 字节、SHA-256 `68d39a9bed4cb4eb94172cb27bebf2811a690441b052807b5a2f9c7277818084`、512×288/39 帧/1.625 秒，远端 job 404（[result-disconnect.json](docs/assets/evidence/tela-video-recovery-20261215/result-disconnect.json)）。即**客户端在响应返回前断连不会取消后台任务**，任务照常完成；当前代理不监听客户端断开来取消任务，视频生成接口也没有取消入口。
- 结论与边界：共 4 个单次样本，均为 512×288/1 秒/39 帧/无音频、固定单实例与单提示词。已验证：远端 job 被删按失败且不重提；`executor=tela` 任务在代理强杀重启后按 `provider_task_id` 恢复成功、无重复 create；优雅关停时短任务排空完成；客户端 RST 断连不取消任务。未覆盖：真实轮询/下载失败、真实 `unknown` 中间状态的持久化观测、真实客户端取消（无 HTTP 入口）与 tela 自身取消、多节点分配、队列满载和长时运行；短任务排空成功不能外推到长时间任务在关停窗口内的表现，也不外推并发、画质或资源稳定性。

#### tela 参考图编辑 1 至 16 图经生产代理的真实样本（2026-12-15）

- 条件与开关：生产 `config.yaml` 默认 `tela.image_edit_enabled: false`，本组抽样先将其临时改为 `true` 并重启代理（PID 36556，`/__proxy/health` 确认 `image_edit_enabled=true`），完成后恢复为 `false` 并再次重启（PID 22708，确认 `image_edit_enabled=false`；`git diff config.yaml` 为空）。tela 为 `v0.5.19` PID 42400（`127.0.0.1:8765`，未显式设置 `--max-body-mb`），全程 `degraded_reason=host_ram_insufficient`。参考图为 [prepare_inputs.py](docs/assets/evidence/tela-edit-counts-20261215/prepare_inputs.py) 生成的 3 张 640×480 PNG（白底红圆、深蓝底黄三角、浅绿底紫方，哈希见 [inputs.json](docs/assets/evidence/tela-edit-counts-20261215/inputs.json)），经 `reference_images` 以 data URL 传入；请求与结果均在 [tela-edit-counts-20261215](docs/assets/evidence/tela-edit-counts-20261215/)。
- 公共结果：两次均经 `POST /api/v2/image/minimax/generate` 提交，`n=1`、显式 `size`/`seed`、固定 prompt，由 [run_sample.py](docs/assets/evidence/tela-edit-counts-20261215/run_sample.py) 轮询 `/api/v2/image/minimax/tasks/{id}`；两次任务均为 `executor=tela`、`instance_url=http://127.0.0.1:8765`、`provider_task_id=img_…`，最终 `success`，`/__proxy/tasks` 与任务库一致，[代理日志](docs/assets/evidence/tela-edit-counts-20261215/proxy-process-enabled.log) 共 22 行且无 ComfyUI `/prompt` 提交、无回退或警告。
- 样本 1 图：任务 `comfy_8ebb6697f9074852967be2281dbc238d`，`img_00001650_538ec666`，`params=1:1 · 1024×1024 · 1.05MP · 1 图 · seed 20261219`，prompt 为“保持 `<Picture 1>` 中的红色实心圆主体与位置基本不变，只把背景从白色改为浅蓝色。”（[请求](docs/assets/evidence/tela-edit-counts-20261215/request-one.json)）。prepare 531 ms、submit 27,375 ms、output_download 16 ms，提交至查询成功 28.64 秒；输出 `output-one.png` 为 1024×1024 RGB PNG、968,810 字节、SHA-256 `038d36006a80b19100668a44505992bc48b25d9a5dffb9a36ae04bb4a1cd85bf`（[结果](docs/assets/evidence/tela-edit-counts-20261215/result-one.json)）；tela `renders` 20→21。
- 1 图画面核对：背景由白色变为浅蓝（角点 RGB(136,201,234)，浅蓝像素占 78.7%），红圆保留（红像素占 20.8%，中心归一化 (0.500,0.500)）；但圆形位置由输入的左偏 (0.39,0.50) 变为居中、跨度由约 0.41W 增至 0.51W，**“位置基本不变”未被严格遵守**，边缘还有轻微渐变/杂纹（[量测](docs/assets/evidence/tela-edit-counts-20261215/measurements.json)）。

![1 图编辑输出：浅蓝背景上的红色实心圆](docs/assets/evidence/tela-edit-counts-20261215/output-one.png)

- 样本 3 图：任务 `comfy_983410d7a14641c795316e95f08b7822`，`img_00001660_c37de7e8`，`params=16:9 · 1536×864 · 1.33MP · 3 图 · seed 20261220`，参考顺序为红圆→蓝底黄三角→绿底紫方，prompt 为“以 `<Picture 1>` 的红色实心圆为主体，背景使用 `<Picture 2>` 的深蓝色，并在画面右上角放置 `<Picture 3>` 的紫色正方形；保持三个元素的颜色和形状。”（[请求](docs/assets/evidence/tela-edit-counts-20261215/request-three.json)）。prepare 515 ms、submit 46,079 ms、output_download 31 ms，提交至查询成功 47.5 秒；输出 `output-three.png` 为 1536×864 RGB PNG、1,217,667 字节、SHA-256 `87118ee377be47efac385b0c18400b395356496e1db1a0197514eb8980bf16f0`（[结果](docs/assets/evidence/tela-edit-counts-20261215/result-three.json)）；tela `renders` 21→22。
- 3 图画面核对：背景为深蓝（左上 RGB(22,36,99)，接近 `<Picture 2>` 的 (18,36,102)，深蓝像素占 81.0%），中央为红圆（中心 (0.499,0.501)，占 12.1%），右上为紫色方形（bbox 0.78–0.97W × 0.04–0.38H，占 6.5%）；未出现黄色三角（提示只要求使用 `<Picture 2>` 的深蓝背景）。该样本内三个不同参考的编号与顺序对应一致，输出尺寸 1536×864 与请求一致。

![3 图编辑输出：深蓝背景、中央红圆与右上紫色方块](docs/assets/evidence/tela-edit-counts-20261215/output-three.png)

- 样本 4 图（2026-12-15 第二轮，同一开关流程）：第 4 张参考图为白底紫色六边形（`inputs/input-4-purple-hexagon.png`），任务 `comfy_7de29af6158247baab4f434533506be6`，`img_00001744_3fa362f7`，`params=16:9 · 1536×864 · 1.33MP · 4 图 · seed 20261227`，参考顺序为红圆→蓝底黄三角→绿底紫方→紫六边形，prompt 为“以 `<Picture 1>` 的红色实心圆为主体并保持居中，背景使用 `<Picture 2>` 的深蓝色，在画面左上角放置 `<Picture 3>` 的绿色正方形，在画面右下角放置 `<Picture 4>` 的紫色六边形；保持四个元素的颜色和形状，输出 16:9 横幅画面。”。prepare 515 ms、submit 63,438 ms、output_download 46 ms，提交至查询成功 64.97 秒；输出 `output-four.png` 为 1536×864 RGB PNG、1,257,095 字节、SHA-256 `7fa4d5c33f65c88f813d6fba3d884f8da7145874953399e6b0c0be4ff0b5b0cc`（[请求](docs/assets/evidence/tela-edit-counts-20261215/request-four.json)、[结果](docs/assets/evidence/tela-edit-counts-20261215/result-four.json)、[日志](docs/assets/evidence/tela-edit-counts-20261215/proxy-log-four.txt)）；`executor=tela`，日志无 ComfyUI `/prompt` 提交与回退告警。
- 4 图画面核对：四个参考元素按 `<Picture N>` 编号全部正确落位——红圆居中（中心归一化 (0.500,0.499)，占 15.7%）、绿方位于左上（中心 (0.117,0.203)，占 5.8%）、紫六边形位于右下（中心 (0.884,0.774)，占 4.9%，实际取样 RGB(114,32,174)）、深蓝背景占 72.9%（右下角 RGB(23,39,100)）；输出尺寸 1536×864 与请求一致（[量测](docs/assets/evidence/tela-edit-counts-20261215/measurements.json)）。

![4 图编辑输出：深蓝背景上的中央红圆、左上绿方与右下紫六边形](docs/assets/evidence/tela-edit-counts-20261215/output-four.png)

- 5–16 图数量矩阵（2026-12-15 第三轮，同一开关流程）：[prepare_inputs_5to16.py](docs/assets/evidence/tela-edit-5to16-20261215/prepare_inputs_5to16.py) 复制既有 1–4 号输入并新画 5–16 号，共 16 张 640×480 合成参考图（单张 1.9–3.7 KB，哈希见 [inputs.json](docs/assets/evidence/tela-edit-5to16-20261215/inputs.json)）；[run_samples_5to16.py](docs/assets/evidence/tela-edit-5to16-20261215/run_samples_5to16.py) 对 N=5–16 每个数量提交 1 个任务，请求 `reference_images` 按 1..N 顺序以 data URL 传入、`size=1024x1024`、`seed=20261305–20261316`、`n=1`，提示词只点名 `<Picture 1>`、`<Picture ⌈N/2⌉>`、`<Picture N>` 分别放在画面左侧区域、正中央、右侧区域（请求与结果见同目录 `request-{N}.json`、`result-{N}.json`）。开关临时改为 `true` 并重启代理（PID 26136），抽样完成后已恢复 `false` 并重启（PID 11620，`git diff config.yaml` 为空，[健康快照](docs/assets/evidence/tela-edit-5to16-20261215/health-restored.json)）；tela 仍为 `v0.5.19` 单节点 `127.0.0.1:8765`，全程 `degraded_reason=host_ram_insufficient`。
- 公共结果：12 个任务全部 `executor=tela`、`instance_url=http://127.0.0.1:8765`、`provider_task_id=img_…`、`success`，输出均为 1024×1024 RGB PNG、无轮询错误；tela `renders` 30→42，代理 `tasks` 103→115，[代理日志](docs/assets/evidence/tela-edit-5to16-20261215/proxy-process-enabled.log) 无 ComfyUI `/prompt` 提交或回退警告。逐数量结果（提交至查询成功，单实例热态连续提交，仅单次顺序样本，不是耗时基线；每增加 1 张参考图约 +18–32 秒，12 个合计墙钟约 44 分钟）：

| N | 任务 ID | job ID | 耗时 | 输出 |
|---|---|---|---|---|
| 5 | `comfy_93d02f92585c48768331078f425e253d` | `img_00001758_8ced36f1` | 81.9 秒 | 626,708 字节 / `9d5dfb2f33e27b87…` |
| 6 | `comfy_2199044ca10d424fb056bfa2fc465d47` | `img_00001771_98af8577` | 100.7 秒 | 621,850 字节 / `52e75297a2dd969a…` |
| 7 | `comfy_9bc5354194db44f898d2af9850f5d5cf` | `img_00001785_7dac5a53` | 122.9 秒 | 609,537 字节 / `9ca90f4abe1f53b1…` |
| 8 | `comfy_8fee706a76f949968386bc5105cd5214` | `img_00001800_d4828ae5` | 145.7 秒 | 625,715 字节 / `0fe242e7fd1a6ccf…` |
| 9 | `comfy_7d2f9465a55d45bfa90ec77d700b01fc` | `img_00001816_0c2a0884` | 171.0 秒 | 603,261 字节 / `87f0a5fd7139f7d5…` |
| 10 | `comfy_188ad40aeed7490eabac886ea4b580c1` | `img_00001833_c31484b5` | 198.1 秒 | 574,622 字节 / `cadc5f4d24b45555…` |
| 11 | `comfy_f56d0b782d34437ebf2d86ad4cc466a1` | `img_00001851_a01878b7` | 227.0 秒 | 604,816 字节 / `0fa0b81b36d68e43…` |
| 12 | `comfy_87c783b1bf654ec297141be8e1c494ab` | `img_00001870_ee2b9976` | 256.5 秒 | 641,818 字节 / `459a83f57b7746c4…` |
| 13 | `comfy_d79a8c0274724c4c9779613e7cbb255d` | `img_00001890_55ae957c` | 288.3 秒 | 549,682 字节 / `1fc8f0d25c170480…` |
| 14 | `comfy_e68251f13f3f412d8910b3a46e33e2d4` | `img_00001911_15210687` | 313.3 秒 | 569,116 字节 / `2000c67b266452e1…` |
| 15 | `comfy_cee6bb6355014a3eb8d3d08dc7011083` | `img_00001933_c5790286` | 347.4 秒 | 611,939 字节 / `24b36659a85a03f5…` |
| 16 | `comfy_bf4661a7b3854110ab9b8d6d4b92f961` | `img_00001956_309ed5c3` | 384.4 秒 | 611,310 字节 / `aa4789f2f12764db…` |

- 5–16 图画面核对：[measurements.json](docs/assets/evidence/tela-edit-5to16-20261215/measurements.json) 中 12 个样本全部 `all_zones_match=true`——红圆（`<Picture 1>`）均居左（质心 x 0.160–0.181，占比 5.1%–7.8%）、`<Picture ⌈N/2⌉>` 的中间参考元素居中（x 0.496–0.501，占比 3.7%–10.8%）、`<Picture N>` 的最末参考元素居右（x 0.798–0.834，占比 3.0%–8.4%），颜色与形状与对应参考图逐一匹配，未引用的其余参考元素未混入画面。拼图预览：[5–10 图](docs/assets/evidence/tela-edit-5to16-20261215/contact-sheet-5-10.png)、[11–16 图](docs/assets/evidence/tela-edit-5to16-20261215/contact-sheet-11-16.png)。
- 结论与边界：本轮补齐 5–16 图每个数量各 1 次真实成功样本；连同既有两次双图样本（其中 2026-12-14 样本覆盖显式 `1536×864` 与真实 HTTPS 素材）及 2026-12-15 的 1 图、3 图、4 图各 1 个单次样本，当前 1–16 图每个图数均已有经生产代理的真实 tela 编辑成功样本（共 17 个），且每个 5–16 图样本核对首/中/尾三个 `<Picture N>` 编号落位一致。单图样本中位置约束遵循有限（圆从左侧被重置居中）。未覆盖：真实照片或大尺寸/大素材输入（参考图累计 48 MiB 与请求体 64 MiB 边界仅有模拟与 HTTP 层探测）、同一图数下乱序/重复/越界引用与其他排列语义、其他比例/尺寸/seed、连续任务、并发、长稳、正常/远端取消、`running`/`unknown` 与重启恢复。所有编辑样本均未抓取 tela 实际收到的请求体，参考图数量与顺序由代理实现、既有模拟回归与输出锚点对应推断；耗时随图数近似线性增长只是本次降级状态下单实例观测，不代表性能基线或资源稳定性。

#### tela 单节点容量跨类型共用、满载跳过与多 base URL 失效节点回落（2026-12-15）

- 动机与既有缺口：README 已声明“每个 base URL 的活动容量固定为 1，图片和视频共用”，但既有并发样本（2026-12-13）只覆盖**图片 + 图片**同型竞争，从未实测**视频占容量时图片如何分流**；多 base URL 场景也只有代码与模拟证据，没有真实失效节点样本。本组三个样本补这两处。
- 环境：生产代理 `127.0.0.1:8787`，tela `v0.5.19` `127.0.0.1:8765`（容量 1），ComfyUI 三实例 `10.203.3.52:8000-8002` 均可达；全程 `degraded_reason=host_ram_insufficient`。证据目录 [tela-capacity-skip-20261215](docs/assets/evidence/tela-capacity-skip-20261215/)，脚本 [run_capacity_sample.py](docs/assets/evidence/tela-capacity-skip-20261215/run_capacity_sample.py)。

- 样本 A（容量跨类型共用 + 满载跳过 + 释放后重新命中）：先提交 T2V 任务 `comfy_39f0c598fc15423ebdbcc60d3a603701`（`vid_00001699_f27b5ec3`，`params=16:9 · 512×288 · 0.15MP · seed 20261221 · 1s`，`executor=tela`），其 `instance_url` 指向 tela 后健康接口显示 `tela.instances[8765].active=1`（容量 1 已占满）。此时提交 T2I 任务 `comfy_dad22c63bb264976b1a4f8f4c978a604`（seed 20261222），该任务**未进入 tela**，最终 `instance_url=http://10.203.3.52:8001`、`executor=NULL`（无 `task_executors` 记录）、`provider_task_id=fa5911a3-…`（ComfyUI prompt_id），即**跳过忙碌节点回退 ComfyUI 并成功出图**。视频完成后 `tela.instances[8765].active` 归 **0**；随后第三个 T2I 任务 `comfy_6873f22ab37649439815733533c4fc7c` 重新命中 tela（`executor=tela`、`instance_url=http://127.0.0.1:8765`、`provider_task_id=img_00001720_128542f2`）。产物：`output-video.mp4` 83,107 字节（512×288、39 帧、24 fps、1.625 秒、无音轨）、`output-image-busy.png` 1,498,420 字节（**1376×768**，ComfyUI 尺寸）、`output-image-free.png` 2,009,351 字节（**1536×864**，tela 尺寸）；完整请求、轮询、任务行与健康快照见 [result.json](docs/assets/evidence/tela-capacity-skip-20261215/result.json)，阶段日志见 [代理日志摘录](docs/assets/evidence/tela-capacity-skip-20261215/proxy-log-excerpt.txt)，视频探测见 [video-ffprobe.json](docs/assets/evidence/tela-capacity-skip-20261215/video-ffprobe.json)。
- 样本 A 的附带结论：同一 1K/16:9 图片请求在 tela 得 **1536×864**、在 ComfyUI 得 **1376×768**，与 2026-12-13 双 1K 并发样本的尺寸差异一致，即两后端输出尺寸不一致是既有稳定现象，不是本次抽样引入。
- 样本 B（多 base URL 中失效节点回落）：把 `tela.base_urls` 临时追加不可达地址 `http://127.0.0.1:8799` 并重启代理（PID 43592，健康接口显示两个实例各自 `capacity=1`）。第一个 T2I 任务 `comfy_ca3d7b9fa4634c5db51a64e17cf7e07a`（seed 20261224）轮转到健康节点直接成功（`executor=tela`、`img_00001726_61c01aa9`），该次未触及失效节点；第二个 T2I 任务 `comfy_ba3147d8585442a8a4e4ec98835a9610`（seed 20261225）按轮转**先尝试失效节点**，日志出现 `tela http://127.0.0.1:8799 不可用，回退 ComfyUI：tela 预检失败：All connection attempts failed`，健康接口该实例 `preflight=failed`、`error="tela 预检失败：All connection attempts failed"`，随后任务**回落到健康节点** `http://127.0.0.1:8765` 并成功（`executor=tela`、`img_00001731_ba958f1d`、1536×864）。证据见 [result-two-nodes-2.json](docs/assets/evidence/tela-capacity-skip-20261215/result-two-nodes-2.json) 与 [双节点日志](docs/assets/evidence/tela-capacity-skip-20261215/proxy-log-two-nodes.txt)；抽样后 `config.yaml` 已恢复单一 `base_urls` 并重启代理（PID 33808），`git diff config.yaml` 为空。
- 样本 C（图片 running 阶段强杀后的重启分流）：图片是 tela **同步**接口、任务无远端 job ID，因此恢复语义与视频不同。提交 T2I 任务 `comfy_7dbbd23f66824f2b9933859475ddfdd4`（seed 20261226），在 `status=submitting`、`executor=tela`、`instance_url=http://127.0.0.1:8765`、`provider_task_id=NULL` 时 `Stop-Process -Force` 强杀代理（PID 33808，退出码 0，端口 0.5 秒内关闭），数据库持久化状态仍为 `submitting`。重启代理（PID 27076）后该任务**直接判 failed**，错误为“tela 同步图片任务或缺少远端任务 ID 的记录不可自动恢复；请检查 tela 节点并重新提交”，`executor` 仍为 `tela`、`provider_task_id` 仍为 `NULL`、**产物为空**，任务库总数 102 = 强杀前 101 + 本任务，**未新增任务**；重启日志中 `/prompt` 提交数为 **0**，即不回退 ComfyUI、不重提、不跨节点重试，健康接口 `active_tasks=0`、`tela.instances[8765].active=0`。证据见 [result-image-kill.json](docs/assets/evidence/tela-image-kill-20261215/result-image-kill.json) 与 [重启日志](docs/assets/evidence/tela-image-kill-20261215/proxy-process-restart.log)。
- 结论与边界：单节点容量在图片与视频之间**确实共用**，满载时后来者跳过 tela 回退 ComfyUI，容量在任务结束后**正确释放**并重新命中 tela；多 base URL 下失效节点被预检拦下并回落健康节点，错误状态按 `(base_url, capability)` 隔离缓存；图片任务在无远端 ID 时强杀重启**按失败收尾且不重提**。这些是各 1 组单次样本、单节点单实例、固定 seed 与 512×288/1K 小尺寸，不构成多节点容量、负载均衡、公平性、并发上限或长稳结论；样本 A 的 ComfyUI 回退依赖远程三实例可达，本机无 ComfyUI 实例时该回落路径不可用；样本 B 的失效节点为回环死地址，未覆盖非回环地址的 `api_key` 校验差异；样本 C 只覆盖 `submitting` 阶段强杀，未覆盖下载阶段强杀与真实 `unknown` 中间状态持久化。
