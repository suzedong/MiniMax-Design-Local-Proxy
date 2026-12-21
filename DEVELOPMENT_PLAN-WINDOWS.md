# Windows 开发计划

> **所属平台**：Windows。
> **核对日期**：2026-12-21。
> **返回入口**：[共同开发计划与执行规则](DEVELOPMENT_PLAN.md) · [Windows 核验记录](VERIFICATION-WINDOWS.md)。
> **职责边界**：本文件只维护 Windows 专属未完成任务和验收标准；已完成或已取消条目直接移除，样本结果、未验证边界与证据统一记入 [Windows 核验记录](VERIFICATION-WINDOWS.md)。双平台共同的任务与验收规则、网关共同验收标准及完成规则以 [DEVELOPMENT_PLAN.md](DEVELOPMENT_PLAN.md) 为准。

## 一、P3：按需评估固定多帧、控制视频与续片专项

- **固定 4 关键帧与控制视频**：评估 `first_frame`/`last_frame`/`pins`、ControlNet 模型补丁、权重和组合限制是否足以表达 Design 的完整 DAG；不等价时继续使用现有 ComfyUI/云端路径。
- **续片**：当前未发现 continuation 同义字段；原视频 `refs` 只是参考生成，仅提取末帧又会丢失完整运动、剧情和原声上下文，因此继续现有 FFmpeg 末帧提取与 ComfyUI I2V。只有未来上游出现可证明的上下文/续片机制或取得新的 Design 协议证据时，才重新评估接管。
- 上述专项在实施前需把请求映射、独立配置、恢复语义和验收样本补充到能力调研及代理对照与本计划；未完成设计前不设置默认放行或通用 `providers` 配置。
