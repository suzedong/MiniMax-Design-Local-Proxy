# Windows 开发计划

> **所属平台**：Windows。
> **核对日期**：2026-12-10。
> **返回入口**：[共同开发计划与执行规则](DEVELOPMENT_PLAN.md) · [Windows 核验记录](VERIFICATION-WINDOWS.md)。
> **职责边界**：本文件只维护 Windows 专属任务和验收状态；双平台共同的签名/发行要求、网关共同验收标准及完成规则以 [DEVELOPMENT_PLAN.md](DEVELOPMENT_PLAN.md) 为准。

## 一、P2：发布质量门槛

- [x] 在 Windows 打包 GUI 导出诊断报告并递归扫描全部键和值，确认不含用户目录、配置的内网主机、凭据及令牌；与 macOS 已有证据分别记录。
- [ ] 完成 Windows 正式签名/安装包及不依赖项目 `.venv` 的干净机器或 VM 启动验收；既有本机 `onedir` 候选包、隔离启动和真实客户端链路证据不替代正式发行与净机要求。共同发行验收要求见 [DEVELOPMENT_PLAN.md](DEVELOPMENT_PLAN.md#双平台正式发行验收)。

## 二、P2：Design 网关多版本兼容与控制台管理

- [ ] 完成真实未知 Build 的打补丁、替换、启动和恢复（需对应实际安装），以及实际多版本安装共存、升级并发和净机场景。
- [x] 旧格式清单兼容与跨 Build 备份隔离写保护（2026-12-10，真实 4.0.20 安装与隔离数据目录）：有效旧平铺复用、同 Build 另一原版哈希新建哈希子目录、缺字段清单拒绝覆盖，见 [Windows 核验记录](VERIFICATION-WINDOWS.md#旧格式清单与跨-build-备份隔离写保护2026-12-10)。
- [x] 合法未知 Build 构造档案的“确认写入”、重启读取和本地条目移除（2026-12-10），见 [Windows 核验记录](VERIFICATION-WINDOWS.md#合法未知-build-档案确认写入与本地条目移除2026-12-10)。
- [x] 4.0.20 内置档案下的原生补丁生成、替换/回读/恢复，以及恶意/错误档案导入拒绝和多构建备份共存检测（2026-12-09），见 [Windows 核验记录](VERIFICATION-WINDOWS.md#windows-显式补丁生成与替换当前安装2026-12-09) 和 [网关档案导入校验与多构建备份共存](VERIFICATION-WINDOWS.md#网关档案导入校验与多构建备份共存2026-12-09)。
- **共同验收**：统一执行 [DEVELOPMENT_PLAN.md 的网关共同验收标准](DEVELOPMENT_PLAN.md#二p2design-网关多版本兼容与控制台管理)，本平台还需满足上述真实安装、原生操作及证据要求。
- **证据边界**：实际执行与未验证范围见 [Windows 核验记录](VERIFICATION-WINDOWS.md#未验证)。
