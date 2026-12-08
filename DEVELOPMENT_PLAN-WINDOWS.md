# Windows 开发计划

> **所属平台**：Windows。
> **核对日期**：2026-12-08。
> **返回入口**：[共同开发计划与执行规则](DEVELOPMENT_PLAN.md) · [Windows 核验记录](VERIFICATION-WINDOWS.md)。
> **职责边界**：本文件只维护 Windows 专属任务和验收状态；双平台共同的签名/发行要求、网关共同验收标准及完成规则以 [DEVELOPMENT_PLAN.md](DEVELOPMENT_PLAN.md) 为准。

## 一、P2：发布质量门槛

- [ ] 解决 2026-12-08 Windows 全量回归中 `DesignGatewayTests.test_inspect_cli_prints_stable_json` 的 1 个 error（共 348 项）；在修复或明确平台适用性并复跑前，不得将 Windows 全量测试记为通过。最新命令、失败用例与复跑边界见 [Windows 核验记录](VERIFICATION-WINDOWS.md#windows-全量门禁中的-h3-多参考图回归2026-12-08)。
- [x] 在 Windows 打包 GUI 导出诊断报告并递归扫描全部键和值，确认不含用户目录、配置的内网主机、凭据及令牌；与 macOS 已有证据分别记录。
- [ ] 完成 Windows 真实打包客户端链路、正式签名/安装包及不依赖项目 `.venv` 的干净机器或 VM 启动验收；既有本机 `onedir` 候选包、隔离启动和历史 GUI 完整链路证据不替代本项。共同发行验收要求见 [DEVELOPMENT_PLAN.md](DEVELOPMENT_PLAN.md#双平台正式发行验收)。

## 二、P2：Design 网关多版本兼容与控制台管理

- [ ] 完成 Windows 真实安装、原生目录、客户端链路、打包和净机证据，并覆盖多版本共存、恶意/错误档案、旧 manifest、备份隔离和升级并发边界。2026-12-08 的多版本档案、同步检测、启动记录升级阻断、备份目录和原生目录打开尚未完成真实 Windows 验证。Windows 适配器已有 4.0.19/4.0.20 真实安装文件补丁与恢复证据，但不覆盖上述新功能。
- **共同验收**：统一执行 [DEVELOPMENT_PLAN.md 的网关共同验收标准](DEVELOPMENT_PLAN.md#二p2design-网关多版本兼容与控制台管理)，本平台还需满足上述真实安装、原生操作及证据要求。
- **证据边界**：实际执行与未验证范围见 [Windows 核验记录](VERIFICATION-WINDOWS.md#未验证)。
