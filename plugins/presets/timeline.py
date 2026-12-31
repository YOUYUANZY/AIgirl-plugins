"""旧文件中的时间条目转换成可直接编辑的随消息模板。"""
from hashlib import sha256
import json
import re
from pathlib import Path

ROOT = Path(__file__).parent
DEFAULT_PROJECTION = (ROOT / "history_time.ejs").read_text(encoding="utf-8").strip()
LEGACY_PROJECTION = (ROOT / "time.ejs").read_text(encoding="utf-8").strip()
# 3.7.1 内置历史模板全文的指纹，用户改过任意字符都沿用原文。
PREVIOUS_SAMPLE = "37ae71a850bacd16f7acea09ee067e758772ba37e1d676d87cfda3cceb24c432"
OLD_FORMAT = "<%= timestamp %><% if (gap_minutes !== null) { %>，距上一条消息 <%= gap_minutes %> 分钟<% } %>。"
LEGACY_TEXT = '现在是 {{isodate}} {{isotime}}（{{weekday}}）。\n<% const gap = time_context.since_last_message_seconds; if (gap != null) { %>距上一条公开消息 <%= Math.floor(gap / 3600) %> 小时 <%= Math.floor(gap % 3600 / 60) %> 分钟。\n<% } %>日常问候和作息可参考现实时间，回忆、计划和剧情沿用对话明确的时间。'


def upgrade_time_entry(value):
    if not isinstance(value, dict):
        return value
    if value.get("kind") == "projection" and isinstance(value.get("text"), str):
        text = value["text"].replace("\r\n", "\n")
        if sha256(text.encode()).hexdigest() == PREVIOUS_SAMPLE:
            return {**value, "text": DEFAULT_PROJECTION}
        # 已保存的旧 timeline 可能只改过间隔。
        match = re.match(r"<%\nconst minimumMinutes = ([1-9][0-9]*);", text)
        if match and text == LEGACY_PROJECTION.replace("minimumMinutes = 10", "minimumMinutes = " + match[1]):
            return {**value, "text": DEFAULT_PROJECTION.replace("minimumMinutes = 10", "minimumMinutes = " + match[1])}
        return value
    if (value.get("kind") == "text" and value.get("language") == "ejs" and value.get("text") == LEGACY_TEXT
            and value.get("role") == "system" and value.get("title") == "现实时间" and not value.get("copied_from")
            and value.get("output", "text") == "text"):
        value = {"kind": "timeline", "enabled": value.get("enabled", True)}
    if value.get("kind") != "timeline":
        return value
    minutes = value.get("minutes", 10)
    if type(minutes) is not int or minutes < 1:
        raise ValueError("分段间隔须为正整数")
    previous = value.get("template", OLD_FORMAT)
    base = DEFAULT_PROJECTION if previous == OLD_FORMAT else LEGACY_PROJECTION
    template = base.replace("minimumMinutes = 10", f"minimumMinutes = {minutes}")
    if previous != OLD_FORMAT:
        # 旧文案嵌入 JS 字符串，避免其 EJS 分隔符结束外层模板。
        literal = json.dumps(previous, ensure_ascii=True).replace("<", "\\u003c").replace("%", "\\u0025")
        start = template.index('      annotate(')
        end = template.index('\n', start)
        template = (template[:start] + '      annotate(place.id, "before", formatText(' + literal +
                    ', {timestamp: stamp, gap_minutes: gap ? elapsed : null}));' + template[end:])
    return {"kind": "projection", "title": "时间", "text": template, "enabled": value.get("enabled", True)}
