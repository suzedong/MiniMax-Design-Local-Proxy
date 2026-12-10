# macOS 开发计划

> **所属平台**：macOS。
> **核对日期**：2026-12-10。
> **返回入口**：[共同开发计划与执行规则](DEVELOPMENT_PLAN.md) · [macOS 核验记录](VERIFICATION-MACOS.md)。
> **职责边界**：本文件只维护 macOS 专属任务和验收状态；双平台共同的发行要求、网关共同验收标准及完成规则以 [DEVELOPMENT_PLAN.md](DEVELOPMENT_PLAN.md) 为准。

## 一、P2：发布质量门槛

- [x] 在 macOS 上执行全量测试，确认修复后不带非预期失败放行。
- [ ] 完成 macOS Developer ID 签名、公证/stapler 及不依赖项目 `.venv` 的干净 Mac 或 VM 启动验收；本机 ad hoc 候选构建、同机隔离启动和真实 4.0.19/4.0.20/4.0.22 操作不替代本项。共同发行验收要求见 [DEVELOPMENT_PLAN.md](DEVELOPMENT_PLAN.md#双平台正式发行验收)。

### 排查托管代理日志流关闭后的 ASGI 异常

- [x] **定位并修复源码入口重复初始化导致的日志流关闭**：2026-12-09 确认直接执行 `src/proxy.py` 时模块为 `__main__`，而 `uvicorn.run("proxy:app", ...)` 再次导入 `proxy` 并执行顶层 `configure_proxy_logs()`，关闭旧流后业务 logger 仍持有旧 handler。已改为 `uvicorn.run(app, ...)` 并增加 `ProxyStartupTests`；真实托管源码进程的启动、健康/任务查询及文件 404 日志复验未再出现关闭后写入。
- [x] **复验真实源码 QML 控制台启动与日志增量读取**：2026-12-09 源码控制台 PID 51612 启动代理 PID 52728，健康与进程身份检查通过；QML 日志区增量显示该进程的 Uvicorn 和 ComfyUI 预检日志，“重新检测”完成，当前 stderr 未再出现关闭后写入及相关 Traceback。
- [ ] **完成控制台清除、轮转与持续任务轮询组合复验**：尚未实际执行“一键清除”中的日志清理、4 MiB 阈值轮转及持续任务轮询。需在真实桌面控制台组合这些操作，确认流生命周期及并发写入没有关闭后使用。
- **验收**：在复现环境中重复健康检查、任务轮询、日志读取/清除及必要的日志阈值场景，不再出现关闭后写入和相关 ASGI 异常；不能只以业务请求成功替代日志链路验收。

## 二、P2：Design 网关多版本兼容与控制台管理

- [ ] 完成 macOS 可信旧版本经真实升级后自然产生的旧 Build 启动记录及提示验收，并取得打包和净机证据；同时覆盖多版本共存、恶意/错误档案、旧 manifest、备份隔离和升级并发边界。其他旧版本安装包尚未验证。
- **共同验收**：统一执行 [DEVELOPMENT_PLAN.md 的网关共同验收标准](DEVELOPMENT_PLAN.md#五p2design-网关多版本兼容与控制台管理)，本平台还需满足上述真实升级、原生操作及证据要求。
- **证据边界**：实际执行与未验证范围见 [macOS 核验记录](VERIFICATION-MACOS.md#未验证)。

## 三、P2：启动身份一致性

- [x] **启动身份一致性**：Design 启动前已同时核验 `project_root`、`project_id` 和当前 `instance_id`，三项任一不匹配及健康查询失败阻止启动的回归通过；真实 macOS 客户端启动仍按平台条件另行验收，见 [公共核验](VERIFICATION.md#2026-12-10-可靠性安全与发布工程回归)。
