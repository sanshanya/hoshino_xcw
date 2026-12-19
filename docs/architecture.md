# XCW architecture

See the [KSBot architecture reference (Chinese)](dsh-ksbot-architecture.md) for the upstream task lifecycle, memory, and approval model.

**Design proposal · 14 December 2026**  
Baseline [0581ebc](https://github.com/sanshanya/hoshino_xcw/tree/0581ebc) · [Project overview](../README.md)

Adapted from the [dsh-ksbot architecture at 5a135a7](https://github.com/sanshanya/dsh-ksbot/blob/5a135a75b0b3e813a698b552040fdb07ff0d7ee6/docs/architecture.md). This design carries over the division between messaging, transport, runtime plugins, skills, and product configuration. QQ group roles, shared conversations, and the existing Python services determine how those boundaries work in XCW.

## 1. Current system

[run.py](../XCW/Hoshino/run.py) initializes Hoshino and exposes its ASGI app. The [group preprocessor](../XCW/Hoshino/hoshino/msghandler.py) walks the trigger chain, selects the first match, checks addressing and service permissions, and cancels further processing after handling a command.

A message can also reach group listeners in [aichat](../XCW/Hoshino/hoshino/modules/aichat/aichat.py) and [deepchat](../XCW/Hoshino/hoshino/modules/deepchat/deepchat.py). An early return from the preprocessor can mean a failed permission check. Treating every return as a request for AI would create a permission bypass. A new listener would also compete with existing listeners.

## 2. Target components

| KSBot reference | XCW responsibility | First implementation |
| --- | --- | --- |
| dsh-wps-bot | QQ channel and delivery | Keep Hoshino as the sole QQ connection. Normalize events and choose a handler in Python. |
| wps365-transport | Authenticated operations | Keep credentials inside the Python process. Expose individual service calls with validated inputs. |
| growth-memory | Context across turns | Start with scoped session history. Introduce durable memories only after inspection and deletion work. |
| ai-gate | Review of proposed actions | Enforce QQ permissions in code. An optional reviewer can restrict an action further. |
| Business skills | Instructions for using approved capabilities | Begin with one read-only calendar lookup. Preserve the command interface. |
| Product bundle | XCW persona and defaults | Select skills, model profile, reply rules, and enabled groups. |

Use upstream [DeepSeek Harness](https://github.com/deepseek-ai/deepseek-harness) for agent execution and sessions. Keep WPS credentials, cluster policy, and enterprise skills outside XCW.

## 3. Deployment and message flow

```mermaid
flowchart LR
    QQ[QQ gateway] --> H[Hoshino ingress]
    H --> R{Route}
    R -->|Command| P[Python service]
    R -->|Addressed conversation| D[dsh session]
    R -->|Denied or unrelated| S[Stop]
    D -->|Approved lookup| B[Capability bridge]
    B -->|Structured result| D
    D -->|Final response| O[Hoshino delivery]
    P --> O
    O --> QQ
```

Run dsh as a separate local process. The diagram shows logical ownership. Existing commands can keep their current Python send calls. The bridge must call a data-returning function so a lookup cannot also post a second reply.

1. Deduplicate incoming events by bot account, conversation, and gateway message ID. Ignore the bot's own messages.
2. Resolve command ownership before invoking a model. A recognized command stays on the legacy path, including denials and errors.
3. For pilot groups, replace both legacy chat listeners with one conversation route. Require a direct mention or a verified reply to XCW. Leave other groups unchanged.
4. Serialize turns within each session. Derive the session key from the bot account, conversation type, and group or private peer ID. Preserve the sender separately for permission checks.
5. Deliver the final answer to the original conversation. On timeout, close the turn and discard late responses. Never retry through another chat listener.

### Worker selection prototype

The [Python worker pool](../XCW/Hoshino/dsh_pool.py) assigns new sessions to the available worker with the fewest active turns. Ties rotate. Existing sessions stay on their original worker so follow-up questions retain context. Each worker must still isolate its own sessions.

```python
from dsh_pool import Session, WorkerPool

pool = WorkerPool(["worker-a", "worker-b"], slots=2)
with pool.turn(Session("demo-bot", "group", "demo-room")) as worker:
    print(worker)  # Keep the reservation until the entire response finishes.
```

Use one pool per ingress process. A duplicate turn, full worker, paused binding or exhausted session table raises `Busy`. The caller owns queueing and deadlines. Call `set_available(alias, False)` to drain a worker and `close_session(scope)` after a conversation ends. Idle bindings count toward the default 1,024-session limit. By default, bindings disappear on restart.

#### Optional restart recovery

To restore assignments, generate a random 32-byte key once with `secrets.token_hex(32)` and supply the same hex value through a secret manager on each start. Keep the file in a private directory outside the checkout.

```python
import os
from pathlib import Path
from dsh_pool import BindingFile, WorkerPool

key = bytes.fromhex(os.environ["XCW_BINDING_KEY"])
store = BindingFile(Path.home() / "xcw-bindings.json", key)
pool = WorkerPool(["worker-a", "worker-b"], slots=2, store=store)
```

Give each file a single pool owner. The pool replaces the snapshot on assignment or closure. Each entry contains an HMAC of the session scope and a readable worker alias. Use stable aliases without credentials or internal addresses. A missing file starts an empty pool. A changed key or invalid snapshot stops initialization. If a worker disappears, its sessions return `Busy` until the worker returns or the caller explicitly closes them.

Only assignments survive. Reapply health checks and pause settings on startup. The worker must retain its own history. The prototype does not start dsh, probe health or route live traffic. Run the [offline tests](../tests/test_dsh_pool.py) from the repository root in PowerShell with Python 3.8+.

```powershell
$env:PYTHONPATH = "XCW/Hoshino"
python -m unittest discover -s tests -p test_dsh_pool.py -v
```

## 4. Integration contracts

| Boundary | Required data | Enforced by |
| --- | --- | --- |
| Incoming turn | Event ID, bot, conversation type and ID, sender, addressing evidence, normalized text | QQ adapter |
| Lookup | Turn ID, permitted operation, validated arguments | Python bridge resolves identity from the originating turn and rechecks service access |
| Response | Turn ID, final text, completion status | Delivery layer fixes the destination and rejects unknown or closed turns |
| Future approval | Actor, target, exact arguments, expiry, single-use request ID | Python service verifies the approver and current permissions before execution |

The first pilot accepts text only. Render generated text as plain text so embedded CQ codes cannot trigger mentions or media sends. Disable shell, filesystem, and generic messaging tools for this profile. A model must never select its own privileges or delivery destination.

## 5. State and restart behavior

| State | Owner | Restart behavior |
| --- | --- | --- |
| Service settings and group opt-in | Hoshino | Restore before routing. Missing pilot configuration disables the agent. |
| Conversation history | dsh | Resume only when the session binding matches the incoming scope. |
| Processed event IDs and delivery records | QQ adapter | Retain through the gateway replay window. Flag uncertain sends for inspection. |
| In-flight turns and pending approvals | Runtime and adapter | Close on restart. Require a fresh request before any write. |

Group history is shared within that group. Private preferences must never enter a group prompt. Keep long-term memory disabled during the pilot.

## 6. Rollout and acceptance tests

| Stage | Change | Evidence required before expansion |
| --- | --- | --- |
| 0 · Baseline | Replay sanitized QQ events against the existing handlers | Record command matches, denied requests, silent messages, and actual reply counts. |
| 1 · Conversation | Enable one test group with a mock model, then a live dsh session | One addressed turn produces one reply. Duplicate events, ordinary chatter, and denied commands produce no agent turn. Commands survive a dsh outage. |
| 2 · Read-only skill | Extract a calendar query behind the bridge | Command and skill agree for the same date. Follow-ups stay in scope. A second group and a private chat cannot retrieve the first group's context. |
| 3 · Confirmed action | Pilot a scheduled reminder | Show audience, time zone, time, and text. Reject altered, expired, replayed, and unauthorized confirmations. Verify one scheduled job after confirmation. |

**Rollback** · Disable the pilot for the group, invalidate outstanding turns, and restore the previous listener settings. Replay the baseline fixtures before enabling another group.

## 7. Decisions still open

- Verify the local dsh interface for session resumption, cancellation, and tool restrictions with a minimal client.
- Check the deployed QQ gateway's reply metadata, message ID scope, and replay behavior.
- Identify which calendar functions can return data without sending messages. Define retention and deletion controls before enabling durable memory.
