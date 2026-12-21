"""把宿主素材映射到 ST 与 EJS 的本轮输入，并收集变量写集。"""

from copy import deepcopy
from datetime import datetime
import json
from time import monotonic

from harness_host.sdk import PluginError, PolicyState, PromptMessage

from .js_runtime import PresetScriptError
from .st.compiler import compile_document, variable_changes


VARIABLES = "template_variables"
CURRENT_INPUT = "__current_input__"


def exchange_state(context, variables):
    before = context.get(VARIABLES)
    current = before or {"local": {}, "global": {}}
    stored = {"local": current["local"].get(context.session_id, {}), "global": current["global"]}
    initial = {scope: {**variables.get(scope, {}), **stored[scope]} for scope in stored}
    return before, initial


def variable_update(context, before, initial, output):
    if json.dumps(initial, sort_keys=True) == json.dumps(output, sort_keys=True):
        return None
    updated = deepcopy(before) if before is not None else {"local": {}, "global": {}}
    updated["local"][context.session_id] = output["local"]
    updated["global"] = output["global"]
    return PolicyState(VARIABLES, before, updated)


def time_gap(start, end):
    if start is None or end is None:
        return None
    delta = (datetime.fromisoformat(end) - datetime.fromisoformat(start)).total_seconds()
    return int(delta) if delta >= 0 else None


def script_context(context, inputs, mode, dependencies):
    turn = context.turn
    def message(row):
        return {**row, "sequence": row["seq"], "mode": mode, "body": row["content"]}
    history = [message(row) for row in context.read_facts({"id": "host.history", "version": 1})["value"]]
    current = {**message(context.read_facts({"id": "host.current_input", "version": 1})["value"]), "is_current": True}
    current["published_id"], current["published_seq"] = current["id"], current["seq"]
    current["id"] = CURRENT_INPUT
    if current["seq"] is None:
        current["seq"] = current["sequence"] = history[-1]["seq"] + 1 if history else 1
    latest = history[-1]["created_at"] if history else None
    latest_user = next((item["created_at"] for item in reversed(history) if item["role"] == "user"), None)
    now = datetime.fromisoformat(context.read_facts({"id": "host.now", "version": 1})["value"]).astimezone()
    description = "\n".join(item.text for item in inputs if item.kind == "role" and item.text)
    companion = {"id": context.session_id, "name": context.companion_name or "伴侣",
                 "description": description, "system_prompt": description}
    materials = [{"source": item.source, "id": item.item_id, "title": item.title, "content": item.text}
                 for item in inputs if item.kind == "material" and item.text is not None]
    return {
        "history": history, "summaries": [], "materials": materials, "current_input": current,
        "facts": {d.id: context.read_facts({"id": d.id, "version": d.version}) for d in dependencies},
        "persona": {}, "character_card": {}, "companion": companion,
        "user": {"name": "用户"}, "profile": {}, "mode": mode, "model": turn.model_id,
        "now": turn.now, "local_now": now.isoformat(), "timezone": now.tzname(), "trigger": "normal",
        "time_context": {"last_user_at": latest_user, "last_message_at": latest,
                         "since_last_user_seconds": time_gap(latest_user, turn.input_created_at),
                         "since_last_message_seconds": time_gap(latest, turn.input_created_at)},
    }


def source_ref(identifier):
    return "input" if identifier == CURRENT_INPUT else f"history:{identifier}"


def output_message(output, title, inputs):
    refs = tuple(map(source_ref, output.get("source_ids", ())))
    if len(refs) == 1 and not output.get("name"):
        original = next((item for item in inputs if item.ref == refs[0]), None)
        if original is not None and (original.role, original.text) == (output["role"], output["content"]):
            return refs[0]
    return PromptMessage(output["role"], output["content"], title, refs, output.get("name"))


class PresetCompilation:
    def __init__(self, runtime, context, inputs, variables, mode="wechat", dependencies=()):
        self.runtime = runtime
        self.context = context
        self.inputs = inputs
        self.data = script_context(context, inputs, mode, dependencies)
        self.before, self.initial = exchange_state(context, variables)
        self.variables = self.initial
        self.diagnostics = []
        self.seed = context.operation_id or context.turn.now
        self.deadline = monotonic() + runtime.timeout_seconds

    def check_cancelled(self):
        if self.context.operation_id and self.context.cancel_requested:
            raise PluginError("operation_cancelled", "已停止编译预设", 409)

    def evaluate(self, action, payload, title):
        self.check_cancelled()
        result = self.runtime.evaluate(action, {**payload, "context": self.data, "variables": self.variables,
                                               "seed": f"{self.seed}:{title}"}, deadline=self.deadline,
                                       check_cancelled=self.check_cancelled)
        self.variables = result["variables"]
        self.diagnostics.extend({"entry": title, **item} for item in result["diagnostics"])
        return result

    def block(self, block):
        if block.language == "literal":
            return [PromptMessage(block.role, block.text, block.title)] if block.text.strip() else []
        try:
            result = self.evaluate("render", {"template": block.text, "language": block.language}, block.title)
        except PresetScriptError as error:
            for item in error.diagnostics:
                item["entry_id"] = block.title
            raise
        if block.output == "messages":
            if result["text"].strip():
                raise PresetScriptError(f"「{block.title}」的消息列表模板产生了正文，请使用 emit 输出")
            return [output_message(message, block.title, self.inputs) for message in result["messages"]]
        if result["messages"]:
            raise PresetScriptError(f"「{block.title}」调用了 emit，请将输出切换为消息列表")
        text = result["text"]
        return [PromptMessage(block.role, text, block.title)] if text.strip() else []

    def st_layout(self, document, mode):
        rules = document["regex_scripts"]
        if rules:
            flow = self.data["history"] + [self.data["current_input"]]
            items = [{"text": row["content"], "placement": 1 if row["role"] == "user" else 2,
                      "depth": len(flow) - index - 1, "is_prompt": True, "is_markdown": False, "is_edit": False}
                     for index, row in enumerate(flow)]
            result = self.evaluate("regex_batch", {"items": items, "rule_sets": {"preset": rules}}, "发送正则")
            if result.get("error") or any(item["code"] == "invalid_regex" for item in result["diagnostics"]):
                problem = next((item for item in result["diagnostics"] if item["code"] == "invalid_regex"), {})
                rule_id = problem.get("rule_id")
                rule = next((item for item in rules if rule_id and item.get("id") == rule_id), {})
                label = rule.get("scriptName") or rule_id
                name = f"「{label}」" if label else ""
                raise PresetScriptError(f"发送正则{name}的表达式无效，请检查查找规则", code="invalid_regex",
                                        diagnostics=result["diagnostics"])
            for row, processed in zip(flow, result["items"], strict=True):
                row["content"] = processed["text"]
        result = compile_document(document, self.data, self.variables, mode, self.seed,
                                  self.runtime, self.deadline, self.check_cancelled)
        self.variables = result["variables"]
        self.diagnostics.extend(result["diagnostics"])
        titles = {module["id"]: module["name"] for module in result["modules"]}
        return [output_message(message, titles[message["entry_id"]], self.inputs) for message in result["messages"]]

    def project(self, blocks, step, placements):
        deadline = monotonic() + self.runtime.timeout_seconds
        notes = []
        for block in blocks:
            self.check_cancelled()
            try:
                result = self.runtime.evaluate("project", {"context": self.data, "variables": self.variables,
                    "step": step, "placements": placements, "template": block.text, "seed": self.seed},
                    deadline=deadline, check_cancelled=self.check_cancelled)
            except PresetScriptError as error:
                line = next((item["line"] for item in error.diagnostics if "line" in item), None)
                raise PluginError(error.code, f"随消息条目「{block.title}」编译失败" + (f" · 第 {line} 行" if line else ""), 422) from error
            notes.extend({**note, "entry_id": block.title} for note in result["annotations"])
        return notes

    def sample_binding(self, selection):
        """对编辑器选中的实际绑定试算，使用编译后的变量副本。"""
        bindings = self.runtime.bindings
        if set(selection) == {"path"} and isinstance(selection["path"], str):
            name = selection["path"]
            if name in bindings["values"] and name not in {"step", "placements"}:
                value = {**self.data, **self.variables, "variables": self.variables}
                for key in name.split("."):
                    value = value.get(key) if isinstance(value, dict) else None
                return {"value": value}
        for kind, group in (("macro", "macros"), ("helper", "helpers")):
            if set(selection) != {kind}:
                continue
            item = next((b for b in bindings[group] if b["name"] == selection[kind]), None)
            if item is None or (kind == "helper" and not item["normal"]):
                break
            example = item["example"]
            if kind == "helper":
                example = ("<% " if item["statement"] else "<%= ") + example + " %>"
            result = self.runtime.evaluate("render", {"template": example, "language": "st" if kind == "macro" else "ejs",
                "context": self.data, "variables": self.variables, "seed": self.seed, "skip_macros": kind == "helper"},
                check_cancelled=self.check_cancelled)
            changes = variable_changes(self.variables, result["variables"])
            value = result["messages"] or result["text"]
            return {"value": {"output": value, "variable_changes": changes} if changes else value}
        raise PluginError("preset_sample_invalid", "请选择当前模板环境中的字段、宏或函数", 422)

    def finish(self):
        self.check_cancelled()
        diagnostics = [*self.diagnostics, *({"code": "variable_change", **item}
                                            for item in variable_changes(self.initial, self.variables))]
        return tuple(diagnostics), variable_update(self.context, self.before, self.initial, self.variables)
