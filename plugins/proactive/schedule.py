"""两项任务共用一次只读选取。正式执行时重读，按消息发布顺序先结算、再提议。"""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

from harness_host.sdk import TurnRequest

from .plan import Book, Claim, CONFIG, latest, stamp, writing


CONNECTION_FAILED = "日常联系时模型连接失败，未发送消息"


def daily_connection_failure(turn):
    if not turn or turn["status"] != "failed" or turn["path"] != "event_reply":
        return False
    result = turn.get("result") or {}
    return (result.get("trigger") == "event" and result.get("job") == "daily" and
            result.get("code") == "model_connection" and result.get("published_count") == 0 and
            not result.get("silent"))


def select(book, now):
    s = book.state
    if s.change:
        return now, s.change.job, "change"
    if s.pending:
        return s.recheck or now, s.pending.job, "settle"
    if not book.enabled and not s.grants:
        return None
    owner = "daily" if "daily" in book.enabled or not book.enabled else "appointment"
    if s.grants != book.enabled:
        return now, owner, "bind"
    if s.seeking or latest(book.ctx).get("id") != s.cursor:
        return now, owner, "history"
    if s.choice:
        return now, owner, "choice"
    candidates = []
    plans = [("appointment", item) for item in s.appointments.values()]
    plans.append(("daily", s.daily))
    for job, plan in plans:
        if not plan or job not in book.enabled or book.grants[job].get("paused"):
            continue
        if not plan.at or (job == "appointment" and plan.grant_id != s.grants[job]):
            continue
        due, _ = s.settings.available(max(now, plan.at))
        if s.recheck:
            due = max(due, s.recheck)
        candidates.append((due if job == "daily" else min(due, plan.until), job, plan.at, plan.id))
    if not candidates:
        return None
    due, job, _, identifier = min(candidates)
    return due, job, identifier


def next_due(ctx, now, *, job):
    selected = select(Book(ctx), now)
    return selected[0] if selected and selected[1] == job else None


def consume(book, now):
    s, ctx = book.state, book.ctx
    page = ctx.history_page(after=s.cursor, before=s.seeking, limit=100)
    # 空历史开启后可能一次错过多页。先找到最早一页，随后总是使用 after。
    if not s.cursor and page["next_cursor"]:
        s.seeking = page["next_cursor"]
        return False
    s.seeking = None
    pending = s.pending
    for row in page["items"]:
        at = stamp(row["created_at"], now)
        op = row["operation"]
        s.cursor, s.last_ordinal = row["id"], row["ordinal"]
        if row["role"] == "user":
            s.unanswered = 0
            s.last_user = at
            engine = s.advance(at)
            engine.user_message()
            s.update_algorithm(engine)
            if pending:
                pending.interrupted = True
            if s.choice and s.choice.ordinal < s.last_ordinal:
                s.choice = None
            if s.daily and (s.daily.kind != "wait" or s.last_ordinal > s.daily.ordinal):
                s.daily = None
        elif pending and op == pending.reply:
            if not pending.first:
                pending.first = row["id"]
                s.unanswered += 1
                engine = s.advance(at)
                engine.satisfy()
                s.update_algorithm(engine)
        elif row["role"] == "assistant":
            if s.daily and s.daily.kind == "wait":
                continue
            operation = ctx.operation(op) or {}
            result = operation.get("result") or {}
            if (operation.get("status") == "completed" and
                    operation.get("path") in ("interactive_reply", f"/native/sessions/{ctx.session_id}/messages")
                    and (result.get("assistant_ids") or [result.get("assistant_id")])[-1] == row["id"]):
                s.schedule(at)
    return not page["next_cursor"] and latest(ctx).get("id") == s.cursor


def choose_after_chat(book, now):
    s = book.state
    choice, s.choice = s.choice, None
    operation = book.ctx.operation(choice.operation) or {}
    result = operation.get("result") or {}
    if operation.get("status") != "completed" or result.get("trigger") == "event":
        return
    start = stamp(result.get("finished_at"))
    s.schedule(start or now, choice=choice)


def settle(book, now):
    s, ctx = book.state, book.ctx
    pending = s.pending
    job = ctx.operation(pending.operation) or {}
    answer = job.get("result") or {}
    decision = answer.get("decision")
    if decision in ("busy", "stale"):
        s.pending = None
        if decision == "busy":
            s.recheck = now + timedelta(seconds=CONFIG.recheck_seconds)
        return
    pending.reply = answer.get("reply_operation_id")
    turn = ctx.operation(pending.reply) if pending.reply else None
    if (not decision or decision == "accepted" and (not turn or turn["status"] == "pending")):
        s.recheck = now + timedelta(seconds=CONFIG.recheck_seconds)
        return
    s.recheck = None
    if not consume(book, now):
        return
    result = (turn or {}).get("result") or {}
    done = bool(turn and turn["status"] == "completed" and (pending.first or result.get("silent")))
    daily = pending.job == "daily"
    current = s.daily if daily else s.appointments.get(pending.target_id)
    matches = current and current.id == pending.target_id and (daily or current.revision == pending.revision)
    daily_changed = (s.daily and s.daily.id) != pending.daily_id
    undispatched = (decision == "revoked" and not turn) or (turn and not result.get("dispatched") and not done)
    retained = matches and undispatched and current.until > now and (
        book.grants.get(pending.job, {}).get("paused") or s.settings.available(now)[0] > now)
    if matches and not retained:
        if daily:
            s.daily = None
        else:
            s.appointments.pop(current.id)

    count = result.get("published_count", 0)
    details = {}
    if pending.first:
        label = (f"已发 {count} 条" if done else f"中途停止，已保留 {count} 条")
        if pending.interrupted:
            label += "，你已接话"
    elif done:
        label = "这次选择了安静"
    elif daily and daily_connection_failure(turn):
        label = CONNECTION_FAILED
        details["cursor"] = pending.expected_last_message_id
    else:
        label = {"expired": "已错过", "revoked": "已撤销", "configuration": "配置已变，请重新授权",
                 "interrupted": "已中断", "limit": "达到当日上限"}.get(decision, "这次未发出")
    s.record(now, label, pending.reply or pending.operation, job=pending.job, first=pending.first, **details)
    choice = s.choice if s.choice and s.choice.operation == pending.reply else None
    if choice:
        s.choice = None
    s.pending = None
    if daily_changed:
        return
    if decision == "limit" and daily and matches:
        tomorrow = now.astimezone().date() + timedelta(days=1)
        s.schedule(datetime.combine(tomorrow, datetime.min.time()).astimezone(UTC))
    if pending.interrupted or not done:
        if not daily and turn and s.daily and s.daily.at and s.daily.at <= now:
            s.daily = None
        return
    finished = stamp(result.get("finished_at"), now)
    if s.daily and s.daily.kind == "wait":
        return
    if choice or not s.daily or s.daily.at <= finished or s.settings.minimum:
        s.schedule(finished, wake=True, choice=choice)


def propose(book, job, target, now):
    s, ctx = book.state, book.ctx
    daily = job == "daily"
    plan = s.daily if daily else s.appointments[target]
    if now >= plan.until:
        if daily:
            s.schedule(now)
        else:
            s.appointments.pop(target)
            s.record(now, "约定已错过", plan.operation, job=job)
        return
    start, quiet = s.settings.available(now)
    until = min(plan.until, quiet) if quiet else plan.until
    if start > now or now >= until:
        return
    claim = Claim(job=job, operation=ctx.operation_id, target_id=target, revision=0 if daily else plan.revision,
                  daily_id=s.daily and s.daily.id,
                  request_id=uuid4().hex, valid_from=plan.at, valid_until=until,
                  expected_last_message_id=s.cursor, grant_revision=book.grants[job]["revision"],
                  basis_id=None if daily else plan.basis_id)
    s.pending = claim
    return TurnRequest(request_id=claim.request_id, valid_from=claim.valid_from, valid_until=until,
                       expected_last_message_id=s.cursor, grant_revision=claim.grant_revision,
                       basis_id=claim.basis_id)


@writing
def run(ctx, *, job):
    ctx.check_cancelled()
    now = datetime.now(UTC)
    book = Book(ctx)
    selected = select(book, now)
    if not selected or selected[1] != job or selected[0] > now:
        return
    target = selected[2]
    book.state.recheck = None
    request = None
    if target == "change":
        return book.finish_change()
    if target == "bind":
        book.bind(now)
    elif target == "settle":
        settle(book, now)
    elif target == "history":
        consume(book, now)
    elif target == "choice":
        choose_after_chat(book, now)
    else:
        request = propose(book, job, target, now)
    ctx.check_cancelled()
    book.save()
    return request
