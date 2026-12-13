# macOS 开发计划

> **所属平台**：macOS。
> **核对日期**：2026-12-13。
> **返回入口**：[共同开发计划与执行规则](DEVELOPMENT_PLAN.md) · [macOS 核验记录](VERIFICATION-MACOS.md)。
> **职责边界**：本文件只维护 macOS 专属未完成任务和验收标准；已完成或已取消条目直接移除，证据见 [macOS 核验记录](VERIFICATION-MACOS.md)。双平台共同的任务规则、网关共同验收标准及完成规则以 [DEVELOPMENT_PLAN.md](DEVELOPMENT_PLAN.md) 为准。

## 一、P2：Design 网关多版本兼容与控制台管理

- [ ] 完成 macOS 可信旧版本经真实升级后自然产生的旧 Build 启动记录及提示验收，并留存本机真实操作证据；同时覆盖真实多 App 共存和外部安装器并发升级边界。当前没有可信旧版安装包，不能用受控修改的启动记录冒充自然升级。
- **共同验收**：统一执行 [DEVELOPMENT_PLAN.md 的网关共同验收标准](DEVELOPMENT_PLAN.md#一p2design-网关多版本兼容与控制台管理)，本平台还需满足上述真实升级、原生操作及证据要求。
- **证据边界**：实际执行与未验证范围见 [macOS 核验记录](VERIFICATION-MACOS.md#未验证)。
