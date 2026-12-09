# V28 Oracle Context Digest — LoopX / EOS Code Evidence

日期：2026-12-08
性质：**代码证据摘录**，用于配合 `v28-eos-loopx-oracle-brief-2026-12-08.md`。
本文件只摘录与 V28 裁决有关的实现事实；不代表完整代码或生产批准。

---

## 1. LoopX：当前存储与权威边界

### 1.1 当前不是 PG 控制面

实际代码表现为：

- Goal/Todo 状态写在 Markdown；
- event/rollout/run index 写在 JSONL；
- task lease 是 JSON 文件 + 文件锁；
- scheduler state 是 JSON 文件；
- quota spend 扫描并追加 `runs/index.jsonl`。

迁移桥只产生 readiness/promotion candidate，不执行权威切换：

```python
# loopx/control_plane/runtime/event_store_migration_bridge.py:97-104
return {
    "schema_version": EVENT_STORE_MIGRATION_BRIDGE_SCHEMA_VERSION,
    "goal_id": normalized_goal_id,
    "source_of_truth": MARKDOWN_ACTIVE_STATE_SOURCE,
    "candidate_source": EVENT_PROJECTION_SOURCE,
    "stage": stage,
    "promotion_allowed": False,
    "promotion_candidate": not missing_for_promotion,
    ...
}
```

```python
# loopx/control_plane/runtime/event_store_migration_bridge.py:175-180
"scope": {
    "max_goals": canary_goal_limit,
    "duration_minutes": canary_duration_minutes,
    "write_path": "disabled",
    "read_preference": MARKDOWN_ACTIVE_STATE_SOURCE,
},
```

**结论：LoopX 的 PG 迁移是设计/桥接，不是已实现 PG authority。**

### 1.2 Todo 状态与任务类型

```python
# loopx/control_plane/todos/contract.py:120-130
TODO_STATUS_OPEN = "open"
TODO_STATUS_DONE = "done"
TODO_STATUS_BLOCKED = "blocked"
TODO_STATUS_DEFERRED = "deferred"
TODO_STATUS_VALUES = {
    TODO_STATUS_OPEN,
    TODO_STATUS_DONE,
    TODO_STATUS_BLOCKED,
    TODO_STATUS_DEFERRED,
}
TODO_TERMINAL_STATUS_VALUES = {TODO_STATUS_DONE, TODO_STATUS_DEFERRED}
```

```python
# loopx/control_plane/todos/contract.py:63-74
TODO_TASK_CLASS_ADVANCEMENT = "advancement_task"
TODO_TASK_CLASS_MONITOR = "continuous_monitor"
TODO_TASK_CLASS_USER_GATE = "user_gate"
TODO_TASK_CLASS_USER_ACTION = "user_action"
TODO_TASK_CLASS_BLOCKER = "blocker"
```

### 1.3 Task lease 的真实实现

```python
# loopx/control_plane/work_items/task_lease.py:29-31
TASK_LEASE_SCHEMA_VERSION = "task_lease_v0"
DEFAULT_TASK_LEASE_TTL_SECONDS = 45 * 60
MAX_TASK_LEASE_TTL_SECONDS = 24 * 60 * 60
```

```python
# loopx/control_plane/work_items/task_lease.py:93-102
def task_lease_dir(*, runtime_root: Path, goal_id: str) -> Path:
    return runtime_root / "goals" / normalize_goal_id(goal_id) / "task-leases"

def task_lease_path(*, runtime_root: Path, goal_id: str, todo_id: str) -> Path:
    return task_lease_dir(runtime_root=runtime_root, goal_id=goal_id) / f"{normalize_lease_todo_id(todo_id)}.json"

def task_lease_lock_path(*, runtime_root: Path, goal_id: str) -> Path:
    return task_lease_dir(runtime_root=runtime_root, goal_id=goal_id) / ".task-leases"
```

```python
# loopx/control_plane/work_items/task_lease.py:153-157
with exclusive_file_lock(
    lock_target,
    agent_id=actor_agent_id,
    operation="task_lease_mutation_fence",
):
```

active lease 存在时，lifecycle write 必须匹配 owner、idempotency key、expected version：

```python
# loopx/control_plane/work_items/task_lease.py:192-222
if requested_key is None:
    raise TaskLeaseError(
        "todo has an active task lease; lifecycle mutation requires its idempotency key",
        code="lease_fence_required",
        ...
    )
if (
    lease.get("owner") != normalized_actor
    or lease.get("idempotency_key") != requested_key
):
    raise TaskLeaseError(
        "task lease owner or execution-instance key mismatch",
        code="lease_cas_mismatch",
        ...
    )
assert_expected_version(lease, expected_version)
```

**结论：LoopX 已有 lease/fence 语义，但当前 fence 的本质是文件锁 + execution-instance key + version CAS，不是 PG 行锁/SQL fencing token。**

### 1.4 Quota should-run 是决策编译器

```python
# loopx/control_plane/quota/should_run.py:138-160
def build_quota_should_run(
    status_payload: dict[str, Any],
    *,
    goal_id: str,
    agent_id: str | None = None,
    available_capabilities: Any = None,
    include_scheduler_detail: bool = False,
    ...
) -> dict[str, Any]:
    safe_goal_id = str(goal_id or "").strip()
    resolved_scheduler_context = resolve_scheduler_execution_context(...)
    registry_goal = _registry_goal_by_id(status_payload).get(safe_goal_id) or {}
    plan, goal_health_ok = _build_quota_plan_for_goal(status_payload, goal_id=safe_goal_id)
    ...
```

paused 是硬暂停，所有自动权限关闭：

```python
# loopx/control_plane/quota/should_run.py:58-64
"""Project one canonical paused contract with no contradicting lane authority.

The whole Goal is hard-paused, so every automatic authority field resolves to
the same terminal decision: should_run=false, all delivery/repair permissions
false, DONT_NOTIFY, no quota spend, and a scheduler cadence that is never
run_now.
"""
```

Quota 状态：

```python
# loopx/control_plane/quota/states.py:6-14
QUOTA_STATE_ORDER = (
    "blocked_health",
    "operator_gate",
    "focus_wait",
    "eligible",
    "waiting",
    "throttled",
    "paused",
)
```

### 1.5 Settlement 代数

```python
# loopx/control_plane/effect_program.py:77-93
class SettlementStepKind(StrEnum):
    VALIDATION = "validation"
    TODO_COMPLETION = "todo_completion"
    DURABLE_WRITEBACK = "durable_writeback"
    QUOTA_SPEND = "quota_spend"

class SettlementFailureKind(StrEnum):
    INVALID_IDENTITY = "invalid_identity"
    RECEIPT_MISSING = "receipt_missing"
    IDENTITY_MISMATCH = "identity_mismatch"
    WRITEBACK_MISSING = "writeback_missing"
    WRITEBACK_REJECTED = "writeback_rejected"
    QUOTA_SPEND_REJECTED = "quota_spend_rejected"
    CANCELLED = "cancelled"
    PERMISSION_DENIED = "permission_denied"
    BUDGET_REJECTED = "budget_rejected"
```

```python
# loopx/control_plane/effect_program.py:96-105
@dataclass(frozen=True, slots=True)
class SettlementIdentity:
    goal_id: str
    agent_id: str
    todo_id: str
    turn_instance_id: str

    @property
    def effect_id(self) -> str:
        return f"{self.goal_id}:{self.agent_id}:{self.todo_id}:{self.turn_instance_id}"
```

`SettlementResult.bind()` 的短路语义：失败不会继续 writeback/spend，也不会抹掉已累积 receipts：

```python
# loopx/control_plane/effect_program.py:195-207
def bind(self, step: Callable[[T], SettlementResult[U]]) -> SettlementResult[U]:
    if self.failure is not None:
        return SettlementResult(
            value=None,
            receipts=self.receipts,
            failure=self.failure,
        )
    next_result = step(cast(T, self.value))
    return SettlementResult(
        value=next_result.value,
        receipts=(*self.receipts, *next_result.receipts),
        failure=next_result.failure,
    )
```

### 1.6 Turn 事务阶段

```python
# loopx/control_plane/turn_driver/transaction.py:24-32
TRANSACTION_PHASES = (
    "host_execute",
    "typed_result",
    "validation",
    "durable_writeback",
    "quota_spend",
    "scheduler_apply",
    "scheduler_ack",
)
```

当前 Turn journal 是每 turn 一个 JSON 文件，临时文件 + `os.replace`，不是 DB transaction。

**结论：LoopX 最可移植的是 typed state machine + settlement algebra + authority/fencing 语义；当前存储实现不应照搬。**

---

## 2. EOS：开发治理模型与文件锁实现

### 2.1 Card 模型

```python
# eos/framework/epic.py:1173-1203
@dataclass
class Card:
    path: Path
    meta: dict[str, Any]
    body: str
    error: str | None = None

    @property
    def id(self) -> str:
        v = self.meta.get("id")
        return str(v) if v else self.path.stem

    @property
    def title(self) -> str:
        return str(self.meta.get("title") or "")

    @property
    def status(self) -> str:
        return str(self.meta.get("status") or "")

    @property
    def stage(self) -> str:
        return str(self.meta.get("stage") or "")
```

Card front matter 的关键字段包括：

```text
id, title, stage, lane, gate, status, owner,
depends_on, decisions, spec, evidence,
created, updated, priority, kind, severity,
stream, tags, owns_paths, related,
worktree, branch, agent, claim_epoch,
claimed_at, owner_pid, evidence_hashes
```

### 2.2 Claim 的真实语义

```python
# eos/framework/epic.py:4296-4333
def claim_card(
    epic: Epic,
    card_id: str,
    *,
    agent: str,
    note: str = "Claimed for execution",
    worktree: str | None = None,
    branch: str | None = None,
    session_tool: str | None = None,
    session_id: str | None = None,
    chat_title: str | None = None,
    owns_paths: list[str] | None = None,
    strict_paths: bool = False,
    allow_overlap: bool = False,
    override_capacity: bool = False,
    override_quota: bool = False,
    accept_remote_card: bool = False,
    expected_queue_rev: str | None = None,
    ack_precedence: str | None = None,
    expected_claim_epoch: int | None = None,
    owner_pid: int | None = None,
    lane: str | None = None,
    stream: str | None = None,
) -> Path:
    """Atomically claim a card across concurrent IDEs/agents (CAS under POSIX ``flock``)."""
```

CAS 检查：

```python
# eos/framework/epic.py:4453-4475
cur_epoch = card_claim_epoch(card)
if expected_claim_epoch is not None and cur_epoch != expected_claim_epoch:
    raise StaleClaimEpochError(
        card_id,
        expected_epoch=expected_claim_epoch,
        actual_epoch=cur_epoch,
        holder=claimed_by(card),
    )
if card.status in ("done", "moved", "dropped"):
    raise EosError(f"{card_id} is closed ({card.status}) and cannot be claimed")
if is_card_held(card):
    ...
if is_card_claimed(card):
    holder = claimed_by(card) or "another agent"
    if holder != clean_agent:
        raise CardClaimedError(...)
    was_already_claimed = True
```

### 2.3 Reclaim 与 claim_epoch

```python
# eos/framework/epic.py:5592-5609
old_epoch = card_claim_epoch(card)
new_epoch = old_epoch + 1
tag = "auto-reclaimed" if actor == "auto-reclaim" else f"reclaimed by {actor}"
hist_note = f"[{tag}: {clean_reason}; claim_epoch {old_epoch} -> {new_epoch}]"
...
_set_status_unlocked(
    target_epic,
    card_id,
    dest_status,
    hist_note,
    clear_agent=True,
    claim_epoch=new_epoch,
    priority=boosted_prio,
)
```

### 2.4 Evidence hash

```python
# eos/framework/epic.py:379-399
def compute_card_evidence_hashes(
    epic_obj: "Epic",
    evidence_refs: list[str],
    *,
    repo_root: Path | None = None,
) -> dict[str, str]:
    """Compute ``{normalized_ref: 'sha256:<hex>'}`` for every existing local evidence artifact on a card."""
    eff_root = repo_root or epic_obj.repo_root
    out: dict[str, str] = {}
    for raw in evidence_refs:
        cand = parse_evidence_ref(raw)
        if not cand or cand in out:
            continue
        resolved = resolve_evidence_path(epic_obj, cand, repo_root=eff_root)
        if resolved is None:
            continue
        try:
            out[cand] = hash_evidence_target(resolved)
        except OSError:
            continue
    return out
```

验证回执包含 Git HEAD、命令、退出码、stdout/stderr、时间和 SHA-256：

```python
# eos/framework/epic.py:743-760
receipt_body = (
    f"EOS Verification Receipt (v{EOS_VERSION})\n"
    f"Card: {card_id}\n"
    f"Epic: {epic_obj.name}\n"
    f"Agent: {(agent or pre_card.opt('agent') or 'local').strip()}\n"
    f"Git HEAD: {git_head}\n"
    f"Command: {cmd_str}\n"
    f"Status: {status_label}\n"
    f"Exit Code: {exit_code}\n"
    f"Started (UTC): {started_utc}\n"
    f"Finished (UTC): {finished_utc}\n"
    f"Duration (s): {duration_s}\n"
    ...
)
```

### 2.5 Checkpoint

```python
# eos/framework/epic.py:8248-8256
def run_checkpoint(epic: Epic, now: datetime | None = None) -> tuple[int, list[str]]:
    """The orchestrator's checkpoint: render, validate --strict, stamp STATE.md,
    STATE.md freshness, stale in_progress + fast cross-epic check.
    """
```

checkpoint 会先 render、strict validate，通过后才 stamp STATE.md，并做 stale evidence 扫描。

### 2.6 Board 的文件模型

```python
# eos/framework/eos_board.py:1-10
"""Cross-session presence registry, atomic reservations, and threaded message board.

Phase 1 (Local, zero dependencies):
- Stores ephemeral presence, append-only messages, per-agent read cursors, and
  TTL-backed atomic reservations inside gitignored ``.eos-board/`` ...
- Serialized via advisory POSIX ``flock`` and crash-safe atomic writes ...
"""
```

**结论：EOS 的开发领域模型很完整，但当前并发与持久化依赖文件/POSIX；V28 可以在 PG 中重建同一语义。**

---

## 3. pg-agent 当前接缝

### 3.1 V24 M2 已实现

- V24 kernel M2 已实现 `session_bindings` / `session_commands`。
- schema 从 10 表扩展到 12 表。
- `v24.advance` 仍是执行域唯一领域写口。
- session command 先取 session advisory lock，再取全局 advance lock；run/effect mutation 仍委托给 run verbs。

### 3.2 V27 仍是计划

- V27 负责公共 `start/poll/wait/cancel/steer/respond`。
- V27 不直连 HostDB、不直写 V24 表/journal。
- V27 projection/cache/wait loop 不是权威终态。
- V27 N1 必须等 V24 M2 session-aware commands/binding。

### 3.3 V26 仍是 spike-only

- W9 当前裁决：P1 feasible_spike_only；P2–P5 conditionally_feasible_spike_only。
- D1–D5 integration debt 未关闭。
- 不能把 W4/W8 scratch schema 当生产实现。

### 3.4 V25

- V25 定义 intent/boundary/execute/settle/reconcile。
- 当前主要是 Rust core/reference owner；生产 PostgreSQL LedgerPort adapter 尚未完成。

---

## 4. 对 Oracle 的核心提示

1. LoopX 和 EOS 单独都能完成宏观开发管理，二者不是互相必需。
2. LoopX 的优势是通用控制语义，EOS 的优势是开发治理语义。
3. 两者当前都是文件实现，V28 必须在 PG 中重建权威，不能直接移植存储。
4. 用户明确目标是 Native EOS，不应为了通用性过早引入 research/ops 等领域。
5. V28 可以与 V24 并存：V24 管执行域，V28 管宏控制域；关键是通过 DispatchIntent/receipt 连接，而不是共享可写表。
6. V27 应保持为 Session Control Plane，不应扩张成整个产品控制面。
7. gnomon 不是核心依赖。
