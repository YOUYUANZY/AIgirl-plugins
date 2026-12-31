"""共享聊天预设及其原生回合编排。"""

from functools import partial
from pathlib import Path
from tomllib import load
from typing import Annotated, Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError, model_validator

from harness_host.sdk import FactDependency, GENERATION_FIELDS, MaterialUse, PluginError, PromptMessage, TurnAssembly, TurnSettings

from .js_runtime import PresetScriptError, TemplateRuntime
from .st.schemas import PresetInput as STDocument
from .st.transfer import analyze_import, export_document
from .timeline import DEFAULT_PROJECTION, upgrade_time_entry
from .templates import PresetCompilation, VARIABLES, exchange_state


Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Positive = Annotated[int, Field(strict=True, gt=0)]
Number = Annotated[float, Field(strict=True, allow_inf_nan=False)]


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Block(Record):
    enabled: Annotated[bool, Field(strict=True)] = True


class Instruction(Block):
    kind: Literal["text"]
    title: Text
    role: Literal["system", "user", "assistant"]
    text: str
    facts: list[FactDependency] = Field(default_factory=list)
    copied_from: str | None = None
    language: Literal["literal", "st", "ejs"] = "literal"
    output: Literal["text", "messages"] = "text"

    @model_validator(mode="after")
    def check_output(self):
        if self.output == "messages" and self.language != "ejs":
            raise ValueError("消息列表须使用 EJS")
        return self


class Projection(Block):
    kind: Literal["projection"] = "projection"
    title: Text
    text: str
    facts: list[FactDependency] = Field(default_factory=list)


class History(Block):
    kind: Literal["history"]


class MaterialGroup(Block):
    kind: Literal["materials"]
    position: Literal["before_history", "before_current_input"]


class Source(Block):
    kind: Literal["source"]
    source: Text
    item_id: Text | None = None


class NativeInput(Block):
    kind: Literal["role", "input"]


Entry = Annotated[Instruction | Projection | History | MaterialGroup | Source | NativeInput, Field(discriminator="kind")]


class Generation(Record):
    temperature: Number | None = None
    top_p: Number | None = None
    frequency_penalty: Number | None = None
    presence_penalty: Number | None = None
    max_output_tokens: Positive | None = None


def upgrade_preset(value):
    """只转换读取到的副本。旧条数和轮数无法折算成 Token。"""
    if not isinstance(value, dict) or not isinstance(value.get("blocks"), list):
        return value
    blocks = []
    for block in value["blocks"]:
        if isinstance(block, dict) and block.get("kind") == "history":
            block = {key: item for key, item in block.items() if key != "recent"}
        blocks.append(upgrade_time_entry(block))
    result = {**value, "blocks": blocks}
    result.pop("history_window", None)
    return result


class Preset(Record):
    name: Text
    blocks: list[Entry]
    facts: list[FactDependency] = Field(default_factory=list)
    generation: Generation = Field(default_factory=Generation)
    context_window_tokens: Positive | None = None
    history_projection: Annotated[bool, Field(strict=True)] | None = None
    reply_delivery: Literal["auto", "tools"] = "auto"
    st_document: STDocument | None = None
    st_profile: Literal["wechat", "scene"] = "scene"
    variables: dict[Literal["local", "global"], dict] = Field(default_factory=dict)

    @model_validator(mode="before")
    @classmethod
    def upgrade_blocks(cls, value):
        value = upgrade_preset(value)
        if isinstance(value, dict) and "context_window_tokens" not in value and isinstance(value.get("st_document"), dict):
            profiles = value["st_document"].get("profiles", {})
            profile = profiles.get(value.get("st_profile", "scene"), {}) if isinstance(profiles, dict) else {}
            if isinstance(profile, dict):
                value = {**value, "context_window_tokens": profile.get("max_context_tokens")}
        return value

    @model_validator(mode="after")
    def check_blocks(self):
        input_blocks = [block for block in self.blocks if block.kind == "input"]
        if len(input_blocks) != 1 or not input_blocks[0].enabled:
            raise ValueError("需要一个已启用的本轮输入条目")
        used = set()
        for block in self.blocks:
            if isinstance(block, (Instruction, Projection)):
                continue
            if isinstance(block, Source):
                key = block.kind, block.source, block.item_id
            else:
                key = block.kind, getattr(block, "position", None)
            if key in used:
                raise ValueError("历史、材料来源和原生插槽只能放置一次")
            used.add(key)
        return self


class Save(Record):
    id: UUID | None = None
    revision: Positive | None = None
    preset: Preset


class Delete(Record):
    id: UUID
    revision: Positive


def checked(schema, value):
    try:
        return schema.model_validate(value)
    except ValidationError as error:
        issue = error.errors(include_input=False, include_context=False, include_url=False)[0]
        field = ".".join(str(part) for part in issue["loc"])
        raise PluginError("preset_invalid", f"预设内容无效{f'（{field}）' if field else ''}，{issue['msg']}", 422) from error


def library(context):
    return context.storage.get("library") or {}


def commit_library(context, original, records):
    if not context.storage.compare_set("library", original, records):
        raise PluginError("preset_conflict", "预设库已更新，请重新读取后再操作", 409)


def current(records, identifier, revision):
    record = records.get(identifier)
    if record is None:
        raise PluginError("preset_missing", "预设已不存在，请重新读取", 409)
    if record["revision"] != revision:
        raise PluginError("preset_conflict", "预设已更新，请重新读取后再保存", 409)
    return record


def save(context, arguments):
    request = checked(Save, arguments)
    original = context.storage.get("library")
    records = dict(original or {})
    identifier = request.id.hex if request.id else uuid4().hex
    revision = current(records, identifier, request.revision)["revision"] + 1 if request.id else 1
    records[identifier] = {"id": identifier, "revision": revision, "preset": request.preset.model_dump(mode="json")}
    commit_library(context, original, records)
    return {"id": identifier, "revision": revision, "model_calls": 0}


def delete(context, arguments):
    request = checked(Delete, arguments)
    original = context.storage.get("library")
    records = dict(original or {})
    identifier = request.id.hex
    current(records, identifier, request.revision)
    references = context.turn_policy_references("preset", identifier)
    if references:
        raise PluginError("preset_in_use", "预设正在使用，请先切换伴侣的编排", 409)
    del records[identifier]
    commit_library(context, original, records)
    return {"id": identifier, "model_calls": 0}


def daily_instructions():
    text = (Path(__file__).parent / "prompts" / "DAILY.md").read_text(encoding="utf-8-sig").strip()
    for section in text.removeprefix("## ").split("\n## "):
        title, body = section.split("\n", 1)
        yield Instruction(kind="text", role="system", title=title, text=body.strip()).model_dump()


def read_page(context, *, runtime):
    records = [{**record, "preset": upgrade_preset(record["preset"])} for record in library(context).values()]
    try:
        bindings = runtime.bindings
    except PluginError as error:
        if error.code != "preset_runtime_missing":
            raise
        bindings = {"helpers": [], "values": {}, "macros": [], "error": str(error)}
    return {"presets": records, "references": context.turn_policy_references("preset"),
            "daily_instructions": list(daily_instructions()),
            "projection": Projection(title="时间", text=DEFAULT_PROJECTION).model_dump(),
            "bindings": bindings}


def import_preset(context, arguments):
    return checked(Preset, arguments.get("preset")).model_dump(mode="json")


def import_st(context, arguments):
    data = arguments.get("document")
    if not isinstance(data, dict) or data.get("schema_version") == 2:
        raise PluginError("st_import_invalid", "请选择 SillyTavern 聊天补全预设", 422)
    try:
        imported = analyze_import(data)
        document = imported["preset"]
        slots = [{"kind": "role"}, {"kind": "materials", "position": "before_history"},
                 {"kind": "materials", "position": "before_current_input"}, {"kind": "input"}]
        source_generation = document["profiles"]["scene"]["generation"]
        generation = {key: value for key, value in source_generation.items() if key in GENERATION_FIELDS}
        body = data["data"] if isinstance(data.get("data"), dict) and "prompts" in data["data"] else data
        delivery = (body.get("extensions") or {}).get("aigirl_reply_delivery", "auto")
        preset = checked(Preset, {"reply_delivery": delivery, "name": document["name"], "blocks": slots, "generation": generation,
                                  "st_document": document, "context_window_tokens": document["profiles"]["scene"]["max_context_tokens"]})
    except (AttributeError, TypeError, ValueError) as error:
        raise PluginError("st_import_invalid", "无法读取 ST 预设的条目、编排或参数", 422) from error
    issues = list(imported["issues"])
    for key in source_generation.keys() - generation.keys():
        issues.append({"code": "GENERATION_UNAVAILABLE", "message": f"保留导入参数 {key} 供 ST 导出"})
    return {"preset": preset.model_dump(mode="json"), "issues": issues, "model_calls": 0}


def export_st(context, arguments):
    preset = checked(Preset, arguments.get("preset"))
    if preset.st_document is None:
        raise PluginError("st_layout_missing", "请选择使用 ST 布局的预设", 422)
    document = preset.st_document.model_dump(mode="json")
    document["name"] = preset.name
    document["profiles"][preset.st_profile]["max_context_tokens"] = preset.context_window_tokens
    document["profiles"][preset.st_profile]["generation"].update(preset.generation.model_dump(exclude_none=True))
    exported = export_document(document, preset.st_profile)
    body = exported["data"] if isinstance(exported.get("data"), dict) and "prompts" in exported["data"] else exported
    issues = body["extensions"]["aigirl_export_report"]["issues"]
    if preset.reply_delivery == "tools":
        body["extensions"]["aigirl_reply_delivery"] = "tools"
        issues.append({"code": "REPLY_DELIVERY", "message": "工具发送策略在 Harness 导入后生效。"})
    else:
        body["extensions"].pop("aigirl_reply_delivery", None)
    for block in preset.blocks:
        if isinstance(block, Projection):
            issues.append({"code": "WINDOW_PROJECTION", "entry_id": block.title, "message": "随消息标注由 Harness 预设执行，完整源码保存在原生 JSON。"})
    dependencies = active_dependencies(preset)
    if dependencies:
        issues.append({"code": "TURN_FACTS", "sources": [d.id for d in dependencies], "message": "已引用的回合事实由当前宿主和插件提供，依赖声明保存在原生 JSON。"})
    return exported


def variables(context, arguments):
    snapshot = context.storage.get(VARIABLES) or {"local": {}, "global": {}}
    return {"local": snapshot["local"].get(context.session_id, {}), "global": snapshot["global"]}


def set_variables(context, arguments):
    before = context.storage.get(VARIABLES)
    snapshot = before or {"local": {}, "global": {}}
    current = {"local": snapshot["local"].get(context.session_id, {}), "global": snapshot["global"]}
    if current != arguments["expected"]:
        raise PluginError("turn_state_conflict", "预设变量已更新，请重新读取", 409)
    updated = {**snapshot, "local": {**snapshot["local"], context.session_id: arguments["value"]["local"]},
               "global": arguments["value"]["global"]}
    if not context.storage.compare_set(VARIABLES, before, updated):
        raise PluginError("turn_state_conflict", "预设变量已更新，请重新读取", 409)
    return arguments["value"]


def active_dependencies(preset, trigger=None):
    groups = [(preset.name, preset.facts)]
    groups.extend((block.title, block.facts) for block in preset.blocks if block.enabled and
                  (isinstance(block, Projection) or isinstance(block, Instruction) and block.language == "ejs"))
    if preset.st_document:
        enabled = {slot.id for slot in preset.st_document.profiles[preset.st_profile].entries
                   if slot.enabled and (trigger is None or not slot.triggers or trigger in slot.triggers)}
        groups.extend((entry.name, entry.facts) for entry in preset.st_document.entries
                      if entry.id in enabled and entry.language == "ejs")
    sources = {}
    for title, dependencies in groups:
        for dep in dependencies:
            previous = sources.get(dep.id)
            if previous and previous.version != dep.version:
                raise PluginError("fact_version_conflict", f"「{title}」与「{previous.declared_by}」引用了不同版本的 {dep.id}", 422)
            if previous is None or (dep.required and not previous.required):
                sources[dep.id] = dep.model_copy(update={"declared_by":title})
    return tuple(sources.values())


def resolve(context, option, draft):
    if draft is None:
        record = library(context).get(option)
        if record is None:
            raise PluginError("preset_missing", "所选预设已不存在", 409)
        preset = checked(Preset, record["preset"])
        revision = record["revision"]
    else:
        preset = checked(Preset, draft)
        revision = None
    sources = [block for block in preset.blocks if isinstance(block, Source)]
    use = MaterialUse(sources=frozenset(block.source for block in sources if block.enabled),
                      positions=frozenset(block.position for block in preset.blocks
                                          if block.enabled and isinstance(block, MaterialGroup)),
                      history_projection=preset.history_projection,
                      excluded_sources=frozenset(block.source for block in sources if not block.enabled and block.item_id is None))
    return TurnSettings(preset.name, revision, preset.generation.model_dump(exclude_none=True), preset, use,
                        preset.context_window_tokens, active_dependencies(preset, context.trigger), reply_delivery=preset.reply_delivery)


def assemble(context, settings, inputs, *, runtime):
    try:
        return assemble_preset(context, settings.data, inputs, runtime, settings.facts)
    except PresetScriptError as error:
        first = next((item for item in error.diagnostics if item.get("code") == error.code), {})
        if not first:
            first = next((item for item in error.diagnostics if item.get("entry_id") or item.get("line")), {})
        entry = f" · 条目 {first['entry_id']}" if first.get("entry_id") else ""
        line = f" · 第 {first['line']} 行" if first.get("line") else ""
        detail = str(error)
        if error.code == "preset_script_error":
            stage = "EJS" if first.get("stage", "").startswith("ejs:") else "预设脚本"
            cause = "语法错误，请检查表达式和括号" if "while compiling ejs" in detail else "执行失败，请检查条目源码"
            detail = f"{stage} {cause}"
        if first.get("fact"):
            detail = "请在「插入」中添加事实依赖 " + first["fact"]
        raise PluginError(error.code, detail + entry + line, 422) from error


def assemble_preset(context, preset, inputs, runtime, dependencies):
    blocks = [block for block in preset.blocks if block.enabled]
    sources = [block for block in preset.blocks if isinstance(block, Source)]
    explicit_sources = {block.source for block in sources if block.item_id is None}
    explicit_items = {(block.source, block.item_id) for block in sources if block.item_id is not None}
    item_sources = {block.source for block in sources if block.enabled and block.item_id is not None}
    materials = [item for item in inputs if item.kind == "material"]
    entries, missing, placed_materials = [], [], set()
    compilation = None
    projections = [block for block in blocks if isinstance(block, Projection)]
    variables = {**(preset.st_document.variables if preset.st_document else {}), **preset.variables}
    binding = context.preview_binding
    if (projections or preset.st_document is not None or (binding is not None and "scope" not in binding)
            or any(isinstance(block, Instruction) and block.language != "literal" for block in blocks)):
        compilation = PresetCompilation(runtime, context, inputs, variables,
                                        preset.st_profile if preset.st_document else "wechat", dependencies)
    for block in blocks:
        if isinstance(block, Projection):
            continue
        elif isinstance(block, Instruction):
            if compilation is not None:
                entries.extend(compilation.block(block))
            elif block.text.strip():
                entries.append(PromptMessage(block.role, block.text, block.title))
        elif block.kind == "input":
            if preset.st_document:
                entries.extend(compilation.st_layout(preset.st_document.model_dump(mode="json"), preset.st_profile))
            if context.trigger == "event":
                entries.append("event")
            elif not preset.st_document:
                entries.append("input")
        elif isinstance(block, (Source, MaterialGroup)):
            if isinstance(block, Source):
                available = [item for item in materials if item.source == block.source]
                if block.item_id is None:
                    candidates = [item for item in available if (item.source, item.item_id) not in explicit_items]
                else:
                    candidates = [item for item in available if item.status == "pending" or item.item_id == block.item_id]
                if not candidates and (block.item_id is not None or not available):
                    missing.append(block.source)
            else:
                candidates = [item for item in materials if (item.position or "before_history") == block.position
                              and item.source not in explicit_sources and (item.source, item.item_id) not in explicit_items
                              and not (item.status == "pending" and item.source in item_sources)]
            for item in candidates:
                if item.ref not in placed_materials:
                    entries.append(item.ref)
                    placed_materials.add(item.ref)
        else:
            entries.extend(item.ref for item in inputs if item.kind == block.kind)
    diagnostics, state = compilation.finish() if compilation is not None else ((), None)
    project = partial(compilation.project, projections) if projections else None
    sample = None
    if binding is not None and "scope" in binding:
        if set(binding) != {"scope", "key"} or binding["scope"] not in ("local", "global") or not isinstance(binding.get("key"), str):
            raise PluginError("preset_sample_invalid", "请选择一个局部或全局变量", 422)
        values = compilation.variables if compilation else exchange_state(context, variables)[1]
        scope = values[binding["scope"]]
        if binding["key"] in scope:
            sample = {"value": scope[binding["key"]]}
    elif binding is not None:
        sample = compilation.sample_binding(binding)
    return TurnAssembly(tuple(entries), tuple(missing), diagnostics, state, project, sample)


def activate(registry):
    with Path(__file__).with_name("config.toml").open("rb") as file:
        config = load(file)
    runtime = TemplateRuntime(config["template_timeout_seconds"], config["template_heap_mib"] * 1024 * 1024,
                              registry.python_worker("engine"))
    registry.turn_policy("preset", resolve, partial(assemble, runtime=runtime), event=True)
    registry.page_data(partial(read_page, runtime=runtime))
    registry.command("save", "global", save)
    registry.command("delete", "global", delete)
    registry.command("import_st", "global", import_st)
    registry.command("import_preset", "global", import_preset)
    registry.command("export_st", "global", export_st)
    registry.command("variables", "session", variables)
    scope = {"type": "object", "required": ["local", "global"], "additionalProperties": False,
             "properties": {"local": {"type": "object"}, "global": {"type": "object"}}}
    registry.command("set_variables", "session", set_variables, input_schema={
        "type": "object", "required": ["expected", "value"], "additionalProperties": False,
        "properties": {"expected": scope, "value": scope},
    })
