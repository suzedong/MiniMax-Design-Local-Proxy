# Windows 开发计划

> **所属平台**：Windows。
> **核对日期**：2026-12-13。
> **返回入口**：[共同开发计划与执行规则](DEVELOPMENT_PLAN.md) · [Windows 核验记录](VERIFICATION-WINDOWS.md)。
> **职责边界**：本文件只维护 Windows 专属未完成任务和验收标准；已完成或已取消条目直接移除，证据见 [Windows 核验记录](VERIFICATION-WINDOWS.md)。双平台共同的任务与验收规则、网关共同验收标准及完成规则以 [DEVELOPMENT_PLAN.md](DEVELOPMENT_PLAN.md) 为准。

## 一、P2：Design 网关多版本兼容与控制台管理

- [ ] 完成实际多版本安装共存、真实跨 Build 升级和升级并发场景：升级后旧版本不被误判、跨 Build 备份不被覆盖，安装器或客户端更新与控制台操作并发时不会误写新版本。
- **共同验收**：统一执行 [DEVELOPMENT_PLAN.md 的网关共同验收标准](DEVELOPMENT_PLAN.md#一p2design-网关多版本兼容与控制台管理)，本平台还需满足上述真实安装、原生操作及证据要求。
- **证据边界**：实际执行与未验证范围见 [Windows 核验记录](VERIFICATION-WINDOWS.md#未验证)。

## 二、P2：开发入口一致性

- [ ] **真实低版本 Windows 客户端的明确报错**：使用实际低版本安装确认 inspect、启动和恢复的版本拒绝及错误信息；不得用未知 Build、合成 Python 版本资源或无效 PE 文件替代。
