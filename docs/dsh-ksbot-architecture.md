# DSH-KSBot 架构参考

本文整理 [KSBot 产品仓原始设计](https://github.com/sanshanya/dsh-ksbot/blob/5a135a75b0b3e813a698b552040fdb07ff0d7ee6/docs/architecture.md)（5a135a7）和 [WPS 通道源码](https://github.com/sanshanya/dsh-wps-bot/blob/143c21d7806f111a77d604ab610784e4b91c29f9/src/bot.ts)（143c21d）。前四节描述这两个版本，第五节讨论 [XCW 迁移方案](architecture.md)。源码链接固定在对应提交，部分链接需要仓库访问权限。

## 1. 谁负责什么

KSBot 把一次群聊请求组织成一个可追踪的任务。通道负责识别任务和交付结果，DeepSeek Harness（dsh）负责执行，产品包把角色、记忆、工具规则和业务知识装到同一运行环境中。

```mermaid
flowchart TB
    U[WPS 群聊或私聊] <-->|消息、卡片、附件| C[dsh-wps-bot]
    C <-->|任务输入、会话事件、审批| D[DeepSeek Harness]
    B[KSBot 产品包] -.-> C
    B -.-> M[成长记忆插件]
    B -.-> G[AI 门禁插件]
    B -.-> S[业务技能]
    M -->|步骤开始前提供记忆| D
    D <-->|工具调用审查| G
    D -->|按需读取| S
    D -->|按技能指引执行| T[业务脚本与 wps365 CLI]
    T --> W[WPS 业务接口]
```

虚线表示启动配置，实线表示运行时交互。图中组件可以由同一个 dsh 进程加载。两个仓库的边界不要求两个独立服务。

| 层次 | 职责 | 源码入口 |
| --- | --- | --- |
| 产品装配 | 加载人格、注册插件、解析安装目录并汇集产品和通道的技能目录 | [cordis.patch.yml](https://github.com/sanshanya/dsh-ksbot/blob/5a135a75b0b3e813a698b552040fdb07ff0d7ee6/bundle/dsh-ksbot/cordis.patch.yml) · [rootinfo.js](https://github.com/sanshanya/dsh-ksbot/blob/5a135a75b0b3e813a698b552040fdb07ff0d7ee6/bundle/dsh-ksbot/rootinfo.js) |
| 技能 | 解释何时调用脚本、如何读取结果、何时结束任务 | [技能目录](https://github.com/sanshanya/dsh-ksbot/tree/5a135a75b0b3e813a698b552040fdb07ff0d7ee6/skills) |
| 运行时插件 | 在固定执行阶段提供记忆、审查工具请求 | [growth-memory](https://github.com/sanshanya/dsh-ksbot/blob/5a135a75b0b3e813a698b552040fdb07ff0d7ee6/plugins/growth-memory/src/index.ts) · [ai-gate](https://github.com/sanshanya/dsh-ksbot/blob/5a135a75b0b3e813a698b552040fdb07ff0d7ee6/plugins/ai-gate/src/index.ts) |
| 业务接口 | 封装业务请求和凭据缓存，供业务脚本使用 | [REST 客户端](https://github.com/sanshanya/dsh-ksbot/blob/5a135a75b0b3e813a698b552040fdb07ff0d7ee6/libs/wps365-transport/src/rest.ts) · [缓存](https://github.com/sanshanya/dsh-ksbot/blob/5a135a75b0b3e813a698b552040fdb07ff0d7ee6/libs/wps365-transport/src/cache.ts) |
| 消息通道 | 收事件、关联任务、更新卡片、处理审批、发送结果 | [插件入口](https://github.com/sanshanya/dsh-wps-bot/blob/143c21d7806f111a77d604ab610784e4b91c29f9/src/index.ts) · [任务协调](https://github.com/sanshanya/dsh-wps-bot/blob/143c21d7806f111a77d604ab610784e4b91c29f9/src/bot.ts) · [消息客户端](https://github.com/sanshanya/dsh-wps-bot/blob/143c21d7806f111a77d604ab610784e4b91c29f9/src/client.ts) |

产品仓包含五个技能目录，分别为成长记忆、WPS 文档、聊天服务查询、Kubernetes 集群和 SGLang 运维。klog 随 SGLang 技能提供。通道另行提供聊天技能，因此只看产品仓目录会漏掉通道能力。

## 2. 一条群消息如何变成任务

以群成员发起文档查询、随后引用回复补充条件为例。

1. **接收与去重**。通道把平台事件转换为内部消息，检查事件是否已经处理。重复推送不应创建第二个任务。参见 [protocol.ts](https://github.com/sanshanya/dsh-wps-bot/blob/143c21d7806f111a77d604ab610784e4b91c29f9/src/protocol.ts) 和 [dedup.ts](https://github.com/sanshanya/dsh-wps-bot/blob/143c21d7806f111a77d604ab610784e4b91c29f9/src/dedup.ts)。
2. **关联会话**。新任务使用根消息事件 ID 作为任务 ID。[会话键](https://github.com/sanshanya/dsh-wps-bot/blob/143c21d7806f111a77d604ab610784e4b91c29f9/src/task-keys.ts) 为 `wps-bot:<chatId>:<ownerUserId>:<taskId>`。同一人在同一群里可以并行发起多个任务。[路由器](https://github.com/sanshanya/dsh-wps-bot/blob/143c21d7806f111a77d604ab610784e4b91c29f9/src/task-router.ts) 结合[引用登记](https://github.com/sanshanya/dsh-wps-bot/blob/143c21d7806f111a77d604ab610784e4b91c29f9/src/quote-registry.ts) 判断补充消息应进入哪个任务。
3. **执行**。dsh 在相应会话中运行。模型按需读取文档技能，通过业务脚本查询数据。会话记录保存当前任务的上下文，成长记忆提供跨任务信息。
4. **反馈**。通道根据会话事件更新[进度卡](https://github.com/sanshanya/dsh-wps-bot/blob/143c21d7806f111a77d604ab610784e4b91c29f9/src/live-card.ts)。遇到需要确认的调用时，通道将审批请求呈现给用户，并将决定交回运行时。
5. **交付**。[交付服务](https://github.com/sanshanya/dsh-wps-bot/blob/143c21d7806f111a77d604ab610784e4b91c29f9/src/task-delivery.ts) 负责发送结果与附件。排查“任务已完成但群里没有结果”时，要分别检查执行终态、交付记录和平台发送结果。

## 3. 记忆与审批的边界

**成长记忆**分为机制和使用规则。[初始化逻辑](https://github.com/sanshanya/dsh-ksbot/blob/5a135a75b0b3e813a698b552040fdb07ff0d7ee6/plugins/growth-memory/src/root.ts) 补齐缺失文件，保留已有内容。插件在 `agent/pre-step` 阶段读取索引与工作快照，通过内容哈希减少重复注入。[记忆技能](https://github.com/sanshanya/dsh-ksbot/blob/5a135a75b0b3e813a698b552040fdb07ff0d7ee6/skills/growth-memory/SKILL.md) 说明哪些信息值得保留、如何维护。任务键只能隔离会话，跨会话记忆仍需单独定义读写范围。

**AI 门禁**针对 KSBot 的集群运维场景。当前版本先根据集群配置筛选命令，未命中时该插件直接放行。命中后，评审结果按下表处理。

| 评审结果 | 下一步 |
| --- | --- |
| `allow` | 继续执行 |
| `model_fixable` | 阻止本次调用，把原因交给模型修正 |
| `approval_required` | 通过 dsh 请求人工确认 |
| 评审异常或超时 | 转人工确认，等待决定 |

[通道审批服务](https://github.com/sanshanya/dsh-wps-bot/blob/143c21d7806f111a77d604ab610784e4b91c29f9/src/task-approval.ts) 负责用户交互，[授权窗口](https://github.com/sanshanya/dsh-wps-bot/blob/143c21d7806f111a77d604ab610784e4b91c29f9/src/consent.ts) 管理临时许可，[审计模块](https://github.com/sanshanya/dsh-wps-bot/blob/143c21d7806f111a77d604ab610784e4b91c29f9/src/audit.ts) 记录决定。集群筛选规则没有覆盖 QQ 禁言、群公告、定时发送等操作。

## 4. 重启恢复与验证

| 状态 | 重启后的处理 |
| --- | --- |
| 任务目录、历史、引用关系、已持久化的去重记录 | 从存储恢复任务关联，检查重复事件 |
| dsh 会话、成长记忆 | 分别恢复任务上下文与长期信息 |
| 等待中的审批、临时许可、卡片交互和内存队列 | 原有内存状态失效。旧卡片仍可能可见，不能据此认定授权有效 |
| 审批审计 | 保留历史决定供追溯，不能用于恢复临时许可 |

KSBot 的[集成测试框架](https://github.com/sanshanya/dsh-ksbot/blob/5a135a75b0b3e813a698b552040fdb07ff0d7ee6/test/integration/harness.ts) 启动真实 dsh，使用模拟模型和测试端点控制输入。迁移时可沿用这种方法，分别验证消息路由、插件行为和最终交付。本文未运行上游测试。

## 5. XCW 应该继承哪些设计

| 问题 | XCW 建议 | 首个验收场景 |
| --- | --- | --- |
| 谁接管消息 | Hoshino 统一选择旧命令或 dsh，避免多个群聊监听器同时回复 | 一条消息只触发一次回复，命令权限拒绝后不进入模型 |
| 群聊如何续问 | 普通聊天沿用群上下文，多步任务增加发起人和根消息标识 | 两人同时查不同活动，引用回复分别回到各自任务 |
| 谁能读取记忆 | 先隔离群聊与私聊，再按范围启用长期记忆 | 私聊偏好不会出现在群聊回答中 |
| 谁能执行变更 | Python 服务重新核验 QQ 身份和权限，绑定操作参数与确认人 | 普通成员无法通过自然语言绕过群管理权限 |
| 如何处理重启 | 保留事件去重记录，作废未完成确认 | 重放事件不会重复发送提醒，旧确认无法触发新操作 |

建议先用只读日历查询验证完整路径，再引入定时提醒。具体部署、回退和分阶段验收见 [XCW 架构提案](architecture.md)。
