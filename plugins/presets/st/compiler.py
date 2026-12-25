"""编译 ST 布局及 EJS 模板的历史、正文和深度注入。"""

from copy import deepcopy
import re

from ..js_runtime import PresetScriptError


_ST_TEXT_MARKERS = re.compile(r"[{}<\\\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff]")


def _is_literal_text(value: object) -> bool:
    """判断 value 是否为能由固定 ST 原样返回的纯文本，返回是否可沿用。"""
    # 保守保留带标记的正文和未配对代理字符，空白及正常 Unicode 保持原字面。
    return isinstance(value, str) and _ST_TEXT_MARKERS.search(value) is None


def variable_changes(before: dict, after: dict) -> list[dict]:
    """比较before/after的两级变量，返回含增删改的预览列表；不改变输入或保存数据。"""
    # 缺失与显式null分开记录，编辑器能解释实际删除效果。
    changes = []
    for scope in ("local", "global"):
        left, right = before.get(scope, {}), after.get(scope, {})
        for key in sorted(set(left) | set(right)):
            if key not in left or key not in right or left[key] != right[key]:
                changes.append({"scope": scope, "name": key, "before": left.get(key), "after": right.get(key), "deleted": key not in right})
    return changes


def _author_error(code: str, message: str, entry_ids: list[str], help_key: str) -> PresetScriptError:
    """用 code/message、关联 entry_ids 和帮助锚点创建作者诊断；返回异常，不修改变量。"""
    # 一个问题可以涉及多个条目；单 entry_id 保留给旧的定位入口。
    identifiers = list(dict.fromkeys(identifier for identifier in entry_ids if identifier))
    diagnostic = {"code": code, "message": message, "entry_ids": identifiers, "help_key": help_key}
    if identifiers:
        diagnostic["entry_id"] = identifiers[0]
    return PresetScriptError(message, code=code, diagnostics=[diagnostic])


def _prepare_entries(document: dict, context: dict, mode: str, settings: dict | None) -> list[dict]:
    """将document当前mode引用准备成明确来源和卡槽；context提供资料，settings为已校验原生设置或None，返回条目列表，不写数据。"""
    # 条目身份与ST原始属性只在这里解释，求值循环消费准备后的来源与替换选项。
    definitions = {entry["id"]: entry for entry in document["entries"]}
    card, world = context.get("character_card", {}), context.get("world_info", {})
    prepared = []
    for placement in document["profiles"][mode]["entries"]:
        entry = definitions[placement["id"]]
        source = entry["metadata"].get("aigirl_source") or entry["metadata"].get("st_marker")
        slot = entry["metadata"].get("aigirl_slot", entry["id"])
        if source == "card_post":
            slot = "jailbreak"
        replacement = card.get("system_prompt") if slot in {"main", "responsibility"} and card.get("use_system_prompt") else card.get("post_history_instructions") if slot == "jailbreak" and card.get("use_post_history_instructions") else None
        if mode == "scene" and entry["metadata"].get("st_prompt", {}).get("forbid_overrides") is True:
            replacement = None
        content = entry["content"]
        # 动态源先成为完整资料块，再由原条目的宏阶段求值包装模板。
        if settings is not None:
            if source in {"worldInfoBefore", "worldInfoAfter"}:
                block = world.get("before" if source == "worldInfoBefore" else "after", "")
                template = settings["wi_format"]
                content = template.replace("{0}", block) if block and template.strip() else block
            elif source in {"scenario", "charPersonality"} and entry["language"] == "st" and entry["content"] == ("{{scenario}}" if source == "scenario" else "{{personality}}"):
                # 作者改写的marker模板属于本地源码，原生包装不能覆盖它。
                field = "scenario" if source == "scenario" else "personality"
                block = context.get("companion", {}).get(field, "")
                template = settings[field + "_format"]
                content = template if block and template else block
        prepared.append({**entry, "placement": placement, "source": source, "slot": slot,
                         "prepared_content": content, "card_replacement": replacement})
    return prepared


def _message_name(name: str) -> str:
    """按ST的ASCII名称净化与UTF-16前64单元规则处理name，返回API消息名称，不修改显示姓名。"""
    # JS replace逐UTF-16单元替换，表情等代理对会得到两个下划线。
    encoded = name.encode("utf-16-le", errors="surrogatepass")
    units = [chr(int.from_bytes(encoded[index:index + 2], "little")) for index in range(0, min(len(encoded), 128), 2)]
    return "".join(character if character.isascii() and (character.isalnum() or character == "_") else "_" for character in units)


def _name_history(outputs: list[dict], context: dict, settings: dict, sources: dict) -> list[dict]:
    """给outputs逐条聊天添加settings指定名称；context给参与者，sources为本轮ID索引，返回副本，保留自定义system和示例。"""
    # 只有单一真实来源的user/assistant属于原生聊天消息，合成提示与自定义聚合文本不猜姓名。
    result = []
    for output in outputs:
        message = dict(output)
        identifiers = message.get("source_ids", [])
        source = sources.get(identifiers[0]) if len(identifiers) == 1 else None
        if source is not None and message["role"] in {"user", "assistant"}:
            default_name = context["user"].get("display_name") or context["user"].get("name") or "User" if source["role"] == "user" else context["companion"].get("name") or "Character"
            name = str(source.get("name") or default_name)
            message["content"] = message["content"].replace("\r", "")
            if settings["names_behavior"] == 1:
                message["name"] = _message_name(name)
            elif settings["names_behavior"] == 2:
                message["content"] = f"{name}: {message['content']}" if message["content"] else ""
        result.append(message)
    return result


def _squash_system(messages: list[dict]) -> list[dict]:
    """合并相邻系统说明；转成系统角色的历史仍须能按回合独立裁剪。"""
    def squashable(item):
        return (item["role"] == "system" and not item.get("name") and not item["source_ids"]
                and item.get("source_kind") not in {"history_boundary", "example_boundary"})

    result = []
    for original in messages:
        message = deepcopy(original)
        previous = result[-1] if result else None
        if previous and squashable(message) and squashable(previous):
            previous["content"] += "\n" + message["content"]
            previous["entry_ids"] = list(dict.fromkeys([*previous.get("entry_ids", [previous["entry_id"]]), *message.get("entry_ids", [message["entry_id"]])]))
        else:
            result.append(message)
    return result


def _inject(messages: list[dict], injections: list[dict], primary: str | None, context: dict) -> list[dict]:
    """把 injections 按 primary 真实来源深度插入 messages；context 提供主线，返回副本，歧义抛作者诊断。"""
    # 深度只数主历史的真实消息；旁路引用、说明、其他条目不制造锚点。
    if not injections:
        return messages
    affected = [item["entry_id"] for item in injections]
    if primary is None:
        raise _author_error("DEPTH_REFERENCE_REQUIRED", "深度插入需要选择一个逐条输出的历史条目作为参照，请到当前模式的“深度参照历史”选择。", affected, "history")
    current_id = context["current_input"]["id"] if context["current_input"] else None
    valid_ids = {item["id"] for item in context["history"]}
    if current_id:
        valid_ids.add(current_id)
    anchors, mapping = [], {}
    for index, message in enumerate(messages):
        if message["entry_id"] == primary and message["content"]:
            for identifier in message["source_ids"]:
                if identifier in valid_ids and identifier not in mapping:
                    anchors.append(identifier)
                    mapping[identifier] = index
    # 本轮输入允许在独立条目输出；它仍是参照流的最后一条真实消息。
    current_index = next((index for index, message in enumerate(messages) if message["content"] and current_id in message["source_ids"]), None)
    if current_id not in mapping and current_index is not None:
        anchors.append(current_id)
        mapping[current_id] = current_index
    # 纯宏输入可展开为空：保留其存储和来源，但空消息不占深度，空流在主块位置接收注入。
    empty_index = next((index for index, message in enumerate(messages) if message["entry_id"] == primary and not message["content"]), None)
    if not anchors and empty_index is None:
        raise _author_error("DEPTH_REFERENCE_HAS_NO_SOURCES", "深度参照历史没有输出可追踪来源；请启用该条目，并让逐条历史输出保留 source_ids。", [primary, *affected], "history")
    positioned = {}
    for item in injections:
        depth = item["placement"]["depth"]
        target = max(0, len(anchors) - depth)
        index = empty_index if not anchors else mapping[anchors[-1]] + 1 if target == len(anchors) else mapping[anchors[target]]
        if 0 < target < len(anchors) and mapping[anchors[target - 1]] == mapping[anchors[target]]:
            raise _author_error("DEPTH_INSIDE_MERGED_HISTORY", "深度插入落在合并引用的正文内部；请将参照历史改为逐条对话，或把深度调整到合并块边界。", [primary, item["entry_id"]], "history")
        # 同深度/优先级/角色按照ST合并；反转的是角色消息，组内正文仍保持编排顺序。
        bucket = positioned.setdefault(index, {})
        for message in item["messages"]:
            if message["content"].strip():
                key = (depth, item["placement"]["order"], message["role"])
                bucket.setdefault(key, []).append(message)
    result = list(messages)
    role_order = {"assistant": 0, "user": 1, "system": 2}
    for index in sorted(positioned, reverse=True):
        combined = []
        for key in sorted(positioned[index], key=lambda key: (-key[0], key[1], role_order[key[2]])):
            group = positioned[index][key]
            combined.append({**group[0], "content": "\n".join(item["content"] for item in group).strip(),
                             "source_ids": list(dict.fromkeys(identifier for item in group for identifier in item["source_ids"])),
                             "entry_ids": list(dict.fromkeys(item["entry_id"] for item in group)),
                             "current_input": any(item["current_input"] for item in group)})
        result[index:index] = combined
    return result


def compile_document(document, context, initial, mode, seed, runtime, deadline, check_cancelled):
    """求值document在context/initial下的一次候选，mode/seed 决定本轮随机流；返回消息及变量，不持久化。"""
    profile = document["profiles"][mode]
    settings = document["extensions"].get("st_chat_completion") if mode == "scene" else None
    variables, diagnostics = deepcopy(initial), []
    definitions = {entry["id"]: entry for entry in document["entries"]}
    literal_run = False  # 连续纯文本展开的首步已通过 V8 归一化变量 JSON。

    def run(action: str, payload: dict, stage: str) -> dict:
        """用当前 variables 执行 action/payload，stage 确定随机位置，返回结果并更新变量与诊断。

        连续纯文本的首步保留 V8 的变量转换，后续沿用原文并检查取消。
        """
        nonlocal variables, literal_run
        # 卡指令替换时 original 可能另有正文，沿用该阶段的完整 V8 入参处理。
        text = payload.get("text")
        literal = action == "expand" and _is_literal_text(text)
        if literal_run and literal and context.get("original", text) == text:
            check_cancelled()
            return {"text": text}

        # 每次调用使用相同冻结上下文，但不同阶段的随机流彼此区分。
        entry_id = stage.split(":", 1)[1] if stage.startswith(("entry:", "entry-original:", "ejs:")) else None
        random_stage = stage
        if entry_id is not None:
            origin = definitions[entry_id]["metadata"].get("aigirl_origin_id", entry_id)
            random_stage = stage.split(":", 1)[0] + ":" + origin

        check_cancelled()
        try:
            result = runtime.evaluate(action, {**payload, "context": context, "variables": variables,
                                               "seed": f"{seed}:{random_stage}"}, deadline=deadline,
                                      check_cancelled=check_cancelled)
        except PresetScriptError as error:
            # 模板运行错误回到实际条目和源码行；只补归属，不替换V8给出的具体原因。
            for diagnostic in error.diagnostics:
                diagnostic.setdefault("stage", stage)
                if entry_id is not None:
                    diagnostic.setdefault("entry_id", entry_id)
                    diagnostic.setdefault("entry_ids", [entry_id])
                    diagnostic.setdefault("help_key", "advanced")
            raise
        # 只有完整执行过的纯文本展开才确认当前变量可在下一步直接沿用。
        variables = result["variables"]
        literal_run = literal
        for diagnostic in result.get("diagnostics", []):
            diagnostic = {"stage": stage, **diagnostic}
            if entry_id is not None:
                diagnostic.setdefault("entry_id", entry_id)
                if isinstance(diagnostic.get("offset"), int):
                    diagnostic.setdefault("line", str(payload.get("text", payload.get("template", "")))[:diagnostic["offset"]].count("\n") + 1)
            diagnostics.append(diagnostic)
        return result

    # 人设、作者注和发送正则已在扫描及预算试算前冻结，候选不重复推进它们的变量。
    # 所有条目先按profile顺序执行原生宏，不能按深度排序后再赋值。
    modules = []
    card = context.get("character_card", {})
    prepared = _prepare_entries(document, context, mode, settings)
    for entry in prepared:
        placement = entry["placement"]
        active = placement["enabled"] and (not placement["triggers"] or context.get("trigger", "normal") in placement["triggers"])
        # 卡指令只在显式启用的对应位置替换，original只在本插槽的展开阶段可见。
        source, content, replacement = entry["source"], entry["prepared_content"], entry["card_replacement"]
        if active and replacement and mode == "scene":
            # ST先准备原插槽，再把其结果提供给卡指令的original宏；原正文副作用只执行一次。
            content = run("expand", {"text": content}, f"entry-original:{entry['id']}")["text"]
        context["original"] = content
        expanded = run("expand", {"text": replacement if replacement else content}, f"entry:{entry['id']}")["text"] if active else content
        context.pop("original", None)
        if active and settings is None and source in {"worldInfoBefore", "worldInfoAfter"}:
            expanded = context.get("world_info", {}).get("before" if source == "worldInfoBefore" else "after", "")
        modules.append({**entry, "placement": placement, "expanded": expanded, "status": "sent" if active else "disabled", "message_indices": []})
    # 活跃世界书必须有明确位置，不能静默丢正文却提交计时状态。
    world = context.get("world_info", {})
    active_sources = {module["metadata"].get("aigirl_source") or module["metadata"].get("st_marker") for module in modules if module["status"] != "disabled"}
    for key, marker in (("before", "worldInfoBefore"), ("after", "worldInfoAfter")):
        if world.get(key) and marker not in active_sources:
            raise _author_error("WORLD_INFO_SLOT_MISSING", "当前预设缺少已激活世界书的位置。请到设置→提示词预设，选择当前绑定预设，从更多操作→创建ST兼容副本；审阅并确认创建后，点击“使用当前预设”重新绑定，再预览或发送。", [], "world-info")
    if card.get("use_post_history_instructions") and card.get("post_history_instructions") and not any(module["slot"] == "jailbreak" and (mode == "scene" or module["status"] != "disabled") for module in modules):
        raise _author_error("CARD_INSTRUCTION_SLOT_MISSING", "已启用卡片历史后指令，但预设没有对应插槽，请创建ST兼容副本。", [], "cards")
    if card.get("use_system_prompt") and card.get("system_prompt") and not any(module["slot"] in {"main", "responsibility"} and (mode == "scene" or module["status"] != "disabled") for module in modules):
        raise _author_error("CARD_INSTRUCTION_SLOT_MISSING", "已启用卡片系统指令，但预设没有主指令插槽，请启用主指令或使用ST兼容副本。", [], "cards")
    # ST历史宏按新到旧执行，最终消息仍按时间正序输出。
    for message in reversed(context["history"]):
        message["content"] = run("expand", {"text": message["content"]}, f"history-macro:{message['id']}")["text"]
    ordered, injections = [], []
    # 摘要是合法素材来源，但不进入下方的真实聊天名称索引或历史深度锚点。
    current = context["current_input"]
    history_sources = {item["id"]: item for item in context["history"]}
    if current:
        history_sources[current["id"]] = current
    valid_ids = history_sources.keys() | {item["id"] for item in context["summaries"]}
    current_count = 0
    current_entries = []
    for module in modules:
        if module["status"] == "disabled":
            continue
        source = module["source"]
        if source == "dialogueExamples":
            # 原ST示例解析保持system+name，示例来源不冒充真实消息或当前输入。
            text = "\n".join([*world.get("examples_before", []), context.get("companion", {}).get("mes_example", ""), *world.get("examples_after", [])])
            rendered = run("examples", {"text": text}, f"examples:{module['id']}")
            limit = context.get("example_block_limit")
            blocks = rendered["blocks"] if limit is None else rendered["blocks"][:limit]
            outputs = []
            boundary = run("expand", {"text": settings["new_example_chat_prompt"]}, f"example-boundary:{module['id']}")["text"] if settings is not None and blocks else ""
            for block_index, block in enumerate(blocks):
                if boundary:
                    outputs.append({"role": "system", "content": boundary, "source_ids": [], "source_kind": "example_boundary", "example_block": block_index})
                outputs.extend({**message, "source_ids": [], "source_kind": "example", "example_block": block_index} for message in block)
        elif module["language"] == "ejs":
            rendered = run("render", {"template": module["expanded"], "language": "ejs", "output": module["output"], "skip_macros": True}, f"ejs:{module['id']}")
            if module["output"] == "text" and rendered.get("messages"):
                raise _author_error("OUTPUT_MODE_MISMATCH", "此条目调用了 emit、emitCurrent、emitHistory 或 emitSummaries，输出方式需要选择“消息列表”；当前文字输出会丢失这些消息。", [module["id"]], "advanced")
            if module["output"] == "messages" and rendered.get("text", "").strip():
                raise _author_error("OUTPUT_MODE_MISMATCH", "此条目选择了“消息列表”，却产生了未交给 emit 的正文；请把正文交给 emit，或改为文字输出。", [module["id"]], "advanced")
            outputs = rendered.get("messages", []) if module["output"] == "messages" else [{"role": module["placement"]["role"], "content": rendered["text"], "source_ids": []}]
        else:
            if module["output"] == "messages":
                raise _author_error("OUTPUT_MODE_MISMATCH", "ST 文字条目应选择“文字输出”；需要输出消息列表时，请改用 EJS 和 emit 帮助函数。", [module["id"]], "advanced")
            outputs = [{"role": module["placement"]["role"], "content": module["expanded"], "source_ids": []}]
        # 名称只作用真实聊天来源，边界只属于明确的深度参照历史块。
        if settings is not None and source != "dialogueExamples":
            outputs = _name_history(outputs, context, settings, history_sources)
            if module["id"] == profile["depth_reference_id"]:
                last = next((item for item in reversed(outputs) if item["content"]), None)
                if current and last is not None and last["role"] == "assistant" and settings["send_if_empty"]:
                    # 原生补充消息直接使用保存正文，不执行赋值宏或改变变量。
                    outputs.append({"role": "user", "content": settings["send_if_empty"], "source_ids": [], "source_kind": "empty_user"})
                boundary = run("expand", {"text": settings["new_chat_prompt"]}, f"history-boundary:{module['id']}")["text"]
                if boundary:
                    outputs.insert(0, {"role": "system", "content": boundary, "source_ids": [], "source_kind": "history_boundary"})
        tagged = []
        for output in outputs:
            ids = output.get("source_ids", [])
            if set(ids) - valid_ids:
                raise ValueError(f"条目{module['name']}输出了不存在的历史或摘要来源。")
            is_current = current is not None and current["id"] in ids
            current_count += int(is_current and bool(output.get("content")))
            if is_current and output.get("content"):
                current_entries.append(module["id"])
            if output.get("role") not in {"system", "user", "assistant"} or not isinstance(output.get("content"), str):
                raise ValueError(f"条目{module['name']}输出的消息结构无效。")
            tagged.append({"role": output["role"], "content": output["content"], "source_ids": ids, "entry_id": module["id"], "current_input": is_current,
                           **{key: output[key] for key in ("name", "source_kind", "example_block") if key in output}})
        if current is None and not history_sources and module["id"] == profile["depth_reference_id"]:
            # 无对话时仅保留深度插入位置。占位项在 _inject 后被过滤。
            tagged.append({"entry_id": module["id"], "content": "", "source_ids": []})
        if module["placement"]["position"] == "in_chat":
            injections.append({"entry_id": module["id"], "placement": module["placement"], "messages": tagged})
        else:
            ordered.extend(tagged)
    if current and current["content"] and current_count != 1:
        affected = current_entries or [module["id"] for module in modules if module["status"] != "disabled"]
        raise _author_error("CURRENT_INPUT_DUPLICATED" if current_count else "CURRENT_INPUT_MISSING",
                            f"本轮输入须通过 emitCurrent 或 emitHistory 实际输出一次，当前为 {current_count} 次。请检查相关历史与本轮输入条目，保留一个入口。", affected, "history")
    if (world.get("examples_before") or world.get("examples_after")) and "dialogueExamples" not in active_sources:
        raise _author_error("WORLD_INFO_SLOT_MISSING", "已激活示例位置世界书，但预设没有示例插槽。请到设置→提示词预设，选择当前绑定预设，从更多操作→创建ST兼容副本；审阅并确认创建后，点击“使用当前预设”重新绑定，再预览或发送。", [], "world-info")
    # 世界书深度和作者注共用真实历史锚点；显式关闭作者注时按ST忽略其前后内容。
    extra = list(world.get("depth", []))
    note = context.get("author_note", {})
    if note.get("enabled") and note.get("content"):
        extra.append({"content": "\n".join([*world.get("an_before", []), note["content"], *world.get("an_after", [])]), "depth": note.get("depth", 4), "role": note.get("role", "system")})
    card_note = (context.get("character_card", {}).get("extensions") or {}).get("depth_prompt") or {}
    if card_note.get("prompt"):
        extra.append({"content": card_note["prompt"], "depth": card_note.get("depth", 4), "role": {0: "system", 1: "user", 2: "assistant"}.get(card_note.get("role"), "system")})
    for index, item in enumerate(extra):
        identifier = f"world-depth:{index}"
        injections.append({"entry_id": identifier, "placement": {"depth": item.get("depth", 0), "order": item.get("order", 100)},
                           "messages": [{"role": item.get("role", "system"), "content": item["content"], "source_ids": [], "entry_id": identifier, "current_input": False, "source_kind": "world_info"}]})
        modules.append({"id": identifier, "name": "世界书／角色深度提示", "status": "sent", "message_indices": [], "expanded": item["content"]})
    messages = [item for item in _inject(ordered, injections, profile["depth_reference_id"], context) if item["content"]]
    if settings is not None and settings["squash_system_messages"]:
        messages = _squash_system(messages)
    if not messages and current:
        raise ValueError("预设执行后没有可发送的消息。")
    for index, message in enumerate(messages):
        for entry_id in message.get("entry_ids", [message["entry_id"]]):
            next(module for module in modules if module["id"] == entry_id)["message_indices"].append(index)
    return {"messages": messages, "modules": modules, "variables": variables, "diagnostics": diagnostics, "history_sources": context["history"]}
