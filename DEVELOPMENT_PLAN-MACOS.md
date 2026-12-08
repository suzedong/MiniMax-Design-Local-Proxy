# macOS 开发计划

> **所属平台**：macOS。
> **核对日期**：2026-12-08。
> **返回入口**：[共同开发计划与执行规则](DEVELOPMENT_PLAN.md) · [macOS 核验记录](VERIFICATION-MACOS.md)。
> **职责边界**：本文件只维护 macOS 专属任务和验收状态；双平台共同的发行要求、网关共同验收标准及完成规则以 [DEVELOPMENT_PLAN.md](DEVELOPMENT_PLAN.md) 为准。

## 一、P2：发布质量门槛

- [x] 在 macOS 上执行全量测试，确认修复后不带非预期失败放行。
- [ ] 完成 macOS Developer ID 签名、公证/stapler 及不依赖项目 `.venv` 的干净 Mac 或 VM 启动验收；本机 ad hoc 候选构建、同机隔离启动和真实 4.0.19/4.0.20 操作不替代本项。共同发行验收要求见 [DEVELOPMENT_PLAN.md](DEVELOPMENT_PLAN.md#双平台正式发行验收)。

### 排查托管代理日志流关闭后的 ASGI 异常

- [ ] **定位并消除真实桌面托管运行中的日志流异常**：macOS 4.0.20 GUI 图片验收期间，健康检查、任务轮询等请求伴随 `ValueError: I/O operation on closed log stream` 和 ASGI 异常栈，但业务请求成功；根因尚未定位，不得未经证实归因于日志轮转。需覆盖实际 stdout/stderr 托管、控制台日志增量读取与清除、健康检查和任务轮询的组合，确认流生命周期及并发写入没有关闭后使用，并补充针对性回归。
- **验收**：在复现环境中重复健康检查、任务轮询、日志读取/清除及必要的日志阈值场景，不再出现关闭后写入和相关 ASGI 异常；若确认仅为测试环境或外部宿主导致，也需保留可复核证据和结论，不能只以业务请求成功替代。

## 二、P2：Design 网关多版本兼容与控制台管理

- [ ] 完成 macOS 可信旧版本经真实升级后自然产生的旧 Build 启动记录及提示验收，并取得打包和净机证据；同时覆盖多版本共存、恶意/错误档案、旧 manifest、备份隔离和升级并发边界。其他旧版本安装包尚未验证。
- **共同验收**：统一执行 [DEVELOPMENT_PLAN.md 的网关共同验收标准](DEVELOPMENT_PLAN.md#二p2design-网关多版本兼容与控制台管理)，本平台还需满足上述真实升级、原生操作及证据要求。
- **证据边界**：实际执行与未验证范围见 [macOS 核验记录](VERIFICATION-MACOS.md#未验证)。
