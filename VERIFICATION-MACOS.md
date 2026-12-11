# macOS 核验记录

> **所属平台**：macOS。
> **核对日期**：2026-12-11。
> **返回入口**：[公共/跨平台核验记录](VERIFICATION.md) · [macOS 开发计划](DEVELOPMENT_PLAN-MACOS.md)。
> **证据边界**：本文件只保存 macOS 专属的真实客户端、桌面控制台、公证/打包、权限、启动恢复和平台测试记录；未注明平台的代理协议、工作流、故障恢复及双平台网关自动化证据见 [公共核验记录](VERIFICATION.md#已核验)。静态检查、mock、临时目录和离屏测试不替代真实 macOS 安装或客户端验收。

## 已核验

### 真实生成与 Design GUI 端到端

#### H3 在真实 MiniMax Design 中的结果

- 2026-11-30 至 2026-12-01，macOS MiniMax Design 4.0.18.174 项目 `macOS真机验收-20261130` 完成 H3 T2I 和 I2V。T2I 任务 `comfy_8d710b0f9394414d8d1775f5e8961175` 在客户端展示橘猫、红围巾、雪景窗台及指定木牌文字，`generated_files/comfy_file_014226a34d234b4aa25ec056822efb65.png` 实为 1024×1024 JPEG；I2V 任务 `comfy_7aabeaac2b20417c861397c68e2925f0` 输出 `generated_files/comfy_file_bd8e86f95fa94c109032865764b72828.mp4`，为 H.264/AAC、1024×1024、24 fps、107 帧、4.458333 秒。两项均由 `8000` 执行，客户端资产、项目文件、代理下载与本地文件一致，完整解码和人工查看通过。
- 同项目完成 H3 高清放大真实云端透传：客户端任务 `tsk_016e26dca58d`、云端任务 `838mGe0JDJ0m`，请求为 `provider=qwen_edit`、`model=minimax-h3-image`、`scale=2`，最终为 2048×2048 PNG；不计为 Qwen 图片入口验收。

#### OpenAI、Qwen、Seedream 与云端边界的 macOS GUI 证据

- **OpenAI GUI 通过**：2026-12-01，macOS Design 任务 `tsk_6dba8e6677e8` 为 `completed`，输入为 `backend=openai`、`modelId=gpt-image-2.6-flare`、`resolution=1k`；代理任务 `comfy_31dbcd9667aa4bf681053fb81ed94a31` 在 `8000` 成功，history 记录实际英文改写提示词、seed `474227944351139` 和 `megapixels=1.05`。`generated_files/comfy_file_73525745241345f1813cfd20d7c461ec.png`、项目 `store/ver_8ce9dede2337.png` 与代理 HTTP 下载的大小和 SHA-256 一致；实际为 1056×1056、RGB24 PNG，完整解码和人工查看通过，杯身完整显示 `GUI-OPENAI-20261201-A`，并非 1024×1024。
- **Qwen GUI 未通过**：带 `GUI-QWEN-20261201-B` 的误提交任务 `tsk_5947816256ba` 实际为 `provider=nano_banana`、`modelId=nano_banana_2_flash`，不计为 Qwen 验收。`@qwen` 无结果，本地模型条目仍要求下载且“我的本地模型”为空；静态映射中的 `General Image 2` / `General Image Pro` 也均指向 `nano_banana_2_flash`，本轮没有 Qwen 代理生成任务。
- **Seedream GUI 按限制跳过**：`@seedream` 和 `GUI-SEEDREAM-20261201-C` 只得到当前会话未启用及需手动启用重发的提示，没有生成或代理任务；按要求不继续尝试确定依赖云端的服务，不记为通过。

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

- 最终执行 `.venv/bin/python -m unittest discover -s tests -v`，**214 项全部通过**，耗时 5.623 秒；`src`、`tests` 的 `compileall` 和 3 个 macOS `.command` 的 `zsh -n` 通过。`pyside6-qmllint` 返回成功，但仍有未限定上下文属性、内联组件/单例遮蔽及一条 `qmlimportscanner` 提示；当前环境没有 `pwsh`，本轮未执行 PowerShell 语法或 Windows QML 实机验收。
- macOS 原生源码及打包界面核验覆盖默认/最小窗口、Retina 中文与日志显示、SplitView、设置滚动和固定底栏、键盘焦点/复制/目录选择、单实例、取消关闭及忙碌关闭提示。使用隔离的合成活动任务确认界面显示“活动任务仍在运行”并保留控制台和代理；暂停本次测试代理后，第二次 Cmd+W 显示“操作正在进行”，停止超时显示失败且窗口保留，恢复代理后可正常停止。合成任务随后对账为失败，不是真实生成。
- 使用 Python 3.14.10、PyInstaller 6.22.3 在 macOS 26.2 arm64 上从 `packaging/MiniMaxDesignLocalProxy.spec` 全新构建 `/tmp/minimax-qml-final.MPag4S/dist/MiniMax Design Local Proxy.app`。`codesign --verify --deep --strict` 通过仅表示本地构建完整性检查，不是发布签名或公证；包内配置、生产模板、QML 和 arm64 FFmpeg 均已核对。打包 `--design-gateway --help` 退出码为 0，未初始化 Qt，也未修改真实客户端。
- 同日继续按用户截图移除默认设置页的多余垂直空白：双面板由 214 降为 176 px、ComfyUI 地址区由 112 降为 96 px、连接检查面板由 128 降为 96 px。离屏实测默认 1120×820 窗口的设置内容高 501 px、可视区高 544 px，内容完整且无需滚动；高度缩至 600 px 时仍按预期启用滚动。新增 `test_settings_default_size_fits_without_scrolling`，全量 **216 项测试通过**；重新构建的应用已核对上述四处 QML 尺寸、签名及 H3 图标引用。
- 同日按用户实机截图收紧设置控件：输出目录输入/浏览行、连接检查、取消和保存按钮的首选及最大高度均设为 32 px，修复父布局把原 40 px 输出行拉伸到 63 px 的问题。新增 `test_settings_controls_use_compact_height`；离屏渲染实测输入框与浏览按钮均为 32 px，全量 **215 项测试通过**。重新构建仓库 `dist` 应用后，包内四处尺寸约束均已核对，签名、H3 图标引用及内部网关帮助入口检查通过；本轮视觉预览为离屏渲染，不记为新的原生交互验收。
- 同日修复 macOS 图标未替换：`BUNDLE` 现显式使用 `assets/h3_proxy.icns`，该文件由现有 1024×1024 H3 PNG 生成并包含完整 Retina 尺寸。重新构建仓库 `dist/MiniMax Design Local Proxy.app` 后，`CFBundleIconFile=h3_proxy.icns`，包内 ICNS 与源文件逐字节一致，不再包含 PyInstaller 默认 `icon-windowed.icns`；`codesign --verify --deep --strict` 通过并已刷新 LaunchServices 注册。本项是包结构与图标资源核验，不是发布签名或公证。
- 打包 GUI 使用隔离用户配置和数据目录实际启动内部代理；health 确认仅访问 `http://127.0.0.1:1`，资源根位于 App 的 `Contents/Resources`，实例 ID 基于稳定的 `Contents/MacOS`，数据目录为 `/private/tmp/minimax-qml-final.MPag4S/runtime`，任务和活动任务均为 0，离线预检按预期失败。选择停止并退出后主程序、内部代理均终止，8787 释放，日志记录“控制台已关闭；代理进程已停止。”最终隔离运行未访问真实 ComfyUI；整个迁移验收未提交真实生成，亦未启动、补丁或恢复真实 MiniMax Design。
- 同日完成状态面板三卡两行正文布局的离屏核验：在 1440×900、1280×760、900×560 下检查实际行高、单行省略和完整文本保留，并以模拟健康数据核对在线、离线、检查中、忙碌、控制台接管、外部启动和来源未确认状态。完整 unittest 共 **217 项**通过（6.537 秒），Python 编译、QML lint 和 `git diff --check` 通过；`Main.qml` 仅有既有未限定上下文属性警告。重新构建 `dist/MiniMax Design Local Proxy.app` 后，`codesign --verify --deep --strict` 通过，包内 `ProxyStatusPanel.qml`、`Main.qml` 与源码一致，`CFBundleIconFile=h3_proxy.icns` 且 ICNS 与源文件一致，内部 `--design-gateway --help` 退出码为 0。本轮未启动真实代理或 Design，未执行补丁、恢复或真实生成；当前行为见[桌面应用与源码入口](README.md#51-桌面应用与源码入口)。

#### macOS P0 启动状态修复（2026-12-03）

- **macOS 打包 GUI 诊断复核**：使用当前源码执行 PyInstaller `--noconfirm --clean packaging/MiniMaxDesignLocalProxy.spec` 成功重建 macOS `.app`，并在真实打包控制台点击“导出诊断”，生成 `diagnostic-20261203-141454.json`（167,851 字节）。JSON 可正常解析，递归遍历全部键、字符串和嵌套值后，检查实际用户目录、用户名 token、macOS `/Users/...`、Windows `C:\Users\...`（含 JSON 转义形式）、私网 IPv4、URL 凭据与查询参数、Bearer、敏感键值及配置的内网主机；共复核 1 个经 `desktop_services.is_internal_host()` 判定的内网主机，发现 0 项。生命周期与诊断脱敏的 7 项聚焦测试同时通过。该证据仅覆盖 macOS 打包 GUI，不替代 Windows 包；本轮未发起真实生成，也未修改、补丁或恢复 MiniMax Design 网关。

#### macOS MiniMax Design 4.0.19 适配（2026-12-03）

- 真实 `/Applications/MiniMax Design.app` 的 Info.plist 为 `version=4.0.19`、`build=4.0.19.176`、`bundle=com.minimax.hub`，主程序及网关路径符合适配器预期。网关原始 SHA-256 为 `e2f8e1b259fdc6c4fe563c5539078ae30443e33b12c84111d4461c02b02c1900`，与已核验的 Windows 4.0.19 原始备份逐字节相同；原始/补丁代码特征计数分别为 1/0，单次替换后的 SHA-256 为 `e0b7a67b7dc0c1837c8bc7ef288d509c32b590deafba59a7f720e5de77d45008`。当前支持范围见 [README 第 5.1 节](README.md#51-桌面应用与源码入口)。
- 使用上述真实网关的临时副本完成补丁、重复补丁、恢复和重复恢复，最终内容与真实原始文件一致；新增回归确认 macOS 检查接受 4.0.19 并拒绝 4.0.18。全量 `unittest discover` 共 **236 项全部通过**，相关 Python 编译及 `git diff --check` 通过。
- 使用 PyInstaller 6.22.3 重建仓库 `dist/MiniMax Design Local Proxy.app`，`codesign --verify --deep --strict` 通过。打包内部 `--design-gateway` 在代理离线时通过真实客户端版本、结构及网关哈希检查，随后按预期以本地代理未响应退出；调用前后真实网关 SHA-256 均保持上述原始值。本轮未对真实客户端执行补丁、启动或恢复，也不将该离线识别检查记为 GUI 启动验收。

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
- 用户选择仅继续离线适配后，核验真实文件中 `CLOUD_GATEWAY_ENV` 目标特征唯一，`cloud_gateway_env_v1` 替换结果的 SHA-256 为 `49e0e14c54d300a56ece02a075e735d329c2827d2e8de156643659c034aad9b1`，与 Windows 4.0.20 已登记值一致。当时尚未提交的工作区已加入 macOS 4.0.20.178 精确档案及识别/哈希断言；使用真实 `Info.plist`、`main.js` 和可执行文件占位构造临时 App 副本，完整通过 `original_ready → 补丁写入与备份 → patched_ready → 恢复 → original_ready`，未触碰真实安装或真实备份目录。随后真实安装的只读检测为 `original_ready`、`profile_source=builtin`、`transform_id=cloud_gateway_env_v1`、`backup_state=missing`。65 个网关相关测试通过，Ruff 和全量 342 个 `unittest` 测试通过；这些离线结果与下条真实客户端生命周期分别计算，均不替代 Design GUI 请求或生成验收。
- 同日 19:59，在用户明确授权后通过当前源码临时控制台执行真实回归。启动前再次核对版本、原始哈希、无 Design 进程和 8787 空闲；点击“启动 MiniMax Design”后，在按原始哈希隔离的真实备份目录 `4.0.20-4.0.20.178/d4ae9c66…dae2d/` 创建 manifest 和原版 `main.js.original`，随后写入补丁并得到 `49e0e14c…d9b1`。Design 主进程 PID 为 **66883**，19:59:37 的源码启动记录包含该 PID、`process_start_token`、`proxy_url=http://127.0.0.1:8787`、`launch_source=console` 和 `pending_restore=4.0.20 / 4.0.20.178`；控制台显示“运行中 · 已由控制台接管”。代理 PID 66458 的启动健康与项目身份检查通过，独立健康请求返回 `status=ok`、`active_tasks=0`，ComfyUI `8000/8001/8002` 预检正常。Design 窗口完整加载已有项目，未见权限错误或升级阻断弹窗；未点击生成或提交任务，因此没有取得 4.0.20 真实 Design 业务请求经代理或生成成功的证据。
- 20:01 通过 Cmd+Q 和原生“退出”确认框退出 Design；20:02:51 控制台从上述备份恢复成功。最终真实 `main.js` 与备份 `main.js.original` 的 SHA-256 均为 `d4ae9c6620334945e42193b63416b27336465c335922a5c935e29293585dae2d`，manifest 保留版本、Build、Bundle ID 和双哈希，dist 目录无 `.main.js.*` 临时文件。恢复后检测为 `original_ready / builtin / backup=not_needed`；`not_needed` 表示原版状态下不选择恢复候选，备份目录和文件仍保留，并非备份已删除。启动记录按现有手动恢复语义保留，未据此声称已验证跨 Build 调和。
- 收尾通过“停止代理”停止 PID 66458，并确认 8787 无监听；临时控制台的 Cmd+Q 未使其退出，随后仅对明确的 PID 66414 发送 SIGTERM，确认进程退出并删除 `/tmp` 应用包装。未重建或验证桌面包，未执行真实 Design GUI 请求/生成、真实跨 Build 升级记录调和、Windows 新功能回归或正式签名/公证/净机验收。

#### macOS 4.0.20 真实 GUI 图片链路与受控跨 Build 复核（2026-12-08）

- 环境仍为真实 4.0.20.178 和上述当时尚未提交的工作区，使用独立临时 Qt 控制台及隔离 `TMPDIR=/tmp/minimax-gui-cross-tmp`；代理监听 `127.0.0.1:8787`，任务写入源码模式 `data/proxy_state.sqlite3`。经用户另行授权，只在 Design GUI 提交一次本地 H3 Image 1K、1:1 文生图，没有视频、批量或云端付费生成。测试项目 `H3-4.0.20-GUI-20261208-A` 和输出图片保留，未通过 GUI 删除项目。
- GUI Agent 改写了提示词。最终任务 `comfy_5d23397233474d57adaa0db4a2e38ec7` 在数据库中为 `kind=image`、`provider=minimax`、`status=success`，ComfyUI prompt ID 为 `b6aca974-6714-4edb-bd72-8104bb0a0b1e`，实例为 `http://10.203.3.52:8000`。运行日志记录 `prepare`、`submit`、`queue_execute`、`output_download` 成功及图片任务查询 200；控制台显示接收 1、完成 1，Design 显示“生成 1 张图片（已完成）”和作品图片。未取得带 HTTP 状态码的 POST access log，因此不把该访问日志作为独立证据；任务创建、ComfyUI 提交和后续查询由持久记录、prompt ID 及执行日志交叉证实。
- ComfyUI `/history/{prompt_id}` 返回成功和一张输出图。输出文件 ID 为 `comfy_file_6f0ead43fd7c46739c3bc5919b26c88e`，库内 PNG 为 626,946 字节、1024×1024；文件下载返回 HTTP 200、`image/png`，下载内容与库内文件 SHA-256 一致。GUI 还显示查看模型能力、作品类型、读取文件和思考等规划阶段；未审计这些阶段的云端请求，因此结论只覆盖最终本地图片任务，不代表整个 GUI 会话没有云端调用。
- **受控旧 Build 记录**：先以当前 4.0.20.178 参数调用调和函数，返回 `changed=False`、无警告，真实控制台等待后也未改写同 Build 记录。随后仅把隔离启动记录的 `pending_restore` 改为 `4.0.19 / 4.0.19.176`，模拟旧版本身份；这不是真实旧版本运行后自然升级。20:39:23 真实控制台写入 `restore_state=restore_blocked_upgrade`、`restore_block.reason=client_upgraded` 和期望/当前版本字段，并显示“Design 旧版本恢复已阻断”弹窗及日志。关闭弹窗并手动“重新检测”后，记录逐字节不变，未重复弹窗或新增重复警告。
- 为核验磁盘持久性而重启临时控制台后，20:50:51 新进程从同一记录再次显示阻断弹窗和警告，记录仍逐字节不变。另用真实当前安装对象执行同 Build `_revalidate_installation`，复核通过；以 `dataclasses.replace` 构造旧 `4.0.19 / 4.0.19.176` 期望身份，并传入空的临时备份根调用真实 `design_gateway.restore()`，在任何备份写入前得到 `restore_blocked_upgrade`，当前 `main.js` 保持补丁 SHA-256 `49e0e14c…d9b1`。空备份根确保即使复核失效也不会覆盖真实安装，异常被明确断言为升级阻断而非备份缺失。
- Design 经 Cmd+Q 和原生“退出”确认框退出。当前命令行进程恢复 `/Applications` 文件时因权限返回 `Operation not permitted`，随后由具备宿主权限的同一临时控制台确认恢复成功；最终 `main.js` 恢复为原始 SHA-256 `d4ae9c66…dae2d`。本轮控制台、代理和 Design PID 均已退出，8787 无监听。验收后 Ruff 通过，全量 **342 项 unittest** 通过，`git diff --check` 通过。
- 本轮另观察到代理日志流的 `ValueError: I/O operation on closed log stream` 及 ASGI 异常栈，涉及 `proxy_logging.py`、请求限流/来源校验和 Uvicorn 访问日志；健康检查、任务查询和生成均成功。当时不能仅凭出现时间归因于日志轮转；后续已确认源码入口重复导入的根因并修复，见下文 2026-12-09 复验。上述结果不包括真实 4.0.19→4.0.20 升级及自然产生的旧启动记录。

#### macOS 4.0.22 未知 Build 显式补丁、原生保存/替换与真实客户端点击（2026-12-09）

- 真实安装已升级至 **4.0.22 / Build 4.0.22.184**，Bundle ID 为 `com.minimax.hub`；App 为 `/Applications/MiniMax Design.app`，网关为 `Contents/Resources/gateway/dist/main.js`。原版 SHA-256 为 `0b568b7af3f09db0a09b6021e9798254337e14cde8cf493960e14b0b302b9452`，唯一特征转换后的补丁 SHA-256 为 `521ea2850c887442001dc52f2cc58a40ec1606333b18cbe455de353d66b2362b`。初始只读检测为 `unsupported_build`，没有匹配的内置档案；本轮新增的是本地用户档案，不记为内置版本支持。
- 初次显式准备被已知 Build 门禁拒绝，随后已修复为经平台安装发现和结构校验后执行唯一代码特征检查；普通检测、启动前补丁、实际替换及恢复的已知档案门禁未放宽。手动“重新检测”原先因快照相同而不写完成摘要，修复后 16:50:19 实际出现“Design 网关重新检测：版本=4.0.22，build=4.0.22.184，文件=unsupported_build…”，按钮和状态均能结束本次重检。
- 真实原生保存 sheet 标题为“保存完整已补丁 main.js”，默认文件名为 `main-4.0.22.184-patched.js`；点击“保存补丁”后导出 `/tmp/minimax-4.0.22-acceptance/main-4.0.22.184-patched.js`，大小 18,418,136 字节、权限 `0600`，SHA-256 与上述补丁值一致。替换前确认面板实际展示版本/Build、App、可执行文件、网关路径、档案计划及原版/补丁双哈希；首次计划为“新增 1”，后续准备显示“一致/重复 1、新增 0、更新 0”，覆盖本地档案幂等路径。
- 前两次真实写入在 `/Applications` 同目录临时文件创建处返回 `Operation not permitted`，其中一次由关闭 Trae 命令沙箱的宿主启动，原版文件均未改变，已登记档案按设计保留。改由已获“App 管理”权限的 Terminal 宿主运行 `start_console.command` 后，17:01:35 替换及回读成功；该现象与权限归属实际 GUI 宿主一致，不能仅归因于 shell 沙箱。备份位于 `~/Library/Application Support/MiniMaxDesignLocalProxy/4.0.22-4.0.22.184/0b568b7a…b9452/`，`manifest.json` 和 `main.js.original` 均存在，备份 SHA-256 为原版值，目录中无 `.main.js.*` 临时残留。
- 17:02:53 代理启动，PID **39477**，监听 `127.0.0.1:8787`，健康及身份检查通过，ComfyUI `8000/8001/8002` 连接正常，每实例 9 个工作流预检均为 `passed`。17:03:17 真实 Design 启动，PID **39538**，控制台显示“运行中 · 已由控制台接管”；启动环境包含 `CLOUD_GATEWAY_BASE_URL` 和 `HILO_LOCAL_CLOUD_GATEWAY_BASE_URL`，均指向本地代理。已有项目“安妮的夏天”成功加载，`/api/v1/config` 经本地代理转发并返回 HTTP 200；一次真实鼠标点击落在“技能·插件”，技能商店页面随后加载，因此只记为该导航点击通过，不声称点击了“项目库”。未提交生成任务，未核验生成端点、积分扣费、ComfyUI 生成或模型输出。
- Design 经 Cmd+Q 和原生退出确认框点击“退出”，17:05:36 控制台显示未运行。17:06:29 在主窗口点击“恢复客户端”并在确认框点击“确认恢复”，随后显示备份恢复及复核成功；最终 `main.js` 回到上述原版 SHA-256，CLI 为 `file_state=original_ready`、`errors=[]`，备份目录和文件保留，`backup_state=not_needed` 不表示备份被删除。记录收尾时源码控制台 PID **39190** 和代理 PID **39477** 仍运行，8787 处于监听状态，Design 已退出。
- 本轮代理 stderr 再次出现 `ValueError: I/O operation on closed log stream`、`proxy_logging.py:66` 和 ASGI 异常栈，即使健康检查、预检及 `/api/v1/config` 成功也不能认定结构化日志链路通过。当时根因尚未定位；同日已确认并修复源码入口重复导入，见下条。本轮未重建或验证桌面包，未做 Windows 4.0.22、其他未知 Build、真实跨 Build 升级、正式签名/公证、净机或干净 Mac 验收。

#### 源码启动日志流修复后的真实进程复验（2026-12-09）

- 根因是 `src/proxy.py` 以 `__main__` 运行后，`uvicorn.run("proxy:app", ...)` 再次导入 `proxy`，模块顶层第二次调用 `configure_proxy_logs()` 并关闭首个流，而 Uvicorn 和业务 logger 仍持有旧 handler。修复为 `uvicorn.run(app, ...)`，并新增启动参数回归；公共自动化结果见 [VERIFICATION.md](VERIFICATION.md#2026-12-09-显式补丁生成与替换桌面回归)。
- 以 `H3_PROXY_MANAGED_LOGS=1 .venv/bin/python src/proxy.py` 按桌面托管方式启动修复后的真实源码进程，PID **51035**。`GET /__proxy/health` 返回 200 和 `status=ok`，`GET /__proxy/tasks` 返回 200；请求未索引的本地文件返回预期 404，并写入 `WARNING Design 拒绝 method=GET path=/__proxy/files/startup-log-regression-missing status=404 reason=file_not_indexed_or_missing`。当前 stderr 含格式化的 `Started server process [51035]`、`Application startup complete` 和 `Uvicorn running on http://127.0.0.1:8787`，未出现 `--- Logging error ---`、`Traceback (most recent call last)` 或 `I/O operation on closed log stream`。验证后已停止该进程，8787 无监听。
- 同日通过 `scripts/start_console.command` 启动源码 QML 控制台，PID **51612**；在 8787 空闲后点击“启动代理”，代理 PID **52728** 的父进程为 51612，命令行为项目 `src/proxy.py`。健康接口返回 `status=ok`、同一 PID 和源码 `project_root`，任务接口返回 200。QML 运行日志区增量显示 `Started server process [52728]`、`Application startup complete`、`Uvicorn running on http://127.0.0.1:8787`，以及三个 ComfyUI 实例的 `/object_info` 和每实例 9 个工作流预检通过；17:53:57“重新检测”完成并显示 4.0.22 / 4.0.22.184 / `original_ready` / `local`。当前 stderr 仅含本次启动和预检日志，无 `--- Logging error ---`、`Traceback (most recent call last)` 或 `I/O operation on closed log stream`，观察期间未出现新的健康检查失败。
- 本轮已覆盖源码 QML 启动、健康/身份检查、任务接口查询、网关重检和日志增量读取；未实际执行会同时删除现有任务记录及输出的“一键清除”，未制造 4 MiB 阈值轮转，未专门持续跟踪任务轮询，也未复测云端转发、Design GUI 或打包入口。因此当时只关闭“源码启动重复初始化”和 QML 增量读取项，[清除、轮转及持续轮询组合复验](DEVELOPMENT_PLAN-MACOS.md#排查托管代理日志流关闭后的-asgi-异常)仍保留；该组合场景已于 2026-12-10 完成，见下节。

#### 控制台清除、轮转与持续轮询组合复验（2026-12-10）

- 本轮只使用隔离目录 `/private/tmp/h3-log-acceptance.Srq20K`，其中配置、数据库、日志和占位输出均与真实 `data/`、`logs/`、`generated_files/` 分离；未删除用户真实任务、日志或生成物。首次“一键清除”被健康请求自身造成的 `inflight_requests=1` 阻断，随后将 `GET /__proxy/health` 排除出 HTTP 生命周期计数并新增回归。重启后健康请求返回 `inflight_requests=0`，第二次经真实 QML 确认清除，11:18:05 显示删除 7 个测试文件，代理按原状态自动重启为 PID **72264**，启动及进程身份检查通过。清除后的可视日志只显示新进程内容；macOS 无障碍树曾保留旧文本节点，不能据此认定旧日志被重新追加，也未直接读取运行进程的模型内部行集合。
- 对运行中的代理连续发送 **30,000** 次无效 JSON 本地生成请求，均得到 HTTP 400，10.6 秒完成。压力结束后，`stderr.log.1` 为 **4,194,201 字节**，当前 `stderr.log` 为 **846,720 字节**，确认运行中的日志流再次越过 4 MiB 阈值并完成单份备份轮转；日志目录未匹配 `Traceback`、`ASGI`、`I/O operation`、`closed file`、`Exception` 或 `ERROR`，健康接口显示 `active_tasks=0`、`inflight_requests=0`。
- 11:44 在压力及轮转后实际点击“重新检测”，控制台完成检测并显示真实 4.0.22 / Build `4.0.22.184` 无匹配档案，未写入客户端。11:47 再提交一个引用 `127.0.0.1:9` 不可达图片的隔离视频请求 `comfy_ecb3c316ae9045db9cb97fe9ac385f22`；任务在素材地址校验阶段失败，`provider_task_id=null`，未提交 ComfyUI prompt。QML 随最近任务轮询将任务数从 0 更新为 1，并显示该失败行及错误摘要，活动任务为 0，无异常弹窗。该项只证明失败任务的轮询和界面响应，不是真实生成验收。
- 最终使用项目 `.venv` 执行 `scripts/check_quality.py`：Ruff 通过，`Ran 445 tests in 15.059s`，结果 `OK`。其中包含健康检查不计入停止排空，以及 macOS/Windows 网关备份后、写入前 Build 变化回归；公共网关证据见 [2026-12-10 公共核验](VERIFICATION.md#2026-12-10-可靠性安全与发布工程回归)。

#### macOS 图片比例修复包构建与冒烟（2026-12-11）

- 使用 Python 3.14.11、PyInstaller 6.22.3、PySide6 6.12.1 和当前工作区比例修复，先在 `/tmp/minimax-proxy-ratio-fix.1aoLVq/` 完成 `onedir` / `.app` 构建及隔离冒烟，通过后更新仓库 `dist/MiniMaxDesignLocalProxy/` 与 `dist/MiniMax Design Local Proxy.app/`。内置 `config.yaml` 已核对包含新枚举和 `ratio_dimensions`；签名为 ad hoc，`codesign --verify --strict` 通过，不代表正式签名、公证或净机验收。
- 冻结包冒烟使用 `scripts/smoke_frozen.py --executable <临时 App 可执行文件>`，结果为 `Frozen smoke passed: proxy health/version, temporary data/config, bundled resources, proxy shutdown, and offscreen QML.`。随后确认旧代理 PID `24827` 的启动时间为 09:29:10、仍在运行修复前构建，并在活动任务为 0 时停止旧控制台 PID `24819` 和该代理；10:01 启动新包后，健康检查确认新代理 PID `34121`、启动时间为 10:01:38。未执行 Design 客户端画布验收；比例提交校验、后续真实生成及未验证边界见 [公共记录](VERIFICATION.md#h3-image-比例枚举与极端比例提交校验2026-12-11)。
- 同日为 Image Edit 增加 `4K=16 MP` 后，使用同一 Python/PyInstaller 环境重新执行 `python -m PyInstaller --noconfirm --clean packaging/MiniMaxDesignLocalProxy.spec`，并对仓库 `dist/MiniMaxDesignLocalProxy/` 默认入口再次运行 `scripts/smoke_frozen.py`，上述冻结冒烟通过。App 内置 `Contents/Resources/config.yaml` 已核对包含 Edit `1K=1`、`2K=4`、`4K=16`，`codesign --verify --strict` 通过。12:16 重新启动仓库 `.app`，健康接口返回代理 PID `51405`、进程启动令牌 `Fri Dec 11 12:16:48 2026`、`active_tasks=0`，三个 ComfyUI 实例的全部生产工作流预检均为 `passed`。这不是 Edit 4K 真实生成或 Design GUI 验收，相关未验证边界见[公共记录](VERIFICATION.md#未验证)。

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

- 使用 Python 3.14.10、PyInstaller 6.22.3 和当时工作区（HEAD `07ec959`，含当时的未提交修改）成功构建临时 `onedir` / `.app`，产物位于 `/tmp/h3-release-20261204.2A29qL/`，仅作本机候选。构建日志有 1 条 PySide6 `Qt/labs/assetdownloader` 插件二进制不存在的 WARNING；当前 QML 未引用该模块，未将构建描述为零警告。
- `codesign --verify --deep --strict` 通过，但签名为 `Signature=adhoc`、`TeamIdentifier=not set`，`spctl -a -vvv -t exec` 返回 rejected（退出码 3）。本机代码签名身份数量为 0，且未取得已确认可用的 notarytool 凭据，因此未提交公证或 stapler；按用户决定暂不继续正式签名、公证，本包不是正式发行包。
- 冒烟由系统 `/usr/bin/python3` 驱动，App 与工作目录均在项目仓库外，使用独立 HOME、`H3_PROXY_DATA_DIR` 和仅含 `HOME`、`PATH`、`LANG`、`H3_PROXY_DATA_DIR` 的最小环境，不传入 `VIRTUAL_ENV`、`PYTHONPATH` 或 `PYTHONHOME`。ComfyUI 指向未使用的 `127.0.0.1:9`，未执行真实生成。
- `--proxy-child` 和正常启动的原生 QML 控制台均通过健康及最近任务请求；校验非法 Host 返回 400、9 个生产模板存在、`project_root` 位于 App 内、数据目录已隔离，`lsof` 未发现代理或控制台打开项目仓库文件。SQLite `PRAGMA integrity_check` 为 `ok`，内置 FFmpeg 可执行并报告 9.0，`--design-gateway --help` 返回 0；控制台进程存活，其自动启动的代理父 PID 与控制台 PID 一致。
- 收尾仅按本轮记录的精确 PID 发送 SIGTERM，并确认 8787 释放；这不是正常窗口关闭或“停止并退出”点击验收。本轮未执行真实 Design、ComfyUI 或云端链路。运行环境仍是同一台构建机，不是干净 Mac/VM，不能证明全新系统、隔离下载 quarantine、Gatekeeper 首次打开或无既有系统依赖条件下的部署；当时正式签名、公证和净机验收仍保留在开发计划；该发行验收已于 2026-12-10 取消，当前计划见 [macOS 开发计划](DEVELOPMENT_PLAN-MACOS.md)。

## 未验证

以下为 macOS 专属待核验边界；真实跨 Build 升级、多图并发与长稳、真实 Design 多图入口和回环防护等共同限制见 [公共未验证项](VERIFICATION.md#未验证)，开发跟踪见 [macOS 开发计划](DEVELOPMENT_PLAN-MACOS.md)。

- macOS 4.0.20.178 只完成一次源码控制台中的本地 H3 Image 1K 文生图；4.0.22.184 仅验证补丁管理、启动接管、配置请求和技能页导航，未提交真实生成。其他生成类型、视频/音频、批量任务及打包控制台内的真实 GUI 链路未逐一核验；多图编辑的 macOS 真实生成及打包多图链路也未单独核验。
- 2026-12-08 多版本档案与设置页自动化回归未重建包；尚未核验迁移后的 4.0.18/4.0.19 多哈希变体及设置页导入/删除的真实原生操作。
