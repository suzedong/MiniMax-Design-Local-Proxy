# Windows 开发计划

> **所属平台**：Windows。
> **核对日期**：2026-12-08。
> **返回入口**：[共同开发计划与执行规则](DEVELOPMENT_PLAN.md) · [Windows 核验记录](VERIFICATION-WINDOWS.md)。
> **职责边界**：本文件只维护 Windows 专属任务和验收状态；双平台共同的签名/发行要求、网关共同验收标准及完成规则以 [DEVELOPMENT_PLAN.md](DEVELOPMENT_PLAN.md) 为准。

## 一、P2：发布质量门槛

- [x] 修复 Windows 既有目录断言及 Darwin 子进程平台假设测试，或按平台正确标记跳过；Windows 全量测试已无失败。
- [x] 在 Windows 打包 GUI 导出诊断报告并递归扫描全部键和值，确认不含用户目录、配置的内网主机、凭据及令牌；与 macOS 已有证据分别记录。
- [ ] 完成 Windows 真实打包客户端链路、正式签名/安装包及不依赖项目 `.venv` 的干净机器或 VM 启动验收；既有本机 `onedir` 候选包、隔离启动和历史 GUI 完整链路证据不替代本项。共同发行验收要求见 [DEVELOPMENT_PLAN.md](DEVELOPMENT_PLAN.md#双平台正式发行验收)。

## 二、P2：Design 网关多版本兼容与控制台管理

- [ ] 完成 Windows 真实安装、原生目录、客户端链路、打包和净机证据，并覆盖多版本共存、恶意/错误档案、旧 manifest、备份隔离和升级并发边界。2026-12-08 的多版本档案、同步检测、启动记录升级阻断和备份目录变更尚未在真实 Windows 环境运行；Windows 适配器此前仅在 macOS 上通过临时目录和平台 mock 完成单元测试，未进行真实安装复核或原生目录打开验证。
- **验收**：新增版本档案不会使旧版本失效；未知 Build/哈希不会创建备份、写入文件或经控制台启动；任何跨 Build 备份都不会覆盖当前客户端；本地档案不能注入任意代码；Windows 与 macOS 使用一致的状态语义和操作边界。
- **证据边界**：自动化测试、临时目录、平台 mock、offscreen/software 界面测试和真实文件临时副本均不能替代真实 Windows 安装、原生目录操作或打包 GUI 客户端链路。实际执行范围以 [Windows 核验记录](VERIFICATION-WINDOWS.md) 和 [公共核验记录](VERIFICATION.md) 为准。
