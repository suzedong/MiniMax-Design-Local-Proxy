# Design 网关多版本兼容与控制台管理设计

> **状态**：计划设计，尚未实施。
> **设计日期**：2026-12-08。
> **适用范围**：Windows 与 macOS 的 MiniMax Design 网关档案、补丁/恢复状态识别、桌面控制台交互和本地档案导入。
> **权威边界**：本文只描述拟议实现，不代表当前已支持多版本或本地档案导入。当前行为、支持版本和操作限制以 [README.md](../README.md) 为准；开发任务与验收跟踪以 [DEVELOPMENT_PLAN.md](../DEVELOPMENT_PLAN.md) 为准；已执行的核验以 [VERIFICATION.md](../VERIFICATION.md) 为准。

## 1. 背景与问题

当前 Windows 和 macOS 适配器各自只保存一个受支持版本及一组原始/补丁 SHA-256。安装识别与版本支持判断耦合在 `inspect_installation()` 中，版本或哈希不匹配时直接抛出 `GatewayError`。这会带来三个问题：

1. 新增版本时替换旧常量，旧版本不再可补丁或恢复。
2. 控制台只探测 Design 进程和健康状态，不显示安装版本、网关是否已补丁、备份是否匹配。
3. 遇到未知新版本时，只能等待程序更新，无法通过受控的本地档案完成现场适配。

现有实现已经按 `version-build` 隔离备份，manifest schema 1 也记录平台、版本、Build 和双哈希。新设计应复用这些安全基础，不改变已验证的原子写入、启动记录、进程身份和代理健康校验。

## 2. 已确认决策

- 遇到未知版本或未知文件时**失败关闭**：默认禁止自动补丁、写入和经控制台启动，不使用“代码特征看起来相似就尝试写入”的实验模式。
- 兼容档案采用**内置档案 + 本地覆盖/追加**，不引入远程档案下发。
- Windows 与 macOS 使用统一模型、状态和控制台交互，平台适配器只保留安装发现、进程识别、启动方式和权限差异。
- 本地档案只能提供精确哈希和程序内置的 `transform_id`，**不能提供任意 JavaScript、文件路径、URL 或 shell 命令**。

## 3. 目标与非目标

### 3.1 目标

- 同时保留多个已核验版本，新增档案不删除旧版本。
- 支持同一 Build 的多个原始文件哈希变体。
- 在控制台展示“版本、文件状态、档案来源、备份状态”，并据此启用或禁用启动/恢复。
- 允许用户导入经维护者核验的本地档案，以支持尚未随程序发布的新版本。
- 客户端升级后保留旧备份，但禁止把旧版本备份跨 Build 覆盖到新安装。
- 所有启动、补丁和恢复操作在执行前重新校验，不能信任界面缓存。

### 3.2 非目标

- 不实现未知版本的自动逆向、自动生成哈希或模糊补丁。
- 不允许导入任意补丁代码，也不实现远程签名档案服务。
- 不提供“强制覆盖未知文件”或“忽略 Build 恢复旧备份”。
- 不改变 MiniMax Design 的业务请求、代理路由或 ComfyUI 工作流。
- 不承诺仅靠哈希档案即可适配注入点已经变化的版本；这种情况需要新增转换器并重新发布程序。

## 4. 总体结构

```text
QML：状态、重新检测、启动/恢复、导入档案
  ↓ 用户意图与状态事件
DesktopController / DesktopRuntime：门禁、Worker、缓存、事件
  ↓ inspect / patch / restore
GatewayStatusResolver：平台 + Build + 文件哈希 + 备份解析
  ↓                         ↓
内置多版本档案           本地用户档案
  ↓
平台适配器：安装发现、进程、启动、权限与平台 CLI
  ↓
gateway_common：原子写入、备份 manifest、补丁、恢复、启动记录
```

建议新增 `src/gateway_profiles.py`，职责限定为：

- 定义 `GatewayProfile`、档案目录 schema 和自然键；
- 保存内置多版本档案；
- 加载、校验和合并本地 JSON；
- 按平台、Build、原始哈希或补丁哈希查询档案。

`gateway_common.py` 继续负责补丁转换、备份和写入，并维护转换器注册表，例如当前的 `cloud_gateway_env_v1`。档案解析器不执行文件写入；导入档案时由公共网关模块确认 `transform_id` 已注册。

## 5. 档案格式与匹配规则

### 5.1 本地档案文件

本地文件统一使用 `RUNTIME.paths.data_dir / "gateway-profiles.user.json"`：

- 源码模式的 `data_dir` 是项目根目录，因此文件为 `<项目根>/gateway-profiles.user.json`，不是 `data/` 目录；实施时须将该文件加入 `.gitignore`。
- 打包模式位于 [README](../README.md) 第 5.1 节所述平台用户数据目录下。
- 测试通过现有 `H3_PROXY_DATA_DIR` 隔离。

结构示例如下，其中哈希仅为占位符，不是可导入档案：

```json
{
  "schema_version": 1,
  "profiles": [
    {
      "platform": "win32",
      "version": "4.0.20",
      "build": "4.0.20.178",
      "transform_id": "cloud_gateway_env_v1",
      "original_sha256": "<64-hex>",
      "patched_sha256": "<64-hex>"
    }
  ]
}
```

字段约定：

| 字段 | 说明 |
| --- | --- |
| `schema_version` | 档案格式版本；当前只接受 `1`。 |
| `platform` | 沿用 manifest 的 `win32` / `darwin`，界面映射为 Windows / macOS。 |
| `version` | 展示用短版本，例如 `4.0.20`；必须与 Build 的版本前缀一致。 |
| `build` | EXE 或 `Info.plist` 读取到的完整版本/Build。 |
| `transform_id` | 程序内置补丁转换 ID；未知值拒绝导入。 |
| `original_sha256` | 未修改网关文件的精确 SHA-256。 |
| `patched_sha256` | 经指定转换器修改后的预期 SHA-256。 |
| `override_builtin` | 可选布尔值，默认 `false`；仅用于显式覆盖同自然键的单条内置档案，仍须在导入预览中确认。 |

哈希统一转为小写并按 64 位十六进制校验。档案不得包含 `path`、`url`、`command`、`javascript`、`replacement` 等执行性字段；遇到未知字段时拒绝该条目，避免把档案格式当成可执行配置。

### 5.2 自然键与冲突

档案自然键为：

```text
platform + build + original_sha256
```

`transform_id` 是档案内容，不参与自然键。所有冲突默认拒绝，不能静默合并：

- 同一导入文件或已落盘本地文件内出现重复自然键：该文件无效；即使两条内容完全相同也不例外。
- 与内置或现有本地档案同键，且除 `override_builtin` 外全部字段一致：视为重复，导入时幂等忽略。
- 与内置档案同键但 `version`、`transform_id` 或 `patched_sha256` 不一致：只有本地条目显式设置 `override_builtin: true`，并在导入预览中确认新旧值后，才允许覆盖这一条内置档案；生效来源记为 `local_override`。未声明该标记时拒绝导入并显示具体冲突。
- `override_builtin` 只能针对已存在的同键内置档案，不能用于普通新增条目，不能批量覆盖或删除内置档案，也不能影响其他自然键。普通追加条目的来源为 `local`。
- 与现有本地档案同键但内容不同：导入预览必须列出旧值和新值，经用户确认后才更新该本地条目；不得用 `override_builtin` 绕过内置覆盖条件。
- 同一 Build 下不同 `original_sha256`：允许共存，用于不同发行变体。
- 导入文件中任一条目无效时，整次导入失败且不写入部分结果。已落盘的本地档案若在检测时校验失败，则整张本地档案不生效并显示档案错误，内置档案仍可独立使用；不得只应用部分条目或退化为模糊匹配。

实施时把现有 Windows、macOS 记录迁移到内置档案，并补回被单版本替换掉的 Windows 旧版本记录。具体哈希以迁移后的 `gateway_profiles.py` 为准，不在本文复制，避免形成第二份需要同步的版本清单。

### 5.3 匹配顺序

1. 发现安装路径并读取 `version`、`build`。
2. 读取网关文件的 `size`、`mtime_ns`，用于界面状态缓存。
3. 需要展示或执行操作时计算 SHA-256；执行写入前无条件重新计算。
4. 先以 `platform + build` 缩小候选，再分别匹配 `original_sha256` 或 `patched_sha256`。
5. 没有可用档案包含该 Build：`unsupported_build`。
6. 有该 Build 的可用档案但哈希不匹配：`unknown_file`。
7. 原始哈希由自然键保证唯一；匹配原始哈希后进入 `original_ready`。补丁哈希若匹配多个档案，则进入 `check_failed` 并报告匹配歧义，不得任选其中一个备份；恰好匹配一个时才进入 `patched_ready`。
8. 按当前档案检查旧版平铺备份位置和哈希子目录中的 manifest、备份文件及哈希，得到 `available`、`missing`、`mismatch`、`invalid` 等备份状态。

不允许跨 Build 用哈希“猜测”当前安装版本。版本资源读取失败时不执行自动补丁或恢复。

## 6. 状态机与操作门禁

文件状态和备份状态分开建模，避免“没有备份”被误解为“不能启动已补丁客户端”。

### 6.1 文件状态

| 状态 | 含义 | 经控制台启动 | 自动恢复 |
| --- | --- | --- | --- |
| `checking` | 正在识别版本或计算哈希 | 禁止 | 禁止 |
| `check_failed` | 安装发现、版本读取、当前档案解析/匹配或 IO 失败 | 禁止 | 禁止 |
| `not_installed` | 未发现受支持安装结构 | 禁止 | 禁止 |
| `unsupported_build` | Build 不在任何档案中 | 禁止 | 禁止 |
| `unknown_file` | Build 存在，但当前文件既不是已知原版也不是已知补丁版 | 禁止 | 禁止 |
| `original_ready` | 当前文件精确匹配原始哈希 | 允许，先备份和补丁 | 无需恢复 |
| `patched_ready` | 当前文件精确匹配补丁哈希 | 允许，直接启动 | 仅在备份有效且匹配时允许 |

“允许启动”还必须继续满足现有条件：控制台不忙碌、Design 未运行、进程探测无错误、代理健康/身份校验通过，以及平台权限检查通过。

### 6.2 备份状态

- `available`：所选备份位置的 manifest 平台、版本、Build、原始/补丁哈希与当前档案一致，且备份文件哈希通过校验。
- `missing`：当前档案没有精确匹配的备份；不影响已补丁客户端直接启动，但不能恢复。其他 Build 的旧备份不会自动成为当前 Build 的候选。
- `mismatch`：候选位置存在备份或 manifest，但其身份属于其他 Build、其他哈希变体或与当前档案不一致；保留文件，禁止用于当前安装。
- `invalid`：候选备份或 manifest 无法读取、格式损坏或哈希校验失败；禁止覆盖。
- `not_needed`：当前为已知原版。

恢复操作还必须满足：

1. Design 已完全退出，包括托盘和辅助进程。
2. 当前文件哈希等于档案中的 `patched_sha256`。
3. 备份 manifest 与当前 `platform + build + original_sha256 + patched_sha256` 一致。
4. 恢复前再次读取并校验，不能使用 UI 缓存。

当前为原版时恢复是幂等无操作；当前为未知文件时拒绝覆盖。客户端升级后，如果启动记录中的待恢复版本与当前 Build 不同，应将自动恢复标记为 `restore_blocked_upgrade`，保留启动记录和旧备份并通知用户，不能继续执行旧恢复。

## 7. 控制台设计

### 7.1 状态展示

在现有 Design 状态单元格中分层显示：

- 主文本：运行状态保持现有优先级，例如未运行、运行中、来源未知。
- 详情第一行：`版本 4.x.x（Build ...）· 原版/已补丁/未知/未支持`。
- 详情第二行：`档案：内置/本地追加/本地覆盖 · 备份：可用/缺失/版本不匹配`。
- 错误详情：使用可展开详情或诊断导出展示预期 Build、实际 Build、哈希前缀和备份路径；主界面不显示完整哈希。

建议新增到 `DesktopController` 的属性：

- `designGatewayState`
- `designVersionText`
- `designGatewayDetailText`
- `designBackupText`
- `designProfileSource`
- `canInspectDesignGateway`
- `canImportGatewayProfile`

现有 `canStartDesign` 和 `canRestoreDesign` 继续保留，但内部必须合并网关状态。QML 只绑定属性和发送意图，不自行判断哈希或版本。

### 7.2 用户操作

- **启动 Design**：`original_ready` 时执行“确保备份 → 补丁 → 启动”；`patched_ready` 时直接启动。
- **恢复原版**：仅 `patched_ready + backup available` 时可用；点击后继续使用现有确认对话框。
- **重新检测**：清空显示缓存并重新读取版本、哈希和备份。
- **导入版本档案**：放在设置窗口的 Design 区域。选择 JSON 后先执行完整校验，展示平台、Build、条目数、转换 ID、哈希摘要，以及新增、重复、待更新本地条目和将覆盖的内置条目；内置覆盖必须已在条目中显式声明 `override_builtin: true`。用户确认预览后才按自然键合并到现有本地档案、原子写入并重新检测。现有本地档案无法解析时不得尝试合并；预览必须明确提示将替换不可用的本地文件，经确认后才能写入本次完整档案。
- **打开备份目录**：作为异常排查辅助入口；不提供强制恢复或删除旧备份。

导入、检测、补丁和恢复都应进入现有忙碌状态，避免并发 Worker 操作同一文件。

### 7.3 运行时与缓存

在 `desktop_runtime.py` 增加 `design_inspect` 命令及对应状态事件。检测时机包括：

- 控制台初始化；
- 手动重新检测；
- Design 启动、退出或探测到安装变化；
- 补丁、恢复和档案导入完成后；
- 存在待恢复记录或升级提示时。

显示缓存以网关文件 `size + mtime_ns` 和安装 Build 为键；命中缓存时不重复计算完整哈希。该缓存只用于减少探测开销，真正执行补丁、恢复前必须强制重新哈希。

macOS 目前通过子进程调用网关适配器，建议增加 `--inspect-gateway`，输出单个稳定 JSON。Windows 可继续直接调用 Python 适配器，但两个平台必须使用相同字段和状态语义。拟议响应结构如下，值均为示意：

```json
{
  "schema_version": 1,
  "platform": "win32",
  "version": "<version>",
  "build": "<build>",
  "file_state": "original_ready",
  "profile_source": "builtin",
  "transform_id": "cloud_gateway_env_v1",
  "backup_state": "missing",
  "errors": []
}
```

`profile_source` 取 `builtin`、`local`、`local_override`，分别对应内置、本地追加和本地覆盖。该接口是拟议内部接口，不是当前已提供的 HTTP API，也不向代理路由增加端点。

## 8. 旧备份与数据迁移

- 保留各平台现有备份根目录及 `<version-build>/` 布局和 manifest schema 1：Windows 为 `RUNTIME.paths.data_dir / "design-gateway-backup"`，macOS 为 `~/Library/Application Support/MiniMaxDesignLocalProxy`。旧版平铺的 `main.js.original` 与 `manifest.json` 继续只读兼容，不批量迁移。
- 为支持同一 Build 的多个原始哈希变体，新备份写入对应备份根目录下的 `<version-build>/<original_sha256>/`，目录内仍使用 `main.js.original` 和 `manifest.json`。如果旧版平铺备份已与当前档案完全匹配，可继续原位使用；旧位置属于其他哈希变体时不得覆盖，应为当前变体使用哈希子目录。
- 新档案如需在 manifest 中记录 `transform_id` 等附加信息，只能作为可选字段；旧 manifest 缺少这些字段时仍可由现有平台、Build、双哈希和备份文件校验。
- 不批量删除或迁移旧备份。新版本安装后，旧备份继续留在原目录供排查；恢复时只能选择与当前档案完整身份匹配的备份。
- 一键清除生成文件或任务记录时，不默认删除网关备份；如未来提供“清理网关备份”，必须单独列出范围并二次确认。
- 控制台重启后应能从备份目录和 manifest 恢复展示状态，而不是只依赖内存。

## 9. 代码与测试改动面

### 9.1 预计修改

| 位置 | 改动 |
| --- | --- |
| `src/gateway_profiles.py`（新增） | 档案模型、内置多版本表、本地档案加载/校验/合并与匹配。 |
| `src/gateway_common.py` | 转换器注册表、统一检测结果、备份状态和操作前复核；保留原子写入与恢复安全规则。 |
| `src/windows_gateway.py` | 移除单版本常量，安装发现后交给解析器；提供统一检测入口。 |
| `src/design_gateway.py` | 同 Windows，并增加 macOS 检测 JSON CLI。 |
| `src/desktop_runtime.py` | 检测命令、状态事件、缓存失效、启动/恢复前复核和升级阻断。 |
| `src/desktop_controller.py` | 新属性、导入槽、文件选择对话框及启动/恢复门禁。 |
| `src/qml/` | Design 版本/备份状态、重新检测和设置中的档案导入入口。 |
| `tests/test_*gateway*.py` | 表驱动多版本、本地档案、冲突、未知哈希、旧备份和升级测试。 |
| `tests/test_desktop_state.py`、`tests/test_desktop_qt.py` | 检测事件、缓存、按钮门禁、导入确认和错误展示。 |

实施时如新增文件或改变配置/存储行为，必须按 [AGENTS.md](../AGENTS.md) 同步文件职责、README 当前行为和 VERIFICATION 证据。

### 9.2 必测矩阵

1. 旧版本与新版本档案同时存在，均可完成补丁、幂等重复补丁和恢复。
2. 同一 Build 的多个哈希变体正确匹配，互不串用备份。
3. 未知 Build、未知哈希、补丁哈希匹配歧义、版本资源读取失败时不创建备份、不写文件、不启动。
4. 本地档案合法导入、重复导入、格式错误、未知字段、未知转换 ID、未声明 `override_builtin` 的内置冲突、显式覆盖、本地更新和部分无效均有明确结果；已落盘本地档案无效时其条目不生效，且不影响匹配的内置档案。
5. 本地档案不能携带或执行任意替换代码，也不能通过 `override_builtin` 删除或批量改写内置档案。
6. 旧 schema 1 平铺备份仍可恢复；哈希子目录、损坏备份、缺失备份、同 Build 其他哈希变体和跨 Build 备份均不会被误用或覆盖。
7. 已补丁状态下升级客户端后，旧备份保留且自动恢复被阻断。
8. 显示缓存不会漏掉外部修改；正式写入前的强制哈希复核能阻止 TOCTOU 风险。
9. Worker 忙碌时不能并发检测、导入、补丁或恢复。
10. Windows 与 macOS 的 JSON 字段、状态语义和 QML 按钮行为一致。

真实安装验证仍须区分：临时副本测试、真实文件写入/恢复、真实客户端启动、真实代理请求和真实生成，不得相互替代。

## 10. 实施顺序与完成标准

1. **档案层**：新增多版本注册表和本地档案 schema，迁移现有版本；先保持原 CLI 行为。
2. **检测层**：拆分安装发现、支持判断和备份状态，提供跨平台统一结果。
3. **运行时与界面**：接入 Worker、缓存、QML 状态及启动/恢复门禁。
4. **导入与升级边界**：完成本地档案导入、冲突提示、升级后恢复阻断和旧备份兼容。
5. **回归与发行**：运行全量质量门禁，按平台执行真实客户端验证，重建需要的桌面包并更新文档。

完成标准：旧版本不因新增版本而失效；未知版本/未知文件绝不会被自动写入；跨 Build 备份绝不会覆盖；控制台状态与实际文件一致；本地档案导入经过严格校验且可追踪来源；所有当前行为变化均已同步到 README 和核验记录。

## 11. 实施后的文档生命周期

该设计只服务于开发阶段。功能完成后，应把用户可见的操作、档案位置、兼容范围、错误语义和备份边界迁入 [README.md](../README.md)，并在 [VERIFICATION.md](../VERIFICATION.md) 记录实际核验范围。届时应将本文更新为“已实施”并链接当前说明，或删除已被实现文档取代的计划细节；不得让本文长期保留与代码不一致的拟议接口和状态名。
