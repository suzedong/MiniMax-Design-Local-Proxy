<!-- 由 scripts/sync_project_memory.py 从 TRAE 项目记忆单向镜像生成，不要手工编辑本文件。 -->
<!-- 源：~/.trae-cn/memory/projects/-d-Code-MiniMax-Design-Local-Proxy--p2-8a11a5c6a864c9155995/project_memory.md -->

> TRAE 项目记忆镜像：内容是 TRAE 本机项目记忆的只读快照，用于跨机器同步；需要修改时在本机 TRAE 中更新记忆，然后重新运行 `python scripts/sync_project_memory.py`。

## Hard Constraints
- tela 承担普通 minimax `image.t2i`、`openai` 无参考全景 T2I、独立开关控制的 `image.edit`（含精确 Storyboard DAG `508770976364388360` 转换图）、独立 `enhance_enabled` 控制的单图高清 upscaler 和独立 `video_enabled` 控制的标准 H3 无参考 T2V；不代理 Redraw（重绘）、Erase（擦除）、带参考画布的 360° 全景、Outpaint（扩图）、Remove background（去背景）、Layer decompose（图层拆分）、Multi-shot（多角度）、Relight（重打光）。无参考全景仅在全部 ComfyUI 实例都有活动任务且 tela 空闲时进入，不优先于活动计数为 0 的 ComfyUI 实例，不新增跨执行器等待队列；下载后复用全景接缝混合。Storyboard 只豁免其自身精确 DAG 和内部标记，当前合法生产请求带 1–4 张参考图，因此实际走 image.edit；enhance 只接受有效目标宽高或正数倍数。上述排除项继续走既有 ComfyUI 专用工作流、DAG 转换或云端，音乐不进入 tela；Ref2VA 探针仅保留历史证据，不规划重绘/擦除生产接入、mask/边缘优化或相关专项验收
- Windows 和 macOS 上的 MiniMax Design 不会出现两个版本并存，程序不允许，也不可能多开；不得将多版本安装、多 App 共存或多开列为兼容/验收目标。多版本网关档案仅用于顺序升级、版本哈希识别和备份隔离
- Design 通过自动升级更新，用户没有旧版或历史安装包；真实低版本拒绝、自然跨 Build 升级和安装器并发无法主动安排，不列为待办，只能在未来自动升级时顺带观察，不能用受控修改的启动记录冒充自然升级
- Storyboard 路由仅接管 1–5 行/列、总格数 ≥2 的合法请求，不合法参数直接返回 Vibe 参数错误，不回退云端
- Storyboard 网格分辨率映射：`max(rows, cols) ≤ 2` 用 1K，`=3` 用 2K，`4–5` 用 4K
- Storyboard 4×4、5×5 生成必须使用强制网格措辞，否则模型会自动退回 2×2 格式
- 重打光引擎默认使用 Qwen-2509，若三台实例缺失对应权重会直接预检失败，不会自动静默回退 H3
- 图片与视频的模板选择按 provider 和请求内容区分，不按 model 字段分流；部分路由白名单仍会校验 model/model_name
- 仅标准 H3 视频模型的六类工作流有等价的本地实现，H3 Max 及其他视频模型无对应本地工作流，请求到达时仅按标准 H3 近似执行，不保证与官方同名模型输出一致

## Lessons Learned
- 多宫格故事板拆镜方案对比：逐镜循环生成+跨镜锚定方案显存与时间开销过大，已弃用；单次整图生成方案成本最低、一致性最好，为当前实现
- 4×4 网格使用 2K 分辨率时单格细节不足，改为 4K 后细节表现显著提升
- 故事板故事句数不足时会出现尾部格子构图重复，建议撰写时句数接近网格总格数
- 360°全景本地接管主方案为 Qwen-Image-2.1 + 360 outpaint LoRA，无参考图时走 H3 Image T2I；开关自 2026-12-13 默认开启（此前关闭），下载后的镜像余弦接缝混合已实现，Windows Design 4.0.22 GUI 端到端（提交、轮询、画布回写）已通过；有参考图主方案失败后不自动切换引擎，无参考图使用既定 H3 T2I 分支
- 音频路由仅接管普通 Music-3.0 模型，器乐需 `is_instrumental=true`、人声需携带非空歌词，其余请求及 `/api/v1/audio/lyrics/generate` 接口一律透传云端

## Engineering Conventions
- 程序不打算发布，也不使用 GitHub Actions 做验证、测试或发布；除非用户另行提出，不主动推进发布或发行相关工作
- 验证优先使用模拟代理、ASGI/路由回归、Fake ComfyUI/tela 或直接请求本地代理，不通过 Design 发起生成、代理请求或 GUI 功能验收；不设主动的 Design 网关真机验收待办，网关安装、替换、启动、恢复等仅在相关代码变更、故障排查或用户明确要求时按需执行。ComfyUI 和 tela 可按需直接真实调用，没有调用成本顾虑；当前只使用 Python 3.12，不安排 Python 3.10 实际解释器验证，现有 3.10+ 启动检查不视为已完成 3.10 运行验收
- 项目记忆仅同步 `project_memory.md` 到仓库的 `docs/project-memory.md` 目录，过程性会话日志不纳入版本控制，使用 `scripts/sync_project_memory.py` 执行单向同步，不回写本地记忆文件
- 重打光引擎接管范围覆盖完整 DAG 即视为完整替代，效果优化不影响接管状态判定
- 能力调研及代理对照文档（`docs/topic-minimax-design-capability.md`）的表格条目仅保留结论性描述，不写入实现细节、中间步骤或代码逻辑
