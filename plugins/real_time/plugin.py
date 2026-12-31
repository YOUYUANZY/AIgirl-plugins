"""按本地日期和消息间隔提示时间，允许伴侣按需查询本机时钟。"""

from collections.abc import Callable
from datetime import datetime
from pathlib import Path
import re
from tomllib import load

from langchain_core.tools import StructuredTool
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from harness_host.sdk import Context, MaterialSource, PluginError, Registrar


ROOT = Path(__file__).parent
CURRENT = (ROOT / "prompts/local_time.md").read_text(encoding="utf-8").strip()
HISTORY = "历史时间 {time}"
TOOL = "仅在需要确认此刻的本机日期和时间时查询。已有足够时间信息时无需调用。"
TOKENS = re.compile("YYYY|MM|DD|HH|mm|ss|dddd|Z")
REQUIRED = ("YYYY", "MM", "DD", "HH", "mm")
SEPARATORS = "年月日时点分秒 -./:：_（）()[]【】，,、·|"


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    current_enabled: bool
    history_enabled: bool
    tool_enabled: bool
    minimum_gap_minutes: int = Field(ge=0)
    current_format: str = Field(max_length=64)
    history_format: str = Field(max_length=64)

    @field_validator("current_format", "history_format")
    @classmethod
    def time_format(cls, value):
        parts = TOKENS.findall(value)
        if (not all(token in parts for token in REQUIRED) or len(parts) != len(set(parts))
                or any(char not in SEPARATORS for char in TOKENS.sub("", value))):
            raise ValueError("请检查时间格式")
        return value


class Configuration(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    revision: int = Field(ge=0)
    settings: Settings


with (ROOT / "config.toml").open("rb") as file:
    DEFAULTS = Settings.model_validate(load(file))


def configuration(ctx: Context) -> Configuration:
    saved = ctx.storage.get("settings")
    return Configuration.model_validate(saved) if saved else Configuration(revision=0, settings=DEFAULTS)


def configure(ctx: Context, arguments: dict) -> dict:
    try:
        change = Configuration.model_validate(arguments)
    except ValidationError as exc:
        raise PluginError("real_time_invalid", "请检查时间格式、开关和间隔分钟数", 422) from exc
    previous = ctx.storage.get("settings")
    updated = {"revision": change.revision + 1, "settings": change.settings.model_dump()}
    revision = previous["revision"] if previous else 0
    if change.revision != revision or not ctx.storage.compare_set("settings", previous, updated):
        raise PluginError("real_time_conflict", "已存设置有变化，请重新读取后再编辑", 409)
    return updated


def time_fields(local: datetime) -> dict[str, str]:
    return {
        "YYYY": f"{local.year:04d}", "MM": f"{local.month:02d}", "DD": f"{local.day:02d}",
        "HH": f"{local.hour:02d}", "mm": f"{local.minute:02d}", "ss": f"{local.second:02d}",
        "Z": local.isoformat(timespec="seconds")[19:], "dddd": "星期" + "一二三四五六日"[local.weekday()],
    }


def format_time(local: datetime, pattern: str) -> str:
    fields = time_fields(local)
    return TOKENS.sub(lambda token: fields[token[0]], pattern)


def page(ctx: Context) -> dict:
    return {**configuration(ctx).model_dump(), "defaults": DEFAULTS.model_dump(), "required": REQUIRED,
            "sample": time_fields(datetime.now().astimezone()), "separators": SEPARATORS,
            "current": CURRENT, "history": HISTORY}


def local_stamp(value: str | None) -> datetime | None:
    if value:
        try:
            stamp = datetime.fromisoformat(value)
            if stamp.tzinfo is not None:
                return stamp.astimezone()
        except (ValueError, OverflowError, OSError):
            return None
    return None


def starts_segment(last: datetime | None, current: datetime, minutes: int) -> bool:
    if last is None or current < last:
        return False
    return current.date() != last.date() or (current - last).total_seconds() >= minutes * 60


def local_time(ctx: Context) -> str | None:
    # 主动会话的宿主事件已经包含本轮时刻。
    if ctx.trigger == "event" or ctx.turn is None:
        return None
    settings = configuration(ctx).settings
    if not settings.current_enabled:
        return None
    received = local_stamp(ctx.turn.input_created_at)
    now = local_stamp(ctx.turn.now)
    if not received or not now:
        return None
    previous = ctx.history_page(limit=1)["items"]
    if previous and not starts_segment(local_stamp(previous[0]["created_at"]), received, settings.minimum_gap_minutes):
        return None
    return CURRENT.format(time=format_time(now, settings.current_format))


def history_projector(ctx: Context) -> Callable | None:
    settings = configuration(ctx).settings
    if not settings.history_enabled:
        return None

    def project(step: dict, placements: list[dict]) -> list[dict]:
        seen = set()
        notes = []
        previous = None
        for place in placements:
            marked = False
            for ref in place["source_refs"]:
                if ref in seen:
                    continue
                seen.add(ref)
                source = step["sources"][ref]
                stamp = local_stamp(source["created_at"])
                if stamp is None:
                    continue
                if not marked and (previous is None or starts_segment(previous, stamp, settings.minimum_gap_minutes)):
                    text = HISTORY.format(time=format_time(stamp, settings.history_format))
                    notes.append({"target": place["id"], "side": "before", "text": text})
                    marked = True
                previous = stamp
        return notes

    return project


class NoArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")


def tool_available(ctx: Context) -> bool | dict:
    if configuration(ctx).settings.tool_enabled:
        return True
    return {"code": "real_time_disabled", "reason": "已在「现实时间」中关闭查询工具"}


def time_tool(ctx: Context) -> StructuredTool:
    def get_time() -> str:
        return CURRENT.format(time=format_time(datetime.now().astimezone(), "YYYY-MM-DD HH:mm:ssZ dddd"))

    return StructuredTool.from_function(get_time, description=TOOL, args_schema=NoArguments, handle_validation_error=True)


def activate(registry: Registrar) -> None:
    registry.context("local_time", local_time, when={"preview": True}, event=True,
                     source=MaterialSource("现实时间", position="before_current_input"),
                     history_projector=history_projector)
    registry.tool("get_time", time_tool, title="查询本机时间", description=TOOL, args_schema=NoArguments,
                  definition_mode="declared", interactive=True, event=True, produces_media=False,
                  available=tool_available)
    registry.page_data(page)
    registry.command("configure", "global", configure)
