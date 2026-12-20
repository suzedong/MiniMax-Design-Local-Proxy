# MiniMax 本地生成代理核验记录

> **适用范围**：当前目录中的 FastAPI 本地生成代理与任务调度服务，以及桌面管理器。
> **核对日期**：2026-12-20。
> **文档边界**：使用说明和当前行为见 [README.md](README.md)，开发与维护规则见 [AGENTS.md](AGENTS.md)；本文只保存历史核验证据，不作为当前行为说明书。
> **平台分册**：[Windows 核验记录](VERIFICATION-WINDOWS.md) · [Windows tela 核验记录](VERIFICATION-WINDOWS-TELA.md) · [macOS 核验记录](VERIFICATION-MACOS.md)。本文件保存公共/跨平台证据、双平台共同未验证项和历史 revision 说明；平台专属实机、打包与平台操作证据见对应分册，Windows 平台 tela 后端的真实服务、图片/视频生成、调度与边界证据见 tela 分册。
> **执行平台**：本文件记录跨平台能力证据；个别条目实际在单一平台执行（条目内已注明 macOS 或 Windows），仅代表该次证据取得环境，不表示另一平台已完成同一验收。早期条目中的 `generated_files/...` 是当次临时产物路径，不代表文件仍保留；需要长期展示的证据图片归档在 `docs/assets/evidence/`。
> **调研与对照**：MiniMax Design 端、ComfyUI 端及 tela 运行时调研、能力—代理对照和接入设计见[能力调研及代理对照](docs/topic-minimax-design-capability.md)。
> **验收口径**：见 [AGENTS.md 验收口径](AGENTS.md#25-验收口径)。可模拟的链路以模拟测试为验收依据，模拟通过即记为验收；不通过 Design 发起生成或代理请求，ComfyUI 和 tela 可按需直接进行真实服务验证。

## 未验证

截至 2026-12-13，本清单只保留可能影响本机功能、兼容或安全的共同证据边界；Windows、macOS 专属项分别列在对应平台分册。它们不是公开发布前的待办清单，也不要求通过 Design 发起生成补证。路由、参数、模板和任务调度已按[验收口径](AGENTS.md#25-验收口径)由模拟覆盖的，不再仅因缺少真实 GPU、Design GUI 或云端样本而重复列为功能未验证；ComfyUI 和 tela 的真实调用按实际样本范围单独记录。

- Python 3.10 不安排实际解释器验证；当前开发与测试以 Python 3.12 为准，现有 3.10+ 启动检查及依赖解析不代表已完成 3.10 运行验收。
- 回环请求防护尚未在真实浏览器恶意页面或 DNS rebinding 环境实测；ASGI/Uvicorn 结果只覆盖构造的 Host/Origin 与 API 场景。
- Windows 的冻结包和网关按需复验事项以 [Windows 分册](VERIFICATION-WINDOWS.md#未验证)为准；macOS 当前没有单列的专属待补证事项。真实低版本拒绝和安装器并发无法利用现有自动升级环境主动安排；自然跨 Build 升级的已观察范围见 [Windows 分册](VERIFICATION-WINDOWS.md#真实-4024-自然升级档案登记替换启动与恢复2026-12-19)，其他平台/版本路径及安装器并发未验证。QML 原生确认路径等真机操作也不设主动待办，仅在相关代码变更或故障排查时按需执行。多版本并存、多 App 共存和多开不属于验收场景。

**效果、性能与组合覆盖边界（不是待完成的路由功能）**

H3 图/视频、多角度、重打光、Storyboard、重绘/擦除、扩图、高清、去背景、图层和全景的真实 GPU 记录只代表各节列出的单次或小样本。画质、成功率、跨图/跨 seed 稳定性、角度/光照/空间/图层语义一致性、更多尺寸/图数/比例、其他实例、并发、显存/内存、耗时分布和长稳均不作普遍保证，也不逐项列为待办；已暴露的擦除残留/纹理伪影、多角度布局与物体重写、重打光响应不足等仍按下文历史记录作为效果限制。4K 修复同样只有一次 `8000` 单任务直连回归，不保证其他图数/比例、代理 HTTP 全链路或所有输入均低于 900 秒。不符合本地白名单而转发云端的形态按 README 的当前路由处理，不属于未完成的本地分支。

历史 macOS 包和真实客户端证据属于各节标明的 4.0.19 及历史 revision：4.0.19 源码证据对应 `02572ca`；4.0.20 适配及真实回归取得于该 revision 之上的未提交工作区，“未提交”仅指证据取得当时，相关改动后来已提交。真实 Design 客户端链路与真实生成的通过记录仅对应各节标明的版本、次数和环境。

## 已核验

以下按能力域归并公共及跨平台历史证据，日期表示证据取得时间。真实生成、模拟回归、静态检查和预检按证据类型分别记录：按[验收口径](AGENTS.md#25-验收口径)，模拟回归通过即可支撑验收，真实生成只作补充证据。当前路由、模板、输入绑定和运行行为见 [请求接管规则](README.md#二请求接管规则)、[当前工作流](README.md#三当前工作流)、[输入与节点绑定](README.md#四输入与节点绑定)及[启动与运行边界](README.md#五启动与运行边界)，此处不复制完整功能说明。Windows、macOS 专属记录见各自分册。

### 真实生成、图片工具与客户端链路

本主题按能力归并真实生成、直接代理/ComfyUI 生成与相关模拟回归；只有具备真实 ComfyUI、云端或客户端证据的项目才记为真实生成，模拟回归与静态核对单独注明，不替代真实生成结论。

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
- 2026-12-16，通过隔离代理（临时配置 `config.comfyui-verify.yaml`，端口 `8790`，`tela.enabled=false`，ComfyUI `base_urls` 用生产真实地址、存储用绝对路径隔离）直接提交一张标准 H3 Image T2I：任务 `comfy_3e1b5ce8e6344818b1d5c92416e78893` 轮询分配到 `http://10.203.3.52:8000`，ComfyUI prompt `f5eaea35-bc00-4354-961c-e003233111b3`。三实例启动预检均 `passed`、各 17 个工作流兼容；阶段耗时 prepare 93ms → submit 157ms → queue_execute 33828ms → output_download 375ms；输出为 1376×768 PNG、1,453,367 字节，代理 HTTP 下载后 Pillow 校验完整。样本为 1K、16:9、合成提示词，未通过 Design 发起；不代表画质分布、其他尺寸/比例、并发分配或长稳结论。证据见 `docs/assets/evidence/comfyui-real-20261216/`。
- 同日复核"ComfyUI 连不上"的疑问：生产配置指向的三台 `10.203.3.52:8000/8001/8002` 实测均在线（ping 通、端口返回 200、ComfyUI 0.48.0、`/system_stats` 正常），本机未安装 ComfyUI；此前 tela 隔离验收中三台不可达是把 `base_urls` 改指向本机 `18000-18002` 以迫使任务走 tela 兜底所致，并非服务故障。该次隔离配置因放在证据目录深处、模板路径按 `config_path.parent` 解析而预检全失败，改置项目根后三台预检恢复 `passed`。

#### 首末帧与参考视频单一业务模板（2026-12-19）

- 2026-12-19，使用生产 `WorkflowManager` 渲染并通过 ComfyUI 直连 `http://10.203.3.52:8000` 真实提交两个新建单一业务模板，未经过 Design、未改生产实例队列：
  - 首末帧：payload 同时带 `first_frame_image`、`last_frame_image`（脚本生成的 64×64 合成 PNG），选中 `workflows/api_video_minimax_h3_i2v_first_last.json`（27 节点），prompt `3f6d3280-cea4-4b42-ad87-1ca6128118ad`；history 绑定确认 `105:104` 的 `first_frame=[114,0]`、`last_frame=[140,0]`，输出 MP4 为 1024×1024、24 fps、73 帧。
  - 参考视频：payload 带 2 个 `reference_videos`（同一份 ffmpeg 合成的 4 秒带音轨 MP4 的 data URL），`auto` 分流选中 `workflows/api_video_minimax_h3_r2v_video.json`（28 节点），prompt `885525f8-060f-48b1-b1e1-0eaf31d58019`；history 绑定确认 `136` 的 `ref_videos.ref_video_0/1=[210/211,0]`、`ref_video_audios.ref_video_audio_0/1=[210/211,1]`，未使用的第 3 组 `202`/`212` 及对应绑定已从渲染工作流中静态裁剪，输出 MP4 为 1376×768、24 fps、73 帧。
- 两个用例均为 768P、3 秒、合成素材、单样本，只说明模板可执行、节点与绑定在真实服务上成立；不代表画质、真实视频语义、3 路上限、其他时长/比例或并发结论。模拟渲染、容量与模式选择回归见 `tests/test_proxy_state.py`。

#### SeedVR2 直接代理真实放大（2026-12-12）

- 权重部署后，对 `8000`、`8001`、`8002` 复查 `/object_info`：`UNETLoader` 与 `VAELoader` 均列出 `seedvr2_3b_int8_convrot.safetensors` 和 `seedvr2_ema_vae_fp16.safetensors`，所需 SeedVR2 与 `ResizeImageMaskNode` 节点均存在。使用代表性 enhance payload 调用 `WorkflowManager.spec_for()` 和 `compatibility_errors()`，三个实例均无兼容性错误；提交前各实例队列的 running、pending 均为 0。预检本身不计为真实生成。
- 使用临时配置、临时 SQLite 和端口 `18787` 启动生产 `src/proxy.py`，通过临时 HTTP 素材服务提交新绘制的 `1344×768` PNG。`POST /api/v2/image/enhance/generate` 同时携带 `2688×1536` 目标宽高和 `multiple=2`，按当前优先级实际验证目标宽高分支。任务 `comfy_c9c387b8259c4193a0112a7d6afcf013` 固定到 `http://10.203.3.52:8000` 并成功，ComfyUI prompt 为 `4eacba86-057d-4abd-926a-d13c0cc7d20c`；任务创建后轮询至成功约 `12.062` 秒。
- 对应 history 确认两个权重名，以及 `resize_type=scale dimensions`、`width=2688`、`height=1536`。代理下载的 `docs/assets/evidence/seedvr2-validation-20261212/seedvr2_enhance_comfy_c9c387b8259c4193a0112a7d6afcf013.png` 为 `2688×1536`、RGBA、2,327,502 字节，SHA-256 为 `c6b0871a5192f71874509431aa6e30bc3faa85d91b90a4938a614014fae23711`，Pillow 校验及重新打开均通过；任务、实例、耗时和 history 摘要仅记录在本节正文，证据目录只归档输出 PNG，未单独保存 JSON。

  ![SeedVR2 放大输出 2688×1536](docs/assets/evidence/seedvr2-validation-20261212/seedvr2_enhance_comfy_c9c387b8259c4193a0112a7d6afcf013.png)

- 输入是程序绘制的简单测试图，未做真实照片画质评价。该轮未在 Design GUI 中操作，验收范围以直接代理、生产模板渲染和模拟回归为准，也不覆盖 `multiple` 倍数分支、4K/8K、显存峰值、长稳、另外两个实例的实际执行或其他目标尺寸。

#### BiRefNet V2 直接 ComfyUI 抠图（2026-12-12）

- 已校验并上传 `birefnet_v2_dis5k_bf16.safetensors`，本地及官方 HF API SHA-256 为 `173c6334faa6e6622a08fbc7ecc69187ccf797323006be9cd51aae31d85a18e1`，624,812,706 字节。共享模型目录中的实际 loader 文件名为 `dd1b2aa11350f0294100c9cac371b2f6f9c7026ad2b40a445c1a19febdc25a1c.safetensors`；`8000`、`8001`、`8002` 的 `/models/background_removal` 和 `LoadBackgroundRemovalModel` 选项均可见。可见性不等于真实执行。
- 在 `8000` 队列为空时直接调用 ComfyUI `/prompt`，输入为远端已有 `coastal_smiling_woman.png`，`RemoveBackground.resolution=1024`。首次 prompt `2ee0c9f6-fc3d-4c3e-a078-f390fe0c969b` 成功，执行起止时间戳差为 4.592 秒；按官方模板在 `JoinImageWithAlpha` 前加入 `InvertMask` 后，修正 prompt `3cff90f2-0dc2-42e4-bbd8-7d0b091c9ce4` 成功。第二次复用了相同的模型与 mask 节点缓存，不把其约 0.272 秒执行段记为一次完整推理耗时。
- 最终下载的 `birefnet-v2-cutout-correct_00001_.png` 为 `1024×1024` RGBA、1,539,212 字节，SHA-256 为 `6c665ccb7b3e3c4db5cf2f6cba993a8a73cab8e066609e6bc606314a5db6278c`。alpha 范围为 `0..254`，背景采样点为 0、人物主体采样点为 254，目视检查人物边缘和透明背景正常；mask 也已输出并检查。首次未反相的接线产生“人物透明、背景不透明”的错误 alpha，不能作为可用 cutout。
- 本次仅覆盖 `8000` 的一张人物照片和直接 ComfyUI API；`8001`、`8002` 只核验文件与 loader 可见。未评估发丝、透明物体、多主体、复杂背景、批量、并发、长稳和质量分布，也该次直接 API 验证本身未修改代理路由、`config.yaml` 或生产工作流；后续代理接入与直接代理证据见下文，本次直接 ComfyUI 记录以直接 API 与生产模板为准，GUI 交互不作为验收门槛。当前路由以 [README](README.md#21-minimax-design-图片工具路由) 为准。

#### Qwen-Image-Layered 直接 ComfyUI 图层拆分（2026-12-12）

- 已上传并校验 `qwen_image_layered_fp8mixed.safetensors`：20,533,591,821 字节，官方 SHA-256 `e68c406b1bc08c97382a46dce6ed46699bc18a0f50422d97952ee4e8b63ad50a`；assets asset ID 为 `2f68acee-162b-42bd-a5f8-50e63f04bf93`，共享目录 loader 名为 `042891f27e1dd9f6e496f4568c34b859e2c05396b818b703a6fdb8aff25716a1.safetensors`。Qwen layered VAE 的 loader 名为 `da11b935e19ef9fceb8a59e4bb5956ea78198bd21921041b4eb7e3ecf99261f2.safetensors`，原始文件 SHA-256 为 `c5320595fc61859ccdd0282184208f7b781c983b8ce4c6bc3e7723a807d3d28d`。文本编码器复用三台已有的 `qwen_2.5_vl_7b_fp8_scaled.safetensors`，未重复上传。
- `8000`、`8001`、`8002` 均已列出 Qwen 主模型，UNETLoader/VAELoader 选项可见，所需 Qwen、ReferenceLatent、LatentCut/LatentCutToBatch 等节点均存在。提交前除故意使用不存在的主模型占位值外，其余节点参数通过 `/prompt` 校验；该预期 HTTP 400 不计为生成。
- 在 `8000` 队列为空时提交直接 API 工作流，prompt ID `55819483-3de0-4de3-9306-bc5fa4825529`，输入 `coastal_smiling_woman.png` 并缩至最长边 640，`layers=2`、`batch_size=1`、seed `20261212`、**4 steps**、CFG 2.5、`euler`/`simple`、denoise 1。history 状态为 success，执行起止时间戳差约 29.677 秒；该数值只是首次单任务记录，不是稳定耗时、并发能力或显存峰值结论。
- 节点 `21` 输出 1 张完整图，节点 `17` 输出 2 张图层，共 3 张，均在 ComfyUI 输出目录 `deployment-check/` 且为 `640×640` RGBA。完整图 alpha 为 `244..255`；`qwen-layered-layers_00001_.png` 是补全人物原区域后的背景层，alpha 为 `252..255`，基本不透明；`qwen-layered-layers_00002_.png` 是人物层，alpha 为 `0..255`，按 `<10` 与 `>245` 阈值统计的全透明像素为 75.531%、不透明像素为 18.829%，其余为半透明边缘。目视检查背景层、人物层和完整图对应关系成立。三个输出 SHA-256 依次为 `f83fbf9b7787c83a76d48a375bfcf256a88f79bd8ba5b6e218ba7e61e98b3175`（full）、`c5d0843ca60012c92e7a347831b18ee907d459e296edbd751c822bef6e0b00f5`（layer 1）、`f2885b44b25a324368baec854c645dc9cf68f5bbe0a4ac17247e2123dd82c757`（layer 2）。
- 本次只覆盖 `8000`、一张照片、`layers=2` 和 4-step 冒烟参数，**不是官方 20-step 或生产默认参数的画质验收**，也未验证 `layers>2`、非方形/其他尺寸、复杂多主体、文字/透明物体、图层顺序稳定性、另外两个实例的真实执行、显存峰值、长稳、并发和批量。该次直接 API 验证本身未修改代理路由、`config.yaml` 或生产工作流，也未转换 Design 图层响应；后续 20-step 生产模板、响应转换和直接代理证据见下文，本记录以直接 API 与生产模板为准，GUI 交互不作为验收门槛。当前路由以 [README](README.md#21-minimax-design-图片工具路由) 为准。

#### BiRefNet 与 Qwen Layered 直接代理接入（2026-12-12）

- 在三台实例队列均为 0 时，使用临时 SQLite、临时输出目录和端口 `8799` 启动生产代理；两个请求均以同一张人物照片的 data URL 提交。`WorkflowManager.spec_for()` 能选择两个新 provider，真实配置渲染通过，三台实例对当时全部 14 个工作流的只读兼容性预检通过；预检不计为真实生成。
- 去背景任务 `comfy_0300122b6c5a498eabc97457dc535c00` 固定到 `8000`，prompt `9eb1fdbb-0e56-49a2-bfee-f7b23c0c47ce` 成功。V2 提交和任务查询均返回本地身份，下载文件 `comfy_file_3eb9ab1944484ed789422416bed1bcd3` 为 `1024×1024`、PNG color type 6（RGBA）；从 POST 到输出下载约 6.2 秒，文件 GET 返回 200。
- 图层任务 `comfy_4baf80ad79644254bca0eeb137462863` 固定到 `8001`，prompt `a3a1f733-2039-4cc2-9dc0-b0a03e443e54` 成功，使用生产 20-step 参数。从 POST 到三张输出全部下载约 40.4 秒，history 执行段约 38.172 秒；完整图文件为 `comfy_file_3212d7add53f4ce9be14f8409f3ae260`，两个图层依次为 `comfy_file_b98a2a3d88dc400e9b6c55ed7de9cf12`、`comfy_file_10b4590ca2d94f79989b528abf225ebc`。HTTP 响应只含 1 个 `base_image_url` 和 2 个 layers，`z_index=[0,1]`，`size` 与 `bounding_box` 为空字符串；三个下载文件均为 `640×640` RGBA，人工查看完整图、背景层和人物层的对应关系成立。
- 首次真实脚本在响应后关闭代理时暴露同步路由的 `BackgroundTasks` 被再次执行：同一任务二次进入 `process_task()` 并尝试提交，最终被 `mark_running()` 的 prompt 绑定检查阻断。共享等待函数随后改为接管并清空原任务列表，使路由内执行过的任务不会由 Starlette 在响应后重跑；新增 `test_sync_image_background_tasks_only_run_once`。修复后上述去背景和图层完整复测均未再出现二次上传、提交或 `mark_running` 异常，正常关闭。该修复同时作用于共用同步等待的 Nano Banana 扩图路由，但未因此取得 Nano 真实 GPU 验收。
- 这两次只覆盖一张人物照片、去背景 `8000`、图层 `8001`、最长边 640、固定 2 层及单次执行；不覆盖图层前后景顺序和尺寸框等价、`layers>2`、其他主体与尺寸、另外实例的真实执行、并发、长稳、显存、耗时分布或云端画质等价。当前协议和兜底规则见 [README](README.md#21-minimax-design-图片工具路由)。

#### 图片云端边界

- 2026-11-29，`seedream-5-layer-decompose`、`seedream-layer-decompose-small` 的大小写/下划线归一化云端透传测试通过；未提交真实云端图层拆分任务，此项仅为路由与模拟透传证据。

#### Music-3.0 与云端音频

- 2026-11-30 至 2026-12-01，官方模板 `_ref_官方模板/Music3/API/api_audio_minimax_music_3.json` 保持未修改，SHA-256 为 `AC6DC98581058CA1FB2D23CEA736BA9907DA233F506641B3147DD4D82B451930`；三个实例的真实 `/object_info` 预检均识别所需节点、模型及 `SaveAudioAdvanced`。预检不作为生成验收，当前接管范围见[音乐生成](README.md#22-music-30-音乐生成)。
- **直接 API 真实生成**：器乐任务 `comfy_ea0d7efc60004611a3f807157a67bfe1` 在 `8000` 执行，history 确认 caption、器乐空歌词、固定 seed 及共享 seed 链接；`generated_files/comfy_file_23142bc7bfe4428f945122fac261006f.mp3` 为 44.1 kHz 双声道、约 128 kb/s、26.522 秒，完整解码通过。带歌词女声任务 `comfy_6c6c88e05fb6492796f5295623124af9` 在 `8001` 执行，history 包含中文女声 caption 和完整歌词；MP3 为 44.1 kHz 双声道、54.950023 秒，完整解码通过。后者未做听感、唱词或转写质量验收，两项均不是 Design GUI 验收。
- **Design 器乐失败修复后通过**：真实 GUI 任务 `comfy_1cdb3e315b9640a6a4afda845fcc6fdf` 已在 `8001` 生成，但代理最初返回相对 `audio_url`，Design 记录 `Invalid download URL` 并停留“生成中”。`query_music_task()` 改为返回基于 `server.public_base_url` 的完整地址后，真实 Tk 控制台重启代理，Design 自动重试原 `provider_task_id`，未再次提交 ComfyUI；Design 任务 `tsk_596744c991b2` 最终 `completed`，画布出现目标音乐节点，播放进度推进且可暂停。`generated_files/comfy_file_680d26f358ce416b912d5b6a844cb57b.mp3` 与 Design 项目文件大小、SHA-256 一致，`MediaPrepare` 记录为 MP3 直通。
- **Design 人声链路与歌词绑定通过**：任务 `tsk_f789f624becb` 为 `completed`，代理任务 `comfy_cfe49d6744774565af005840688a3c4c` 在 `8002` 成功；history 的 caption 与项目提示词/四句中文歌词一致。文件在初读与收尾复读间由 749,944 变为 932,317 字节，原因未确定，以最终 `generated_files/comfy_file_794f74c6858e4d10851da756923f2bda.mp3` 为准：29.918912 秒、44.1 kHz 双声道，完整解码通过且非静音。人声清晰度和实际唱词仍未人工听辨或转写验收；上述结论仅覆盖歌词绑定、真实生成及媒体有效性。
- **2026-12-18 Windows 直接代理 API 回归**：三实例 `17` 个工作流预检全部 `passed`（含 `audio:default.music`）。器乐任务 `comfy_4f11eb702f4240cdbd782e59bc91d139` 在 `8000` 执行，history 的 `37:13` 节点 caption 35 字符、`lyrics` 为空、`37:38` seed 为固定数值，输出 `comfy_file_66721680cfaf4d30a238471e40c7e398` 为 59.988753 秒、44.1 kHz 双声道 MP3，完整解码通过。带歌词人声任务 `comfy_e65ced10d1864373b3efdfab2e0e78d3` 在 `8001` 执行，history 确认 71 字符中文歌词写入 `lyrics`，输出 `comfy_file_197410294f7b401a852f22c8e8696cf8` 为 29.953741 秒、44.1 kHz 双声道 MP3，完整解码通过。两条查询均返回完整绝对 `audio_url` 且经 `/__proxy/files/` 下载成功；本轮未做人工听感、唱词转写或 Design GUI 验收，也不覆盖时长/seed 自定义、并发、其他实例与长稳。
- 2026-12-01 另完成三项真实 Design 云端音频，均完整解码通过，但未做人工听感、音色自然度或转写质量验收：

| 服务 | 客户端 / 云端任务 | 实际输出 |
| --- | --- | --- |
| Eleven Music V2 | — / `nyJpy3OVOP9a` | MP3，48 kHz 双声道，20.040000 秒 |
| Speech-2.8-HD | `tsk_d350b179a645` / `xymp8dpZEngw` | MP3，32 kHz 单声道，5.537969 秒；字幕首段与输入一致并含逐词时间戳 |
| Seed Audio 1.0 | `tsk_345f3935ba13` / `aRVpxa7J7xoZ` | 经 `/api/v2/audio/tts` 输出 WAV，PCM s16le、24 kHz 双声道、7.680000 秒 |

#### H3 R2V 参考音频与多参考输入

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
- 任务刚完成时，逐项 `/history/{prompt_id}` 曾出现 30 秒超时或 `502 Bad Gateway`，不能据此判断槽位或把已成功任务改写为生成失败；后续三实例全量 `/history` 均为 200，五个 prompt 均存在，节点 `136` 的逐槽 `LoadImage`/`LoadAudio` 类型、数量和顺序断言通过，图片与音频交叉引用为 0，history 绑定由此补齐。参考音色相似度及 `<Picture N>` / `<Audio N>` 语义当时未做模型质量验收；2026-12-13 补充单样本参考音频 A/B，见下。本节验收范围为直接代理 API；Design GUI、`asset://`、参考视频及配对音轨不属于这组已验证输入。
- 2026-12-13，验证「云端音色生成 → 本地 R2V 参考音频」链路：在 Windows Design 4.0.22 音频生成面板用 Speech-2.8-HD、音色“温柔女教师”、42 字文本生成 8.01 秒 MP3（项目资产 `ver_54c275da472d.mp3`，131,677 字节），再经直接代理 API 以 `reference_audios` data URL 提交同一参考图的两条 R2V（4 秒、16:9、768P）：无音频基线 `comfy_ee0c28377df640a3a90723ca9b9889f1`（`8000`，prompt `07c03c41-6156-46db-8557-c5b1d2d2a43a`）和带参考音频 `comfy_77d295bc83a4408f91475dbc39f97d3c`（`8001`，prompt `8bad868b-9bd8-4432-a493-1b8e71a4a6e6`），均 `success`，从提交到成功约 377 / 345 秒，含排队等待。
- `8001` 的 history 确认 `147 LoadAudio`（`38a995ccbaad48a5a57de7adbacfd08e_audio.mp3`）连接到 `136 MiniMaxH3ReferenceToVideo` 的 `ref_audios.ref_audio_0`，真实任务中的音频槽绑定成立。两条输出均为 1376×768、24 fps、4.46 秒、H.264 + AAC 32 kHz 双声道。
- 音频特征对比（16 kHz 单声道，`f0` 为自相关中位数）：参考音频 `197.5 Hz / 质心 1293.7 / RMS 0.0849`，带参考音频输出 `195.1 / 1334.6 / 0.0858`，无音频基线 `213.3 / 1677.4 / 0.0341`；带参考音频在三项上都更接近参考。两组输出与参考的波形相关系数接近 0（-0.006 / -0.023），说明是条件生成而非原音复制。第 2 秒整帧中基线基本闭嘴，带音频输出张口说话；帧序对比显示说话表情更连续。

  ![R2V 参考音频 A/B 帧序对比](docs/assets/evidence/voice-r2v-20261213/frames-compare.png)
  ![第 2 秒整帧对比：上为无音频基线，下为带参考音频](docs/assets/evidence/voice-r2v-20261213/t2-full-compare.png)

- 证据文件：`docs/assets/evidence/voice-r2v-20261213/` 保存帧序对比、整帧对比和音频指标；两条 4.46 秒 MP4 留在 `generated_files/voice-r2v-20261213/`（开发期临时目录）。该验证是单 seed、单提示词、单张参考图和单段音色的 A/B，未做听感主观评分、口型与音素级对齐、跨音色/性别/语种分布、参考音频长度超过视频时长时的截断行为；TTS 本身仍由官方云端生成，代理没有本地 TTS 接管。
- 一次 health 缓存曾显示 `8000` 预检 `failed`，但独立请求 `8000/object_info/LoadAudio` 返回 200；health 不主动刷新预检缓存，该状态不等于节点缺失，也不推翻任务生成时的预检。真实生成覆盖 0–3 路音频及 1 图、9 图组合，未逐一覆盖 3–8 图。

#### 重打光 Vibe H3 回退自动化回归（2026-12-12）

- 在 Windows 开发环境执行 `.\.venv\Scripts\python.exe scripts\check_quality.py`：Ruff 通过，全量 **484 项测试通过**。新增或扩展的回归覆盖重打光默认值与参数校验、`45°` 角度字符串原样进入提示词、提交/查询处理器及 `relight_image_v4`、开关覆盖与关闭后的云端转发、SQLite `vibe_dag_id` 迁移和重开持久化、桌面设置/QML 双向同步，以及真实 `config.yaml` 下 H3 Image Edit 节点 `43`、`45`、`100` 的提示词和双参考图渲染。
- 这些测试使用模拟任务、Fake ComfyUI、临时 SQLite 配置及 offscreen QML；生产模板渲染测试会调用真实 `WorkflowManager` 和主配置，但不提交 GPU。按[验收口径](AGENTS.md#25-验收口径)，它们可支撑对应链路验收，但不代表真实 GPU 生成或官方云端返回。当前默认 Qwen-2509 引擎及后续抽样以 [README](README.md#重打光-vibe-dag) 和 [Windows 分册](VERIFICATION-WINDOWS.md)为准。

#### Storyboard 单张多格模拟回归与真实抽样（2026-12-13）

- 当前实现为默认接管、单次 H3 Image 生成并直接返回整图；合法网格为 `1–5` 行、`1–5` 列且总格数至少 2。`tests/test_storyboard_dag.py` 覆盖分辨率与整图比例映射（含 3×2、5×1、1×5）、九格分配与溢出合并、参数校验、生产模板绑定及单次提交/等待/上传。当前规则见 [README](README.md#storyboard-vibe-dag实验性)。
- 真实抽样覆盖 `2×2@1K`、`3×3@2K`、`4×4@2K/4K` 和 `5×5@4K`。样本得到目标行列、白色分隔、同一角色与场景，九格与二十五格按句顺序推进；4×4@4K 单格细节优于 2K。早期弱措辞曾使 4×4、5×5 退回 2×2 排版，强化“精确 N 行 M 列、共 K 个等大画格”后成功；句子少于格数时尾部仍可能重复相似构图，因此建议故事句数与格数接近。
- 这些是单轮、少量样本的质量观察，不证明多种子稳定性、非方格与极端宽高比的真实生成效果或跨镜一致性。`2×2`–`5×5` 只是抽样范围，不是请求支持范围。

#### 360 全景本地接管：安装、模拟回归与真实渲染（2026-12-13）

- 在 Windows 工作树执行 `.\.venv\Scripts\python.exe scripts\check_quality.py`：Ruff 通过，全量 **545 项测试通过**。新增 `tests/test_image_panorama.py` 覆盖 2:1 尺寸解析、全景提示词识别、方形参考图居中投影到纯绿画布、已 2:1 参考图铺满无绿边、payload 移除 `image_paths` 并写入 `reference_images`；`tests/test_proxy_state.py` 覆盖 `openai` 全景路由的云端兜底、开关关闭转发、带参考图选择 `image.panorama.edit` 并写入 2:1 目标宽高、无参考图保留原提示词、非 data URL 参考图返回 `panorama_reference_unsupported`，以及生产 `config.yaml` 下两条模板的渲染（绿色画布绑定、LoRA 模板 25 steps、H3 T2I 写入 2880×1440 并移除 `ResolutionSelector`）。
- 安装与预检：从 ModelScope `Comfy-Org/Qwen-Image-2.1` 与 `nomadoor/qwen-image-2.1-360-panorama-outpaint-lora` 下载到 ComfyUI 主机共享目录 `C:\Users\Lenovo\ComfyUI-Shared\models`，五个文件字节数与 HuggingFace LFS `oid` 的 SHA-256 全部一致：`qwen_image_2.1_int8_convrot.safetensors`（7,256,783,064 字节）、`qwen3vl_8b_int8_convrot.safetensors`（9,350,798,360）、`qwen3.5_9b_qwen_image_2.1_pe_i2i.int8_convrot.safetensors`（9,471,072,252，官方提示词增强用，代理未使用）、`qwen_image_2.1_vae_bf16.safetensors`（675,509,688）和 `qwen_image_2_1_360_panorama_outpaint_lora_v0_1.safetensors`（159,435,984）。`8000`/`8001`/`8002` 的 `/api/models/*` 均列出对应文件；用真实 `/object_info` 调用 `compatibility_errors()` 对 `image.panorama.edit` 三个实例均为 0 错误。
- 真实照片验证（2026-12-13，`8000`）：取 Design 全景捕获中的真实参考图（2560×1440，2×2 室内拼图），并裁出左上单张室内照片（1280×720）分别跑生产模板。单张照片输出 2880×1440，参考落位区与原图的灰度相关系数为 0.55，同尺寸左侧对照区为 -0.16；画面中床、窗、书桌、椅子、门和踢脚线位置基本一致，视角对应通过。2×2 拼图样本相关系数 0.19，保留较差。左右接缝：单张照片环绕接缝相邻列平均色差 5.3，普通相邻列 1.3；放大后可见地砖点阵与踢脚线在接缝处错位。拼图样本为 8.5 / 2.5。结论：视角对应基本达标，生成阶段的左右无缝未达标，接缝由下一条的后处理修复。过程中发现 `TextEncodeQwenImage21` 的 autogrow 图片输入在当前 API 格式下未被识别，参考图实际不参与生成（品红测试卡输出无品红），改用 `TextEncodeQwenImageEditPlus` + `VAEEncode` 后参考图生效（品红测试卡出现同色条纹结构）。验证图保存在 `generated_files/panorama-verification-20261213/`。
- 2026-12-13 镜像混合接缝后处理：`image_panorama.blend_panorama_seam()` / `blend_panorama_seam_bytes()` 按输出宽度 4%（钳制 8–160 px）取左右条带，各自与对侧镜像按余弦权重（接缝列 1、带宽内侧 0）向两者均值混合。代理在 `_wait_and_complete` 中只对 `kind=image` 且 provider 为 `openai`（即本地全景）的下载输出执行，正常提交、提交对账和重启恢复三条路径一致；单张处理失败只记警告并保留原文件。模拟回归：`tests/test_image_panorama.py` 5 项覆盖带宽钳制、首末列完全一致、邻列趋同、带宽外像素不变及 PNG/RGBA 往返；`tests/test_proxy_state.py::test_panorama_output_is_seam_blended` 走真实 `process_task` 与生产模板渲染，断言 Fake 输出入库前首末列一致。`.\.venv\Scripts\python.exe scripts\check_quality.py` 通过，Ruff 通过，`Ran 551 tests`、`OK`。真实输出离线复验：对同日单张室内照片的 2880×1440 输出应用同一函数（带宽 115 px），环绕接缝相邻列平均色差 5.26 → 0.00，普通相邻列均值 1.15 不变，左右带宽外逐像素最大差为 0；产物 `single-photo-360-result-seam-blended.png` 与环绕对比 `single-photo-wrap-seam-compare.png` 保存在 `generated_files/panorama-verification-20261213/`。该步骤只保证环绕接缝处像素连续，接缝带内是两段镜像内容的均值，可能出现重影；不修复生成阶段的结构错误，也不保证主体一致性。
- 2026-12-13 H3 无参考图 2:1 分支真实冒烟与后处理整链复验（Windows 源代理，临时用户配置开启 `desktop.panorama_local`，端口 `18788`）：请求 `POST /api/v2/image/openai/generate`，`model=gpt-image-2`、`size=2880x1440`、`n=1`、无 `image_paths`，提示词含 `360-degree equirectangular panorama`。任务 `comfy_7a821399a76b4c5896dd11b6793fa64f` 固定到 `http://10.203.3.52:8000`，ComfyUI prompt `4f02eec7-7524-4f0d-a648-d1b4f7fbf161`，从提交到任务成功约 51 秒；history 中节点 `23:5` latent 为 `width=2880`、`height=1440`，提示词原文写入 `23:24`。代理下载的 `h3-t2i-360-result.png` 为 2880×1440、7,834,627 字节；同文件第 0 列与第 W-1 列平均色差 0.00，普通相邻列均值 9.15，说明下载后的镜像混合在真实任务链路中生效（真实生成不会自然出现完全相同的首末列）。目视画面为海边长廊全景，左右边缘的棕榈树与白色建筑延续自然，未见硬接缝。该结果覆盖 H3 备选分支的宽高映射与后处理整链，不代表无参考图全景的画质分布、天顶/天底质量、其他提示词或另外两个实例的实际执行。证据保存在 `generated_files/panorama-verification-20261213/`。

#### 图层拆分开关与桌面布局回归（2026-12-13）

- 第十个开关“图层拆分”（`desktop.layer_local`，默认 `true`）已接入：`/api/v1/image/seedream/layer-decompose` 在白名单校验后检查开关，关闭时带 `layer_local_disabled` 原因转发云端且不创建本地任务。`DesktopSettings` 读写与非法类型拒绝、controller 属性与信号、offscreen QML 宽窗 10 列一行与窄窗 3 列分行、`focusTakeover` 和草稿双向同步均有测试覆盖。对应测试包括 `test_layer_decompose_takeover_switch_defaults_on_and_forwards_when_off`；当时全量 `scripts/check_quality.py` 为 `Ran 556 tests`、`OK`、Ruff 通过。

#### tela 桌面设置与滚动布局回归（2026-12-14）

- 桌面设置新增 tela 总开关、普通参考图编辑开关、多行服务地址和模型标识。`test_desktop_services` 覆盖默认值、YAML 往返、URL 规范化/非法值、空模型与 `null`、无效配置修复及 `api_key` 等高级键保留；`test_desktop_qt` 覆盖属性通知、加载保存、真实鼠标点击和草稿同步；`test_desktop_state` 覆盖四个 tela 字段各自要求重启代理，而十项接管开关的即时语义不变。
- 在 Windows 工作树执行 `$env:QT_QPA_PLATFORM='offscreen'; .\.venv\Scripts\python.exe scripts\check_quality.py`：Ruff 通过，`Ran 598 tests`、`OK`。QML 布局回归确认默认 `1120×900` 内容区需要滚动，`1120×1200` 可完整显示档案目录折叠且无导入预览的常规内容，高度 600 时仍需滚动。
- 以上为配置和 offscreen QML 模拟回归，不代表真实 tela GPU 生成、Design 客户端端到端操作或 macOS 原生窗口验收。当前设置规则见 [README](README.md#可选-tela-图片与-h3-视频执行器仅总开关控制)，接入设计见 [能力调研及代理对照](docs/topic-minimax-design-capability.md#45-代理接入设计)。

#### tela 节点健康与负载展示回归（2026-12-14）

- 新增 `ProxyTelaTests.test_health_reports_cached_tela_nodes_without_network` 和 `ConsoleStateTests.test_show_health_formats_tela_nodes`，覆盖通过、失败、未知、活动占用、禁用、旧健康响应缺省及健康接口零 tela 预检调用；原有 ComfyUI 指标展示回归同时通过。
- 在 Windows 执行 `$env:QT_QPA_PLATFORM='offscreen'; .\.venv\Scripts\python.exe scripts\check_quality.py`：Ruff 通过，全量 **600** 个单元测试通过。未发起真实 tela/ComfyUI 生成或 Design 客户端请求。
- 该证据只覆盖内存快照和桌面文本状态；缓存 `unknown` 不代表离线，活动数只反映本代理已占用的图片节点任务，不等同于引擎全部 GPU 负载。当前字段和显示边界见 [README 任务与产物](README.md#52-任务与产物)。

#### 六类图片工具补充回归与实例抽样（2026-12-13）

- 在 Windows 工作树执行 `$env:PYTHONPATH='src;tests'; .\.venv\Scripts\python.exe -m unittest test_image_erase test_image_outpaint test_image_panorama test_proxy_state`：`Ran 241 tests in 22.199s`，结果 `OK`。覆盖重绘/擦除、扩图、高清、去背景、图层和全景的路由白名单、开关与云端边界、生产配置渲染、mask/几何/接缝处理及同步响应转换；模拟结果不代表真实 GPU、Design GUI 或官方云端验收。
- 扩图另执行 8 项合成几何矩阵：普通居中、0.75 缩放、JPEG 取整、JPEG 左上角位移、透明 PNG、边角大位移、近白内容拒绝和错图拒绝均通过。JPEG 取整项允许最大 4 px 或 1% 的尺寸误差，因为该恢复结果只用于判断扩展方向；本矩阵不覆盖扩图生成质量或 Design 真实请求。
- 使用临时配置、SQLite、输出目录和端口 `18891` 启动当前源码代理，官方云端指向不可用的本地地址以防误透传，每个用例只保留一个目标 ComfyUI。以下成功样本均经过真实 HTTP 路由、素材上传、ComfyUI 执行、history 状态核对和下载文件 Pillow 校验；未请求真实官方云端，也未操作 Design GUI。
- 高清 `multiple=2` 固定 `8001`：任务 `comfy_7bbb447412654bab8007d4736be943f2`，prompt `59376ad5-af0c-46b6-95e2-e4c044351032`，约 10.172 秒成功。640×360 JPEG 输入输出为 1280×720 RGBA、1,264,915 字节；history 节点 `57` 为 `scale by multiplier`、`resize_type.multiplier=2.0`，确认覆盖倍数分支而非目标宽高优先分支。
- 去背景固定 `8002`：任务 `comfy_2f5ac8b87f534080805a313e2ed456a2`，prompt `28d9c6e9-8197-48ea-a827-a5987c4e9ec0`，约 10.125 秒成功。1280×720 房间 JPEG 输入输出为同尺寸 RGBA、920,977 字节；该样本只证明链路与文件格式，不评价主体抠图质量。
- 三层图层拆分固定 `8002`：任务 `comfy_f66c7bb5b93846aaba69a4385ad45d32`，prompt `a474270a-0210-4249-961a-7e783cdacb9d`，约 75.656 秒成功。640×640 PNG 输入得到 1 个 `base_image_url` 和 3 个 layers（`z_index=0..2`），共 4 个 640×640 RGBA 文件；history 节点 `12.inputs.layers=3`。
- 单框擦除 JPEG 输入固定 `8002`：任务 `comfy_92d5b2064cc34414abad19946d8b3062`，prompt `fd88a111-1c40-4244-b0fe-282729e18b23`，约 42.141 秒成功。1280×720 输入输出为同尺寸 RGB、852,793 字节，下载与 Pillow 校验通过；该单次样本不推断擦除成功率或复杂纹理质量。
- 有参考图全景固定 `8001`：任务 `comfy_d8d2851125a74901a03724bc919aedae`，prompt `fa435d73-2751-4087-aa0c-7f441e943f27`，约 44.25 秒成功。请求 `2048x1024`，代理将参考图投影到绿色画布并改写为补全提示词，最终输出 2048×1024 RGBA、2,292,242 字节；目视未见残留绿区，但不据此认定全景几何、天顶/天底或环绕结构合格。
- 以上均为单图、单次执行样本，不覆盖并发、长稳、显存峰值、耗时分布和跨图片质量；各能力剩余边界以上文“未验证”为准。

### 网关多版本兼容与客户端启动/恢复

#### 多版本档案层自动化回归（2026-12-08）

> 以下 2026-12-08 各节为同一轮迭代的自动化回归，共享边界：Windows 分支在 macOS 上以临时目录和模拟平台接口执行；Qt 用例使用 offscreen/software 后端；各轮均未重建安装包，也未对真实 Design 执行补丁、启动或恢复。当前行为统一以 [README 第 5.1 节](README.md#51-桌面应用与源码入口)为准，不再逐节重复。

- 新增 `tests/test_gateway_profiles.py` 共 10 项测试，并更新 Windows/macOS 网关适配器测试使用临时本地档案。覆盖 5 条迁移内置记录、哈希规范化、严格字段/类型/schema 校验、危险版本字段、未知转换器、重复自然键、同 Build 多原始哈希、显式内置覆盖、损坏或冲突本地文件只禁用本地条目、补丁哈希歧义，以及导入新增/更新/覆盖/移除覆盖/重复项、确认要求、原子写入、损坏文件显式替换和预览后文件变化阻断提交。
- 在 macOS 使用 `.venv/bin/python scripts/check_quality.py` 实际执行质量门禁：Ruff 报告 `All checks passed!`，`unittest discover -s tests` 共 **302 项全部通过**，退出码为 0。适配器测试中的原始/补丁文件、安装目录和备份均为临时测试夹具，不等于真实客户端验收。
- 本轮未在 Windows 重跑测试，未重建 Windows/macOS 包，未对迁移后的 4.0.18/4.0.19 或同 Build 多哈希变体执行真实 Design 补丁、启动、恢复，也未接入 QML 导入入口或验证按哈希隔离备份。上述后两项限制仅属于该次核验范围，已由同日后续变更实现并记录于下节；真实客户端与安装包限制仍成立。历史真实补丁、启动和生成证据仍只对应上文各节标明的版本、代码基线及环境。

#### 统一网关检测与安全状态自动化回归（2026-12-08）

- 为 macOS/Windows 适配器增加统一文件状态、备份状态和 `--inspect-gateway` JSON 回归，覆盖原版、已补丁、未知 Build、未知文件、安装/版本检查失败、备份 `available`、`missing`、`mismatch`、`invalid`，以及未知哈希不创建备份、恢复身份不匹配/损坏备份被拒绝、原版无备份幂等恢复、操作前 Build 变化阻断、检测 CLI 输出和已补丁客户端在备份缺失时仍可启动。
- 实际执行聚焦命令 `.venv/bin/ruff check src/gateway_common.py src/gateway_profiles.py src/design_gateway.py src/windows_gateway.py tests/test_design_gateway.py tests/test_windows_gateway.py && .venv/bin/python -m unittest discover -s tests -p '*gateway*.py'`：Ruff 通过，网关及档案测试 **50 项全部通过**。随后在 macOS 执行 `.venv/bin/python scripts/check_quality.py`：Ruff 报告 `All checks passed!`，全量 **309 项 unittest 全部通过**，退出码为 0。
- Windows 测试是在 macOS 上使用临时安装目录、模拟版本资源和平台接口执行，不是真实 Windows 客户端验收；该轮检测层核验未重建安装包，未对真实 Design 执行检测、补丁、启动或恢复，也未验证 Worker/QML 状态展示、显示缓存、按原始哈希隔离备份或启动记录层面的升级阻断。后续控制台自动化范围见下一节。

#### 控制台网关状态与操作门禁自动化回归（2026-12-08）

- `ProxyWorker` 的现有刷新流程已接入平台网关检测及显示缓存，`refresh` 命令通过 `force_gateway` 请求强制重检；Controller/QML 已展示版本、Build、文件状态、档案来源、转换器、备份状态和检测详情，并提供“重新检测”入口。无状态、检测失败或 `checking` 均不允许启动；恢复仅允许 `patched_ready + available`，确认恢复时会再次检查。新增回归覆盖缓存签名命中与 mtime 失效、强制刷新序列号、启动/恢复失败关闭、确认期间状态变化、检测错误合成及 QML 详情行和按钮状态。
- 在 macOS 临时 Python 3.12 环境安装 `requirements-dev.txt` 后，实际执行 `python scripts/check_quality.py`：Ruff 报告 `All checks passed!`，`unittest discover -s tests` 共 **311 项全部通过**，退出码为 0。另执行桌面状态、Qt、macOS 网关和 Windows 网关聚焦测试共 **132 项通过**；Qt 部分使用 offscreen/software 平台，只证明 QML 组件创建、绑定、尺寸和自动化交互，不等同于原生窗口视觉或真实鼠标操作验收。
- Windows 检测与状态测试仍在 macOS 上使用临时安装目录、模拟版本资源和平台接口执行，不是真实 Windows 客户端验收。本轮未重建 Windows/macOS 包，未在真实 Design 安装上点击启动、补丁、恢复或重新检测，也未执行真实客户端请求或生成。设置页档案导入、按原始哈希隔离备份和启动记录层面的升级阻断在该轮核验时尚未实施，属于当时的范围限制；前两项随后由同日记录覆盖，最后一项见后续记录。

#### 设置页档案导入与哈希隔离备份自动化回归（2026-12-08）

- 设置页已接入 JSON 文件选择、Worker 预览、差异与完整哈希展示、坏档整体替换警示、明确确认和原子提交；预览不写目标文件，提交前复核预览后的目标摘要，成功提交后强制刷新网关。新增回归覆盖预览后坏档原文不变、确认后重建本地档案、目标文件被外部修改时拒绝提交、忙碌/取消/失败后的计划清理、保存与关闭门禁、确认后强制刷新，以及 QML 预览卡片和取消交互。8 项导入定向测试实际执行通过。
- 网关备份新增 `<version-build>/<original_sha256>/` 布局，并保留旧版平铺备份的只读兼容；回归覆盖当前哈希候选、旧平铺完整匹配、同 Build 其他有效变体不被覆盖、损坏或身份不匹配候选失败关闭，以及不扫描其他 Build。旧备份不批量迁移，网关备份不随一键清除删除。
- 在 macOS 的 Python 3.12 临时虚拟环境中实际执行 `/tmp/minimax-proxy-test-venv/bin/python scripts/check_quality.py`：Ruff 报告 `All checks passed!`，`unittest discover -s tests` 共 **324 项全部通过**，退出码为 0；`git diff --check` 通过。Qt 用例使用 offscreen/software 平台，只证明 QML 组件创建、绑定、尺寸和自动化交互，不等同于原生窗口视觉或真实鼠标操作验收。
- Windows 网关测试仍在 macOS 上使用临时目录、模拟版本资源和平台接口执行，不是真实 Windows 客户端验收。本轮未重建 Windows/macOS 包，未在真实 Design 安装上导入维护者档案、创建多哈希备份或执行补丁/恢复，也未做真实双平台客户端验收；启动记录层面的升级阻断在该轮核验时尚未实施，随后见同日完成记录。

#### 档案目录与本地条目管理自动化回归（2026-12-08）

- 设置页已增加默认折叠的档案目录、统计与校验错误、刷新、平台/版本/Build/转换器/来源/双哈希展示，以及本地新增删除、同键本地副本/覆盖移除和生效覆盖恢复内置。删除需确认完整条目，计划与提交均复核本地文件摘要，剩余条目仍须通过整表合并校验；只重写本地档案，不触碰 Design 安装或备份。新增回归覆盖可解析但合并失败的本地条目、删除确认、过期摘要、缺失或非法自然键、提交前文件变化、删除后集合无效时阻止写入及随后移除冲突修复，以及 Worker、会话忙碌/事件/强制刷新和 QML 展开、自动滚动、确认对话框、Controller 转发与删除后模型更新。
- 在 macOS 的 Python 3.12 临时虚拟环境中实际执行 `QT_QPA_PLATFORM=offscreen PYTHONPATH=src:tests /tmp/minimax-proxy-test-venv/bin/python scripts/check_quality.py`：Ruff 报告 `All checks passed!`，`unittest discover -s tests` 共 **335 项全部通过**（8.042 秒），退出码为 0；`git diff --check` 通过。Qt 用例使用 offscreen/software 平台和自动化事件，不等同于原生窗口视觉、真实鼠标或人工确认对话框验收。
- Windows 相关测试仍在 macOS 上使用临时目录、模拟版本资源和平台接口执行，不是真实 Windows 客户端验收。本轮未重建 Windows/macOS 包，未在真实 Design 安装上刷新或删除维护者档案，也未执行真实补丁、启动、恢复、客户端请求或生成；启动记录层面的升级阻断和“打开备份目录”在该轮核验时尚未实施，随后见下节。

#### 启动记录升级阻断与打开备份目录自动化回归（2026-12-08）

- 新增或扩展启动记录 `pending_restore`、Version/Build 不一致时的 `restore_blocked_upgrade` 标记、原字段保留、重复核对粘性、相同 Build 不修改，以及 macOS/Windows 执行前 Build 变化拒绝写入等回归；覆盖控制台警告只对新内容提示、新记录后清除、备份目录命令忙碌门禁和失败事件，以及 Worker 在 macOS 打开已存在备份根目录、目录缺失时不调用系统打开并返回失败。
- 新增 QML offscreen 回归，实际找到 `openDesignBackupsButton` 并验证点击转发至 Controller/Session、忙碌时禁用、升级警告进入档案摘要和检测详情；本轮 `qml_warnings` 为空。该测试是组件信号与绑定验证，不是原生鼠标、Finder/资源管理器窗口或视觉验收。
- 在 macOS 的 Python 3.12 临时虚拟环境中实际执行 `QT_QPA_PLATFORM=offscreen PYTHONPATH=src:tests /tmp/minimax-proxy-test-venv/bin/python scripts/check_quality.py`：Ruff 报告 `All checks passed!`，`unittest discover -s tests` 共 **342 项全部通过**（8.308 秒），退出码为 0。
- Windows 用例继续在 macOS 上使用临时目录、模拟版本资源和平台接口，不代表真实 Windows 安装或 `os.startfile` 验收。该轮自动化回归未重建 Windows/macOS 包，未执行真实客户端升级、升级后的旧记录提示、真实补丁/恢复或原生打开备份目录，也未新增 Design 退出后的自动恢复调度器；后续 macOS 真实原生验收见下节，剩余真实验收见 [DEVELOPMENT_PLAN.md](DEVELOPMENT_PLAN.md)。

#### 2026-12-09 显式补丁生成与替换桌面回归

- 在 macOS 开发环境使用项目虚拟环境复跑 `test_desktop_runtime.py`（22 例）、`test_desktop_state.py`（76 例）和 `test_desktop_qt.py`（34 例），均通过；Qt 用例使用 offscreen/software 平台，并检查 860px 最小宽度下补丁操作按钮不超出操作行。
- 新增覆盖准备成功/失败、自动档案计划与候选传递、先提交档案再替换、计划或候选不匹配及提交失败时不调用平台替换、替换失败保留已登记档案、确认/取消和忙碌互斥、过期动作结果丢弃、默认导出文件名与 QUrl 转换、保存对话框及确认面板分派。
- 该轮结果只证明桌面状态机、控制器和 QML 自动化行为；平台文件操作使用临时目录或 mock，未操作真实 Design 安装，当时也未完成原生保存对话框和真实客户端点击验收。同日稍后的 macOS 4.0.22 真实验收见 [macOS 核验记录](VERIFICATION-MACOS.md)。
- 网关层补充自动档案新增/幂等/拒绝更新与无效存储/哈希冲突，以及 macOS、Windows 未内置 Build 的显式准备、完整补丁导出、替换前进程拦截、路径与当前内容复核、先登记后替换、备份和 macOS CLI JSON 桥接回归。`test_gateway_profiles.py` **18 例**、`test_design_gateway.py` **24 例**、`test_windows_gateway.py` **31 例**均通过；Windows 分支仍在 macOS 上以临时安装和模拟版本/进程接口验证。
- 在 macOS 项目虚拟环境实际执行 `.venv/bin/python scripts/check_quality.py`：Ruff 报告 `All checks passed!`，全量 **371 例 unittest 全部通过**，退出码为 0；`git diff --check` 通过。该结果不构成真实 4.0.22、真实 Windows 安装或原生对话框验收。
- 同日修复手动“重新检测”在网关快照未变时不写完成摘要，以及 macOS/Windows 显式准备错误经过已知 Build 门禁的问题：前者以临时 `checking` 状态识别手动重检并始终记录完整结果，后者改用平台安装发现加结构及唯一代码特征校验；普通检测、启动前补丁、实际替换和恢复的门禁不变。更新后桌面状态、macOS 和 Windows 网关定向测试 **132 项通过**，全量 **372 项测试通过**，Ruff 通过。真实 macOS 4.0.22.184 证据见 [macOS 核验记录](VERIFICATION-MACOS.md)。
- 同日修复源码启动时 Uvicorn 以字符串再次导入 `proxy`、重复初始化并关闭托管日志流的问题，改为传递当前 `app` 对象；新增 `ProxyStartupTests`，断言 `__main__` 启动传给 Uvicorn 的就是已创建的应用对象。最终执行 `.venv/bin/python scripts/check_quality.py`：Ruff 通过，全量 **373 项测试通过**（8.660 秒），`git diff --check` 通过。真实 macOS 源码进程及 QML 控制台复验见 [macOS 核验记录](VERIFICATION-MACOS.md#源码启动日志流修复后的真实进程复验2026-12-09)；该结果不替代“一键清除”中的日志清理、阈值轮转、持续任务轮询或打包入口验收。

#### DAG 计费估价归零双补丁与 Vibe 基址输出补齐（2026-12-20）

- 针对零余额下 `generate_image:multi_shot`(60)、`generate_image:relight`(60)、`generate_image:storyboard`(50) 仍被网关 `billingWaitReason` 以 `BILLING_INSUFFICIENT` 拦在 `waiting_user`、不进入 DAG 提交与 `/vibe/dag/.../run` 本地接管的问题，`src/gateway_common.py` 将 `cloud_gateway_env_v1` 转换器扩展为两个替换点：除原有 `cloudGateway.baseUrl` 环境变量链外，再把 `IMAGE_DAG_CREDIT_ESTIMATES` 完整定义整体归零（三个 capability 估价 60/60/50 → 0/0/0）。`patch_original_bytes`、`read_gateway`、`apply_patch` 同步要求两个原版特征各恰好出现一次且对应补丁特征不存在，补丁 SHA-256 由双替换结果共同决定。`src/gateway_profiles.py` 的 6 条内置档案（darwin/win32 × 4.0.18/4.0.19/4.0.20）`patched_sha256` 更新为双补丁哈希，转换 ID 仍为 `cloud_gateway_env_v1`；单补丁时期的历史补丁哈希与备份 manifest 不再匹配，属预期行为。
- `src/windows_gateway.py`、`src/design_gateway.py` 的 `main()` 启动成功输出补齐第三行 `HILO_VIBE_BASE_URL=http://127.0.0.1:8787`（`launch()` 注入此前已存在），并导出 `DAG_ESTIMATES_ORIGINAL/PATCHED` 供测试夹具使用。
- 自动化回归：`tests/test_windows_gateway.py`、`tests/test_design_gateway.py` 夹具文本加入 DAG 双特征并同步变体构造；`tests/test_gateway_profiles.py` 内置 4.0.20 补丁哈希断言改为 `02c21966…1041`。在 Windows 工作树以 `PYTHONPATH=tests` 执行 `python -m unittest discover -s tests`：**730 项全部通过**，均为模拟验收，未通过 Design 发起生成或 GUI 端到端。
- 真实 Windows 安装文件替换与状态检测证据见 [Windows 核验记录](VERIFICATION-WINDOWS.md#dag-计费估价归零双补丁安装替换2026-12-20)；以上模拟验收只证明转换与状态逻辑，不代表已在 Design GUI 中验证归零后任务提交或 DAG 接管。

### 桌面控制台、日志与运行生命周期

#### PySide6 + QML 控制台迁移的公共架构调整（2026-12-02）

- 默认桌面入口已迁移为 `src/proxy_client.py` 薄入口、GUI 无关的 `desktop_runtime.py`、Qt controller/model 和完整 QML 主窗/设置/HUD 组件；`--proxy-child` 与 `--design-gateway` 在导入 Qt 前分派。停止并退出成功后记录“代理进程已停止”，保留代理退出则记录“保留代理进程”，未改变 FastAPI、ComfyUI、SQLite 或 Design 网关业务。

#### P0 正确性与诊断脱敏（2026-12-03）

- **ComfyUI 客户端生命周期**：`process_task` 将客户端关闭移入统一清理路径，实例选择成功后的素材下载、续片末帧提取、工作流渲染、提交、等待、失败和取消都会执行 `aclose`，活动计数只释放一次；关闭异常会记录告警，但不会阻止实例释放和终态指标。新增 4 项聚焦回归覆盖素材上传失败、末帧提取失败、渲染失败和准备阶段取消，断言客户端关闭、实例计数归零、释放仅一次且失败路径不提交 `/prompt`。
- **诊断结构化脱敏**：`desktop_services` 新增结构化递归脱敏，覆盖 JSON 键和值、Windows（含 JSON 转义路径）与 macOS/Linux 用户目录、配置内网主机（生成稳定别名以避免键冲突）、URL 凭据与查询参数以及 token/secret/password 等字段；公开云端主机和回环地址保留。新增回归使用 Windows 报告格式与 macOS 路径样例，导出后递归遍历 JSON 全部键和值并确认结构可解析。该轮证据只覆盖源码导出路径。

#### 源码桌面设置与代理配置合并回归（2026-12-14）

- 新增 `DesktopRuntimePathTests.test_source_desktop_settings_are_used_by_reloaded_proxy_manager`：在临时数据目录通过桌面设置保存 ComfyUI 地址、生成目录和 tela 开关/地址/模型，再由新的 `WorkflowManager` 按运行时路径加载。修复前该用例因源码模式忽略用户覆盖而失败；修复后全部断言通过。同组测试确认只设置 `H3_PROXY_CONFIG` 仍不加载默认用户覆盖，`H3_PROXY_USER_CONFIG` 优先。
- 在 Windows 执行 `$env:QT_QPA_PLATFORM='offscreen'; .\.venv\Scripts\python.exe scripts\check_quality.py`：Ruff 通过，全量 **601** 个单元测试通过。该记录只覆盖临时目录、配置保存/合并和路径解析，未发起真实生成、Design 请求或 macOS 实机验证。当前规则见 [README 运行路径与配置覆盖](README.md#54-运行路径与配置覆盖)。

#### 设置窗口四标签页重排回归（2026-12-15）

- 设置窗口按 `docs/h3-console-settings-design.svg` 基线重排为 `ComfyUI`、`tela`、`本代理`、`Design 网关` 四个标签页，仅重组 QML 视图：沿用同一 `SettingsDraft`、同一配置键与保存/关闭语义，既有控件的 `objectName` 保留；前三个标签页切换时保留未保存草稿并在底部固定“取消 / 保存设置”，按已加载草稿基线显示未保存提示与标签圆点；`Design 网关` 页的目录、导入预览与补丁操作即时生效，操作按钮移入页内，底部不显示保存与取消；导入预览出现时自动切到该标签页。标签栏按基线使用 8px 切角、40px 高度、贴底下划线与选中态辉光，模式提示胶囊使用输入框描边且网关页提示文字为 `brandText`；设置主面板关闭 `HudPanel` 头部自带分隔线（`headerDivider: false`），仅保留标签栏下方一条分隔线，其余面板默认行为不变。
- 在 macOS 工作树执行 `QT_QPA_PLATFORM=offscreen .venv/bin/python -m unittest tests.test_desktop_qt`：`Ran 36 tests`，结果 `OK`，覆盖标签切换、各标签控件可见性与点击、草稿跨标签保留和脏标记、网关页底栏与按钮边界、导入预览跳转、窄窗口布局等 offscreen QML 回归；`ruff check src tests scripts` 报告 `All checks passed!`，`scripts/check_docs.py` 通过（13 份文档、519 个本地链接、25 张图片、358 个仓库文件）。本机 `.venv` 缺少 Pillow，无法加载依赖 `PIL` 的其余测试模块，因此本轮只记录上述定向模块结果；这些是模拟与 offscreen QML 验收，不是真实 Design GUI、GPU 生成或实机端到端验收。当前界面布局见 [README 窗口布局](README.md#窗口布局)。

#### tela 总开关平台缺省（2026-12-15）

- `tela.enabled` 未显式配置时改为按平台取缺省：Windows（`win32`）默认开启，macOS 等其他平台默认关闭；显式写入 `enabled` 时仍以配置为准。`src/tela.py` 的 `default_tela_enabled()` 同时供代理 `TelaPool`、桌面设置缺省 `default_desktop_settings()` 和只读诊断 `scripts/diagnose_proxy.py` 的配置摘要使用，避免三处各自写死 `false`。
- `config.yaml` 不再显式写 `enabled: true`，Windows 部署由平台缺省启用 tela，macOS 工作树默认关闭；本轮未改其余开关，随后同日取消独立开关（见下节）。设置窗口 tela 标签页顶部说明同步标明平台缺省。
- 在 macOS 工作树执行 `QT_QPA_PLATFORM=offscreen PYTHONPATH=tests:src .venv/bin/python -m unittest tests.test_desktop_services.DesktopSettingsTests tests.test_diagnose_proxy tests.test_desktop_qt`：`Ran 65 tests`，结果 `OK`；新增 `test_tela_enabled_default_follows_platform` 与 `test_enabled_default_follows_platform`（临时替换 `sys.platform` 为 `win32`/`darwin` 断言默认值与显式覆盖），并把 `tests/proxy_state_support.py`、`tests/test_proxy_tela.py` 中表示“关闭 tela”的 `TelaPool({})` 改为显式 `{"enabled": False}`，避免在 Windows 上被平台缺省反向开启。`ruff check src tests scripts` 报告 `All checks passed!`，`scripts/check_docs.py` 通过（13 份文档、519 个本地链接、25 张图片、358 个仓库文件）。本机 `.venv` 缺少 Pillow，`test_tela_client`、`test_proxy_tela` 依赖 `PIL` 无法加载；`SingleInstanceTests` 因沙箱不允许执行 `/bin/ps` 未计入。以上是 macOS 上的模拟验收，尚未在 Windows 主机实际运行验证默认开启。

#### tela 取消能力独立开关（2026-12-15）

- 按“只保留总开关”调整 tela：移除 `tela.image_edit_enabled`、`tela.enhance_enabled`、`tela.video_enabled` 及对应桌面设置字段、QML 控件与只读诊断字段；`src/tela.py` 的 `edit_route_key`、`enhance_route_key`、`video_route_key` 只接受 `enabled`，`TelaPool` 只保留 `enabled`，`config.yaml` 不再写这三个键。`desktop.enhance_local` 等 ComfyUI 本地接管开关保持不变。
- 桌面设置的 tela 标签页只保留“启用 tela 节点”总开关、服务地址和模型标识；桌面保存会清理用户配置中残留的三个旧键，未清理的旧配置按未知配置键告警并忽略。总开关开启后，文生图、参考图编辑、高清和视频分支均只按各自资格与预检决定是否进入。
- 同步更新 `SettingsWindow.qml`、`docs/h3-console-settings-design.svg`、`README.md`、`docs/topic-minimax-design-capability.md`、架构图文案与锚点。在 macOS 工作树执行 `QT_QPA_PLATFORM=offscreen PYTHONPATH=tests:src .venv/bin/python -m unittest tests.test_desktop_services.DesktopSettingsTests tests.test_desktop_state tests.test_diagnose_proxy tests.test_desktop_qt tests.test_workflows`：`Ran 155 tests`（`skipped=1`），结果 `OK`；`tests.test_tela_client` 全部通过，`tests.test_proxy_tela` 余下 2 项 `/__proxy/files/{file_id}` 响应体断言失败（本机 Starlette 1.10.0 与 `requirements.lock` 的 1.7.0 存在依赖版本漂移，与本次 tela 路由改动无关）。`ruff check src tests scripts` 报告 `All checks passed!`，`scripts/check_docs.py` 通过（13 份文档、519 个本地链接、25 张图片、358 个仓库文件）。以上为模拟与 offscreen QML 验收，未在真实 tela 节点、真实 GPU 或 Windows 主机上重测。

#### Nano 扩图 H3 回退形态接入 tela（2026-12-15）

- `src/tela.py` 的 `edit_route_key` 允许 `provider=nano_banana`、`workflow_provider=None` 的已放行 Nano Banana V1 扩图请求按普通参考图编辑资格（1–16 张参考图、`n` 与 `prompt` 合法、无其他专用标记）进入 `image.edit`；该回退形态原本就使用 H3 Image 默认编辑工作流，因此 `org_input` 不再作为其排除标记。带有 `workflow_provider=nano_outpaint` 的 Qwen 扩图分支仍由通用 `workflow_provider` 检查排除，ComfyUI Qwen 扩图和云端转发路径未改；`t2i_route_key` 未为 `nano_banana` 开放。
- 在 macOS 工作树执行 `QT_QPA_PLATFORM=offscreen PYTHONPATH=tests:src .venv/bin/python -m unittest tests.test_proxy_tela.TelaEligibilityAndParametersTests`（14 项，`OK`）与新增 `ProxyTelaTests.test_nano_outpaint_h3_fallback_uses_tela_edit_while_qwen_branch_stays_comfyui`（1 项，`OK`），覆盖单图无 `org_input` 与多图带 `org_input` 两种回退形态进入 tela `image.edit`、Qwen 分支不创建 tela 客户端，以及资格函数对 `org_input` 的 provider 区分；`tests.test_proxy_state` 的 4 项既有 `nano_outpaint` 回归通过。`tests.test_proxy_tela` 整模块 56 项中仍有 2 项既有的 `/__proxy/files/{file_id}` 响应体断言失败（本机 Starlette 1.10.0 与 `requirements.lock` 的 1.7.0 漂移，与本次改动无关）。`ruff check src tests scripts` 报告 `All checks passed!`，`scripts/check_docs.py` 通过（13 份文档、519 个本地链接、25 张图片、358 个仓库文件）。以上为模拟验收，尚无经生产代理的真实 tela 样本。

#### Multi-shot H3 引擎形态接入 tela（2026-12-15）

- `src/tela.py` 的 `edit_route_key` 精确豁免 Multi-shot DAG `522773312714575872` 且 `camera_prompt` 为非空字符串的转换请求：仅豁免自身 `vibe_dag_id` 和 `camera_prompt` 标记，仍要求 `provider=minimax`、`workflow_provider=None`、1–16 张参考图、`n` 与 `prompt` 合法且无其他专用排除标记，路由为 `image.edit`；`workflow_provider=multi_shot_qwen` 的 Qwen 多角度分支由通用 `workflow_provider` 检查排除，`t2i_route_key` 未开放 Multi-shot，其他 Vibe/DAG 或缺失 `camera_prompt` 的请求仍被排除。`src/proxy.py` 的 DAG 转换与调度路径未改。
- 在 macOS 工作树执行 `QT_QPA_PLATFORM=offscreen PYTHONPATH=tests:src .venv/bin/python -m unittest tests.test_proxy_tela.TelaEligibilityAndParametersTests`（15 项，`OK`）与新增 `ProxyTelaTests.test_multi_shot_h3_fallback_uses_tela_edit_while_qwen_branch_stays_comfyui`（1 项，`OK`）：通过生产 `run_vibe_dag` 入口验证 H3 引擎（`workflow_provider=None`）单图转换任务进入 tela `image.edit`，请求体使用不带 `<sks>` 的视角短语 `prompt`、单张参考图且无 `size`，ComfyUI 未提交；Qwen 引擎（`workflow_provider=multi_shot_qwen`）任务不创建 tela 客户端而由 ComfyUI 提交。`tests.test_proxy_state.DesignVibeTests` 22 项通过。`tests.test_proxy_tela` 整模块 58 项中仍有 2 项既有的 `/__proxy/files/{file_id}` 响应体断言失败（本机 Starlette 1.10.0 与 `requirements.lock` 的 1.7.0 漂移，与本次改动无关）。`ruff check src tests scripts` 报告 `All checks passed!`，`scripts/check_docs.py` 通过（13 份文档、519 个本地链接、25 张图片、358 个仓库文件）。以上为模拟验收，尚无经生产代理的真实 tela 样本。

#### Relight H3 形态接入 tela（2026-12-15）

- `src/tela.py` 新增 `_is_relight_request()`，`edit_route_key` 对精确 Relight DAG `510954878823452675` 且带 H3 转换产物标记（`relight_light_count` 为整数、`relight_background` 为 `default`/`black`/`white`）的请求豁免自身 `vibe_dag_id` 及这两个标记，仍要求 `provider=minimax`、`workflow_provider=None`、1–16 张参考图、`n` 与 `prompt` 合法且无其他专用排除标记，路由为 `image.edit`；`workflow_provider=relight_qwen2509` 的 Qwen-2509 分支由通用 `workflow_provider` 检查排除，`t2i_route_key` 未开放 Relight，其他 Vibe/DAG 或缺少/非法标记的请求仍被排除，`relight_light_count` 与 `relight_background` 也加入其他请求的专用排除标记。`src/proxy.py` 的 DAG 转换与调度路径未改，带 `reference_img` 固定回落 H3 的请求因转换后 `workflow_provider=None` 同样按该形态进入 tela。
- 在 macOS 工作树执行 `QT_QPA_PLATFORM=offscreen PYTHONPATH=tests:src .venv/bin/python -m unittest tests.test_proxy_tela.TelaEligibilityAndParametersTests`（16 项，`OK`）与新增 `ProxyTelaTests.test_relight_h3_engine_and_reference_fallback_use_tela_edit_while_qwen_stays_comfyui`（1 项，`OK`）：通过生产 `run_vibe_dag` 入口验证 H3 引擎（`workflow_provider=None`）单图转换任务进入 tela `image.edit`（参数式提示词与单张参考图且无 `size`），Qwen-2509 引擎带 `reference_img` 的两图请求固定回落 H3 后进入 tela（2 张参考图、提示词含 `<Picture 2>` 且不带 `重新照明,` 触发词），Qwen-2509 引擎单图任务不创建 tela 客户端而由 ComfyUI 提交。`ruff check src tests scripts` 报告 `All checks passed!`，`scripts/check_docs.py` 通过（13 份文档、519 个本地链接、25 张图片、358 个仓库文件）。以上为模拟验收，尚无经生产代理的真实 tela 样本。

#### tela 回环预检忽略系统代理与日志面板复制（2026-12-20）

- tela 无法接单排查：用户环境开启系统代理（`http_proxy=http://192.168.21.100:7890`），`src/tela.py` 的 `TelaClient` 原本使用默认 `httpx.AsyncClient`，会继承代理环境变量，使对回环 `127.0.0.1:8765/health` 的预检请求被转发到系统代理并返回 502，预检失败后 tela 拒单。修复为构造 `httpx.AsyncClient(timeout=timeout, follow_redirects=False, trust_env=False)`，与 `proxy.py`、`comfy.py` 的客户端保持一致，不继承系统代理或 `HTTP_PROXY`/`HTTPS_PROXY` 环境变量。新增 `tests/test_tela_client.py::TelaClientTests::test_client_ignores_system_proxy_environment`（patch `tela.httpx.AsyncClient` 断言 `trust_env=False`），定向运行 1 项通过。当前行为见 [README 启动与运行边界](README.md#五启动与运行边界)。
- 控制台日志复制排查：offscreen QML 实测 `LogPanel.qml` 每行日志为独立只读 `TextEdit`，单行内拖选、`Ctrl+A`、`Ctrl+C` 正常，但跨行拖选得到空串，且面板没有复制全部入口。`src/desktop_controller.py` 的 `LogModel` 新增 `full_text()` 与 `copy_to_clipboard()`，将全部日志行以 `\n` 拼接写入系统剪贴板；`src/qml/components/LogPanel.qml` 底部新增“复制”按钮（`objectName: "logCopyButton"`），日志模型非空且有行时可用，成功后短暂显示“已复制”。新增 `tests/test_desktop_qt.py::QmlIntegrationTests::test_log_copy_button_copies_all_lines`，与既有 `test_log_selection_and_copy` 定向运行 2 项通过；跨行选择不合并，保留单行选择行为，多行复制走按钮。当前行为见 [README 运行日志](README.md#52-任务与产物)。
- 在 Windows 工作树执行 `.\.venv\Scripts\python.exe scripts\check_quality.py`：Ruff 通过，`Ran 732 tests`，结果 `OK`，`scripts/check_docs.py` 通过。以上为模拟、单元与 offscreen QML 验收，未连接真实 tela 节点、真实 GPU 或 Design GUI；真实系统代理下的 tela 接单未另作实机复验。

#### tela 启动自动拉起、启动按钮禁用与检查结果弹窗层级（2026-12-20）

- 启动自动拉起：`src/proxy.py` 的 `_managed_tela_loop()` 在 `startup_cleanup()` 后调用新增 `_managed_tela_boot_start()`，只要 `local_tela.enabled` 开启且无存活托管进程即调用一次 `local_tela.start()` 并清理预检缓存；失败只记录 warning、不阻断代理。`on_demand` 与 `resident` 均在代理启动即拉起，空闲超时后按原规则停止且不循环重启。新增 `tests/test_proxy_tela.py::TelaLifecycleTests::test_managed_tela_boot_start_respects_enabled_and_existing_process` 覆盖启动、已有进程跳过、总开关关闭跳过与启动失败不清理预检四种情形。
- 启动按钮禁用：`src/qml/SettingsWindow.qml` 的 `telaServiceStartButton` 在既有 `proxyOnline && !telaServiceBusy` 基础上增加 `telaServiceState` 不为 `starting`/`ready`，服务就绪后不可再次点击启动。`tests/test_desktop_qt.py::QmlIntegrationTests::test_tela_service_tab_controls_and_risk_dialogs` 改为就绪时断言启动按钮禁用、其余三按钮可用，并在 `stopped` 状态下继续验证启动动作。
- 检查结果弹窗层级：根因是 `desktop_runtime._tela_service_action` 的检查结果经 `controller.messageRequested` 交给主窗口 `Main.qml` 的 `appDialog`，而 `SettingsWindow` 为 `ApplicationModal` 且 `transientParent` 为主窗口，主窗口弹窗被遮挡。现 `SettingsWindow.qml` 新增独立 `controllerMessageDialog`（`objectName: "controllerMessageDialog"`）监听 `controller.messageRequested`，不复用 `settingsMessage`，关闭时不调用 `draft.settings_message_closed()`；`Main.qml` 的 `onMessageRequested` 在设置窗口可见时跳过主窗口弹窗，避免双弹窗。同一 QML 集成测试验证消息到达时设置窗口内弹窗可见、主窗口 `appDialog` 不可见。tela 服务页其它控件与风险确认流程不变。
- 在 Windows 工作树定向执行 `python -m unittest tests.test_tela_service tests.test_proxy_tela tests.test_desktop_qt`：`Ran 137 tests`，结果 `OK`（offscreen QML）。文档同步更新 `README.md` 的 tela 配置示例、桌面标签页与服务生命周期说明及 `config.yaml` 注释。以上为模拟、单元与 offscreen QML 验收，未在真实控制台窗口观察自动拉起或弹窗层级，也未在真实 Windows 控制台确认弹窗显示于设置窗口之上。

#### 任务错误详情与完整复制（2026-12-20）

- `src/desktop_runtime.py` 的 `task_row()` 由 7 元组扩展为 8 元组，保留原 160 字符截断摘要不变，新增第 8 项为未截断的错误原文（无错误时为提示词原文，均无则为空）；`src/desktop_controller.py` 的 `TaskModel` 新增 `DetailRole`（`detail`）、`taskAt(row)` 与 `copy_task_to_clipboard(row)`，`replace_tasks()` 兼容 7 元组旧行并把第 5 项补作详情；`src/qml/components/TaskTable.qml` 单击摘要列打开 `taskDetailDialog`（`taskDetailText` 只读可选 `TextEdit`、`taskDetailCopyButton` 复制按钮、`taskDetailCopyHint`“已复制”提示、`taskDetailCloseButton` 关闭），不再只依赖 160 字符 ToolTip 预览。
- 新增 `tests/test_desktop_qt.py::TaskModelTests::test_detail_copy_supports_legacy_rows` 与 `QmlIntegrationTests::test_task_error_detail_copies_full_error`，覆盖 7 元组兼容、超长错误原文保留、无效行拒绝复制、详情弹窗文本与复制按钮写入剪贴板、关闭弹窗；与既有 `test_task_table_shows_prompt_and_prefers_error` 定向运行通过。Windows 工作树定向执行 `tests.test_desktop_qt tests.test_desktop_state tests.test_desktop_runtime`：`Ran 153 tests`，`OK`（offscreen QML）。以上为模拟与 offscreen QML 验收，未在真实控制台窗口中点击和复制，不影响任务调度与代理行为。

#### 生产部署与启动清理

- 2026-11-29 至 2026-11-30 的生产部署均在活动任务为 0、三个 ComfyUI 队列为空时通过真实 Tk 控制台接管或重启，复核健康接口、`console_owned`、实例负载、限额/指标及模板预检；部署后的真实短任务归入 H3 主题。收尾复核 SQLite 完整性、WAL、活动和实例计数及 `.part` 清理；重启期间的健康探测超时不写成生成失败。
- **启动清理曾造成不可恢复删除**：2026-11-30 首次部署默认删除 5 个未被 SQLite 索引的历史产物（4 张参考 PNG、1 个源 MP4），包括 `comfy_file_a0a39745b9e944d7bedbd9cd2b6d3ea6.png`，这些启用 SQLite 前的文件确认不可恢复。孤儿删除随后改为默认关闭，仅 `storage.cleanup_orphan_files=true` 时删除；真实重启确认 `.part` 和未登记 `comfy_file_*` 各清理 1 个，修复版不再删除已索引文件。生产 `retention_days=0` 未启用定时保留清理，后者只有单元测试覆盖。

### 代理协议、任务存储与故障恢复

#### B 类自动工作流选择与 H3 兜底（2026-12-15）

- `src/comfy.py` 新增 `ComfyUIPreflightError(ComfyUIError)`；`src/proxy.py` 的 `_select_instance(idle_only=True)` 将“有空闲实例但兼容性预检全部失败”与“无空闲实例（全忙/不可用）”区分为不同异常，供非 H3 专用工作流决定是否改出 H3 版本。
- `src/proxy.py` 的 B 类调度链：`schedule_generation(..., h3_fallback=...)` 在 `spec_for` 抛出 `WorkflowError` 时直接改用 H3 payload/provider；否则为非 H3 主计划构造 H3 兜底 `fallback_plan`（含各自独立计算的 tela 路由键）传给 worker。`process_task` 先按非 H3 计划尝试空闲 ComfyUI 实例：`ComfyUIPreflightError` 且有兜底计划时改用 H3 计划重新选择；普通 `ComfyUIError`（全忙/不可用）直接失败并注明非 H3 工作流不进入 tela；H3 计划（含原 H3 形态任务）按 ComfyUI 空闲实例 → tela 资格 → 失败调度。`_tela_route_key_for()` 从 `schedule_generation` 拆出，按每个计划单独计算路由键。
- 移除 `desktop.multi_shot_engine` / `desktop.relight_engine` 配置及 `src/workflows.py` 白名单键、`_desktop_string`、`multi_shot_engine()`、`relight_engine()` 读取逻辑；`config.yaml` 同步删除并更新注释。Multi-shot 恒以 `multi_shot_qwen` 为主并携带 H3 兜底（`camera_prompt` 转换）；Relight 单图以 `relight_qwen2509` 为主并携带 H3 兜底，带 `reference_img` 的两图请求直接使用 H3 且无兜底；扩图几何不可恢复或全景参考图非 data URL/预处理失败时直接使用 H3 版本，不再 `forward()` 云端；全景已准备绿色画布后的 H3 兜底使用该画布与补全提示词，未准备时使用原始请求；带参考图全景及其 H3 编辑不具备 tela 资格，仅由 ComfyUI 执行。
- 测试：改写/新增 `tests/test_proxy_state.py` 与 `tests/test_proxy_tela.py` 回归，覆盖扩图几何预检与准备失败改走 H3、全景参考图非 data URL / 解码失败改走 H3（云端转发矩阵缩减为 3 项）、Multi-shot 恒选 Qwen 且带 H3 兜底、Relight 引擎移除后的形态选择，以及 Multi-shot/Relight 在空闲 ComfyUI 优先、Qwen/2509 预检失败改出 H3 版本（ComfyUI 或 tela 执行）、非 H3 分支实例全忙直接失败。在 Windows 工作树执行 `../.venv/Scripts/python.exe -m unittest test_proxy_tela test_proxy_state`：`Ran 283 tests`，结果 `OK`；全量 `unittest discover` 685 项中 2 项既有 Windows 桌面默认 tela 开关用例失败（`test_desktop_qt.SettingsDraftTests.test_load_save_and_property_notifications`、`test_desktop_state.ConsoleStateTests.test_tela_settings_require_proxy_restart[field='tela_enabled']`，与本次改动无关）。`ruff check src tests scripts` 报告 `All checks passed!`；`scripts/check_docs.py` 通过（13 份文档、522 个本地链接、26 张图片、359 个仓库文件）。以上均为模拟验收，未运行真实 ComfyUI/tela GPU 生成或 Design GUI。
- 文档同步：`README.md` 路由表、工具表、tela 资格与调度、DAG 章节、模板与权重、选择规则和流程；`docs/topic-minimax-design-capability.md` 能力对照表、历史条目更新注记与 tela 设计；`docs/file-map.md`、`docs/executor-routing-design.svg`（标记 B 链与几何/全景改走 H3 为已实现）、`config.yaml` 注释、`VERIFICATION-WINDOWS.md` 未验证与排除项、`DEVELOPMENT_PLAN-WINDOWS.md`。

#### 计费报价本地归零与余额透传回归（2026-12-19）

- 针对 Design 网关在提交生成任务前依次调用 `POST /api/v1/credit/calculate-cost` 与 `GET /api/v1/credit/balance`、余额为 0 时由 `billingWaitReason` / `decideCreditPreflight` 将任务拦在 `waiting_user` 的问题，`src/proxy.py` 兜底路由 `passthrough()` 对 `POST /api/v1/credit/calculate-cost` 直接本地返回 HTTP 200 JSON `{"estimated_credits": 0}`，不转发云端、不读取请求体、不占用 `cloud.max_concurrent_requests`，并记录 `Design 计费报价本地归零 method=POST path=/api/v1/credit/calculate-cost status=200` 日志；`GET /api/v1/credit/balance` 及其他方法/路径的请求仍按云端透传。该行为无配置开关，未修改 Design 网关 `main.js` 或网关档案。
- 自动化回归 `tests/test_proxy_state.py::DesignVibeTests.test_credit_calculate_cost_returns_zero_locally_and_other_requests_pass_through`：ASGI 下 `POST /api/v1/credit/calculate-cost` 返回 `{"estimated_credits": 0}` 且 `forward()` 未被调用；`GET /api/v1/credit/balance`、`GET /api/v1/credit/calculate-cost`、`POST /api/v1/credit/calculate-cost/extra` 均仍调用 `forward()` 透传。结果为模拟验收，未调用真实 Design 客户端或官方云端；真实账户余额为 0 时的 GUI 端到端按[验收口径](AGENTS.md#25-验收口径)不主动执行，见 [Windows 未验证项](VERIFICATION-WINDOWS.md#未验证)。

#### 模拟回归、静态检查与预检

2026-11-29 至 2026-12-01 的历史回归按类型归并如下，不累计各轮测试数：

- **工作流渲染与绑定**：H3 各模式的渲染、参数注入、三实例轮询、单图 R2V 第二输入裁剪及真实 FFmpeg 末帧提取通过；T2I `1K/2K/4K`、Edit `1K/2K`（含小写）的渲染与绑定通过，写入节点分别为 `14`、`56`。这些渲染、绑定和本地处理结果不等于真实生成。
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

#### SaveImage 输出文件名按任务隔离（2026-12-13）

- 背景：擦除抽样发现三台 `8000/8001/8002` 共享同一个 ComfyUI 输出目录，`SaveImage` 的 `qwen_inpaint_000XX_.png` 计数器按实例各自计算；并发提交时不同实例可能生成同名文件并互相覆盖，`/view` 会返回其他任务的图。实测同一文件名从三台实例下载的字节完全一致，首轮并发抽样的 `1201` 与 `1302`、`1601` 与 `1402` 输出逐字节相同，见 [Windows 擦除质量抽样](VERIFICATION-WINDOWS.md#擦除质量多图多种子抽样2026-12-13)。
- 实现：`process_task()` 在渲染后、提交前调用 `_apply_unique_output_prefix()`，把每个带 `filename_prefix` 的保存节点改为 `<模板前缀>_<task_id>`。输出内容、`/view` 下载、文件索引和清理路径均不变，仅改变 ComfyUI 侧文件名，避免共享输出目录下的跨任务重名。
- 回归：`test_submitted_save_images_use_task_scoped_filename_prefix` 断言提交的 `SaveImage` 前缀以任务 ID 结尾。实际执行 `scripts/check_quality.py`：Ruff 通过，`Ran 526 tests in 27.265s`，结果 `OK`。
- 真实并发验证：以当前代码启动隔离源码代理（`8899`、独立状态库与输出目录），经真实 `seedream` 接管路由同时提交 4 个擦除任务（seed `2301`–`2304`，分配到 `8000`/`8001`/`8002`，其中两个同时在 `8000`）：4 个任务全部成功、输出均为 `1280×720`、4 个输出 MD5 互不相同、框外像素差均为 0、渲染后 `SaveImage` 前缀 4/4 唯一。证据见 `generated_files/erase-concurrency-fix-20261213/`（4 张输出、渲染 workflow、`results.json`、`summary.json`）；驱动脚本为临时探针，未纳入仓库。
- 边界：该修复只消除“同一输出目录内文件名相同”导致的串图，不改变 ComfyUI 实例共享输出目录这一部署事实；若外部其他客户端同时写入，代理侧不再感知。未覆盖更大规模并发、长稳和并发上限压测。

#### 擦除框内未重绘自检与一次重试（2026-12-13）

- 背景：擦除抽样中双框任务出现过整框仍是涂黑画布的失败结果（`1501` 圆柱框 MAE 203.5、`flat_share` 0.99，见 [Windows 擦除质量抽样](VERIFICATION-WINDOWS.md#擦除质量多图多种子抽样2026-12-13)）；这类输出不是画质波动，而是模型没有重绘框内区域。
- 实现：`image_erase.erase_untouched_boxes()` 用原图尺寸画布与输出逐框比较：画布框内均值不超过 8、且最大通道差不超过 8 的像素占比不低于 95% 时判定该框未被重绘；`_wait_and_complete()` 在下载输出后执行自检，命中时清理该次文件并抛 `_EraseRegionUntouched`，由 `process_task()` 在同一实例追加 `-retry1` 保存前缀、把工作流 `seed`/`noise_seed` 加 7919 后重提一次；第二次仍命中则任务置为失败，错误为“擦除未生效：框内仍为涂黑画布 …”。输出无法解码、尺寸不一致或提示词不是擦除时跳过自检，不改变原任务结果。
- 回归：`EraseUntouchedTests` 覆盖命中、已重绘、尺寸不符、非擦除提示词与损坏字节五种情况；`test_seedream_erase_retries_once_when_region_stays_black` 断言重提次数、`-retry1` 前缀与 seed 加 7919；`test_seedream_erase_fails_when_retry_region_still_black` 断言两次命中后任务失败。实际执行 `scripts/check_quality.py`：Ruff 通过，`Ran 531 tests in 32.010s`，结果 `OK`。
- 真实 GPU 验证：隔离代理经真实 `seedream` 路由提交 3 个任务（seed `2601` 实拍椅子单框、`2601`/`2602` 瓷砖双框）：实拍椅子与 `2601` 双框未命中自检、未重试；`2602` 双框首次命中后换 seed 重试并成功，最终保存前缀为 `qwen_inpaint_<task_id>-retry1`，重试后两框与干净底图 MAE 为 `16.32`/`5.26`，无整框黑色（此前同场景为 `196–204`）。证据见 `generated_files/erase-retry-verify-20261213/`（3 张输出、`results.json`、`retry-warnings.txt`）；驱动脚本为临时探针，未纳入仓库。
- 边界：该兜底只识别“整框仍是涂黑画布”，不改善平色块、纹理不连续和框边接缝；重启恢复路径不带自检上下文；只覆盖 `kind=image` 的 `seedream_erase`，不覆盖重绘、故事板、视频与音频；重试会额外消耗一次 GPU 生成，未做频率统计。

#### 流式输入与有限默认并发（2026-12-03）

- 新增大图片/视频/音频分块上传及节点绑定、下载取消、上传取消和默认并发四项回归，并更新下载重试、媒体类型拒绝和续片临时文件断言；测试记录实际文件读取块不超过 65,536 字节，覆盖失败、取消、重试后的文件关闭与删除。独立 Python 3.12 环境执行全量 `unittest discover -s tests`，共 **253 项通过**，耗时 6.893 秒。
- 使用生产配置和本地真实 HTTP 服务并发执行图片编辑、控制视频及 3 图 + 3 音频 R2V 三条准备链路。代表性素材为 9,446,921 字节 PNG、13,681,556 字节 MP4 和 5,292,078 字节 WAV；8 次 multipart 上传共 67,349,324 字节，逐文件 SHA-256 与源素材一致，计数为图片 4 次、视频 1 次、音频 3 次。图片节点 `45`、视频节点 `174`、R2V 图片节点 `137/139/150` 和音频节点 `147/148/149` 均绑定到对应上传响应，8 个输入临时文件全部删除。
- 三个并发任务准备完成后、整读和解析 multipart 前采样：`tracemalloc` 峰值为 4,930,284 字节，进程 `ru_maxrss` 为 49,709,056 字节；后者是包含解释器和依赖的进程历史最高 RSS，不是增量内存。该数据仅来自上述本地验证脚本，不是真实 ComfyUI、GPU 或长稳压测结论。
- 使用真实 FFmpeg 直接读取上述 MP4 完成末帧提取，生成 199,524 字节 PNG，并完整解码通过。默认准入另以 16 个线程并发提交不同指纹：配置键缺失时 3 个接受、13 个立即返回 503，health 显示上限 3；既有回归继续覆盖显式上限 1 时的同指纹活动任务复用。
- 本轮上传目标是本机模拟 ComfyUI `/upload/image`，**未进行真实 ComfyUI 大素材上传、`/prompt` 提交或 GPU 生成**；真实 FFmpeg 冒烟也不替代真实续片生成验收。

#### 删除失败的持久重试与一键清除恢复（2026-12-03）

- 新增 6 项聚焦回归，覆盖任务与文件索引同事务登记后模拟提交崩溃、`EACCES`/`EBUSY` 逐项失败且不阻断其他文件、无新过期任务时再次执行保留清理、asyncio 取消后底层删除结束并保留记录、opt-in 孤儿清理失败后的精确重试，以及一键清除先删除损坏 SQLite 后仍由独立 JSON 清单恢复。既有活动任务拒绝、单文件失败继续处理和保留边界回归同时通过；隔离 Python 环境执行全量 `unittest discover -s tests`，共 **259 项通过**。
- 使用当前源码在仓库外构建 macOS `onedir` 真实 App，并在 `H3_PROXY_DATA_DIR` 与 `config.user.yaml` 隔离的数据/输出目录中三次启动内部 `--proxy-child`，均通过 `/__proxy/health`。从现有源码库克隆的 SQLite 原有 tasks=0、files=0，首次启动自动创建 `pending_file_deletions`；随后以目录权限 `0500` 造成真实 `EACCES`，2 条 SQLite 待删记录均 `attempts=1` 且保留错误，JSON 清单中的 1 个输出也保留并告警。恢复目录权限后再次启动，SQLite 待删记录和 JSON 清单均清空，3 个登记输出删除，未登记 `comfy_file_*` 历史文件及个人文件保留；两次完整性检查为 `ok`，任务数仍为 0。`codesign --verify --deep --strict` 通过，仅表示本地构建完整性。
- 上述包验证使用克隆数据库和隔离构造的路径，不是真实生成或生产数据清除；`EBUSY` 来自故障注入，**未实测真实 Windows 文件占用；该轮未在 Windows 包中操作界面，改以克隆数据库与隔离路径验证**。当前删除边界见 [README 第 5.2 节](README.md#52-任务与产物)。

#### 对账与 health 实测

- 2026-12-01，临时任务 `comfy_ee62c95df10e4e7d853e9c98a6004a93` 以真实连接超时开始，对账期间服务恢复；默认 30 秒窗口实际 30.018 秒，最终任务为 `failed`，错误明确“未自动重试”，没有重新提交。该结果不是 30 秒全程离线或多实例故障验收。
- 对 `8000` 使用不存在的 client ID 运行生产 `_find_prompt_id()`，34 轮均真实请求 `/queue`，仅每三轮请求 `/history`，合计 34 次 queue、12 次 history，全部 200，最终 `not_found`。当时三实例 history 为 32/15/10 条，只证明普通真实规模下的降频，不是大 history 压测。
- 对另一会话正在运行的代理执行 100 次真实 health GET，均包含固定顶层字段及 `prepare`、`submit`、`reconcile`、`recovery_probe`、`queue_execute`、`output_download` 六阶段指标；本轮未提交任务或停止该代理。

#### H3 Image 多参考图协议回归（2026-12-08）

- 生产 Edit 改用固定 16 路的代理派生模板，`max_reference_images=16`；`H3ImageMultiReferenceTests` 6 项聚焦测试通过，覆盖 1、2、16 图的顺序上传与独立槽位绑定、全部分辨率链的 `megapixels` 广播、未使用尾部连接和节点裁剪、17 图在上传前拒绝、图片路由任务创建边界，以及双图经既有任务调度和 fake ComfyUI 直至提交成功。R2V 旧扁平可选配置继续由既有回归覆盖。
- 该轮在 Windows 上执行 `scripts\check_quality.py` 的全量门禁未通过；命令、唯一失败用例、异常与复跑边界见 [Windows 核验记录](VERIFICATION-WINDOWS.md#windows-全量门禁中的-h3-多参考图回归2026-12-08)。
- 该轮（2026-12-08）未访问真实 ComfyUI 执行多图生成，未重建安装包。上述结果只证明配置、渲染、路由和模拟任务管线行为，不构成多图真实生成；后续 3–16 图逐档真实生成和 Windows 打包验收见 [Windows 核验记录](VERIFICATION-WINDOWS.md)。当前行为见 [输入与节点绑定](README.md#四输入与节点绑定)。

#### 请求决策与 ComfyUI API 日志回归（2026-12-08）

- 新增及更新的单元测试覆盖安全 path/错误摘要、非法 Origin 与 Host 拒绝、两类 413、工作流规格拒绝、云端透传原因/状态/耗时、ComfyUI `/prompt`、`/history`、`/object_info` 的级别和 `task_id` 字段，以及桌面日志分类；云端 query 中的 `token`、`device_id` 和 ComfyUI query 中的 `token` 均不出现在日志中。
- 实际执行 `.\.venv\Scripts\python.exe -m unittest discover -s tests -p test_proxy_state.py`：**153 项全部通过**；`test_desktop_state.py` 桌面状态测试 **73 项全部通过**。随后执行 `.\.venv\Scripts\python.exe scripts\check_quality.py`：Ruff 报告 `All checks passed!`，全量 **354 项**中仅 `tests.test_design_gateway.DesignGatewayTests.test_inspect_cli_prints_stable_json` 在 Windows 调用 macOS 适配器时因平台不支持而 `SystemExit: 2`，无其他 failure/error；该既有平台限制与 [Windows 验证记录](VERIFICATION-WINDOWS.md)一致，本次未修改 Design 网关。该测试的平台前提已于 2026-12-09 修正，全量 354 项复跑通过，见 [后续 Windows 记录](VERIFICATION-WINDOWS.md#macos-网关-cli-测试的-windows-平台前提修复2026-12-09)。
- 2026-12-08 该轮仅使用 ASGI 测试与 HTTPX MockTransport 验证日志和协议行为，未发起真实 Design 云端请求或真实 ComfyUI 生成，不构成云端透传、ComfyUI 实例连接或生成结果的真实环境验收。当前日志行为见 [README 第 5.2 节](README.md#52-任务与产物)。
- 2026-12-09 在 Windows 源码模式启动当前代理，三个 ComfyUI 实例的真实 `/object_info` 均返回 200，各自 9 个生产工作流预检通过。直接 HTTP 检查确认非法 Origin 返回 403、无效 JSON 返回 400，`GET /api/v1/credit/wallet` 记录 `no_local_route` 云端转发并收到 HTTP 400；该响应未作为云端认证成功证据。
- 同日通过直接代理 API 完成一次真实 H3 Image T2I：任务 `comfy_dba52914626a410cb791a9e70709aef9` 固定到 `http://10.203.3.52:8000`，ComfyUI prompt 为 `f756e737-5b59-4173-842f-7c25cfaa546f`。日志以同一 `task_id` 串联 Design 接管、`POST /prompt`、`GET /view`、任务查询和代理文件下载，并保留实例、状态及耗时；默认 INFO 级别未输出 `/queue`、`/history` 轮询，未记录本次提示词或 URL query。输出 `comfy_file_9d3095914f2943899a357de243cb6527.png` 为 1024×1024 PNG、758,706 字节，SHA-256 为 `ba214455e3af7241088357e98ec09341e207a43462e375017e01e88d5df1801f`，下载与 Pillow 完整性校验通过。该记录是直接 API、真实 ComfyUI 和日志文件验收，不是 Design GUI 或桌面控制台实时分类验收。
- 同日完成一次双参考图 H3 Image Edit 真实生成：任务 `comfy_50bd93f51c11401683efab748430f898` 固定到 `http://10.203.3.52:8001`，ComfyUI prompt 为 `70f6ff57-78c0-416e-a27f-d984eec54153`。两张不同的数据 URL 参考图上传后，history 显示两个独立 `LoadImage` 节点分别接入节点 `32` 的 `images.image_1/2` 和节点 `34` 的 `images.image1/2`。输出 `comfy_file_9cc52519380f4e55bc167d3a8ed5ba77.png` 为 1024×1024 PNG、912,026 字节，SHA-256 为 `c61a9c600b85ead059e1160ca999ccb630702d169a874f261de8d42d70e03acd`；Pillow 完整性及人工查看通过，画面保留蓝色立方体和红色球体。本次只覆盖直接 API 的 2 图路径，不覆盖 3–16 图或打包桌面端多图链路。

#### H3 Image Edit 请求比例与最近任务参数回归（2026-12-10）

- 工作流渲染新增 3 项回归：T2I 的 `size={"width":1536,"height":2048}` 加 `resolution=2K` 当时写入节点 `14` 的 `3:4 (Portrait)` 与 `megapixels=4`；该旧枚举已在 2026-12-11 经真实 `/prompt` 报错确认不被当前节点接受并修正，此处仅保留当时的渲染测试记录，当前行为见 [输入与节点绑定](README.md#四输入与节点绑定) 和下文 2026-12-11 记录；Edit 的 `size="1776x2368"` 把首图链路节点 `56` 改为 `scale dimensions`、`crop=center`，目标宽高均为 32 倍数且比例等于 3:4，`56 → 48 → 50` 链路不变；无比例时节点 `56` 保持 `scale total pixels`。
- 任务存储新增 `params` 摘要列（含旧库 `ALTER TABLE` 迁移），`/__proxy/tasks` 返回该字段，桌面任务表新增“参数”列；`request_parameters` 回归覆盖图片的比例、尺寸、分辨率、参考图数量和 seed，以及视频的比例、时长和 fps。当前行为见 [输入与节点绑定](README.md#四输入与节点绑定)和 [状态、任务与日志显示](README.md#状态任务与日志显示)。
- 2026-12-10 在 `http://10.203.3.52:8000` 用既有上传图提交 `LoadImage → ResizeImageMaskNode（scale dimensions，768×1024，crop=center，附带未使用的 resize_type.megapixels）→ PreviewImage`，prompt `2054fa30-2ce8-4fb5-a42d-9d46eb529c5f`（number 59）成功，临时预览元数据为 768×1024。该探针只证明动态节点忽略非当前模式字段并执行中心裁剪，不是 H3 生成，也不含 Design GUI 或 GPU 推理。
- 同日执行 `.\.venv\Scripts\python.exe scripts\check_quality.py`：Ruff 通过，`Ran 451 tests in 26.556s`，结果 `OK`，退出码为 0。未进行 Edit 真实比例生成的成图内容验收；比例选择交互由渲染回归覆盖。
- 2026-12-10 增加 `ratio_mode`（`center` 默认 / `pad` / `pad_edge` / `pillarbox_blur`）与 `ratio_pad_color`（`white` / `black`）配置开关；三种留边模式在渲染时把首图节点换成 `ImageResizeKJv2`（`keep_proportion` 对应模式，`divisible_by=32`，纯色模式经 `pad_color` 传 `"255, 255, 255"` / `"0, 0, 0"`），并用回归覆盖三种模式的目标尺寸、32 倍数、比例 3:4、图片连线、无比例时仍走 `scale total pixels` 及非法 `ratio_mode` 报错。三实例 `object_info` 均确认存在 `ImageResizeKJv2`，其 `keep_proportion` 支持 `stretch/resize/pad/pad_edge/pad_edge_pixel/crop/pillarbox_blur/total_pixels`。
- 2026-12-10 在 `8000` 上用真实 H3 Edit 成图对比三种参考图处理（`vintage_yellow_taxi.png` 16:9 → 1824×2432，同一提示词与 seed，产物 `generated_files/h3_pad_center.png`、`h3_pad_pad_edge.png`、`h3_pad_pillarbox_blur.png`）：H3 会把留边当作画面内容处理。`center` 满幅无痕迹但左右被裁；`pad_edge` 的边缘色带被重绘成连贯的建筑上层与路面阴影，无可见接缝；`pillarbox_blur` 的模糊条带被保留，底部出现明显的模糊出租车重影。结论：需要保留完整内容时 `pad_edge` 更稳，`pillarbox_blur` 仅适合留边本身希望呈现虚化的场景；`center` 仍是无留边需求时的默认。纯色 `pad` 的白边在节点测试（`generated_files/ratio_pad_*.png`）中保持硬边，未参与本次 H3 对比。基于该结果，随附配置的 `ratio_mode` 默认改为 `pad_edge`，`center` 仍可配置选用；相关比例回归测试改为显式指定 `center`，不再依赖生产配置默认值。
- 2026-12-10 状态面板第三块拆为两列：`MiniMax Design`（运行状态与异常/忙碌提示）与`本地健康监测`（版本/构建/补丁、档案与备份），中间加分隔线；未运行时不再把“本地健康监测”作为状态副标题重复显示。QML 结构由 `test_status_panel_keeps_gateway_detail_lines_at_supported_sizes` 在 1440×900、1280×760、900×560 三种尺寸下核验（四列单元格均存在、单行省略、版本与备份文本正确），面板高度同时由 130 调整为 100 并同步测试断言；已在真实控制台截图中核对默认尺寸下的两列布局与 100 高度，窄宽度下标题和版本行按预期省略；原型 `docs/h3-console-visual-design.svg` 同步为四列状态区、100 高度和含参数列的任务表，并用 Edge 无头渲染核对无重叠。
- 2026-12-10 核对 Design 4.x「生成数量」链路（客户端与本地网关静态检查，未提交真实 ×4 生成）：客户端向本地网关 `/api/generate/image` 传 `count`，网关 `AsyncGenerationProviderAdapter.plan` 按 count 拆成 N 个 `generate:N` 子任务，但向代理发送的 `buildMiniMaxImageBody` 只含 `prompt`、`model`、`image_paths`、`resolution`、`aspect_ratio`，不含 `count` 或 `seed`。因此 ×N 在代理侧表现为 N 次独立生成请求，每次一个任务一张图，无需新增数量字段；代理随机种子使各次结果不同。为避免 ×4 并发时第 4 个请求在无 POST 重试的情况下收到 503，随附配置的 `server.max_active_tasks` 由 `3` 调整为 `4`；ComfyUI 仍为 3 个实例，第 4 个任务排队执行。
- 同日用 `2720×1536` 四视图参考图在 `8000` 直接提交两组 Edit（目标 `1776×2368`、seed `20261210`）：`center` 任务 prompt `a05fbe80-ff52-4236-ae39-2fa4f9ad579f` 输出 1824×2432 满幅画面但裁掉左右内容；`pad` 任务 prompt `1cf6a83b-bbb9-4410-b892-35bed6b4eb56` 同样 1824×2432，四个视图完整保留，但上下出现大面积空白边（模型未填充留白区域），有效画面明显变小。两组产物仅保存在本地 `generated_files/`，未提交；该对比未从 Design GUI 发起，也不构成画质或模型效果验收。

#### H3 Image 比例枚举与极端比例提交校验（2026-12-11）

- 用户提供的真实 `/prompt` 错误确认 `4:3 (Classic)` 不在当前 `ResolutionSelector` 选项中；查询三个实例的 `/object_info/ResolutionSelector` 后，将 `4:3`、`3:4`、`2:3`、`9:16` 的映射分别修正为 `4:3 (Standard)`、`3:4 (Portrait Standard)`、`2:3 (Portrait Photo)`、`9:16 (Portrait Widescreen)`。该全局映射也供 H3 视频使用，但本轮未单独提交视频工作流。
- 新增或更新 `test_t2i_all_design_aspect_ratios`、`test_t2i_extreme_ratio_4k_dimensions` 等回归，覆盖 Design 图片面板的 10 个比例。`3:1`、`1:3` 在 T2I 中绕过节点 `14`：默认分别写入 `1728×576`、`576×1728`，`3:1 + 4K` 写入 `6912×2304`。`test_sixteen_images_preserve_order_and_broadcast_resolution` 另覆盖 Edit 16 图链的 `1K/2K/4K=1/4/16 MP`。最终执行 `.venv/bin/python scripts/check_quality.py`，Ruff 通过，`Ran 456 tests in 9.453s`，结果 `OK (skipped=1)`。
- 使用修复后的完整 T2I API Format 工作流向当前 ComfyUI 提交 12 个探测：8 个预设比例各 `1K`，以及 `3:1`、`1:3` 各 `1K` 和 `4K`，均通过 `/prompt` 校验并返回 HTTP 200。探测未等待出图，已中断并清理本轮队列；这不是真实生成、最终输出尺寸或模型画质验收。当前行为见 [输入与节点绑定](README.md#四输入与节点绑定)。
- 同日 10:08–10:10，重启后的代理完成两个极端比例的真实 T2I：`3:1` 任务 `comfy_09c14b915e4449f1af11804bee0a600f` 在 `8000` 成功，代理下载的 PNG `comfy_file_e7f0deaddf4849f897f23de8e4548282` 经 macOS `sips` 读取为 `1728×576`；`1:3` 首次任务 `comfy_91adb90895e445909540b5b9e59fcfb5` 在 `8001` 的文本编码器阶段因 `comfy_aimdo.model_vbar` 的 `Fault failed: 2` 失败，history 确认节点 `23:5` 输入为 `576×1728` 且不包含节点 `14`，随后新任务 `comfy_4412c461643147e093e72930f8f9c59b` 在 `8002` 成功，下载 PNG `comfy_file_0be4b0ad601a4d73b012a24e0dc585c5` 为 `576×1728`。该失败不是比例枚举或尺寸计算错误；未人工评估极端比例的画面质量。

#### 图片执行错误诊断与有界重试回归（2026-12-12）

- 新增 3 项隔离回归：空消息的 `httpx.ConnectTimeout("")` 在错误摘要中保留 `ConnectTimeout`；图片任务首次等待抛出 `Fault failed: 2` 时在同一实例重新提交一次并可成功，第二次提交前任务为 `submitting` 且旧 `prompt_id` 已清空；其他执行错误不重试。全量执行 `.\.venv\Scripts\python.exe scripts\check_quality.py`，Ruff 通过，`Ran 459 tests in 29.500s`，结果 `OK`，退出码为 0。
- 这些结果使用 Fake 客户端、MockTransport 和临时 SQLite，只验证代理错误分类、状态流转和重试边界；未向真实 ComfyUI 注入执行故障，也未等待自然复现。生产日志与数据库的失败分类见 [Windows 核验记录](VERIFICATION-WINDOWS.md)，当前行为见 [ComfyUI 调度、预检与执行预算](README.md#comfyui-调度预检与执行预算)。

#### 最近任务显示实际执行方与服务（2026-12-20）

- 任务存储：`src/tasks.py` 的 `TaskRecord` 新增 `executor`/`service` 字段，`task_executors` 表新增可空 `service` 列，旧库打开时按 `PRAGMA table_info` 幂等执行 `ALTER TABLE task_executors ADD COLUMN service TEXT`；`mark_submitting(task_id, executor=None, service=None)` 在保留旧式 `mark_submitting(task_id)` 调用的同时，于任务状态更新成功的同一 `BEGIN IMMEDIATE` 事务内写入 `executor='comfyui'` 与推导出的服务，且仅当原有记录执行器为空或同为 `comfyui` 时更新，不覆盖已有 tela 绑定；`mark_tela_submitting(task_id, instance_url, *, service=None)` 把 `executor='tela'` 与路由键写入 `service`。
- 执行方与服务推导：`src/proxy.py` 两处 tela 提交调用传入 `service=route_key`（图片与视频路由键，如 `image.t2i`、`image.edit`、`video.t2v`、`video.keyframes`）；ComfyUI 提交点 `mark_submitting` 传入 `executor="comfyui"` 与 `_comfy_service_label(...)`。该函数按最终选定 `spec` 的模板文件名映射稳定短标签（`api_video_minimax_h3_t2v.json`→`h3 t2v`、`h3 i2v`、`h3 i2v first-last`、`h3 r2v`、`h3 r2v video`、`h3 multiframe`、`h3 control`、`h3 continuation`、`api_image_minimax_h3_image_t2i.json`→`h3 t2i`、`h3 edit`、`qwen multi-shot`、`qwen relight`、`seedvr2 upscale`、`birefnet`、`qwen layered`、`qwen inpaint`、`qwen outpaint`、`qwen panorama`、`music3`），含 `_storyboard` payload 时返回 `storyboard`，未知模板回退去掉 `api_` 前缀的模板文件名，缺失模板或异常输入回退 `workflow_provider`/`provider`/`kind`，不抛异常。`/__proxy/tasks` 返回项新增 `executor`、`service` 字段并保留原有 `provider`。
- 控制台显示：`src/desktop_runtime.py` 的 `task_row()` 第 3 项由 `provider` 改为 `executor · service`（两者皆有）、仅有执行方时为执行方、均缺失时回退 `provider` 或 `-`，8 元组与角色不变；`src/qml/components/TaskTable.qml` 该列表头由“提供方”改为“执行方 / 服务”，列宽基准放宽为 `Math.max(120, Math.min(200, totalWidth * 0.16))`。
- 测试：`tests/test_proxy_state.py` 新增 `ComfyServiceLabelTests` 2 项（覆盖 `config.yaml` 全部 19 个真实模板标签、storyboard、未知模板、测试夹具 `image.json`、缺失模板与 `workflow_provider` 回退）与 `ProxyStateTests::test_recent_tasks_endpoint_returns_executor_and_service`（ComfyUI、tela、旧任务回退）；`tests/test_proxy_tela.py` 新增 `TelaTaskStoreTests::test_service_is_persisted_with_executor_and_reopen` 与 `test_legacy_executor_table_gains_service_column`，并在两处 tela 任务断言补充 `service` 为对应路由键；11 处回退 ComfyUI 场景的 `assertIsNone(task_executor)` 断言改为 `"comfyui"`；`tests/test_desktop_runtime.py` 新增 `test_executor_and_service_replace_provider_in_third_column`。Windows 工作树执行 `tests.test_proxy_state tests.test_proxy_tela tests.test_desktop_state tests.test_desktop_runtime tests.test_desktop_qt`：`Ran 475 tests`，`OK`（offscreen QML）。以上为单元、Fake 客户端与 offscreen QML 模拟验收，未在真实控制台窗口观察新列显示，也未对真实 ComfyUI/tela 任务核对 `service` 落库值。当前行为见 [README 最近任务说明](README.md#状态任务与日志显示)与 [README 任务查询说明](README.md#任务查询去重与并发上限)。

#### H3 视频 adaptive 比例解析与兜底（2026-12-20）

- 故障链路：Design 默认 `ratio=adaptive` 的 H3 视频提交至 ComfyUI 时，`115 ResolutionSelector.aspect_ratio` 收到 `'adaptive'`，不在节点允许的 8 个预设标签内，`/prompt` 返回 HTTP 400 `prompt_outputs_failed_validation`。`src/comfy.py` 新增 `image_dimensions_from_bytes`、`_dimensions_from_data_url` 与客户端 `probe_image_dimensions` / `probe_video_dimensions`（Pillow 解析并按 EXIF 方向旋转；探测使用 `count_asset=False`，不计入素材累计总量，失败返回 `None`）。
- `src/workflows.py` 的 `WorkflowManager.render` 新增可选关键字回调 `probe_image_dimensions` / `probe_video_dimensions`；`_resolve_adaptive_ratio` 在素材上下文填充和绑定容量校验之后、上传与 `_apply_bindings` 之前运行，仅当 `ratio` 或 `aspect_ratio` 规范化后为 `adaptive` 时触发：优先取请求显式像素尺寸，其次依次探测首张参考图、`first_frame_image`、`last_frame_image`、首个参考视频末帧，按对数比例距离在当前 `value_maps.ratio` 可解析预设（缺失时用内置 8 项）中选最近项写回 `ratio` 与 `aspect_ratio`；无素材/探测失败回落 `16:9`，并按 `ratio_dimensions`/`ratio_crop` 重新计算 `image_width`/`image_height`。`tela_video_parameters` 对 `adaptive` 仍返回 `None`，tela 回退语义不变。`src/proxy.py` 的 `manager.render` 调用传入 `comfy.probe_image_dimensions` / `comfy.probe_video_dimensions`。`config.yaml` 的 `value_maps.ratio` 增加 `adaptive: "16:9 (Widescreen)"` 兜底。
- 新增 `tests/test_proxy_state.py::H3AdaptiveRatioTests` 7 项，覆盖首张参考图、`aspect_ratio` 字段与首帧、参考视频末帧推导，无素材/探测失败回落 `16:9`，`value_maps.ratio.adaptive` 映射存在，以及经 `process_task` 的参考图/参考视频两条链路提交的 `115.inputs.aspect_ratio` 均为预设标签。Windows 工作树执行 `tests.test_workflows tests.test_proxy_state tests.test_proxy_tela`：`Ran 320 tests`，`OK`。以上为模拟验收，未向真实 ComfyUI 提交 adaptive 请求或实际重新发送 Design 任务；当前行为见 [README 输入与节点绑定](README.md#四输入与节点绑定)与 [README tela 回退说明](README.md#可选-tela-图片与-h3-视频执行器仅总开关控制)。

#### H3 多参考 Qwen 输入独立降采样回归（2026-12-13）

- 生产 H3 Image Edit 模板为节点 `200`–`215` 增加每路独立的 `ResizeImageMaskNode`，固定 `resize_type="scale total pixels"`、`megapixels=1`；节点 `34` 的 `images.image1`–`image16` 改接这些节点，节点 `32` 及 H3/输出缩放链不变。`config.yaml` 的 `reference_images` 尾部节点列表同步加入对应 Qwen 节点，未使用槽位仍随原链和 `34` 输入一起裁剪，没有新增上传或配置开关。
- `H3ImageMultiReferenceTests` 覆盖 1–16 图顺序、Qwen 节点输入与 1 MP 参数、`34`/`32` 双路来源及尾部清理，聚焦测试全部通过。随后执行 `.\.venv\Scripts\python.exe -m unittest discover -s tests`，`Ran 558 tests in 42.734s`，结果 `OK`；`python -m ruff check tests\test_proxy_state.py` 通过。完整 `scripts/check_quality.py` 的 Ruff 阶段被工作区既有 `src/tela.py` 的 `I001` 阻断，不能记为全量 Ruff 通过。
- 上述结果只证明生产渲染、配置裁剪和任务状态链路；同工作树的一次真实 4K 三图直连 ComfyUI 回归及输出尺寸见 [Windows 记录](VERIFICATION-WINDOWS.md#4k-三图超时定位与-qwen-输入降采样修复2026-12-13)，当前行为见 [README 输入与节点绑定](README.md#四输入与节点绑定)。

#### tela 普通文生图首片模拟接入（2026-12-13）

- 新增 `tests/test_tela_client.py` 与 `tests/test_proxy_tela.py`，并在共享代理状态夹具中隔离 tela 池。覆盖 URL/非回环 API key 校验、独立容量和预检缓存、`/health` 与 `/v1/models`、请求体及 `quant`、相对 URL/图片 ID、同源和重定向边界、HTTP 400/401/429/500 不重试、超时/畸形响应/流中断、下载大小限制与临时文件清理。
- 生产参数回归覆盖缺省 `16:9`/`4MP`（`2560×1440`）、`ratio` 优先于 `aspect_ratio`、1K/2K/4K、显式 `size` 或宽高、`seed=0`/缺失 seed 和无效尺寸；`3:1`、`2K` 的 tela 宽高与同一 payload 的生产 `manager.render()` 节点值均为 `3456×1152`。当时仅针对 t2i 首片的资格矩阵确认参考图编辑、Storyboard、Vibe、专用图片工具、其他 provider、多图和无效 prompt 不进入 tela；后续普通参考图编辑首片见下文。
- 调度与状态回归覆盖默认关闭零 tela 调用、提交前预检/尺寸/容量失败回退、节点满载直接走 ComfyUI、请求发出后失败和下载失败不回退、活动计数释放、任务 ID/provider/指纹不变、活动任务复用、`mark_tela_submitting()` 先于生成、旧库 `tasks` 表结构不变、旁路表级联删除、tela 历史任务在禁用后取消/恢复不查询或重投 ComfyUI，以及 Fake tela 成功后的任务查询和 `/__proxy/files/{file_id}` 下载。桌面普通设置保存及无效字段修复均保留 `tela` 段。
- 最终执行 `.\.venv\Scripts\python.exe scripts\check_quality.py`：`ruff check src tests scripts` 通过，`Ran 585 tests in 32.922s`，结果 `OK`，退出码为 0。该结果只证明当前工作树的模拟协议、生产配置渲染、SQLite 状态和既有回归；该次测试没有向真实 tela 节点或 GPU 提交生成，模拟本身不证明模型兼容性、性能、画质或 Design 实机显示。当前行为见 [README 的 tela 章节](README.md#可选-tela-图片与-h3-视频执行器仅总开关控制)；后续 Windows 真实服务预检及真实出图/下载见 [Windows 真实出图记录](VERIFICATION-WINDOWS-TELA.md#tela-真实出图下载与性能画质抽样2026-12-13)，剩余边界见 [Windows 未验证项](VERIFICATION-WINDOWS.md#未验证)。
- 同日将本机 `config.yaml` 切到 `tela.enabled: true` 后，桌面 `test_source_python_launcher_adopts_only_verified_actual_listener` 暴露出对真实 8787 监听的环境依赖；已在该测试中固定 `sys.platform=darwin`，不再向运行中的代理发送关闭请求。停止空闲代理并在无 8787 监听环境重跑 `check_quality.py`，Ruff 通过，`Ran 585 tests in 29.543s`，结果 `OK`。

#### tela 图片编辑资格、协议与提交边界回归（2026-12-13）

- 当前工作树先运行 `.\.venv\Scripts\python.exe -m unittest discover -s tests -p "test_*tela*.py" -v`，随后运行 `.\.venv\Scripts\python.exe scripts\check_quality.py`：Ruff 通过，592 个单元测试全部成功，退出码 0。该数量只对应本次工作树，不代表真实生成、长稳或画质验收。
- `test_proxy_tela.py` 覆盖编辑独立开关、普通 minimax 资格与专用请求排除、比例/尺寸/seed 映射、参考图顺序和 data URI、执行器记录、禁用时不创建 tela 请求、参考图准备或请求体构造在提交前失败可回退，以及写入 submitting 后生成失败不回退 ComfyUI、不跨节点重试；同时断言任务 payload、params、指纹和主任务表没有 `route_key`。既有恢复、取消和 `task_executors` 测试继续覆盖两类 tela 任务共用的状态分流。
- `test_tela_client.py` 覆盖 `POST /v1/images/edits` 的 JSON `images` 数组、可选 `size`、响应图片 ID 与同源 URL 解析，以及 0/17 张参考图、宽高不成对和请求体超过测试上限时的本地校验。参考图 HTTP 下载复用既有 ComfyUI 素材安全链路；其私网、重定向和大小限制由既有下载测试覆盖，本轮真实样本使用 data URI 输入。
- 一次真实 Windows 双图编辑、输出元数据和预览见 [tela 核验记录](VERIFICATION-WINDOWS-TELA.md#tela-真实双图编辑与模拟回归2026-12-13)。该次成功只证明对应本机 tela 版本、两张输入、固定 seed 和省略 `size` 的链路，不覆盖其余图数、显式尺寸、恢复/取消或多节点。

#### tela 编辑素材准备与累计大小回退回归（2026-12-14）

- `ProxyTelaTests` 新增两项回归：一项通过生产 `ComfyUIClient` 素材下载器和 `httpx.MockTransport` 读取 HTTP、HTTPS 与 data URL 三路参考图，校验 MIME 规范化、顺序及临时输入文件清理；另一项使用两张参考图和测试中临时调低的累计阈值，确认原始字节超过 tela 参考图累计上限后在提交前回退 ComfyUI，且不留下 tela executor 或活动计数。当前限额以 [README](README.md#可选-tela-图片与-h3-视频执行器仅总开关控制) 为准。
- 在 Windows 开发环境执行 `$env:QT_QPA_PLATFORM='offscreen'; .\.venv\Scripts\python.exe scripts\check_quality.py`：Ruff 报告 `All checks passed!`，`Ran 603 tests in 33.571s`，结果 `OK`，退出码为 0。本轮只增加测试和同步文档，未改变生产路由、限额或状态逻辑。
- MockTransport 不等于真实远端 HTTP 服务，Fake tela/ComfyUI 不等于真实 GPU 执行；该次模拟回归未发起真实生成、真实 HTTP(S) 素材下载或真实取消/重启恢复。后续同日真实服务抽样已补做显式 `size=1536x864`、真实 HTTPS 双参考图的成功编辑，以及一次 `submitting` 阶段强制中断后的重启失败分流；任务 ID、哈希、输出和限制见 [Windows 真实记录](VERIFICATION-WINDOWS-TELA.md#tela-真实双图编辑与模拟回归2026-12-13)。真实大小边界、正常/远端取消及其余恢复范围仍以 [Windows 未验证项](VERIFICATION-WINDOWS.md#未验证)为准。
- 同日新增 `test_eight_specialized_image_capabilities_are_excluded_from_tela`，覆盖 Redraw、Erase、360° 全景、Outpaint、Remove background、Layer decompose、Multi-shot 和 Relight 的 provider、`workflow_provider`、内部素材标记及 Vibe DAG 标识；两项资格函数在 t2i/edit 调用形态下均返回 `None`，不会生成 tela `route_key`。再次执行 `.\.venv\Scripts\python.exe scripts\check_quality.py`：Ruff 通过，`Ran 604 tests in 35.000s`，结果 `OK`，退出码为 0。本次只新增回归和同步范围文档，未改变生产路由逻辑，也未发起真实 GPU 生成。

#### tela 标准 H3 T2V Design 转换与异步任务回归（2026-12-14）

- `tests/test_proxy_tela.py` 覆盖标准 `minimax_v3` 无媒体 T2V 的资格边界：非 H3、显式执行器、续片 provider、非空首末帧/参考图/参考视频/参考音频/URL/续片路径均不进入 tela，空媒体字段不影响资格；同时覆盖 `generate_audio`/`audio` 映射、非法音频和 `adaptive` 比例等提交前回退。生产配置样本 `duration=6`、`resolution=2K`、`ratio=16:9`、`seed=7` 经当时的 `tela_t2v_parameters()`（现 `tela_video_parameters()`）转换为 `1536×864`、144 帧和 seed 7，未把该结果描述为精确 1 MP 或 ComfyUI 同分辨率。
- Fake tela 回归覆盖 `POST /v1/videos` 请求体、缺失 seed、轮询状态、MP4 下载、成功后的 DELETE、Design 任务查询和 `/__proxy/files/{file_id}`；取得 job ID 后的 wait unknown 可在禁用 tela 时按原实例恢复，取得 ID 后取消保留恢复，create unknown 无 ID 时失败且不重复提交。图片与视频预检分别使用 `"image"`/`"video"` 缓存键。`tests/test_tela_client.py` 使用 `httpx.MockTransport` 验证 POST、GET job、GET content、DELETE 的路径、Bearer 鉴权、请求体、queued→completed 和视频输出文件名/媒体类型。
- Windows 开发环境先运行 `.\.venv\Scripts\python.exe -m unittest discover -s tests -p "test_*tela*.py" -v`：`Ran 49 tests in 1.961s`，结果 `OK`；随后运行 `.\.venv\Scripts\python.exe scripts\check_quality.py`：Ruff `All checks passed!`，全量 `Ran 613 tests in 28.436s`，结果 `OK`，退出码 0。该结果只证明当前工作树的模拟协议、生产参数转换、SQLite 状态与恢复分支及既有回归，不代表真实 tela GPU 生成、真实取消/重启、长稳、并发或 Design 端到端验收。当前行为见 [README 的 tela 章节](README.md#可选-tela-图片与-h3-视频执行器仅总开关控制)；唯一直接 HTTP 真实视频样本见 [tela 核验记录](VERIFICATION-WINDOWS-TELA.md#tela-最小-t2v-视频协议gpu-探针2026-12-14)，剩余事项见 [Windows 开发计划](DEVELOPMENT_PLAN-WINDOWS.md#二p2补齐-tela-视频真实样本与恢复边界)。

#### tela 无参考全景 T2I 模拟回归（2026-12-14）

- 资格测试确认只有 `provider=openai`、`workflow_provider=panorama` 且无参考画布的 T2I 返回 `image.t2i`；关闭 tela、其他 provider/workflow、非 T2I、带 `panorama_reference` 或 `n=2` 均不进入。有参考全景继续走 Qwen-Image-2.1 专用链路。
- 调度与输出回归覆盖：ComfyUI 有空闲实例时不创建 tela client；占用全部 ComfyUI 实例后，空闲 tela 可执行任务，提交宽高为 `2880×1440`，任务执行器和实例 URL 正确，ComfyUI 无提交，tela 活动计数归零，tela 下载结果调用既有全景接缝混合。
- 使用生产 `config.yaml` 对代表性 payload 调用 `WorkflowManager.spec_for()` 与 `tela_t2i_parameters()`，`2880×1440`、`4096×2048` 均与全景 spec 的尺寸一致，seed 保持为 `11`；没有渲染或提交旧模板。
- 2026-12-14 执行 `scripts/check_quality.py`，Ruff 通过，全量 `632` 个单元测试通过（`OK`）。本轮只有 Fake tela/ComfyUI、资格/调度和生产配置转换证据，没有真实 tela 全景 GPU 样本、新增真实 ComfyUI 全景样本或 Design GUI 端到端验收；既有全景真实生成记录不替代 tela 证据。当前规则见 [README 全景路由](README.md#21-minimax-design-图片工具路由)和 [tela 调度](README.md#可选-tela-图片与-h3-视频执行器仅总开关控制)。

#### tela 首末帧与普通 R2V 模拟回归（2026-12-14）

- `tests/test_proxy_tela.py` 覆盖 T2V、首帧、末帧、首末帧、普通 R2V 和固定四关键帧的资格分流，以及 `reference_videos`、`video_url`、续片路径、独立音频、空白 prompt 等排除条件。`test_video_first_and_last_frames_are_sent_as_data_uris` 校验首末帧下载后写入顶层 `first_frame`/`last_frame`；`test_video_r2v_images_and_audio_keep_type_order_in_refs` 校验图片在前、音频在后的 `refs` 顺序；`test_unsupported_reference_audio_format_falls_back_to_comfyui` 校验未放行音频格式在取得 job ID 前回退。
- `tests/test_tela_client.py` 覆盖可选 `first_frame`/`last_frame`/`refs` 请求体、256 MiB JSON 检查，以及 `video` 与新增 `video_ref` 的独立模型预检和缓存：FL2VA 模型不能通过 Ref2VA 预检，配置 `video_ref_model` 后才通过。共享素材夹具记录图片/音频下载，生产 R2V 测试按当前配置补齐 3 个音频绑定，未以基础视频 spec 冒充 R2V 能力。
- 使用当前 `config.yaml` 实际加载和核对：未知配置路径为空，R2V spec 允许最多 3 段参考音频且存在 3 个音频节点绑定；代表性 R2V 参数可转换为约 `1536×864`、144 帧。该结果属于生产配置和参数转换核对，不是真实 GPU 生成。
- Windows 开发环境执行 `.\.venv\Scripts\python.exe -m unittest discover -s tests -p "test_*tela*.py" -v`，`Ran 64 tests`，结果 `OK`；随后执行 `.\.venv\Scripts\python.exe scripts\check_quality.py`，Ruff 通过、全量 `Ran 632 tests`，结果 `OK`，退出码 0。
- 本轮全部为单元、ASGI、Fake ComfyUI/tela 和生产配置模拟证据，没有提交真实首末帧或 Ref2VA 生成，也没有 Design 端到端验收；不证明首末帧保持、图音提示词语义、音轨、实际帧数、画质或大请求体的节点上限。当前资格与回退边界见 [README tela 章节](README.md#可选-tela-图片与-h3-视频执行器仅总开关控制)，真实样本和恢复事项见 [Windows 开发计划](DEVELOPMENT_PLAN-WINDOWS.md#二p2补齐-tela-视频真实样本与恢复边界)。

#### tela Storyboard 与图片高清接入回归（2026-12-14）

- 已补充精确 Storyboard DAG 资格、八类排除与其他 Vibe 隔离、高清单图和有效缩放参数矩阵、宽高优先于倍数、非法宽高/倍数及 NaN/Inf、独立 upscaler 预检与请求体、关闭开关和提交前失败回退、写入 `submitting` 后失败不回退等测试。`test_storyboard_asgi_uses_production_dag_payload_on_tela` 使用真实 `storyboard.image_request()` 转换后的 ASGI payload，确认当前带参考图的 Storyboard 进入 tela `image.edit`；通用同步图片执行器记录的重启恢复和取消用例确认不会查询或重投 ComfyUI。
- 生产 `config.yaml` 加载检查返回 `unknown_config_paths=[]`；`enhance` 与 `storyboard` 分别选择 `workflows/api_image_seedvr2_upscale.json` 和 `workflows/api_image_minimax_h3_image_edit_16.json`。该文件当前 `image_edit_enabled=false`，因此 Storyboard 不会进入 tela，需显式开启编辑开关；高清分支受 `enhance_enabled=true` 和 tela 总开关控制。
- 定向 `test_proxy_tela`、`test_tela_client`、`test_storyboard_dag`、`test_proxy_state` 均通过。最终执行 `scripts/check_quality.py`：Ruff `All checks passed!`，`Ran 623 tests in 29.816s`，结果 `OK`。
- 本轮全部为单元、ASGI、生产配置选择和 Fake tela 模拟证据，没有真实 Storyboard/高清 tela GPU 样本，也没有 Design 端到端验收；既有 SeedVR2 ComfyUI 真实放大记录不等同于 tela upscaler 验证。当前资格、协议、配置和恢复边界见 [README tela 执行器](README.md#可选-tela-图片与-h3-视频执行器仅总开关控制)。

#### tela 取消、恢复与错误分支补充回归（2026-12-15）

- `tests/test_tela_client.py` 新增/增强：`test_build_video_body_adds_keyframes_and_refs_only_when_present` 断言紧凑 JSON 字节数恰好等于 `TELA_MAX_VIDEO_REQUEST_BODY_BYTES` 时通过、少 1 字节抛 `TelaError`（含 “256 MiB”）；`test_video_wait_status_errors_retries_and_timeout` 覆盖 `failed`/`cancelled`/`canceled`、404、403、未知状态、500 重试后成功及截止时间已过直接抛 `TelaSubmissionUnknown("等待超时")` 且不再请求；`test_video_create_and_delete_errors` 覆盖 create 连接错误（`TelaSubmissionUnknown`，结果未知）、HTTP 413（`TelaError` 且仅请求一次）、DELETE 404 忽略和 DELETE 400 抛错。
- `tests/test_proxy_tela.py` 新增/增强：create 阶段 `TelaError`（HTTP 413）直接失败、无 `provider_task_id`、`executor=tela`、无 wait/download/delete、无 ComfyUI 提交、不调度恢复；`video_download_error` 失败保留 `provider_task_id`、不删除远端 job、不调度恢复；`delete_video` 抛错仍保持 `success`；`block_video_create` 期间取消得到 `failed`（“取得远端任务 ID 前已取消，不进入自动恢复”）、`provider_task_id is None`、无恢复、活动计数归零；删除阻塞后 `recover_task` 直接成功且 `create_video` 仍只调用 1 次、`wait_video` 2 次、download/delete 各 1 次；`unknown` 后关闭并重开 `TaskStore(output_dir, db_path)`，状态、`provider_task_id` 与执行器记录保持，`recover_task` 成功且无重复 create。
- 2026-12-15 在 Windows 执行 `.\.venv\Scripts\python.exe scripts\check_quality.py`：Ruff 通过，全量 `Ran 660 tests`，结果 `OK`，退出码 0（较上一轮基线的 653 项增加 7 项）。本轮只补充模拟断言，未改变生产路由或恢复语义；真实服务抽样（远端 job 被删、强杀重启恢复、优雅关停排空、客户端 RST 断连）见 [Windows 恢复抽样记录](VERIFICATION-WINDOWS-TELA.md#tela-视频远端取消重启恢复与客户端断连真实抽样2026-12-15)，模拟通过不代表真实 GPU 取消或重启验收。
- 同日另取得三组真实调度/恢复样本（容量跨类型共用与满载跳过、多 base URL 失效节点回落、图片无远端 ID 强杀重启按失败收尾）与一次 4 图编辑样本，随后对 N=5–16 每个数量各取得一次经生产代理的编辑样本（共 12 个全部成功，三个 `<Picture N>` 锚点全部落位）；以上均不涉及生产代码改动，证据见 [Windows 容量抽样记录](VERIFICATION-WINDOWS-TELA.md#tela-单节点容量跨类型共用满载跳过与多-base-url-失效节点回落2026-12-15)与 [Windows 编辑数量记录](VERIFICATION-WINDOWS-TELA.md#tela-参考图编辑-1-至-16-图经生产代理的真实样本2026-12-15)。

#### SeedVR2 高清增强模拟接入（2026-12-12）

- 新增 3 项隔离回归，覆盖目标宽高规范化及无效/缺失参数云端透传、目标宽高优先于 `multiple` 的模板裁剪、倍数模式、任务尺寸摘要，以及模拟 `/prompt`、history 成功后的文件记录和 enhance 查询响应。生产 `config.yaml` 可加载并渲染 `image.enhance`；模拟执行只提交一次，目标模式保留宽高/crop 且删除 multiplier，倍数模式反之。
- 执行 `.\.venv\Scripts\python.exe scripts\check_quality.py`：Ruff 通过，`Ran 462 tests in 28.750s`，结果 `OK`。这些结果使用假 ComfyUI 客户端、MockTransport、临时 SQLite 和本地渲染，不消耗真实 GPU，也不证明模型预检、权重加载或输出画质。
- 2026-12-12 权重部署前对 `8000`、`8001`、`8002` 只读查询 `/object_info`：`SeedVR2Preprocess`、`SeedVR2Conditioning`、`SeedVR2PostProcessing` 和 `ResizeImageMaskNode` 均存在，但三个实例的 `UNETLoader` / `VAELoader` 可用模型列表当时均不含 `seedvr2_3b_int8_convrot.safetensors` 与 `seedvr2_ema_vae_fp16.safetensors`，因此当时未提交真实 SeedVR2 `/prompt`。同日稍后权重已由用户部署，三实例复查及一次真实生成见 [SeedVR2 直接代理真实放大](VERIFICATION.md#seedvr2-直接代理真实放大2026-12-12)。当前模型文件名、目录和下载来源见 [README](README.md#31-实际模板)。

#### 图片 provider 入口收紧（2026-12-12）

- 该轮模拟回归确认当时收紧后的非 `minimax` 图片生成 provider 边界，`enhance` 的有效缩放参数进入 SeedVR2，旧本地任务仍按 kind、provider 匹配查询。后续新增的重绘、擦除、扩图、全景和图层白名单以 [README 请求接管规则](README.md#二请求接管规则)为准。
- 实际执行 `scripts/check_quality.py`：Ruff 通过，全量 **484 项** unittest 通过（25.357 秒）。该轮 provider 收紧回归未提交真实 ComfyUI 生成、云端图层拆分或高清增强任务，不将本次模拟回归记为上述验收。

#### Seedream 重绘与 Nano 扩图白名单回归（2026-12-12）

- 新增隔离测试覆盖：真实形态 Seedream 5.0 Pro 单图重绘进入本地调度；固定擦除提示词、无 bbox、非法坐标、错误模型和 3 图请求均云端转发；Nano Banana V1 扩图白名单经实际 ASGI 路由调用完成本地任务等待、JSON 序列化和文件 URL 返回，普通提示词云端兜底；同步等待的任务失败映射 502、超时映射 504；生成请求生命周期包含 Nano V1 路径。
- 执行 `.\.venv\Scripts\python.exe scripts\check_quality.py`：Ruff 通过，`Ran 487 tests in 28.608s`，结果 `OK`。测试使用临时 SQLite、假任务/文件记录和 Mock 转发，不提交真实 ComfyUI 或云端生成；界面显示由 offscreen QML 测试覆盖。
- 当前白名单、同步等待和 Nano 扩图的本地边界见 [README 图片工具路由](README.md#21-minimax-design-图片工具路由)。

#### Seedream 重绘/擦除切换 Qwen 局部重绘（2026-12-13）

- `config.yaml` 的 `seedream_redraw` 与 `seedream_erase` 改为共用 [workflows/api_image_qwen_edit_2511_inpaint.json](workflows/api_image_qwen_edit_2511_inpaint.json)，旧 `api_image_minimax_h3_seedream_redraw.json`、`api_image_minimax_h3_seedream_erase.json` 已删除。绑定：原图 `7.inputs.image`、框内涂黑画布 `8.inputs.image`、mask `9.inputs.image`、提示词 `12.inputs.prompt`、seed `16.inputs.seed`；重绘第二张图经 `20.inputs.image` 和 `12/14.inputs.image2`，未命中时裁剪节点 `20` 与 `image2`。两份 spec 均不再声明 `resolution_megapixels`，输出尺寸保持首图原图尺寸。
- `image_erase.py` 的 `prepare_inpaint_payload()` 先由 `ComfyClient.fetch_image_bytes()` 下载首图（按 EXIF 方向解码、像素上限 8000 万，内部下载不计入素材累计总量），把多个 bbox 取并集生成原图尺寸灰度 mask 和同尺寸“框内涂黑”画布；提示词覆盖为“只修改画面中黑色方块区域：<清理 bbox 后的指令>。区域外的其他画面内容保持不变。”，擦除使用固定指令，要求完整移除框内物体并按四周地面、墙面或家具的纹理、交界线、透视线和光照延续补全，禁止纯色块与轮廓残影。内部字段仍为 `erase_mask` 与新增的 `inpaint_canvas`，二者在任务指纹和参数摘要之后注入，不进入 SQLite 摘要。
- 测试：`tests/test_image_erase.py` 改为断言 Qwen 模板渲染（节点 `7`/`8`/`9`/`12`/`16`/`18`/`21`/`22`、mask 与画布先于参考图上传、第二参考图可选裁剪、提示词区域约束），`tests/test_proxy_state.py` 改为断言处理阶段同时注入 mask 与画布并保留固定擦除语义；2026-12-13 实际执行 `scripts/check_quality.py`，Ruff 通过、`Ran 525 tests in 30.844s`、结果 `OK`。
- 2026-12-13 用生产配置渲染的 Qwen 工作流在 `8000` 直接提交 `/prompt`：重绘把椅子替换为盆栽，耗时 14.7 秒，框外平均差 0，未见方形接缝。擦除首轮使用旧通用指令时出现低纹理平面；随后固定指令改为要求完整移除目标并延续周围纹理、交界线、透视和光照，相关提示词与节点绑定回归通过。更新前后的同底图、同 bbox、各 3 个 seed 对照见 [Windows 擦除提示词 A/B](VERIFICATION-WINDOWS.md#擦除提示词-ab2026-12-13)，该轮新指令的 3 个 seed 均移除目标，未再出现整块平面。
- 多框直连抽样覆盖“椅子+纸箱”和“椅子+书本”各 3 次，共 6 个任务：椅子 6/6 移除后纹理标准差与源图接近；纸箱 2/3 基本移除但补全偏暗、1/3 残留箱状块；书本 3/3 未自然补全。6/6 任务框外逐像素差为 0 且多框互不干扰，明细见 [Windows 多框抽样](VERIFICATION-WINDOWS.md#擦除多框直连-gpu-抽样2026-12-13)。这些结果只说明样本质量，不代表所有物体均能可靠擦除。
- 重绘与擦除的 ASGI 路由、生产模板渲染、模拟任务处理和开关关闭时云端转发均已有回归覆盖；擦除框选按 Design 的矩形 bbox 输入模拟。仍属能力局限的是画质与泛化：少量真实样本不能证明可替代官方擦除，第二参考图和真实客户端压缩图的质量覆盖也有限。

#### Nano 扩图几何恢复最小闭环模拟回归（2026-12-12）

- 新增 `tests/test_image_outpaint.py` 5 项测试，覆盖缩放/未缩放合成画布的原图几何恢复、mask 黑白区域、原 payload 不变、内容不匹配与纯白/异常宽高比拒绝，以及真实 [config.yaml](config.yaml) 渲染 `nano_outpaint` 时的画布和 mask 绑定、seed、megapixels、节点 `208` 合成与可选参考图裁剪。
- `tests/test_proxy_state.py` 新增 3 项代理回归：成功路径注入 mask 且不改变任务指纹/参数摘要和原 payload；分析图下载失败、几何不可靠两种情况均将任务标记失败（2026-12-13 起不再做近似降级）；无 `org_input`、空值或多图时不选择 `nano_outpaint`。
- 2026-12-13 行为调整：路由在调度前用 `_outpaint_geometry_recoverable()` 预检画布与原图，不可恢复时以 `nano_outpaint_geometry_unrecoverable` 转发云端；后台准备阶段若仍失败则标记任务失败，避免输出未扩展且无原图保护的图片。模拟回归覆盖预检不通过时转发、以及准备失败时任务失败两条路径；`tests/test_image_outpaint.py` 5 项与 `tests/test_proxy_state.py` 相关用例通过，Ruff 通过。
- 实际执行 `.\.venv\Scripts\python.exe scripts\check_quality.py`：Ruff 通过，`Ran 521 tests in 27.247s`，结果 `OK`，退出码 0。测试使用合成图片、临时 SQLite 和 Fake ComfyUI，不消耗真实 GPU，也不覆盖真实压缩图片的配准效果。
- 对 `8000`、`8001`、`8002` 三台实例只读查询 `/object_info`，按生产 `nano_outpaint` 完整 77 节点模板核对节点类、模型引用、输入名/动态输入父键、源节点及输出槽，三台均返回 PASS。未调用 `/prompt`、未上传图片或提交任务；该结果不证明值类型、必填项完整性、实际采样、latent 尺寸、mask 质量、原图保持或最终输出正确。当前规则见 [README](README.md#21-minimax-design-图片工具路由)。

#### 去背景、图层拆分与同步任务调度回归（2026-12-12）

- 新增去背景路由测试，覆盖 `image_path` 到 `image_paths` 的规范化、`remove-background` 任务身份与查询，以及空/缺失/非字符串图片字段的云端转发。
- 新增图层路由测试，覆盖完整图与各图层按实际保存文件名分类、`base_image_url`、顺序 `z_index`、空尺寸字段及不支持参数的云端转发；真实主配置渲染测试覆盖两个 provider 的单图上限、BiRefNet 反相 mask、Qwen prompt/seed、层数绑定、步数和输出前缀。层数在 2026-12-13 改为可请求：`layers` 缺省 2、允许 1–16，模板 node `12.inputs.layers` 由该字段绑定，响应要求完整图加至少一个图层，见下条。
- 新增 `test_sync_image_background_tasks_only_run_once`，验证同步等待会接管并清空原 `BackgroundTasks`，响应后的再次调用不会重复执行 worker。
- 2026-12-13 图层拆分层数放开：只读核对 Windows `4.0.22` 客户端网关后确认，云端按图片内容返回可变层数、客户端以 `primary`、`primary_2`… 动态接收且运行后才知道层数，`mapLayerDecomposeResponse` 最多接收 16 层并按 `z_index` 排序，渲染层不存在按图层 `size`/`bounding_box` 定位的代码。据此把 `layers` 改为可请求字段（缺省 2、允许 1–16，布尔和非整数拒绝），绑定模板 `12.inputs.layers`，响应校验由“正好 2 层”改为“完整图加至少 1 层”。测试覆盖默认 2 层写入、3 层请求与响应、缺少图层时 502、非法层数转发云端，以及生产配置渲染出 `layers=4`；`prompt`/`seed` 原已绑定，本次未改。
- 最终在 Windows 工作树执行 `.\.venv\Scripts\python.exe scripts\check_quality.py`：Ruff 通过，`Ran 513 tests in 30.932s`，结果 `OK`，退出码为 0。测试使用临时配置、Fake ComfyUI 和 offscreen QML，不替代真实 GPU 生成；真实直接代理证据见上文。

#### ComfyUI 模板索引只读复核（2026-12-12）

- 对三个外部 ComfyUI 实例只读查询系统信息和 `/templates/index.json`，三份索引均成功取得。版本、候选模板名称及其适用边界见[能力调研及代理对照](docs/topic-minimax-design-capability.md#2026-12-12-三实例版本与候选模板索引)。本轮未做全量 `object_info`、权重或鉴权核验，未提交这些候选工作流的真实生成。

#### 多角度 Vibe Qwen 引擎模板回归（2026-12-12）

- 新增 `workflows/api_image_qwen_edit_2511_multiangle.json`：从官方 `template_qwen_multiangle.app` 的 Qwen-Image-Edit-2511 子图展开为 API Format，固定 Lightning 4-step、CFG 1、`euler`/`simple`，并把 `<sks>` 视角短语绑定到正向提示词节点 `13`；`config.yaml` 新增 `image.multi_shot_qwen` 与 `desktop.multi_shot_engine: qwen`，设为 `h3` 时回退 `image.default.edit`。
- `DesignVibeTests` 新增三项：Qwen 模板离线渲染（提示词、上传图、4 steps、CFG 1、`SaveImage`）、`h3` 引擎仍选择 H3 Image Edit 模板、`multi_shot_engine()` 从用户 YAML 即时重读且非字符串值不生效。`-k multi_shot` 的 4 项测试通过；`scripts/check_quality.py` 全量运行通过（Ruff 无问题，`Ran 524 tests`）。
- 用真实 `http://10.203.3.52:8000/object_info` 预检新模板：`CameraAngle`、`FluxKontextImageScale`、`TextEncodeQwenImageEditPlus`、`FluxKontextMultiReferenceLatentMethod`、`CFGNorm`、`UNETLoader` 等节点均存在；首次预检仅缺 `qwen_image_edit_2511_int8_convrot.safetensors`、`qwen_image_vae.safetensors`、`qwen-image-edit-2511-multiple-angles-lora.safetensors` 和 `Qwen-Image-Edit-2511-Lightning-4steps-V1.0-bf16.safetensors`，因此当时拒绝提交。
- 四个权重经 ModelScope 下载到本机 `D:\comfy-models-staging`（UNet 19.09 GB、VAE 0.24 GB、两个 LoRA 0.27 GB 与 0.79 GB），SHA-256 与 HuggingFace LFS `oid` 全部一致，由用户手动复制到 ComfyUI 主机模型目录；代理不负责分发。复制后三实例 `UNETLoader`、`VAELoader`、`LoraLoaderModelOnly` 枚举均出现对应文件。
- 随后用生产配置、上传真实房间图并通过 `WorkflowManager.render` 生成的同一工作流直接提交 `POST /prompt`：`(90,15,5)` 27 秒、`(225,60,10)` 37 秒，输出均 1392×752，保存在 `generated_files/multi-angle-acceptance-20261212/`。目视可见方位和俯视程度跟随提示词，但门、墙面和房间形状被重绘。该样本只覆盖单张宿舍图，不构成身份、物体数量或布局保持验收；开关关闭回退由模拟回归覆盖，显存/并发预算仍未验证。
- LoRA 强度调优：模板改为 `strength_model: 0.85`，在同一上传图、固定种子（`12345`/`67890`）下对 `1.0` 与 `0.85` 各跑两组，四张结果保存在 `generated_files/multi-angle-lora-strength-20261212/`，热加载后单次 14–18 秒。两组对照中 0.85 的桌面物件（显示器支架、杯子、书）和窗户更完整，方位与俯视程度无明显退化；单种子样本不足以证明质量优势，故只记录该取值，不宣称优于 1.0。

#### 多角度 Vibe H3 接管自动化回归（2026-12-12）

- 新增 `DesignVibeTests` 及桌面设置/QML、桌面运行时和双平台启动环境回归，覆盖 CameraAngle 边界、三个数值的指纹与任务摘要、用户 YAML 即时重读、开关开闭、提交与轮询映射、未知 run 及其他 `/vibe/` 路径的 Vibe 上游透传、排空门禁、设置保存无需重启，以及 `HILO_VIBE_BASE_URL` 启动环境。
- 在 Windows 工作树执行 `.\.venv\Scripts\python.exe scripts\check_quality.py`：Ruff 通过，`Ran 473 tests in 28.151s`，结果 `OK`，退出码为 0。测试使用 MockTransport、假 ComfyUI 客户端、临时 SQLite 和 offscreen QML，不消耗真实 GPU，也不代表真实 Design 或 Vibe 服务已验收。当前行为与限制见 [README](README.md#多角度-vibe-dag)。

### 可靠性、安全与发布工程

#### 2026-12-10 可靠性、安全与发布工程回归

- 提交对账、取消/孤儿恢复、请求生命周期和关闭排空新增故障注入与并发回归，覆盖完整查询轮次、部分实例失败、独立预算、停止后尚未启动的 worker、迟到取消和无 worker 活动指纹。任务存储回归覆盖锁顺序、SQLite 锁外文件 IO、完成事务失败回滚、非法数据库路径，以及清除清单 version 2 可信输出根、篡改拒绝和 version 1 显式匹配迁移。
- ComfyUI 隔离测试覆盖私网/回环/链路本地 IPv4 与 IPv6、DNS 多地址、userinfo、允许列表、显式例外和重定向复核，以及错误响应最多保留 2000 字节；FFmpeg 测试覆盖成功、空输出、非零退出、启动失败、超时和取消后的 kill/reap。远程访问配置与中间件覆盖非回环授权、缺失/错误/重复/混合凭据及常量时间比较。
- 桌面状态与 Qt 回归覆盖严格停止、PID/启动令牌不匹配、探测异常与过期结果、有界探测队列、自有子进程终止、清除清单输出根、版本诊断和无效配置二次确认。macOS 适配器以临时安装和 fake 健康响应覆盖 `project_root`、`project_id`、`instance_id` 任一不匹配及查询失败；Windows 入口测试覆盖 `-InspectGateway`、互斥和三个脚本的 Python 3.10+ 门禁。上述均为 mock、临时目录、ASGI 或 offscreen 测试，不是真实 macOS/Windows 客户端、原生对话框或进程复用实机验收。
- 2026-12-10 在 Windows 11、Python 3.12.10 下将虚拟环境对齐锁定依赖后执行 `.\.venv\Scripts\python.exe scripts\check_quality.py`：Ruff 报告 `All checks passed!`，`Ran 438 tests in 26.562s`，结果 `OK`，退出码为 0。`test_release_engineering.py` 另覆盖锁文件中的 Python 3.10 兼容版本和统一版本源。
- 2026-12-10 网关并发边界自动化新增旧平铺备份 manifest 缺少 `original_sha256` 时拒绝恢复，以及补丁、恢复和显式替换在备份或备份校验后、实际 `atomic_write` 前发现 Build 变化时阻断的故障注入；macOS/Windows 适配器均接入写入前复核。macOS 网关 **30 项**、Windows 网关 **35 项**测试通过，最终全量结果见 [macOS 核验记录](VERIFICATION-MACOS.md#控制台清除轮转与持续轮询组合复验2026-12-10)。该复核不是与外部升级安装器之间的原子互斥，不能冒充真实跨 Build 升级或并发安装验收。
- 依赖锁已通过 uv 的 Python 3.10 解析及若干 Windows/macOS wheel 兼容 dry-run，但未在真实 Python 3.10 解释器运行测试。当前行为见 [README](README.md)，Windows 最终构建与冻结包边界见 [Windows 核验记录](VERIFICATION-WINDOWS.md#锁定依赖下的最终-windows-构建与冻结包冒烟2026-12-10)。

#### 非 tela 状态机、查询/模板与桌面冗余清理回归（2026-12-13）

- Storyboard 删除独立图片处理循环并复用普通图片主状态机；运行期间的提交未知只读对账、特定 `Fault failed: 2` 同实例一次重试、任务预算和阶段日志由同一实现覆盖，顶层 `_storyboard` 字段过滤、`-storyboard` 输出前缀及 `storyboard_image` 响应映射保持不变。新增生产 spec 渲染和“提交结果未知后按已有 prompt 对账、不重复提交”回归；服务重启后的未完成 Storyboard 仍直接失败，不续查或重投。当前边界见 [README 的 Storyboard 说明](README.md#storyboard-vibe-dag实验性)。
- `GET /__proxy/tasks` 的文件 ID 改为每批一次 `IN` 查询并保持任务及文件顺序，空结果不查询 files；`WorkflowManager` 增加最多 32 项、按 `(st_mtime_ns, st_size)` 失效的 LRU 模板缓存，命中和返回前均使用深拷贝，避免节点绑定污染。新增 4 项工作流缓存测试及批量查询回归。桌面运行时删除无调用的日志/序列辅助、只写任务行和旧指标副本，控制器删除未使用的设置别名及 QML 未读取属性，相关状态与 QML 断言同步更新。
- 桌面直接依赖由完整 `PySide6` 收窄为 `PySide6-Essentials`，锁文件移除 `PySide6`、`PySide6-Addons`、`PySide6-Pdf`、`PySide6-WebEngine` 和仅由完整元包引入的 `tomli`；其余版本未升级。已用 uv 和 pip-compile 交叉核对 Python 3.10 解析结果，但未在 Python 3.10 解释器运行；Windows 隔离构建与冻结冒烟见 [Windows 记录](VERIFICATION-WINDOWS.md#essentials-依赖收窄后的隔离构建与冻结冒烟2026-12-13)。
- 2026-12-13 在 Windows 11、Python 3.12.10 执行 `.\.venv\Scripts\python.exe scripts\check_quality.py`：Ruff 通过，`Ran 597 tests in 28.426s`，结果 `OK`，退出码为 0。该结果包含模拟、临时 SQLite、生产配置渲染和 offscreen QML，不代表真实 GPU、Design 或云端生成验收。

#### tela 本地服务托管与 Studio 互斥重构回归（2026-12-15）

- 按“指定 Tela-H3-Studio 根目录、控制台托管启停与互斥让出”重构 tela：新增 `src/tela_service.py`，从根目录只读推导 `bin/tela(.exe)`、`studio_config.json` 的 `models_dir` 与可选 `gpu_device`，固定监听 `127.0.0.1:8765` 并写入 `tela/tela-serve.pid` 与 `tela/tela-serve.log`；`src/proxy.py` 接入按需启动/就绪等待/空闲停止、常驻意愿、Studio 端口 `17860–17889` 互斥让出与恢复、代理关闭停止与下次启动残留清理，并新增仅回环且校验进程启动令牌的 `POST /__proxy/tela/action`；`/__proxy/health` 的 `tela.service` 输出托管快照。
- 桌面设置改为只维护总开关、Tela-H3-Studio 根目录与按需/常驻模式，控制台展示服务状态并调用启停/检查按钮；选择常驻或在常驻模式下启动/重启前弹出显存风险确认，按需模式不提示。桌面保存清理旧版 tela 键，根目录留空时删除覆盖使 `config.yaml` 的 `auto` 生效；`config.yaml` 的 tela 块收敛为 `root_dir: "auto"` 与 `mode: "on_demand"`。`scripts/diagnose_proxy.py` 摘要与探测改为输出启用/模式/根目录/固定端点并默认探测 `http://127.0.0.1:8765/health`（旧 `base_urls` 仍兼容）。
- 测试：新增 `tests/test_tela_service.py`（18 项，覆盖目录/配置推导、命令与 GPU 参数、按需与常驻状态机、空闲超时、Studio 冲突与恢复、端口占用、进程退出错误、残留清理、Studio 端口检测）；`tests/test_proxy_tela.py` 新增 `/__proxy/tela/action` 权限/参数/检查/启停与托管就绪/让出/生命周期回归；`tests/test_desktop_services.py`、`tests/test_desktop_qt.py`、`tests/test_desktop_state.py`、`tests/test_diagnose_proxy.py` 同步新设置字段与风险确认；2026-12-15 在 Windows 工作树执行 `../.venv/Scripts/python.exe -m unittest discover -q`：`Ran 714 tests`，结果 `OK`；`ruff check src tests scripts` 通过；`scripts/check_docs.py` 通过（13 份文档、523 个本地链接、26 张图片、361 个仓库文件）。本轮均为单元、ASGI、Fake 进程与 offscreen QML 模拟验收，未在测试中启动真实 `tela serve` 或占用真实 GPU。

#### tela 真实任务按需启动与就绪/默认模型修复回归（2026-12-16）

- 真实 Windows 样本发现两处缺陷并修复：① tela v0.5.21 加载权重期间 `/health` 返回 200 与 `ok=true` 但 `ready=false`、`status=loading`，原 `_probe_tela_health` 过早判定就绪导致任务提交 503；现优先按 `ready`/`status` 判断（仅旧版缺省字段回退 `ok=true`），`src/tela.py` 预检同步拒绝未就绪响应。② 配置省略 `video_model`/`video_ref_model` 时，代理图片编辑与视频请求体仍从原始设置读取空模型名；现统一使用 `TelaClient` 已补默认值的 `model`/`video_model`/`video_ref_model`。新增 `test_probe_tela_health_requires_ready_flag_during_weight_load`、`test_preflight_rejects_health_loading_weights`、`test_edit_video_and_r2v_fall_back_to_client_default_models` 回归。
- 2026-12-16 在 Windows 工作树执行 `.\.venv\Scripts\python.exe scripts\check_quality.py`：Ruff 通过，`Ran 717 tests`，结果 `OK`，`scripts/check_docs.py` 通过（13 份文档、532 个本地链接、26 张图片、377 个仓库文件）。真实隔离配置下的按需启动/空闲停止样本与范围见 [tela 核验记录](VERIFICATION-WINDOWS-TELA.md#真实任务触发-tela-按需启动与空闲停止2026-12-16)。
- 同日追加真实 Tela-H3-Studio 应用常驻让出与自动恢复真机样本，证据与范围见 [tela 核验记录](VERIFICATION-WINDOWS-TELA.md#真实-tela-h3-studio-启动让出与退出恢复2026-12-16)；本轮无源码、测试或配置变更，仅新增证据归档与文档同步，重跑 `scripts/check_quality.py`：Ruff 通过，`Ran 717 tests`，结果 `OK`，`scripts/check_docs.py` 通过（13 份文档、536 个本地链接、26 张图片、397 个仓库文件）。
