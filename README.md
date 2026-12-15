# QQ 官方机器人纯文本

> **声明：本项目是 AI 生成的 vibe coding 产物，仅供自用参考，不维护，不保证正确性，不接受 issue 或 PR。**

AstrBot 插件：按「机器人 ID + 会话类型」配置，把 QQ 官方机器人的文本消息强制以纯文本（`msg_type=0` / `content`）发送。

用于解决手表、TIM 等客户端收到 QQ 官方机器人回复时显示「暂不支持该消息类型，请用手机 QQ 查看」的问题——AstrBot 4.30 起 QQ 官方适配器默认用 Markdown（`msg_type=2`）发送文本。

## 行为

- 命中规则的会话：文本消息走纯文本，图片 / 语音 / 视频 / 文件等富媒体保持不变。
- 未命中的会话：保持 AstrBot 默认行为（Markdown）。
- 同时覆盖三条发送路径：
  - 机器人的普通回复与流式回复（`QQOfficialMessageEvent.send` / `send_streaming`）
  - 主动消息、跨平台转发插件通过 `context.send_message` 发出的消息（适配器的 `send_by_session`）
- 补丁只作用于运行期，不改动 AstrBot 源码；卸载插件时恢复原始方法。

## 配置

| 配置项 | 说明 |
| --- | --- |
| 启用纯文本补丁 | 总开关 |
| 生效规则 | 可添加多条；命中任意一条即纯文本 |
| 规则 · 启用 | 单条规则开关 |
| 规则 · 备注 | 仅展示 |
| 规则 · 机器人 ID | 留空或 `*` 为所有 QQ 官方机器人；多个用英文逗号分隔。填 WebUI「机器人」页面的 ID |
| 规则 · 会话类型 | 群聊 / 私聊 / 频道，可多选；私聊同时覆盖 QQ 单聊与频道私信 |

## 安装

WebUI 插件页选择从文件安装，或把整个目录放进 `data/plugins/astrbot_plugin_qqofficial_plaintext` 后重启 / 重载插件。

依赖 AstrBot `>=4.17,<5`，平台适配器 `qq_official` 或 `qq_official_webhook`。

## 许可

MIT
