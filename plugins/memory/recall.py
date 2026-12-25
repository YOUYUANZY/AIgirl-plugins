"""聊天伴侣只读查阅当前文库。"""

import datetime
from typing import Literal, get_args

from pydantic import Field

from harness_host.sdk import PluginError

from .settings import Limits, Record
from .vault import LOCK, Vault, journal, period, title


RECALL = (
    "回想往事时只读日记和回顾，记忆 Agent 负责整理写入。{} 看目录和各类篇数 counts。"
    "keyword、date、path 每次只选一个。搜不到不代表没写过。以后续更正为准，逐字核对请查聊天原话。"
)
Kind = Literal["daily", "weekly", "monthly", "yearly"]


class Recall(Record):
    keyword: str | None = Field(None, description="搜现状或往事摘录，如“末班车”")
    kind: Kind | None = Field(None, description="筛选日记、周记、月记或年记，单填可看该类目录")
    date: str | None = Field(None, description="YYYY-MM-DD，读当天日记或 kind 对应的回顾")
    path: str | None = Field(None, description="照抄返回的 journal/ 路径读正文")
    offset: int = Field(0, ge=0, description="续读目录或正文，沿用原参数并传 next_offset，空时结束")


def _directory(vault: Vault, limits: Limits, kind: Kind | None, offset: int, *, missed=False):
    counts = dict.fromkeys(get_args(Kind), 0)
    names = []
    for name in vault.files():
        if name.startswith("journal/"):
            category = period(name)[0]
            counts[category] += 1
            if not kind or kind == category:
                names.append(name)
    if offset and offset >= len(names):
        return {"error": "目录偏移超出范围，请从头查看目录"}
    page = names[offset:offset + limits.page_size]
    end = offset + len(page)
    result = {"counts": counts, "entries": [{"title": title(p), "path": p} for p in page],
              "next_offset": end if end < len(names) else None}
    if missed:
        result.update(status="no_match", hint="没搜到这个词。entries 是目录。可换词再搜，或去掉 keyword 翻目录、传 path 阅读。")
    else:
        result["status"] = "directory"
    return result


def _read(vault: Vault, limits: Limits, path: str, kind: Kind | None, offset: int):
    # 只接受规范的日记和回顾路径。Vault.read 还支持常驻、现状及阅读说明。
    category = period(path)[0]
    if kind and category != kind:
        return {"error": "kind 与所选文稿不符，可只传 path"}
    doc = vault.read(path)
    if not doc["exists"]:
        return {"status": "not_found", "path": path, "hint": "当前文库没有这一篇，可查看目录或查聊天原话。"}
    text = doc["text"]
    if offset and offset >= len(text):
        return {"error": "正文偏移超出范围，请从头阅读"}
    end = offset + limits.read_chars
    return {"status": "read", "path": path, "title": title(path), "text": text[offset:end],
            "next_offset": end if end < len(text) else None}


def lookup(vault: Vault, limits: Limits, *, keyword: str | None = None, kind: Kind | None = None,
           date: str | None = None, path: str | None = None, offset: int = 0):
    keyword = (keyword or "").strip()
    if sum((bool(keyword), date is not None, path is not None)) > 1:
        return {"error": "keyword、date、path 每次只选一个，查看目录时都省略"}
    if date is not None:
        try:
            day = datetime.date.fromisoformat(date)
            if day.isoformat() != date:
                raise ValueError
        except ValueError:
            return {"error": "date 请用有效日期 YYYY-MM-DD"}
        path = journal(kind or "daily", day)

    with LOCK:
        try:
            if not vault.state()["options"]["enabled"]:
                return {"error": "记忆已关闭"}
            if path is not None:
                return _read(vault, limits, path, kind, offset)
            if keyword:
                if offset:
                    return {"error": "搜索只返回摘录，请传 path 阅读或省略 keyword 翻目录"}
                names = None
                if kind:
                    names = [p for p in vault.files() if p.startswith("journal/") and period(p)[0] == kind]
                hits = vault.search(keyword, limits.search_results, names=names)
                if hits:
                    return hits
            return _directory(vault, limits, kind, offset, missed=bool(keyword))
        except PluginError as error:
            return {"error": str(error)}
        except (OSError, ValueError):
            return {"error": "暂时无法读取记忆，请检查文库文件和编码"}
