# MiniMax Design 本地代理核验记录

> **适用范围**：当前目录中的 FastAPI 本地代理程序。
> **核对日期**：2026-12-01。
> **文档边界**：使用说明和当前行为见 [README.md](README.md)，开发与维护规则见 [AGENTS.md](AGENTS.md)；本文只保存历史核验证据，不作为当前行为说明书。

## 已核验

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
- 2026-11-30 修复文档治理检查发现的三处边界偏差，完成 78 项 `unittest` 以及 `proxy.py`、`comfy.py`、`tests/test_proxy_state.py` 的 `py_compile`：`/prompt` 返回非对象 JSON 时按提交结果未知进入[任务与产物](README.md#52-任务与产物)所述只读对账；结果仅下载显式 `type=output`，缺少类型或自定义类型均跳过；[请求体与输入资产限制](README.md#53-请求体与输入资产限制)所述中间件在下游未读取请求体时，也会于首个响应开始前核验剩余分块。新增非对象 JSON、显式输出类型和未读取分块请求体边界用例；本轮仅做模拟回归，未部署生产代理、未消耗真实 GPU。

- 2026-11-30 macOS 兼容改动通过完整 85 项 `unittest`、改动 Python 文件 `py_compile`、三个 `.command` 的 `zsh -n` 和 `git diff --check`。新增 Darwin 监听/所有权复核、精确 PID 停止、进程启动身份与 Design 主进程识别测试；使用临时伪 App 覆盖首次补丁、幂等、备份不变、重复特征拒绝、写后失败回滚、无权限时原文件不变、备份元数据不匹配、恢复哈希、两个 `open` 环境变量、启动记录和启动失败后恢复。伪 App 测试不等于真实客户端验收，未消耗真实 GPU。
- 2026-11-30 早一轮在 macOS 实际运行 `start_proxy.command` 和 `start_console.command`：代理健康检查通过并返回当前项目 `project_root`，Tk 控制台可接管现有代理并显示三台 ComfyUI 预检失败。通过真实 `ProxyWorker` 后端完成接管代理停止、自有代理启动及停止，监听 PID 与健康信息匹配，停止后 8787 监听均释放；最终代理和控制台均已停止。当时三台 `10.203.3.52:8000/8001/8002` 均连接失败，未提交真实生成任务。
- 2026-11-30 早一轮对真实 `/Applications/MiniMax Design.app` 执行 macOS 适配器时，当前执行环境在 App 同目录创建临时文件即被 `PermissionError: [Errno 1] Operation not permitted` 阻断，未进入补丁写入。原始网关 SHA-256 保持 `39c21f67579c8aab7e43e585a6fd9e9b402735a6ecaa6db9ef4f1a370c3118f8`，App 未运行；App Bundle 外备份已创建且哈希相同。代理离线时执行 `start_design.command --restore` 正确报告已经是原始版本，`codesign --verify --deep --strict` 与 `/usr/sbin/spctl --assess --type execute` 均通过；这些结果只证明当时的原状保持与离线原状恢复分支，不是补丁后恢复验收。
- 2026-11-30 随后按[启动顺序](README.md#51-启动顺序)为“终端”授予 macOS“App 管理”权限并重启终端，在真实 MiniMax Design 4.0.18.174 上完成补丁启动。`start_proxy.command` 启动代理 PID `16316`，三台 ComfyUI 各 8 个生产模板的真实 `/object_info` 预检均为 `passed`；`start_design.command` 启动主进程 PID `17062`，网关 SHA-256 变为预期补丁值 `b757be048854e7933dc8cae20794c83ab1ee4a5fd9ee0bbf3355ec3aab9ab00b`。两个网关子进程 PID `17188/17189` 均带 `HILO_LOCAL_CLOUD_GATEWAY_BASE_URL=http://127.0.0.1:8787`，其 `CLOUD_GATEWAY_BASE_URL` 被主程序覆盖为官方地址；子进程分别监听 `127.0.0.1:8001/8002`，渲染进程使用 `--gateway-url=http://127.0.0.1:8001`。真实客户端配置、模型、钱包等请求经 8787 转发官方云端并获得多项 200；官方 `skill_loading_config` 的 404 为云端响应，不是本地路由失败。客户端运行时再次执行 `start_design.command` 返回退出码 1 和“已在运行”，三个进程集合及补丁哈希均未变化。
- 同轮在独立项目 `macOS真机验收-20261130` 中通过画布选择 MiniMax H3 Image，以 `1:1、1k` 提交真实 T2I。任务 `comfy_8d710b0f9394414d8d1775f5e8961175` 固定由 `8000` 执行，ComfyUI `prompt_id=46f236aa-43ad-41f5-925d-a1187057c49c`；history 确认提示词标识 `MACOS-H3-20261130`、seed `734656669`、1 MP 和 `1:1 (Square)`。客户端成功展示橘猫、红围巾、雪景窗台及指定木牌文字；输出 `comfy_file_014226a34d234b4aa25ec056822efb65.png` 实为 1024×1024 JPEG，SHA-256 为 `9d58fbcc0b8a64a1eb1886a9fb945824d524bc5c67c17120e9bddff92920f3a8`，项目 `assets/`、`store/` 资产、代理下载与 `generated_files/` 本地文件的哈希均一致。
- 同轮通过客户端退出确认正常退出 Design，主进程和两个网关子进程全部消失；在已授权终端执行 `start_design.command --restore` 后，网关恢复原始 SHA-256 `39c21f67579c8aab7e43e585a6fd9e9b402735a6ecaa6db9ef4f1a370c3118f8`，`codesign --verify --deep --strict` 与 `/usr/sbin/spctl --assess --type execute` 均通过。历史启动记录仍保留，但 PID 与启动令牌匹配结果为未运行。最终代理活动任务为 0、三个 ComfyUI 队列均为空，SQLite 完整性为 `ok`、WAL 为 `wal`，日志未发现 ERROR/CRITICAL/Traceback，`generated_files/` 无 `.part` 残留；测试代理 PID `16316` 已停止，8787 端口已释放。
- 2026-11-30 为 macOS 控制台“启动 MiniMax Design”按钮补充事件分发、忙碌时禁止重复操作、空闲时恢复可用及 Design 运行时禁用状态的回归测试；完整 86 项 `unittest`、相关 Python 文件 `py_compile` 通过。按钮及 Darwin 启动分支已在既有 macOS 兼容实现中，本轮未重复修改生产代码。
- 同日完成真实 Tk 控制台按钮验收：从当前执行环境启动的控制台点击后明确报告 App 同目录临时文件 `Operation not permitted`，原始文件未改变；改由已获“App 管理”权限的“终端”运行 `start_console.command` 后再次点击，控制台显示启动完成、PID `23383` 和两个指向 `http://127.0.0.1:8787` 的网关环境变量。实际进程为主进程 `23383` 和网关子进程 `23487/23488`，启动记录的 PID、启动令牌及代理地址匹配。正常退出后三个进程全部消失，原始网关 SHA-256 恢复为 `39c21f67579c8aab7e43e585a6fd9e9b402735a6ecaa6db9ef4f1a370c3118f8`，`codesign --verify --deep --strict` 与 `/usr/sbin/spctl --assess --type execute` 均通过；本轮未提交生成任务。测试代理与控制台随后停止，8787 连接拒绝，相关测试 PID 均已退出。
- 2026-11-30 按[启动顺序](README.md#51-启动顺序)完成控制台主入口改造：新增 `start_console.ps1`，扩展 `start_console.command` 自行创建或复用 `.venv`、选择带 Tk 的 Python 3.10+（含 Homebrew 版本化路径）、核对依赖并启动控制台；Windows/macOS Design 健康检查失败提示改为控制台优先。完整 86 项 `unittest`、相关 Python 文件 `py_compile`、三个 `.command` 的 `zsh -n` 通过。使用临时项目副本和桩 `proxy_client.py` 实际执行 macOS 启动器，复用项目环境和全新创建环境两条路径均成功；未打开真实 GUI、未启动代理或消耗 GPU。
- 2026-11-30：ComfyUI 输出下载重试已完成 MockTransport 模拟回归；使用 `.venv/bin/python -m unittest discover -s tests -p 'test_*.py'` 执行 92 项测试通过。覆盖 `ConnectError → 503 → 200`、部分流中断后完整重下、网络/5xx 重试耗尽、4xx/声明/实际大小超限不重试、零重试、线性退避及 `.part` 清理；当前行为见[任务与产物](README.md#52-任务与产物)和[请求体与输入资产限制](README.md#53-请求体与输入资产限制)。本轮未执行真实 ComfyUI 故障注入。
- 2026-11-30：`max_wait_seconds` 及按任务类型的覆盖值已改为单次 ComfyUI 执行共享墙钟总预算；使用标准 discover 命令执行 98 项 `unittest` 通过，并完成 `comfy.py`、`proxy.py`、`tests/test_proxy_state.py` 的 `py_compile`。覆盖提交前建立预算、阻塞提交转为提交未知、多实例恢复对账共享预算、对账后不重置等待、阻塞轮询、过期预算零请求、输出流超时清理 `.part` 且不重试、重试退避耗尽预算后不再请求，以及总预算耗尽后不删除队列；当前行为见[任务与产物](README.md#52-任务与产物)。本轮仅使用 MockTransport、事件门控、伪时钟和 Fake 客户端模拟，未执行真实 ComfyUI 故障注入。最终复核通过 `git diff --check`，`generated_files/` 无 `.part` 残留。

- 2026-11-30 完成本轮 macOS 启动诊断、输入重定向与分阶段耗时改动，使用标准 discover 命令执行 114 项 `unittest` 通过，并完成 `proxy.py`、`comfy.py`、`proxy_client.py`、`design_gateway.py`、`tests/test_proxy_state.py` 的 `py_compile`。最终复核通过 `git diff --check`，`generated_files/` 无 `.part` 残留。覆盖 App 管理权限引导、超时 stdout/stderr 的 bytes/text/空值处理、控制台/命令行/未知启动来源状态、启动预算耗尽与恢复分支，302/307 相对重定向、缺失/非法/循环重定向、最终响应重试和大小限制、输出下载隔离，以及正常/提交未知/重启恢复耗时、固定 health 聚合、真实观察回调成功/失败/取消和回调异常隔离。当前行为见[启动顺序](README.md#51-启动顺序)、[任务与产物](README.md#52-任务与产物)和[请求体与输入资产限制](README.md#53-请求体与输入资产限制)。本轮仅使用模拟子进程、控制台状态、临时文件、MockTransport 和 Fake 客户端，未修改真实 MiniMax Design、未部署生产代理、未消耗真实 GPU。

- 2026-11-30 云端并发与日志增长限制回归：`.venv/bin/python -m py_compile proxy.py proxy_client.py tests/test_proxy_state.py` 通过，`.venv/bin/python -m unittest discover -s tests -p 'test_*.py'` 共 `122` 项通过。最终复核通过 `git diff --check`，`generated_files/` 无 `.part` 残留。覆盖上限为 `1` 时第二请求在首个响应流结束前不读取请求体，正常结束、提前关闭、流异常、请求体失败/取消和云端 `502` 的许可释放，非正数配置及 health 返回，Tk 末尾换行下的 `2000/2001` 行边界，UTF-8 日志跨阈值滚动和单备份覆盖，以及 `100/101` 事件分批与 FIFO 顺序。当前行为见[启动顺序](README.md#51-启动顺序)和[任务与产物](README.md#52-任务与产物)。
- 2026-11-30 Windows 控制台实机补验：在 Windows PowerShell 中实际执行 `& .\start_console.ps1`，成功复用现有 `.venv`，Python 3.12.10、Tk 和依赖检查通过，`pythonw.exe` 启动真实 Tk 控制台。通过界面“启动代理”启动代理 PID `13872`，`GET /__proxy/health` 返回 200、`console_owned=true` 和当前项目路径。实机发现旧 stderr 警告实际为 GBK 字节；代理子进程补充 `PYTHONIOENCODING=utf-8`、控制台只解码完整 UTF-8 日志行后，新警告在 GUI 正常显示中文，原始新日志可严格 UTF-8 解码且替换字符计数为 0。控制台与 Darwin 兼容性测试共 25 项通过；完整 discover 执行 122 项，其中 121 项通过，既有 `DesignGatewayTests.test_restore_preserves_mode_and_hash` 在 Windows 因权限位预期 `0o640`、实际 `0o666` 失败，与本轮控制台改动无关。本轮未提交真实生成任务；三台 ComfyUI 预检均连接失败，不作为启动失败。
- 2026-11-30 在临时项目副本中实际执行 `start_console.ps1`，从不存在 `.venv` 的状态完成虚拟环境创建和首次联网依赖安装；Python 3.12.10，FastAPI、HTTPX、PyYAML、Uvicorn、imageio-ffmpeg 及 Tk 8.6 导入/检查通过，并由该环境的 `pythonw.exe` 打开真实控制台。验证未修改工作区环境。
- 2026-11-30 使用本地真实回环 HTTP 服务和当前 `ComfyUIClient` 补验网络边界：302、307 与相对 `Location` 成功，`file://` 非法目标和超过 5 跳被拒绝，9 字节输入图片在 8 字节上限下被拒绝。`/view` 连续 503 在重试 2 次的配置下共请求 3 次后失败，两次 503 后第三次成功；声明 8 字节、实际 5 字节的中途断流请求 3 次后失败；9 字节输出在 8 字节上限下请求 1 次即被拒绝。失败下载目录均无文件或 `.part` 残留。本轮是本地 HTTP 故障注入，不是真实 ComfyUI 故障验收，未消耗 GPU。
- 2026-11-30 使用临时配置、随机端口、独立 SQLite 和输出目录启动真实 Uvicorn，将请求体上限缩小至 13 字节：恰好 13 字节的定长与 chunked 请求均返回 200，声明超长和 chunked 超长均返回 413；拒绝前后任务数均为 1，输出索引为空，未访问真实 ComfyUI 或云端。该结果验证协议与无副作用边界，不代表已传输生产 256 MiB 请求或真实超限大文件。
- 2026-11-30 Windows 外部启动/接管补验：通过 `start_proxy.ps1` 外部启动代理 PID `36084`，真实 Tk 控制台显示运行中、32 个既有任务和活动任务 0；通过 GUI 停止后该 PID 消失且 8787 无监听，再通过 GUI 启动新代理，健康状态为 `ok`、监听 PID 为 `37528`（控制台直接启动器子进程为 `37452`），项目根目录正确。新实例三个 ComfyUI 各 8 个生产模板预检均为 `passed`；最终保留控制台自有代理运行，未提交生成任务。
- 2026-11-30 对 GUI PID `36540`、启动器 PID `37452` 和代理 PID `37528` 完成 60 秒空闲轮询资源采样：三者句柄数分别保持 `369/63/193`，线程数保持 `6/1/2`；GUI 与启动器工作集不变，代理工作集从 70,721,536 降至 70,524,928 字节。原始 stdout 从 17,032 增至 29,001 字节（增加 11,969），stderr 保持 1,007 字节。该短期采样未见句柄或线程增长，但不能据此排除长期内存泄漏或验证日志轮转。

- 2026-11-30 Windows 项目日志目录补验：实际重启控制台并通过 GUI 启动代理，界面明确显示 stdout/stderr 位于项目 `logs/`，健康状态为 `ok`、代理 PID 为 `29348`、活动任务为 0；客户端事件、stdout、stderr 三个文件均在项目内生成，旧临时目录 stdout/stderr 分别保持 505,796 和 1,007 字节未再增长，GUI 中文警告显示正常。`py_compile` 及控制台/Darwin 目标测试 26 项通过；完整 discover 执行 123 项，122 项通过，既有 `DesignGatewayTests.test_patch_is_idempotent_and_never_overwrites_original_backup` 在 Windows 因权限位预期 `0o640`、实际 `0o666` 失败，与本次日志路径修改无关。当前路径和轮转边界见 [README 启动顺序](README.md#51-启动顺序)，未提交生成任务。

- 2026-11-30 修复 Windows 启动来源误报：启动脚本新增受限的 `LaunchSource`（默认 `command_line`），控制台显式传入 `console`，PID 与启动 FILETIME 双重匹配保持不变。4 项目标回归、`py_compile` 和 PowerShell AST 语法检查通过；完整 124 项测试中 123 项通过，唯一失败仍是 Windows 上备份权限位期望 `0o640`、实际 `0o666` 的既有用例，与本次改动无关。真实脚本在未传 `LaunchSource` 时写入 `command_line`，GUI 显示“检测到外部启动（命令行）”；重启真实 Tk 控制台加载新代码后，启动记录为 PID `27276`、`launch_source=console`，记录与进程启动 FILETIME 均为 `134405197276287663`、身份匹配为 `true`，GUI 显示“运行中 · 已由控制台接管”。代理 PID 保持 `29348`、活动任务为 0，未提交生成任务。当前行为见 [README 启动顺序](README.md#51-启动顺序)。
- 2026-11-30 至 2026-12-01 完成 Music-3.0 本地音乐生成接入，7 项目标测试通过；完整 discover 执行 131 项，130 项通过，唯一失败仍是 Windows 上既有备份权限位期望 `0o640`、实际 `0o666` 的用例，与音乐改动无关。`proxy.py`、`workflows.py`、`comfy.py`、`tasks.py`、`proxy_client.py`、`design_gateway.py` 的 `py_compile` 均通过；官方模板 `_ref_官方模板/Music3/API/api_audio_minimax_music_3.json` 未修改，SHA-256 复核为 `AC6DC98581058CA1FB2D23CEA736BA9907DA233F506641B3147DD4D82B451930`。当前路由与接管边界见[音乐生成](README.md#22-music-30-音乐生成)。
- 三个实例均通过 `audio/default.music` 真实 `/object_info` 启动预检，识别 Music3 所需节点、模型及 `SaveAudioAdvanced`；该项只是预检，不单独作为生成验收。
- 直接通过本地音乐提交路由完成一次固定 seed=`20261130` 的真实器乐生成：任务 `comfy_ea0d7efc60004611a3f807157a67bfe1`，实例 `http://10.203.3.52:8000`，ComfyUI `prompt_id=6c324669-7bd7-4bbb-ac57-3c3636a82139`。history 确认提示词写入 `37:13.inputs.caption`、器乐空歌词、固定 seed 及 `37:13`/`37:9` 两处共享 seed 链接，保留 `max_duration=60`、MP3 与 `V0`。输出 `generated_files/comfy_file_23142bc7bfe4428f945122fac261006f.mp3`，`audio/mpeg`，790,488 字节，SHA-256 `488993e154759337233d16205feb4c6eb713338bdbc7202fb018e56590055607`；FFmpeg 完整解码通过，44,100 Hz、双声道、约 128 kb/s、时长 26.522 秒。
- MiniMax Design 4.0.18.174 的“音频 → 音乐生成 → Music-3.0”只提交了一次真实器乐任务：任务 `comfy_1cdb3e315b9640a6a4afda845fcc6fdf`，实例 `http://10.203.3.52:8001`，ComfyUI `prompt_id=f3af0610-7049-4999-8647-4477f49ff981`，已下载本地 MP3。首次轮询已返回 `success`，但代理当时返回相对 `audio_url`，Design 网关在 `provider_collect` 阶段明确记录 `Invalid download URL`，界面停留在“生成中”。
- 据此将 `query_music_task()` 的成功响应改为与图像/视频查询一致的 `server.public_base_url` 完整地址，并在两个音频持久化用例中固定完整 URL 断言；未改变响应字段、未新增任务或任务表。部署前代理活动任务为 0、三个 ComfyUI 队列均为空，经真实 Tk 控制台重启，健康检查与三项实例音频预检均通过；最终保留运行的代理 PID 为 `18328`。
- 重启后 Design 网关自动重试原 `provider_task_id`，未再次向 ComfyUI 提交生成。Design 任务 `tsk_596744c991b2` 最终为 `completed`；画布出现《静谧电影钢琴与环境弦乐》音乐节点并显示 1:00，点击播放后按钮变为“暂停”、进度从 0:00 推进到 0:16，随后成功暂停。
- 代理文件 `generated_files/comfy_file_680d26f358ce416b912d5b6a844cb57b.mp3` 与 Design 保存文件 `C:\Users\SZD\Movies\Hub\Projects\未命名项目\store\ver_97d03a725817.mp3` 均为 1,829,067 字节，SHA-256 均为 `76f100851855e2e3850c968c86538a8447632d7552256237f7dba6a0431ff410`，Design 的 `MediaPrepare` 记录为 MP3 直通。
- 最终复核：代理保持运行且活动任务为 0，SQLite `PRAGMA integrity_check` 为 `ok`、WAL 为 `wal`，`generated_files/` 无 `.part` 残留；MiniMax Design 保留在当前项目，音乐处于暂停状态。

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

- MiniMax 相关条目覆盖 H3 文生视频、图生视频、参考图生视频、多关键帧、续片、Fun ControlNet Union，H3 Max/Turbo API、FastH3、Pika H3 等视频变体，H3/H3 Image 文生图与图像编辑，以及 MiniMax Music 3 文生音乐。[当前生产配置](README.md#31-实际模板)使用的 6 个视频、2 个 H3 Image 和 1 个 Music3 模板名称均出现在该索引中。
- `8000` 的 `/api/workflow_templates` 与 `/workflow_templates` 均只返回 `comfyui-kjnodes` 下的 `leapfusion_hunyuuanvideo_i2v_native_testing`；它属于自定义节点示例，不计入上述官方模板包的 678 项。
- 本记录是带日期的在线索引快照，不替代[本地官方模板基准库总览](_ref_官方模板/官方模板基准库总览.md)中的 20 份参考件清单。模板被索引收录不等于对应模型、自定义节点或权重已经安装；本次未逐一下载和核验 678 份工作流，也不构成这些模板的真实生成验收。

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
- [H3 官方页面](https://design.minimaxi.com/h3)将开放权重免费与托管 API 按量收费分开；本地运行仍承担自有硬件和电力成本。本地代理接管与官方计费是正交维度：当前真实 Design 端到端范围以[未验证](#未验证)中的边界为准，本轮没有进行账户积分前后对照，不能声称本地接管后 Design 客户端完全零扣分；未接管工具仍走官方云端并遵循其规则。

## 未验证

- `start_console.ps1` 的无 Tk 环境自动安装仍未验证。
- macOS 真机目前覆盖 MiniMax Design 4.0.18.174 的当前版本补丁启动、重复启动拒绝、H3 Image T2I、macOS 控制台“启动 MiniMax Design”按钮、正常退出与恢复验签；未验证客户端升级后重新补丁、其他版本及 macOS H3 视频端到端。
- 真实 ComfyUI `/view` 连接中断、流中途失败、5xx 及重定向故障注入未执行。
- 生产 256 MiB 请求体上限及真实超限大文件/资产仍未传输验证；缩小的隔离限额不能替代生产规模验收。
- 并发方面只验证了 3 个 T2I 任务同时提交并分别落到三个实例各 1 条；未做更高并发、同实例排队、显存峰值或长时间压力测试。新增云端并发与日志限制使用模拟云端、临时文件和组件测试，未对真实云端执行并发、断连及慢响应压测，也未长时间运行 GUI 验证内存、句柄和磁盘增长；原始代理 stdout/stderr 文件仍无运行期轮转。
- 本轮新增的 App 管理权限诊断、启动预算耗尽/清理和 35 秒外层超时输出保留仅由模拟测试覆盖；未在真实权限拒绝或真实启动挂起场景复验。Windows `launch_source` 已按上条实机补验，macOS `launch_source` 状态仍未单独复验，既有真机授权启动记录不代表这些新增分支已验收。
- 真实 CDN、签名 URL 的输入重定向及真实 ComfyUI 输出重定向故障注入仍未验证。
- 分阶段耗时日志与 health 固定聚合仅由模拟任务和真实 `ComfyUIClient` 观察回调单元测试覆盖；未在真实慢速上传、排队、生成或输出下载中测量，也未据此作性能优化结论。
- 单次 ComfyUI 执行共享总预算、预算耗尽后不执行队列删除、恢复对账 history 降频仅由模拟回归和单元测试覆盖；未在真实阻塞提交、慢速轮询/输出流、真实超时、多实例离线或大 history 场景验证。本地线程写盘、SQLite 等不可抢占操作不提供硬实时强制终止保证。
- `start_design.ps1 -Restore` 与客户端升级后的重新补丁未在真实升级场景执行；目前只验证了语法解析、代理未就绪分支和既有补丁的幂等跳过逻辑。
- 对账短超时只验证了参数传递与正常路径；未在真实离线实例上测量恢复耗时，也未在真实 ComfyUI 上验证 `/queue` 删除行为。
- 真实 MiniMax Design 客户端端到端目前覆盖 H3 Image T2I、H3 T2V 及 Music-3.0 器乐音乐生成；其他图片工具分类属于静态调研，尚未逐一提交真实工具任务，也未验证所有兼容 provider 的客户端入口。
- Music-3.0 当前只验证器乐生成；带歌词人声的真实器乐/人声生成、其他音乐模型、音乐封面/续写、`reference_audios` 真实上传以及 `/api/v1/audio/lyrics/generate` 的真实云端链路仍未验证，其模拟接管/透传边界不能替代真实验收。
- 视频 `768P` 与 `2K` 别名均已在真实视频任务中按 history 的 1 MP 和实际输出核验（两者当前都映射 1 MP）；未采集显存峰值或进行并发压测。
- `asset://` 引用和 H3 参考音频尚未支持。
- H3 enhancement 及其他未接管能力仍走官方云端；Music-3.0 仅接管第 2.2 节允许的普通器乐/带歌词人声请求，其他音频能力仍透传云端。

因此，当前状态是“当前生产配置中的 H3 T2V、I2V、R2V 单/双图、四图多帧、控制视频、续片、H3 Image T2I/Edit 及 Music-3.0 器乐音乐生成均已完成真实生成验收，T2I 的 1K/2K/4K 和 Image Edit 的 1K/2K 已核验真实输出尺寸；真实 MiniMax Design 客户端端到端覆盖 H3 Image T2I、H3 T2V 和 Music-3.0”。这不代表所有客户端工具、provider 入口、音乐人声或封面/续写、并发场景或未接管云端能力均已真机验收。
