"""一位伴侣的一份计划。用整份旧值比较写入，不把回执与计划分开提交。"""

from datetime import UTC, datetime, time, timedelta
from functools import wraps
import json
from pathlib import Path
from random import randint
from threading import Lock
import tomllib
from typing import Annotated, Literal
from uuid import uuid4

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, PositiveInt, ValidationError, model_validator

from harness_host.sdk import PluginError

from .timing import DRIVES, DesireEngine, DesireState


ROOT = Path(__file__).parent
WRITER = Lock()
Job = Literal["daily", "appointment"]
Id = Annotated[str, Field(pattern="^[0-9a-f]{32}$")]
Clock = Annotated[str, Field(pattern="^([01][0-9]|2[0-3]):[0-5][0-9]$")]
Minute = Annotated[int, Field(gt=0, le=525600)]
Note = Annotated[str, Field(max_length=500)]


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


def writing(handler):
    """同一运行包中的短修改串行，防止签发、撤销和调度互相穿插。读取不加锁。"""
    @wraps(handler)
    def wrapped(*args, **kwargs):
        with WRITER:
            return handler(*args, **kwargs)
    return wrapped


class Defaults(Record):
    initial_min: Minute
    initial_max: Minute
    wake_min: Minute
    wake_max: Minute
    appointment_minutes: Minute
    daily_minutes: Minute
    recheck_seconds: PositiveInt
    recent_results: PositiveInt


CONFIG = Defaults.model_validate(tomllib.loads((ROOT / "config.toml").read_text("utf8")))
if CONFIG.initial_max < CONFIG.initial_min or CONFIG.wake_max < CONFIG.wake_min:
    raise ValueError("时间范围上限不能早于下限")


class Settings(Record):
    revision: int = 0
    minimum: Minute | None = None
    maximum: Minute | None = None
    unanswered: Literal["normal", "slow", "wait"] = "normal"
    quiet_start: Clock | None = None
    quiet_end: Clock | None = None
    quiet_until: AwareDatetime | None = None

    @model_validator(mode="after")
    def ranges(self):
        if self.minimum is None:
            if self.maximum is not None or self.unanswered != "normal":
                raise ValueError("请先选择自设频率")
        elif (self.maximum or self.minimum) < self.minimum:
            raise ValueError("间隔范围有误")
        if bool(self.quiet_start) != bool(self.quiet_end) or self.quiet_start and self.quiet_start == self.quiet_end:
            raise ValueError("请设置不同的起止时间")
        return self

    def available(self, instant: datetime) -> tuple[datetime, datetime | None]:
        """下一次可联系时间和下一次免打扰开始时间。每日边界按当地时钟分别换算。"""
        start = max(instant, self.quiet_until or instant)
        if not self.quiet_start:
            return start, None
        local = start.astimezone()
        begin, end = map(time.fromisoformat, (self.quiet_start, self.quiet_end))

        def boundary(day, clock):
            return datetime.combine(local.date() + timedelta(days=day), clock).astimezone(UTC)

        next_day = int(local.time() >= begin)
        stop = boundary(next_day, begin)
        resume = boundary(next_day - int(begin < end), end)
        return max(start, resume), stop


class Choice(Record):
    operation: Id
    ordinal: int
    minutes: Minute | None = None
    at: AwareDatetime | None = None
    note: Note = ""


class Daily(Record):
    id: Id = Field(default_factory=lambda: uuid4().hex)
    kind: Literal["initial", "wake", "manual", "chosen", "wait"]
    at: AwareDatetime | None = None
    until: AwareDatetime | None = None
    note: Note = ""
    operation: Id | None = None
    ordinal: int = 0

    @model_validator(mode="after")
    def window(self):
        if self.kind != "wait" and (self.at is None or not self.until or self.at >= self.until):
            raise ValueError("缺少有效时间")
        return self


class Appointment(Record):
    id: Id
    revision: PositiveInt
    grant_id: str
    at: AwareDatetime
    until: AwareDatetime
    basis_id: str
    message_id: Id | None
    operation: Id
    note: Note = ""


class Claim(Record):
    job: Job
    operation: Id
    target_id: Id
    revision: int
    daily_id: Id | None
    request_id: Id
    valid_from: AwareDatetime
    valid_until: AwareDatetime
    expected_last_message_id: Id | None
    grant_revision: str
    basis_id: str | None
    reply: Id | None = None
    first: Id | None = None
    interrupted: bool = False


class Change(Record):
    operation: Id
    job: Job
    request_id: Id | None
    basis_id: str | None = None


class State(Record):
    version: Literal[1] = 1
    revision: int = 0
    settings: Settings = Field(default_factory=Settings)
    grants: dict[Job, str] = {}
    daily: Daily | None = None
    appointments: dict[Id, Appointment] = {}
    pending: Claim | None = None
    change: Change | None = None
    choice: Choice | None = None
    recheck: AwareDatetime | None = None
    cursor: Id | None = None
    seeking: Id | None = None
    last_user: AwareDatetime | None = None
    last_ordinal: int = 0
    unanswered: int = 0
    recent: list[dict] = []
    algorithm: dict = {}
    previous_algorithm: dict | None = None

    def record(self, now, label, operation=None, **extra):
        self.recent.insert(0, dict(at=now.isoformat(), label=label, operation=operation, **extra))
        del self.recent[CONFIG.recent_results:]

    def advance(self, now: datetime) -> DesireEngine:
        data = self.algorithm
        if data and (data.get("version") != 1 or not isinstance(data.get("updated_at"), str) or
                     not all(isinstance(data.get(key), (int, float)) and 0 <= data[key] <= 1 for key in DRIVES)):
            self.previous_algorithm = data
            data = {}
        engine = DesireEngine(DesireState.from_dict(data))
        engine.advance(now)
        return engine

    def update_algorithm(self, engine):
        self.algorithm = {"version": 1, **engine.state.to_dict()}

    def schedule(self, start: datetime, *, wake=False, choice: Choice | None = None):
        if "daily" not in self.grants:
            self.daily = None
            return
        settings = self.settings
        if settings.minimum:
            if self.unanswered and settings.unanswered == "wait":
                self.daily = Daily(kind="wait", ordinal=self.last_ordinal)
                return
            delay = randint(settings.minimum, settings.maximum or settings.minimum)
            if self.unanswered and settings.unanswered == "slow":
                delay *= 2
            kind = "manual"
        elif choice and not choice.minutes and not choice.at:
            self.daily = Daily(kind="wait", ordinal=choice.ordinal, operation=choice.operation)
            return
        elif choice and (choice.minutes or choice.at > start):
            at = start + timedelta(minutes=choice.minutes) if choice.minutes else max(start + timedelta(minutes=1), choice.at)
            self.daily = Daily(kind="chosen", at=at, until=at + timedelta(minutes=CONFIG.daily_minutes),
                               operation=choice.operation, note=choice.note)
            return
        elif wake:
            engine = self.advance(start)
            delay = engine.next_wake_minutes(CONFIG.wake_min, CONFIG.wake_max)
            self.update_algorithm(engine)
            kind = "wake"
        else:
            delay = randint(CONFIG.initial_min, CONFIG.initial_max)
            kind = "initial"
        at = start + timedelta(minutes=delay)
        self.daily = Daily(kind=kind, at=at, until=at + timedelta(minutes=CONFIG.daily_minutes))


def stamp(value: str | None, fallback=None):
    if value:
        parsed = datetime.fromisoformat(value)
        if parsed.tzinfo:
            return parsed.astimezone(UTC)
    return fallback


def conflict():
    return PluginError("proactive_conflict", "安排已改变，请刷新后确认最新时间", 409)


def granted(grants):
    return {name: item["grant_id"] for name, item in grants.items() if item.get("enabled")}


def latest(ctx):
    rows = ctx.history_page(limit=1)["items"]
    return rows[-1] if rows else {}


class Book:
    def __init__(self, ctx):
        self.ctx = ctx
        self.key = "contact:" + ctx.session_id
        self.original = ctx.storage.get(self.key)
        self.grants = ctx.turn_grants()
        self.enabled = granted(self.grants)
        if self.original is None:
            self.state = State()
            return
        try:
            state = State.model_validate_json(json.dumps(self.original))
            if state.model_fields_set != set(State.model_fields) or any(
                    key != ap.id or ap.at >= ap.until for key, ap in state.appointments.items()):
                raise ValueError("记录不完整")
            self.state = state
        except (ValidationError, ValueError) as exc:
            raise PluginError("proactive_version", "无法读取这位伴侣的计划，请核对插件版本。原记录已保留", 409) from exc

    def bind(self, now):
        s = self.state
        if self.enabled and not s.grants and not s.pending:
            row = latest(self.ctx)
            s.cursor, s.last_ordinal, s.seeking = row.get("id"), row.get("ordinal", 0), None
            s.unanswered = 0
            s.last_user = None
        daily_changed = self.enabled.get("daily") != s.grants.get("daily")
        inactive = sorted((a for a in s.appointments.values()
                           if a.grant_id != self.enabled.get("appointment")), key=lambda a: a.at, reverse=True)
        for appointment in inactive[CONFIG.recent_results:]:
            s.appointments.pop(appointment.id)
        s.grants = self.enabled
        if daily_changed:
            s.choice = None
            s.schedule(now)

    def save(self):
        self.state.revision += 1
        if not self.ctx.storage.compare_set(self.key, self.original, self.state.model_dump(mode="json")):
            raise conflict()

    def finish_change(self):
        s = self.state
        change = s.change
        if change:
            self.ctx.revoke_turn(change.job, request_id=change.request_id, basis_id=change.basis_id)
            s.change = None
            self.save()

    def change(self, job=None, *, target=None, basis=None):
        """先冻结提议及保存新目标，再撤旧资格。中途退出可按原编号重复撤销。"""
        s = self.state
        if s.change:
            raise PluginError("proactive_changing", "正在核对上次修改，请稍后刷新", 409)
        old = s.pending
        if old and (job and old.job != job or target and old.target_id != target):
            old = None
        if old or basis:
            s.change = Change(operation=self.ctx.operation_id, job=job or old.job,
                              request_id=old.request_id if old else None, basis_id=basis)
        self.save()
        if s.change:
            Book(self.ctx).finish_change()
