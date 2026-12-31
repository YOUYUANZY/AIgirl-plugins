"""主动会话的宿主入口。计时、页面和安排工具都不调用模型。"""

from datetime import UTC, datetime, timedelta
from functools import partial
import json
import re
from typing import Literal
from uuid import uuid4

from langchain_core.tools import StructuredTool
from pydantic import AwareDatetime, ValidationError, field_validator

from harness_host.sdk import MaterialSource, PluginError, Registrar, TurnOffer

from .plan import (Appointment, Book, Choice, CONFIG, Daily, Id, Minute, Note, Record, ROOT, Settings,
                   conflict, granted, latest, stamp, writing)
from .schedule import CONNECTION_FAILED, daily_connection_failure, next_due, run


CONTACT = (ROOT / "prompts/contact.md").read_text("utf8").strip()
OWN = ("只安排下次自发联系。later 用 minutes（本轮结束后几分钟）或 at（带时区的 ISO 时间），"
       "note 可留自己想聊的事，分清对方原话和自己的猜测，别把建议写成对方已做的事。"
       "wait 等对方先聊，不填时间。用户约定须用 proactive__request。")
REQUEST = ("quote 逐字引用本步用户的明确要求（含指定时间），含糊先问。book 新约、change 改约、"
           "quiet 免打扰至指定时间，用 minutes（发言后几分钟）或 at。wait 等用户先聊，cancel 取消。改约和取消带当前 id 和 revision。"
           "at 和约定截止 until 用带时区的 ISO 时间。仅 saved 表示成功。")


class Edit(Record):
    id: Id | None = None
    revision: int = 0


class Arrange(Edit):
    at: AwareDatetime
    until: AwareDatetime | None = None
    note: Note = ""


class When(Record):
    at: AwareDatetime | None = None
    minutes: Minute | None = None

    @field_validator("at", "until", mode="before", check_fields=False)
    @classmethod
    def timestamp(cls, value):
        return datetime.fromisoformat(value) if isinstance(value, str) else value

    def resolve(self, start):
        if (self.at is None) == (self.minutes is None) or self.minutes and not start:
            raise PluginError("proactive_time", "请确认一个明确的未来时刻", 422)
        return self.at or start + timedelta(minutes=self.minutes)


class Own(When):
    action: Literal["later", "wait"]
    note: Note = ""


class UserAction(When, Edit):
    action: Literal["book", "change", "cancel", "quiet", "wait"]
    quote: str
    until: AwareDatetime | None = None


def parse(schema, args):
    try:
        return schema.model_validate_json(json.dumps(args))
    except ValidationError as exc:
        raise PluginError("proactive_invalid", "请检查时间、频率和安排编号", 422) from exc


def local(at):
    return at.astimezone().isoformat(sep=" ", timespec="minutes")


def require(book, job):
    if job not in book.enabled:
        title = "聊天里约好联系" if job == "appointment" else "平时也可以来找我"
        raise PluginError("proactive_disabled", f"请先在主动会话中开启「{title}」", 409)


def edit_appointment(book, edit, now, source=None):
    ctx, s = book.ctx, book.state
    old = s.appointments.get(edit.id)
    if edit.id and (not old or edit.revision != old.revision):
        raise conflict()
    if isinstance(edit, Arrange):
        require(book, "appointment")
        until = edit.until or edit.at + timedelta(minutes=CONFIG.appointment_minutes)
        if not now < edit.at < until:
            raise PluginError("proactive_time", "开始须晚于此刻，截止须晚于开始", 422)
        if source and any(a.message_id == source["message_id"] for a in s.appointments.values()):
            raise PluginError("proactive_duplicate", "已用这条发言安排过联系，请确认新的原话", 409)
        identifier = edit.id or uuid4().hex
        intent = source["message_id"] if source else ctx.operation_id
        basis = ctx.issue_basis("appointment", intent, until)
        plan = Appointment(id=identifier, revision=(old.revision if old else 0) + 1, at=edit.at, until=until,
                           grant_id=book.enabled["appointment"], message_id=source and source["message_id"],
                           basis_id=basis, operation=ctx.operation_id, note=edit.note.strip())
        s.appointments[identifier] = plan
        due, stop = s.settings.available(plan.at)
        response = {"id": plan.id, "revision": plan.revision, "at": local(plan.at), "until": local(until),
                    "quiet_conflict": due != plan.at or bool(stop and stop < until),
                    "overlap": any(a.id != plan.id and a.at < until and a.until > plan.at
                                   and a.grant_id == plan.grant_id for a in s.appointments.values())}
    elif old:
        del s.appointments[edit.id]
        s.record(now, "已取消约定", ctx.operation_id)
        response = {"cancelled": edit.id}
    else:
        raise conflict()
    if old:
        book.change("appointment", target=old.id, basis=old.basis_id)
    else:
        book.save()
    return {"status": "saved", **response}


def daily_recovery(book: Book) -> Edit | None:
    s = book.state
    grant = book.grants.get("daily")
    if (not grant or not grant["enabled"] or grant["paused"] or grant.get("reason") or
            s.grants != book.enabled or s.daily or s.pending or s.choice or s.change or s.seeking or
            (s.unanswered and s.settings.unanswered == "wait")):
        return None
    row = next((r for r in s.recent if r.get("job") == "daily"), None)
    if not row or row.get("first") or not row.get("operation"):
        return None
    turn = book.ctx.operation(row["operation"])
    if not daily_connection_failure(turn):
        return None
    last = latest(book.ctx)
    if last.get("id") != s.cursor:
        return None
    if "cursor" in row:
        if row["cursor"] != s.cursor:
            return None
    elif last:
        # 旧版未记录派发时的末条消息，只在时间能证实没有后续发言时允许重排。
        created, started = stamp(last.get("created_at")), stamp(turn.get("started_at"))
        if not created or not started or created >= started:
            return None
    return Edit(id=row["operation"], revision=s.revision)


@writing
def command(ctx, args, *, name):
    book = Book(ctx)
    now = datetime.now(UTC)
    s = book.state
    if s.change:
        raise PluginError("proactive_changing", "正在核对上次修改，请稍后刷新", 409)
    if name == "reschedule_daily":
        if parse(Edit, args) != daily_recovery(book):
            raise conflict()
        s.schedule(now)
        s.record(now, "已重新安排日常联系", ctx.operation_id, job="daily")
        book.save()
        return {"status": "saved", "model_calls": 0}
    if s.grants != book.enabled:
        book.bind(now)
    if name == "bind":
        book.save()
    elif name == "configure":
        options = parse(Settings, args)
        old = s.settings
        if options.revision != old.revision:
            raise conflict()
        options.revision += 1
        s.settings = options
        fields = ("minimum", "maximum", "unanswered")
        changed = any(getattr(old, key) != getattr(options, key) for key in fields)
        if changed:
            s.choice = None
            s.schedule(now)
        quiet_changed = any(getattr(old, k) != getattr(options, k) for k in ("quiet_start", "quiet_end", "quiet_until"))
        if quiet_changed or changed:
            book.change(None if quiet_changed else "daily")
        else:
            book.save()
    elif name == "cancel_daily":
        target = parse(Edit, args)
        if not s.daily or s.daily.id != target.id:
            raise conflict()
        s.choice = None
        s.daily = Daily(kind="wait", ordinal=latest(ctx).get("ordinal", 0))
        s.record(now, "已取消日常安排，等你先聊", ctx.operation_id)
        book.change("daily")
    else:
        return edit_appointment(book, parse(Arrange if name == "appointment" else Edit, args), now)
    return {"status": "saved", "model_calls": 0}


@writing
def own(ctx, args):
    book = Book(ctx)
    s = book.state
    require(book, "daily")
    if (s.settings.minimum or s.grants.get("daily") != book.enabled["daily"] or
            ctx.trigger == "event" and not ctx.turn_request):
        raise PluginError("proactive_fixed", "当前不能自选日常时间", 409)
    now = datetime.now(UTC)
    choice = Own(**args)
    if choice.action == "later":
        if choice.resolve(now) <= now:
            raise PluginError("proactive_time", "应选择未来的时刻", 422)
    elif choice.minutes or choice.at:
        raise PluginError("proactive_time", "等待用户无需指定时间", 422)
    source = ctx.dispatch_input() or latest(ctx)
    if s.daily and s.daily.kind == "wait" and s.daily.ordinal >= source.get("ordinal", 0):
        raise PluginError("proactive_wait", "已约好等对方先聊", 409)
    s.choice = Choice(operation=ctx.operation_id, ordinal=source.get("ordinal", 0),
                      minutes=choice.minutes, at=choice.at, note=choice.note)
    book.save()
    return {"status": "saved", "effective": "本轮正常结束后生效，遵守免打扰"}


@writing
def request(ctx, args):
    source = ctx.dispatch_input()
    action = UserAction(**args)
    quote = action.quote.strip()
    timed = action.action in ("book", "change", "quiet")
    if (not source or not quote or quote not in source["text"] or
            timed and not re.search(r"\d|分|点|时|钟|刻|后|早|晚|夜|明天|午|周|星期|minute|hour|tomorrow", quote, re.I)):
        return {"status": "clarify", "detail": "无法核对本步用户原话，请先确认要求和时间"}
    book = Book(ctx)
    s = book.state
    now = datetime.now(UTC)
    if not book.enabled:
        raise PluginError("proactive_disabled", "尚未开启主动会话", 409)
    if action.action in ("wait", "quiet"):
        if action.action == "wait":
            require(book, "daily")
            s.choice = None
            s.daily = Daily(kind="wait", ordinal=source["ordinal"], operation=ctx.operation_id)
        else:
            until = action.resolve(stamp(source["created_at"]))
            if until <= now:
                raise PluginError("proactive_time", "请确认何时恢复联系", 422)
            s.settings.quiet_until = until
            s.settings.revision += 1
        book.change("daily" if action.action == "wait" else None)
        return {"status": "saved", "until": local(until) if action.action == "quiet" else "你先说话"}
    if (action.action == "book") != (action.id is None):
        raise conflict()
    edit = Edit(id=action.id, revision=action.revision)
    if action.action != "cancel":
        edit = Arrange(**edit.model_dump(), at=action.resolve(stamp(source["created_at"])), until=action.until)
    return edit_appointment(book, edit, now, source)


def tool(ctx, *, handler, schema, description):
    def execute(**args):
        try:
            return handler(ctx, args)
        except PluginError as exc:
            return {"status": "not_saved", "detail": str(exc), "code": exc.code}
    return StructuredTool.from_function(execute, args_schema=schema, description=description,
                                        handle_validation_error=True)


def available(ctx, *, personal):
    if not ctx.session_id or ctx.mode != "interactive_tool_selection":
        return False
    permissions = granted(ctx.turn_grants())
    if not personal:
        return bool(permissions) and ctx.trigger == "normal"
    if ctx.trigger == "event":
        if not ctx.turn_jobs:
            return False
        if "daily" in ctx.turn_jobs and not ctx.operation_id:
            return not Book(ctx).state.settings.minimum
    if "daily" not in permissions:
        return False
    book = Book(ctx)
    return not book.state.settings.minimum and book.state.grants.get("daily") == permissions["daily"]


def quote(ctx, appointment):
    rows = ctx.history(appointment.message_id) if appointment.message_id else []
    if rows and rows[0]["role"] == "user":
        return "\n".join(part["content"] for part in rows[0]["parts"])
    return appointment.note


def opening_ids(ctx, s):
    """以实际发布的首条为准。用户接话时，上一轮可能已发布但尚未结算。"""
    known = {row["first"] for row in s.recent if row.get("first")}
    if s.pending and ctx.trigger == "normal":
        job = ctx.operation(s.pending.operation) or {}
        reply = (job.get("result") or {}).get("reply_operation_id")
        result = (ctx.operation(reply) or {}).get("result") if reply else None
        if result and result.get("assistant_ids"):
            known.add(result["assistant_ids"][0])
    return known


def opening_projector(ctx):
    if not ctx.session_id or (ctx.trigger == "event" and not ctx.turn_jobs):
        return None
    if ctx.trigger == "normal" and not granted(ctx.turn_grants()):
        return None
    openings = {"history:" + key for key in opening_ids(ctx, Book(ctx).state)}
    if not openings:
        return None

    def project(step, placements):
        remaining = openings.copy()
        notes = []
        for place in placements:
            ref = place["source_refs"][0]
            if ref in remaining and step["sources"][ref]["role"] == "assistant":
                notes.append({"target": place["id"], "side": "before", "text": "这一轮是你主动开的头。"})
                remaining.remove(ref)
        return notes

    return project


def conversation(ctx, s):
    """普通输入的历史上界早于本次用户发言，不使用已被这条发言重置的实时计数。"""
    known = opening_ids(ctx, s)
    if not known:
        return []
    before = None
    rounds = 0
    while True:
        page = ctx.history_page(before=before, limit=100)
        for row in reversed(page["items"]):
            if row["role"] == "user":
                last = stamp(row["created_at"])
                now = stamp(ctx.turn.input_created_at) if ctx.turn else None
                if not rounds:
                    return []
                gap = ""
                if now and last and now >= last:
                    minutes = int((now - last).total_seconds() // 60)
                    elapsed = f"{minutes // 1440} 天" if minutes >= 1440 else f"{minutes} 分钟"
                    gap = f"上次用户发言距今约 {elapsed}。"
                return [f"{gap}期间你主动联系了 {rounds} 轮。"]
            if row["id"] in known:
                rounds += 1
        before = page["next_cursor"]
        if not before:
            return [f"此前你主动联系了 {rounds} 轮。"] if rounds else []


def material(ctx):
    if not ctx.session_id:
        return None
    if ctx.trigger == "event":
        request_info = ctx.turn_request
        if not request_info:
            return CONTACT if ctx.turn_jobs and not ctx.operation_id else None
        s = Book(ctx).state
        claim = s.pending
        if not claim or claim.request_id != request_info["request_id"]:
            return CONTACT
        lines = [CONTACT, f"自对方最后一次发言以来，你已主动发过 {s.unanswered} 轮。"]
        if claim.job == "appointment":
            ap = s.appointments.get(claim.target_id)
            if ap and ap.revision == claim.revision:
                lines.append(f"约好在 {local(ap.at)} 联系。{quote(ctx, ap)}")
        elif s.daily and s.daily.id == claim.target_id and s.daily.note:
            lines.append("你上次留给自己的念头（可能有猜测，请核对后续）\n" + s.daily.note)
        return "\n".join(lines)
    if not granted(ctx.turn_grants()):
        return None
    book = Book(ctx)
    s = book.state
    lines = conversation(ctx, s)
    for item in s.appointments.values():
        if item.grant_id == book.enabled.get("appointment"):
            lines.append(f"已有约定 {item.id}，revision {item.revision}，{local(item.at)}。")
    if "appointment" not in book.enabled:
        lines.append("尚未允许聊天里约好联系。不要答应已记下约定，也不能把它改成日常联系。")
    return "\n".join(lines) or None


def page(ctx):
    if not ctx.session_id:
        return {"session_id": None}
    book = Book(ctx)
    s = book.state
    data = s.model_dump(mode="json", include={"settings", "daily", "recent", "unanswered"})
    recovery = daily_recovery(book)
    data["daily_recovery"] = recovery.model_dump() if recovery else None
    for row in data["recent"]:
        row.pop("cursor", None)
        if recovery and row.get("operation") == recovery.id:
            row["label"] = CONNECTION_FAILED
    if book.enabled.get("daily") != s.grants.get("daily"):
        data["daily"] = None
    elif s.daily and s.daily.at:
        due, _ = s.settings.available(s.daily.at)
        data["daily"]["next"] = due.isoformat() if due < s.daily.until else None
    appointments = []
    for a in sorted(s.appointments.values(), key=lambda item: item.at):
        due, stop = s.settings.available(a.at)
        appointments.append({**a.model_dump(mode="json", include={"id", "revision", "at", "until", "note"}),
                             "quiet_conflict": due != a.at or bool(stop and stop < a.until),
                             "quote": quote(ctx, a), "active": a.grant_id == book.enabled.get("appointment")})
    return {**data, "session_id": ctx.session_id, "grants": book.grants, "appointments": appointments,
            "pending": s.pending and (s.pending.reply or s.pending.operation), "changing": bool(s.change),
            "defaults": CONFIG.model_dump()}


def activate(registry: Registrar):
    for job, title, basis in (("daily", "平时也可以来找我", "standing"), ("appointment", "聊天里约好联系", "user_action")):
        registry.session_job(job, partial(next_due, job=job), partial(run, job=job), turn=TurnOffer(title, basis))
    for name, handler, schema, title, description in (
        ("choose", own, Own, "安排下次日常联系", OWN), ("request", request, UserAction, "按用户要求安排联系", REQUEST)
    ):
        personal = handler is own
        factory = partial(tool, handler=handler, schema=schema, description=description)
        registry.tool(name, factory, interactive=True, event=personal, available=partial(available, personal=personal),
                      title=title, description=description, args_schema=schema, definition_mode="declared",
                      produces_media=False)
    registry.context("contact", material, when={"preview": True}, event=True,
                     source=MaterialSource("主动会话", position="before_current_input"),
                     history_projector=opening_projector)
    registry.page_data(page)
    for name in ("bind", "configure", "appointment", "cancel", "cancel_daily", "reschedule_daily"):
        registry.command(name, "session", partial(command, name=name), control=True)
