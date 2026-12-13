# XCW · Hoshino

[![Stars](https://img.shields.io/github/stars/sanshanya/hoshino_xcw?style=flat)](https://github.com/sanshanya/hoshino_xcw/stargazers)
[![Release downloads](https://img.shields.io/github/downloads/sanshanya/hoshino_xcw/total)](https://github.com/sanshanya/hoshino_xcw/releases)
[![License](https://img.shields.io/badge/license-GPLv3-blue)](LICENSE)

XCW began seven or eight years ago as a bot for messaging apps. In the early days, getting a reply meant knowing the right phrase. Then came small neural networks, GPT-3.5, and now a generation of AI agents that can follow a conversation, use tools, and carry a task through to completion.

That changes what we want from a bot. In a busy QQ group, knowing **when to stay quiet** matters as much as knowing how to answer. Remembering a plan is useful only if XCW remembers who made it, which group it belongs to, and who gets to change it. These are architectural questions. They are why we are redesigning XCW for the next generation of human–AI interaction.

**Project status** · This branch contains the Python Hoshino bot. The [DeepSeek Harness (dsh)](https://github.com/deepseek-ai/deepseek-harness) integration is in design. See the [architecture proposal](docs/architecture.md) for the migration plan.

## What the next XCW should feel like

Imagine a group organizing a clan battle. Someone asks XCW for the schedule. A teammate follows up with “What about tomorrow?” XCW understands the reference. When someone asks it to remind the group, it shows the time, audience, and message for confirmation. A conversation in another group starts with its own context.

That example gives us three design goals.

- **Keep familiar commands fast.** A dice roll or a calendar lookup should work even when the model is offline.
- **Make context local.** Separate groups and private conversations. Let people inspect and revoke what XCW remembers.
- **Give people control over actions.** Show the proposed effect before committing a change and report what actually happened.

## Explore the current bot

The [Hoshino application](XCW/Hoshino/) uses NoneBot 1 and aiocqhttp. Its [78 module directories](XCW/Hoshino/hoshino/modules/) cover group administration, game utilities, scheduled updates, chat experiments, and more. Which services are active depends on configuration.

| Start here | What you will find |
| --- | --- |
| [User guide](https://www.xcwbot.top/) | Original Chinese help site |
| [Application entry point](XCW/Hoshino/run.py) · [Dependencies](XCW/Hoshino/requirements.txt) | Startup and Python package requirements |
| [Message dispatch](XCW/Hoshino/hoshino/msghandler.py) · [Services](XCW/Hoshino/hoshino/service.py) | Trigger matching and permission checks |
| [AI Chat](XCW/Hoshino/hoshino/modules/aichat/) · [DeepChat](XCW/Hoshino/hoshino/modules/deepchat/) | Earlier approaches to group conversation |
| [Releases](https://github.com/sanshanya/hoshino_xcw/releases) | Historical packages and release notes |

## Repository activity

Snapshot taken on **14 December 2026**. The [Git history](https://github.com/sanshanya/hoshino_xcw/commits/master/) begins on 22 August 2020, after the project's early experiments.

| Metric | Count | Coverage |
| --- | ---: | --- |
| Release asset downloads | **4,771** | 17 assets across 11 [releases](https://github.com/sanshanya/hoshino_xcw/releases) |
| Git clones | **39** | 28 Nov – 11 Dec 2026 UTC |
| Unique cloners | **20** | Same 14-day window |
| Stars | 225 | At snapshot |
| Forks | 55 | At snapshot |

Download counts sum GitHub release asset counters. They exclude automatic source archives and Git clones. [GitHub Traffic](https://github.com/sanshanya/hoshino_xcw/graphs/traffic) requires repository access and reports a rolling window. Lifetime clone totals are unavailable. Live badges may differ from this snapshot.

## Contributing

The first milestone is a read-only group conversation alongside the existing commands. A useful contribution is an anonymized message sequence with the expected response, including cases where XCW should stay silent. Please remove account IDs, credentials, and private chat content before [opening an issue](https://github.com/sanshanya/hoshino_xcw/issues).

## License

[GNU General Public License v3](LICENSE).

