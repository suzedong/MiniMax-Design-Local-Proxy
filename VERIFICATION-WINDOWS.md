# Windows 核验记录

> **所属平台**：Windows。
> **核对日期**：2026-12-10。
> **返回入口**：[公共/跨平台核验记录](VERIFICATION.md) · [Windows 开发计划](DEVELOPMENT_PLAN-WINDOWS.md)。
> **证据边界**：本文件只保存 Windows 专属的真实客户端、桌面控制台、打包、诊断和平台测试记录；未注明平台的代理协议、工作流、故障恢复及双平台网关自动化证据见 [公共核验记录](VERIFICATION.md#已核验)。静态检查、mock、临时目录和离屏测试不替代真实 Windows 安装或客户端验收。

## 已核验

### 真实生成与 Design GUI 端到端

#### H3 在真实 MiniMax Design 中的结果

- 2026-11-29，MiniMax Design 4.0.18 经 `start_design.ps1` 启动，在独立项目 `H3本地代理端到端验证-20261129` 完成 H3 Image T2I。任务 `comfy_1af8611a47ae4fda8e492e6ed90a70dc` 由 `8000` 执行，history 的提示词、`H3LOCAL1K-20261129` 和 `megapixels=1` 匹配；客户端展示 1024×1024 图片，项目文件、代理下载与 `generated_files/comfy_file_a0a39745b9e944d7bedbd9cd2b6d3ea6.png` 的 SHA-256 一致。该轮暴露的小写 `1k` 未识别问题已在归一化修复后经真实生成复测。
- 同项目随后完成 `6 秒、16:9` H3 T2V：任务 `comfy_c4c4f9fb6e9a41a9b02608a96175cff5` 由 `8000` 执行，history 为 `duration=6.0`、`16:9 (Widescreen)`、24 fps；客户端收集并展示视频，实际输出 864×480、158 帧、约 6.583 秒、H.264/AAC，项目资产、版本文件、代理下载与 `generated_files/comfy_file_8ea1c86c084a41b9a32d69ad61aa03eb.mp4` 哈希一致。158 帧来自官方模板的 17 帧对齐公式；控件虽显示 `2k`，当时模板实际为 `megapixels=0.4`，不是 2K。

### 桌面控制台、Design 启动/恢复与部署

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

#### PySide6 + QML 控制台迁移与 Windows 打包（2026-12-02）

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

#### Windows P0 启动状态修复（2026-12-03）

- **Windows GUI 启动状态**：`windows_gateway.launch` 在 `Popen` 后按有界稳定性窗口确认进程持续存活，并复核进程列表中 PID 与启动 FILETIME 一致；提前退出会报告退出码并触发安全恢复，身份复核失败或恢复失败都有明确错误。新增/更新回归覆盖存活、提前退出、身份不一致和恢复失败；GUI 与独立适配器共用同一 `launch`，环境和工作目录一致。本轮未执行真实打包 GUI 启动、生成和恢复。
- 实际执行 `.venv\Scripts\python.exe -m unittest discover -s tests`，共 **246 项，244 项通过**，耗时约 16 秒；两项仍为既有失败：`QmlIntegrationTests.test_settings_browse_uses_folder_dialog_and_updates_draft` 的 Windows 路径分隔符比较，以及 `DarwinCompatibilityTests.test_design_gateway_child_forwards_arguments_and_exit_code` 在 Windows 返回 0 而非预期 7。Python `compileall` 通过。PyInstaller `--noconfirm --clean packaging/MiniMaxDesignLocalProxy.spec` 成功重建 `dist/MiniMaxDesignLocalProxy/MiniMaxDesignLocalProxy.exe`。本轮未发起真实生成、未修改真实客户端网关、未消耗云端额度，也未运行重建包执行 GUI 启动或诊断导出。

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

#### Windows 全量门禁中的 H3 多参考图回归（2026-12-08）

- 实际执行 `.\.venv\Scripts\python.exe scripts\check_quality.py`：Ruff 报告 `All checks passed!`；`unittest discover -s tests` 共运行 **348 项**，结果为 `FAILED (errors=1)`。唯一错误为 `tests.test_design_gateway.DesignGatewayTests.test_inspect_cli_prints_stable_json` 在 Windows 调用 macOS 适配器时触发 `parser.error("此适配器仅支持 macOS；Windows 请使用 .\\scripts\\start_design.ps1。")` 并以 `SystemExit: 2` 退出。本次未修改 Design 网关；单独复跑该测试仍稳定出现同一错误，未做基线版本复跑，因此不将其归因于本次多图改动，亦不把本轮记为全量测试通过。后续修复与全量复跑见下节。

#### macOS 网关 CLI 测试的 Windows 平台前提修复（2026-12-09）

- 原因是 `test_inspect_cli_prints_stable_json` 直接调用 macOS 适配器 `main()`，但未像 Windows 网关测试一样固定 `sys.platform`；Windows 上因此先触发仅支持 macOS 的参数解析退出，并未执行待测 JSON 输出逻辑。修复仅在该测试的上下文管理器中模拟 `darwin`，未跳过测试、未修改生产代码或网关平台识别行为，macOS CLI 的稳定 JSON 契约继续由跨平台单元测试覆盖。
- 实际执行 `python -m unittest discover -s tests -p test_design_gateway.py`：整个 macOS 网关测试模块通过。随后执行 `.\.venv\Scripts\python.exe scripts\check_quality.py`：Ruff 报告 `All checks passed!`，全量 **354 项** `unittest` 结果为 `OK`、进程退出码为 0。本次仅验证自动化协议与平台分支，未启动真实 Design 客户端或执行真实安装、补丁、恢复。

#### Windows 多图真实生成、GUI 实时日志与打包链路（2026-12-09）

- 同日先以直接 HTTP API 完成 2 图真实编辑，随后完成 3–16 图共 14 档真实生成。请求均发往 `127.0.0.1:8787` 的源码代理，使用对应编号的 320×320 合成参考 PNG、`1:1`、`1K` 和每档独立种子；每档提交前等待 `active_tasks=0` 及三实例队列空闲，严格串行且不自动重试。因此本节表格不是并发或长稳测试。
- 每档任务查询均为 `success`，代理任务行保存本次 `<Picture 1>` 至 `<Picture N>` 提示词、prompt ID 和实际实例。每档 history 节点 `32`/`34` 均恰好保留 N 个图像槽位，尾部未用槽位和节点已删除；N 路独立 `LoadImage` 的实际上传图逐张下载并与原输入 SHA-256 匹配，conditioning 与文本来源一致。ComfyUI 输出与代理下载文件字节数和 SHA-256 一致，Pillow 完整验证及重新加载均通过，全部为 1024×1024。

| 图数 | 本地任务 | ComfyUI prompt | 实例端口 | 耗时秒 | 输出字节 / SHA-256 |
| ---: | --- | --- | ---: | ---: | --- |
| 3 | `comfy_c3b393e198c642b6a7770f4740e35175` | `d9a34ecf-9fdb-45d8-bae5-b1043e6778d3` | 8000 | 90.615 | 950,252 / `3eaed6f8b174c0d68739ddbd3535b3e49965a2bfb68a4da2e201f7bcff61dbf9` |
| 4 | `comfy_3e17094418c44d0dbb9793ee8edbe8e2` | `f8b1ccd4-af14-4750-82d3-34633316e736` | 8001 | 66.760 | 953,261 / `88edc2f2ccf068fdb8c2694cc1eee0efc97317b51fe94f619aaa8ec860867bc4` |
| 5 | `comfy_ae087a87b72147948389b99937e01f66` | `97339eaf-0ffa-470e-8765-776003033143` | 8002 | 76.589 | 850,597 / `83e98aa7430fa0d305747a7c1e21fd45d0bbed444b8381d829ec71c34f674277` |
| 6 | `comfy_5ae472fa91ca45338352c64df429ecbd` | `d7a08ea9-fcc2-4e32-9a82-3360ffff10c2` | 8000 | 81.734 | 1,008,849 / `5eeed84b691a7e8fb3640860d9dc284966422b6e33faca041b96656eb6c8dfcd` |
| 7 | `comfy_9a1ccd9063174e008421aa684d0f970d` | `55041dc2-fbd2-4556-a8b6-bbd68e941569` | 8001 | 96.716 | 942,394 / `80eb670ecee3c021e08ead4c860bc0ac9ea5797743f0fb94626b67480e56a56e` |
| 8 | `comfy_90333046fe8343249f5227876af42851` | `62c2db68-996f-4016-a57b-07fb72273be5` | 8002 | 91.793 | 986,947 / `8bf2824fcb1f851abb80c238201f668589160495161398c638865d241be0fd5d` |
| 9 | `comfy_e41b63e27c244cb2b97cea1d75000954` | `34433ee3-2f33-4520-aa2e-9e9d6800459b` | 8000 | 91.912 | 1,010,776 / `0dbb33226da7727e51cbf71c9f2d95c8412f8f8de5036d7f76222860c86cbf43` |
| 10 | `comfy_d625a0669d3245d5bf11194d3e5f6a14` | `e5026fe3-e7a9-47d6-a3ef-93e7e8fefb3f` | 8001 | 122.051 | 969,971 / `1489709f94b42799153f6444ddf04245172aa9a7f7616b3f8052356bf7ebb545` |
| 11 | `comfy_e868c208e8d44ccaa20e09065a81197d` | `4c1394b4-ae25-404d-aa32-5520445e061f` | 8002 | 116.997 | 1,066,336 / `bd95f54304d8a681a0212dc15741efdc1ffc03f1ba2e567d179759525b599be8` |
| 12 | `comfy_8422314d1e454c90b631dcb642fb07bc` | `70c3b00b-8e2c-4931-874d-c5a7e84fd11b` | 8000 | 135.312 | 1,046,643 / `7b1f2bd83571e4f5f71e81a51413739c5fd63a4c4531f1d1ef81aa0880cf30bf` |
| 13 | `comfy_6221f80a3dcc4cd9961089271b966342` | `a67ceeca-184a-4011-b638-f3104e860403` | 8001 | 147.391 | 952,762 / `666743b8a841089ff22e2c17440699328a66226c17c00135536d881229f9b132` |
| 14 | `comfy_9a8bec3552384afca536a59512bb6cdb` | `9214688e-5db4-475b-8b7a-85285837e10b` | 8002 | 133.264 | 1,065,247 / `811d8f7e83c433155a4d2f6c5b0710b7ee3ee8dbb6a42c7b41b51f6e4f8b4ae4` |
| 15 | `comfy_861736b604984c08a3740782e1ba432b` | `48c13f18-5fc4-4e0c-be46-47cec5966fff` | 8000 | 162.491 | 1,065,883 / `28a48918139ac7cf9a8f15f9ab127e700a6a70fff305c737b6836af97985d1d2` |
| 16 | `comfy_ebc33d0718f4423d8e75d7e3c6759e81` | `3a131eb5-bb05-43ab-875a-dc57d5220d32` | 8001 | 165.473 | 1,041,817 / `d118a5f071e3eab66f54462fd14e715723804d8d863213ed9fb11ea4f647d15a` |

- 独立审计脚本再次检查 14 条记录的任务/prompt 唯一性、成功响应、提示词图位、输入逐槽哈希、双路来源、尾部清理、输出一致性及完整解码，退出码为 0；耗时最小 66.760 秒、最大 165.473 秒、总计 1,579.098 秒。结构化结果、审计脚本和联系表位于 `C:\Users\SZD\AppData\Local\Temp\h3-multiref-20261209\results.json`、`audit_tiers.py`、`contact-3-16.png`。
- 人工查看上述联系表，只能确认主要颜色和部分数字大体可见；多档出现漏数字、数字变形或拼贴分区不完整，例如 7 图接近单一绿色、13 图接近单一橙色。因此这些记录只证明请求、节点绑定和输出文件完整，**不证明语义一致性、数字保留率、画质或模型质量通过**，也不覆盖多次生成的质量分布。

- 源码控制台于 09:44:36 启动并安全接管已运行的源码代理。逐档真实生成期间，实际观察到请求接收、逐路上传、`POST /prompt`、提交成功、任务查询、`GET /view`、`output_download` 和任务完成日志按同一 `task_id` 增量出现；日志视图持续自动滚动到底部（滚动条 `range_value=100`），任务状态、活动数和实例负载同步更新。该证据覆盖真实 Windows 源码 QML 控制台，不覆盖 MiniMax Design GUI 发起请求。
- 使用当前工作区源码实际完成干净 PyInstaller `onedir` 构建，退出码为 0。包内 `config.yaml`、`workflows/api_image_minimax_h3_image_edit_16.json` 和 `src/qml/Main.qml` 与当前源码的 SHA-256 均一致；随包 `imageio_ffmpeg` 可执行文件实际运行 `-version`，输出 9.0.2。构建产物位于本轮临时验收目录，未作为安装包或净机验收。
- 打包完整 GUI 以 `H3_PROXY_DATA_DIR=C:\Users\SZD\AppData\Local\Temp\h3-multiref-20261209\package-data` 启动。首次设置中通过真实键盘输入保存三台 ComfyUI 和隔离输出目录，10:17:24 由 GUI 自动启动打包子代理 PID 11160（父进程为 GUI PID 1436），启动后健康与进程身份检查通过。最终 health 的 `project_id=com.minimax.design.localproxy`、`project_root` 为候选包 `_internal`、`instance_id` 为候选包根目录、`data_dir` 为上述隔离目录，PID 与启动令牌 `134412562428681275` 匹配；三实例预检通过，任务结束后 `active_tasks=0`、三实例活动数均为 0。
- 外部验收脚本直接请求该打包代理的 `POST /api/v2/image/minimax/generate`，完成一次独立提示词和种子的 16 图任务 `comfy_0105e101b3a0403184ca4772fb929f8f`，ComfyUI prompt `1fd0c823-38b2-4926-ae98-0b92fe5fe417`，实例 `8000`，耗时 168.624 秒。任务查询 `success`，history 16 个槽位、16 路输入哈希、双路来源和尾部清理均通过独立审计；ComfyUI、代理隔离输出目录及 HTTP 下载文件均为 901,740 字节、SHA-256 `f3dd4b94526806c8c104555e9f0889ba34aae8bb7cbc613a9c3fec3eb9c54f5e`，图片为 1024×1024 且完整解码通过。隔离 SQLite `integrity_check=ok`，任务行的状态、prompt ID 和实例一致。证据为同目录 `package-results.json`、`package-outputs/n-16.png`、`package-contact-16.png` 和 `package-data/`。
- 打包 GUI 在提交时显示接收任务、16 次上传、`POST /prompt` 和实例负载；完成时增量显示队列执行、`GET /view`、`output_download`、任务完成、成功查询及文件下载，运行日志滚动条保持 `range_value=100`，指标为接收 1、完成 1、失败 0，任务表显示成功。该证据覆盖打包 GUI/其子代理和直接 HTTP 请求，不覆盖真实 MiniMax Design GUI 经该包发起的多图操作。该张输出人工查看同样接近单一绿色且仅有少量白色笔画，不记为多图质量通过。

#### 真实 Windows 4.0.20 控制台与客户端启动/恢复（2026-12-09）

- 在源码控制台对真实安装的 MiniMax Design `4.0.20`、Build `4.0.20.178` 完成只读检测详情核验：初始为 `patched_ready`、`profile_source=builtin`、`transform_id=cloud_gateway_env_v1`、`backup_state=available`。通过控制台打开原生备份目录，实际看到 `4.0.19-4.0.19.176` 和 `4.0.20-4.0.20.178`；档案目录显示“内置 6 · 本地 0 · 生效 6”，未导入、刷新或删除档案。
- 10:50:22 经控制台“启动 MiniMax Design”启动真实客户端 PID `20140`，状态为“已由控制台接管”。`%TEMP%\minimax_h3_proxy.design.json` 记录的 PID、`launch_source=console`、代理 URL 和待恢复版本与之匹配。代理日志记录 `/api/v1/skills/market`、`/api/v1/skills/market/whitelist` 等 GET 的 `no_local_route`、200 云端透传，控制台显示其中一次 GET 200、125 ms；这些证据不覆盖生成请求。
- 为避免修改既有项目，新建独立 V3 项目 `H3代理验收-20261209`（`C:\Users\SZD\Movies\Hub\Projects\H3代理验收-20261209`），保持“加载用户记忆”关闭，并添加独立 H3 Image 节点。未输入提示词、未上传参考图、未点击生成；参数从 `1:1 · 4K` 改为 `1:1 · 1k` 时，界面数值由 35 变为 30，但其是否表示实际积分消耗未能确认。经用户选择“停止提交并恢复”，未提交任务，代理任务总数保持 `51`、活动任务为 `0`，新项目保留且未通过 GUI 删除。
- 11:30:33 通过客户端关闭确认框的“退出”正常结束 Design；11:31:23 经控制台“恢复客户端”并确认恢复，日志显示已按外部备份恢复并复核，检测结果为 `original_ready`、`backup_state=not_needed`。独立执行 `.\.venv\Scripts\python.exe src\windows_gateway.py --inspect-gateway` 得到相同状态；实际 `main.js` 为 `C:\Users\SZD\AppData\Local\Programs\MiniMax Design\current\resources\gateway\dist\main.js`，SHA-256 为 `d4ae9c6620334945e42193b63416b27336465c335922a5c935e29293585dae2d`，与内置 4.0.20 原版档案一致。恢复后的顶部摘要在点击“重新检测”后显示“原版就绪 / 无需备份”；仅观察到恢复日志先更新、顶部摘要需重新检测刷新，未据此认定额外功能修复。
- 截至该次记录，源码控制台 PID `29484` 和已核验的代理 PID `29036` 保留运行，`/__proxy/health` 为 `status=ok`、`tasks=51`、`active_tasks=0`，Design 已退出。该轮仅覆盖客户端启动与 GET 云端透传，未提交生成；后续真实 GUI 图片生成和打包网关闭环见下节。
- 本轮收尾执行 `.\.venv\Scripts\python.exe scripts\check_quality.py`：Ruff 通过，全量 **354 项** unittest 中 **1 项失败**，结果为 `FAILED (failures=1)`。唯一失败是 `QmlIntegrationTests.test_settings_gateway_profile_catalog_refresh_and_remove_dialog` 的 `assertGreater(flickable.property("contentY"), 0)`，实际为 `-0.0`；单独复跑同一用例仍稳定失败。临时离屏几何诊断显示，档案目录展开后 `contentHeight` 从 493 增至 829、滚动视口高度为 544、`panel.y=505`，但 `contentY` 持续为 `-0.0`；布局稳定后由测试侧直接设置 `contentY=493` 可正常保持。随后的一次性回调插桩确认：两层 `Qt.callLater` 均执行，但回调内 `panel.y=0`、`contentHeight=493`，小于滚动视口高度 544，因此计算并写入 `contentY=0`；回调后布局才更新为 `panel.y=505`、`contentHeight=829`，之后没有再次自动赋值。直接原因是自动滚动读取了展开前的旧几何，且当时尚无滚动范围，不是目录未展开、刷新中断、对象查找错误或 ScrollView 不能滚动。该结论仅针对当前 PySide6/Qt 6.12.1 的 offscreen 软件后端，不能据此断言真实窗口必现或属于 Qt 版本回归。诊断阶段仅临时加入并随后移除日志，未通过修改测试断言掩盖失败；首次失败不记为全量通过，同日早些时候的 354 项全量通过记录保留在上节，作为不同轮次的历史结果。
- 随后已按上述根因调整 [SettingsWindow.qml](src/qml/SettingsWindow.qml)：展开时设置一次性待滚动状态，由面板 `y` 或内容高度变化触发，在面板底部已纳入内容高度后计算并执行滚动。目标用例单独复跑通过；随后实际执行 `.\.venv\Scripts\python.exe scripts\check_quality.py`，Ruff 通过，全量 **354 项**测试在 21.702 秒内全部通过（`OK`，退出码 0）。该证据来自 offscreen 软件后端，尚未重启真实控制台核验可见窗口的自动滚动表现，不替代真实 GUI 验收。

#### 真实 Design GUI 图片生成与打包网关闭环（2026-12-09）

- 以提交 `7715ebf8cf932d3405ac6825ebe3332fd14c94d5` 对应的临时 Windows `onedir` 包验收，主程序 SHA-256 为 `a81351a486763d5c4630e04c8359925c62cffb1836d883f281daf651b287e9ef`。打包 GUI 自动启动并可重启子代理，健康接口的资源根、实例、PID/启动令牌和隔离数据目录匹配；三台 ComfyUI 地址及输出目录等用户配置跨重启保留。本轮数据目录为 `C:\Users\SZD\AppData\Local\Temp\h3-real-gui-20261209-2155\data`，未复用源码 SQLite 或输出目录。
- 补丁后的真实 MiniMax Design `4.0.20`、Build `4.0.20.178` 在既有项目 `H3代理验收-20261209` 的 H3 Image 节点以 `1:1`、`1K`、1 张完成一次文生图，提示词包含 `H3GUI20261209A`。代理接管 `POST /api/v2/image/minimax/generate`，本地任务为 `comfy_b0f175b7dee546ea99eda48f058a8b63`，ComfyUI prompt 为 `91f800c1-7c00-47ac-8b05-ef564385e43d`，由 `http://10.203.3.52:8000` 执行；日志未见云端图片生成 POST。
- 最终任务为 `success`、`file_count=1`、`error=null`，health 指标为接收 1、完成 1、活动任务 0。prepare、submit、queue_execute 和 output_download 分别约为 1531 ms、203 ms、36547 ms、594 ms。隔离输出 `comfy_file_c629a79542134962b5bcf7489e6b72ed.png` 为 864,577 字节，SHA-256 为 `a64fe31cb2eeb0c4a85f4c8107215e24a39379ad33fc873459ac08639c83ac7f`。Design 查询同一本地任务至 `success`，随后经 `/__proxy/files/...` 下载并在画布显示 `ver_b400275fb8bf.png`；未单独提取客户端内部任务 ID。
- 同一真实 GUI 会话中，`GET /api/v1/credit/balance` 和 `POST /api/v1/credit/calculate-cost` 均按 `no_local_route` 云端透传并返回 200。未取得生成前后的具体余额或积分流水，因此只能确认上述请求的路由和状态，不能据此认定未扣积分或给出积分变化。
- 完成后正常退出 Design，并经打包控制台“恢复客户端”确认；22:55:15 日志记录网关已按外部备份恢复并复核，随后状态为 `original_ready`、`profile_source=builtin`、`backup_state=not_needed`，“恢复客户端”按钮禁用。实际 `main.js` 恢复为原版 SHA-256 `d4ae9c6620334945e42193b63416b27336465c335922a5c935e29293585dae2d`。随后通过“停止并退出”关闭打包控制台，GUI PID `27872`、代理 PID `32216` 均已退出，8787 无监听。本轮未点击升级到 4.0.22，也未操作其他项目。
- 启动前 Design 曾报 `No free port found from 8001 to 8100`；当时无监听进程，而 Windows TCP 动态端口排除范围覆盖该区间。经用户授权临时停止并恢复 WinNAT 后服务保持 `Running`，Design 恢复本地端口监听。该环境处置不是应用代码修复。另一次新 Design PID `34652` 未被启动来源记录识别，控制台提示“启动来源未确认”；仅记录该现象，尚未完成根因定性，不影响后续真实请求经过本地代理的日志事实。
- 最终 health 仅确认 `8000` 的 9 个生产工作流预检全部 `passed`；`8001`、`8002` 仍为 `failed` 且 `specs={}`，不能记为三台实例在生成时均通过完整工作流预检。代理日志、隔离 SQLite、用户配置、输出及临时排障日志保留在 `C:\Users\SZD\AppData\Local\Temp\h3-real-gui-20261209-2155`；这些本机临时证据不替代正式签名安装包、净机或其他能力验收。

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
- 三轮均通过“停止并退出”关闭控制台；最终无 MiniMax 进程、8787 无监听、网关复核为原版。三个目录内的 `sentinel-baseline.json`、`baseline.json`、`after-replace.json`、`after-restore.json` 记录了替换/恢复前后的文件哈希与 mtime 基线。本轮只有一台真实安装，实际多版本安装共存、真实未知 Build 的补丁/启动、真实升级并发和净机场景仍未覆盖；原版就绪时备份状态固定为“无需备份”，无效旧清单因此通过替换拒绝而非检测摘要暴露。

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

#### `/object_info` 重复拉取评估（2026-12-04）

- 使用本机实际合并配置中的 3 个 ComfyUI 实例，各执行一次只读 `GET /object_info`。响应约 2.25–2.67 MB、包含 1064 或 1311 个节点；单次 HTTP 获取约 0.958–1.140 秒，同一份响应重复解析 5 次的 JSON 耗时中位数为 13.08–16.84 ms，对全部 9 个生产模板执行 `compatibility_errors()` 3 次的总耗时中位数为 3.12–3.38 ms，当次响应下均未报告模板兼容性错误。该结果只是真实实例的只读信息与兼容性函数测量，不是真实生成验收。
- 在隔离 fake ComfyUI 上以 2 个实例、9 个模板和 54 个并发 `ensure` 请求计数：冷启动每实例仅 1 次 `/object_info`，并发请求无额外拉取；缓存有效期内再次执行相同请求仍为 0 次新增；将已有状态标记为正常 TTL 到期后，首轮 9 个模板只刷新 1 次，其余模板复用本轮结果，每实例总计 2 次。`test_preflight_single_flight_cache_and_health`、`test_preflight_partial_template_failure_does_not_block_other_specs` 和 `test_preflight_failure_backoff_limits_rechecks` 3 项聚焦回归通过。
- 结论：当前实例级单飞、模板结果缓存和一次检查内多模板复用已消除可复现的额外请求，**不实施**原始响应缓存，不改变模板键、缓存有效期、失败退避或重新预检语义；本轮无生产代码、配置和 README 行为变更。实际执行 `.\.venv\Scripts\python.exe scripts\check_quality.py`：Ruff 通过，**285 项 unittest 全部通过**，退出码为 0。临时测量脚本未纳入仓库，未执行真实生成、Design GUI、macOS 或打包验收。

#### 未知配置键提醒（2026-12-04）

- `WorkflowManager` 在深度合并前分别检查基础配置与用户覆盖，对固定配置段和工作流 spec 保留键中的未知项输出 WARNING；日志包含来源、文件和点分路径，不包含配置值。提醒不拒绝启动，未知键仍按原合并规则保留，已知键默认值、覆盖优先级和动态绑定语义未改。当前行为见 [README 第 5.4 节](README.md#54-运行路径与配置覆盖)。
- `ConfigKeyWarningTests` 4 项聚焦回归通过，覆盖基础配置顶层/嵌套未知键、用户覆盖未知键及来源定位、凭据值不进入日志、深度合并结果不变，以及自定义 provider/mode、绑定、可选输入/节点、值映射和分辨率选项不误报；另核验生产 `config.yaml` 无未知键警告。
- 实际执行 `.\.venv\Scripts\python.exe scripts\check_quality.py`：Ruff 通过，**289 项 unittest 全部通过**，退出码为 0。本轮只做自动化配置读取与合并回归，未访问真实 ComfyUI 或执行真实生成，未做 macOS、打包或原生 GUI 验证。

#### 同步 SQLite 调用的事件循环阻塞评估（2026-12-03）

- 评估对象为 `TaskStore` 的单连接与 `RLock`：async 路由和事件循环上的 `process_task` 直接调用同步方法；写入事务只包含短 SQL，`complete()` 持锁期间仅逐个本地输出文件改名，文件删除在锁外执行。生产并发受 `server.max_active_tasks=3` 限制。
- 使用临时基准脚本（未纳入仓库）在 Windows Python 3.12 下测得：300 条任务库、3 个持续写入线程、健康检查 1 次/秒、任务提交 1 次/0.5 秒、状态查询每 0.25 秒 ×4，运行 5 秒；健康处理耗时中位数 `0.31 ms`、p99 `5.29 ms`（n=6），任务提交中位数 `0.10 ms`、p99 `0.26 ms`（n=11），状态查询中位数 `0.016 ms`、p99 `3.62 ms`（n=83）。事件循环 5 ms 定时器偏差中位数 `10.7 ms`，由 Windows 定时器粒度（约 15.6 ms）主导，不能作为亚毫秒阻塞证据。
- 额外压力场景（3 个无间隔写入线程加 12 个紧循环客户端，超过生产并发上限）下，状态查询 p99 `37 ms`、最大 `147 ms`，健康处理最大 `14.6 ms`。说明 GIL 饱和时会出现数十至百毫秒延迟，但该负载不可由当前配置的生产流量产生。
- 结论：未发现可由当前生产路径复现的事件循环阻塞，**不实施**将查询和状态更新整体下沉线程，保持现有同步调用、单连接和短事务，不增加异步包装或额外抽象。证据边界为合成基准、Windows 本机且未采集真实 Design 流量；若后续在慢速存储或高并发实测中出现阻塞，再针对具体持锁段评估。

#### 锁定依赖下的最终 Windows 构建与冻结包冒烟（2026-12-10）

- 在 Windows 11、Python 3.12.10 下安装并对齐 `requirements-build.txt` 与 `requirements-dev.lock`，实际使用 PyInstaller 6.22.3、`pyinstaller-hooks-contrib` 2026.11 执行 `python -m PyInstaller --noconfirm --clean --log-level WARN packaging\MiniMaxDesignLocalProxy.spec`，退出码为 0。最终 `onedir` 程序为 `dist\MiniMaxDesignLocalProxy\MiniMaxDesignLocalProxy.exe`，构建对应本轮当前代码。
- 随后执行 `.\.venv\Scripts\python.exe scripts\smoke_frozen.py`，退出码为 0 并输出 `Frozen smoke passed`。冒烟使用临时配置、用户配置路径和数据目录及空闲端口，核对代理健康状态、统一版本、数据目录、打包配置/工作流/QML/图标资源，并以 `--qml-smoke` 和 offscreen 模式加载 QML；未访问真实 ComfyUI、MiniMax Design 或原生 GUI。
- 停止阶段 `CTRL_BREAK_EVENT` 未使 windowed 代理在 15 秒内退出，脚本随后调用 `process.terminate()` 并等待退出，因此本结果只证明受控强制清理和进程退出，不证明信号式优雅停止、排空或退出码 0。PyInstaller 另输出 `qmlassetdownloaderprivateplugin.dll does not exist!` 和 `Hidden import "tzdata" not found!` 警告；本次构建、资源检查和 QML 冒烟通过，但未专项验证这些警告涉及的可选功能。
- 全量质量门禁首次运行时，`test_settings_gateway_profile_catalog_refresh_and_remove_dialog` 在固定 50 ms 等待后出现 `contentY == -0.0` 断言失败；单独运行整个 `test_desktop_qt.py` 35 项通过。测试随后改为最多约 1 秒的内容滚动条件等待，未修改生产滚动逻辑，最终全量 438 项连续通过；没有证据证明真实用户可见滚动故障，本项不记为原生 GUI 缺陷复现或修复。公共测试范围见 [2026-12-10 公共核验](VERIFICATION.md#2026-12-10-可靠性安全与发布工程回归)。

## 未验证

以下为 Windows 专属待核验边界；真实跨 Build 升级、多图并发与长稳、真实 Design 多图入口和回环防护等共同限制见 [公共未验证项](VERIFICATION.md#未验证)，开发跟踪见 [Windows 开发计划](DEVELOPMENT_PLAN-WINDOWS.md)。

- windowed 冻结包的 CTRL_BREAK/信号式优雅停止尚未确认，本次仅以 `terminate()` 完成冒烟清理，详见 [最终构建记录](#锁定依赖下的最终-windows-构建与冻结包冒烟2026-12-10)。
- Windows 4.0.20 真实 GUI 已完成一次 H3 Image 文生图、任务查询、结果下载和画布展示，但视频、H3 Image Edit 多图、音乐及其他能力的真实 Design GUI 入口仍未逐一核验；积分扣费前后数值和流水也未取得。多图并发、长稳及模型质量继续按[公共未验证项](VERIFICATION.md#未验证)保留。
- Windows 4.0.20 已通过真实 GUI 完成“生成补丁文件”的原生保存及“替换当前安装”的确认/替换/回读/恢复；恶意/错误档案的导入拒绝和预览取消不落盘也已在真实 GUI 覆盖。构造的合法未知 Build 档案已完成“确认写入”、重启读取和本地条目移除，见[合法未知 Build 档案确认写入与本地条目移除（2026-12-10）](#合法未知-build-档案确认写入与本地条目移除2026-12-10)；有效旧平铺清单复用、同 Build 另一原版哈希的隔离写入和缺字段旧清单的拒绝覆盖已在真实 GUI 完成，见[旧格式清单与跨 Build 备份隔离写保护（2026-12-10）](#旧格式清单与跨-build-备份隔离写保护2026-12-10)；但真实未知 Build 的打补丁、替换、启动和恢复仍未执行，实际多版本安装共存和升级并发也未覆盖；临时副本测试和自动化测试不替代这些范围。
