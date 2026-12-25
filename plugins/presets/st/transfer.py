"""SillyTavern与本应用共享预设文档之间的显式导入分析和导出。"""

from __future__ import annotations

from copy import deepcopy
import json
import re

from .schemas import PresetInput, STChatCompletionSettings


def import_chat_completion_settings(source: dict) -> dict:
    """从ST原件source（可带data封套）转换八项原生设置，返回固定默认补齐的运行值；无持久副作用。"""
    # 原件封套只在格式边界解释；显式兼容副本与新导入共用同一转换。
    native = source["data"] if isinstance(source.get("data"), dict) and "prompts" in source["data"] else source
    return STChatCompletionSettings.model_validate({key: native[key] for key in STChatCompletionSettings.model_fields if key in native}).model_dump()


SAMPLERS = {"temperature", "top_p", "top_k", "top_a", "min_p", "typical_p", "frequency_penalty", "presence_penalty", "repetition_penalty", "seed", "stop", "reasoning_effort", "verbosity"}
MARKERS = {"charDescription": "{{description}}", "charPersonality": "{{personality}}", "scenario": "{{scenario}}", "personaDescription": "{{persona}}", "dialogueExamples": "{{mesExamples}}", "worldInfoBefore": "", "worldInfoAfter": ""}
MARKER_TEMPLATES = "aigirl_marker_templates"  # 仅本应用恢复的marker高级模板，不宣称ST原生执行。


def _issue(code: str, message: str, *, entry_id: str | None = None, severity: str = "warning") -> dict:
    """用code/message及可选entry_id/severity创建导入诊断，返回字典，不执行文件内容。"""
    # 诊断关联具体字段或条目，导入成功不冒充依赖扩展已经运行。
    return {"code": code, "message": message, "entry_id": entry_id, "severity": severity}


def _regexes(source: dict, issues: list) -> list[dict]:
    """读取source各标准/社区正则来源，向issues追加冲突，返回不重复的规则；不执行脚本。"""
    # 官方位置优先；相同ID的另一来源不同值需要显式报告，绝不重复运行三遍。
    extensions = source.get("extensions") or {}
    candidates = [("extensions.regex_scripts", extensions.get("regex_scripts", []))]
    plugin = extensions.get("SPreset") or {}
    if not isinstance(plugin, dict):
        issues.append(_issue("REGEX_SOURCE_INVALID", "extensions.SPreset 不是对象，未执行其中内容，原值已保留。"))
        plugin = {}
    binding = plugin.get("RegexBinding", {})
    if isinstance(binding, dict):
        candidates.append(("extensions.SPreset.RegexBinding", binding.get("regexes", [])))
    result, identities, signatures = [], {}, set()
    for origin, items in candidates:
        if not isinstance(items, list):
            issues.append(_issue("REGEX_SOURCE_INVALID", f"{origin}不是规则数组，已保留原始信息。"))
            continue
        for rule in items:
            if not isinstance(rule, dict):
                issues.append(_issue("REGEX_RULE_INVALID", f"{origin}含非对象规则。", severity="error"))
                continue
            signature = json.dumps(rule, sort_keys=True, ensure_ascii=False)
            identifier = str(rule.get("id") or rule.get("scriptName") or signature)
            if identifier in identities:
                if signature != identities[identifier]:
                    issues.append(_issue("REGEX_SOURCE_CONFLICT", f"规则{rule.get('scriptName',identifier)}存在不同来源版本；采用官方位置，其他版本保留在原始导入信息中。"))
                continue
            if signature in signatures:
                continue
            identities[identifier] = signature
            signatures.add(signature)
            result.append(deepcopy(rule))
    return result


def analyze_import(original: dict) -> dict:
    """解析 ST 布局并返回预设草稿和导入诊断，不执行模板。"""
    # Prompt Manager包装与完整Chat Completion分别识别，活动顺序来自prompt_order。
    source = original.get("data") if isinstance(original.get("data"), dict) and "prompts" in original["data"] else original
    if not isinstance(source.get("extensions") or {}, dict):
        raise ValueError("ST extensions 须为对象。")
    prompts = source.get("prompts")
    if not isinstance(prompts, list):
        raise ValueError("文件缺少 ST prompts 数组。")
    issues, entries = [], []
    marker_templates = (source.get("extensions") or {}).get(MARKER_TEMPLATES, {})
    if not isinstance(marker_templates, dict):
        issues.append(_issue("MARKER_TEMPLATE_INVALID", "本应用marker模板扩展须为对象；已保留原始信息，未擅自执行。", severity="error"))
        marker_templates = {}
    for index, prompt in enumerate(prompts):
        if not isinstance(prompt, dict):
            raise ValueError("ST prompts条目须为对象。")
        identifier = str(prompt.get("identifier") or f"imported-{index}")
        content = str(prompt.get("content") or "")
        marker = bool(prompt.get("marker"))
        language, output = "st", "text"
        if "<%" in content:
            # ST原生并不执行EJS，语法片段也可能只是普通例文，不能据此授予执行。
            issues.append(_issue("EJS_REQUIRES_OPT_IN", "检测到疑似EJS或插件模板，原文按ST文字保留；确认需要后可在条目内容语法中明确选择EJS。", entry_id=identifier))
        if marker and identifier == "chatHistory":
            content, language, output = "<% emitHistory(); %>", "ejs", "messages"
        elif marker and identifier in MARKERS:
            content = MARKERS[identifier]
        elif marker and not content:
            issues.append(_issue("UNAVAILABLE_MARKER", f"{identifier}依赖当前产品尚未提供的资料，保留为空并报告。", entry_id=identifier))
        if marker and identifier in marker_templates:
            # ST仍按原生marker运行；只有本应用重导入时恢复这份明确标注的自定义模板。
            custom = marker_templates[identifier]
            if not isinstance(custom, dict) or custom.get("language") not in {"st", "ejs"} or custom.get("output") not in {"text", "messages"} or not isinstance(custom.get("content"), str):
                issues.append(_issue("MARKER_TEMPLATE_INVALID", "marker模板扩展结构无效，未覆盖原生映射。", entry_id=identifier, severity="error"))
            else:
                content, language, output = custom["content"], custom["language"], custom["output"]
                issues.append(_issue("MARKER_TEMPLATE_RESTORED", "已恢复本应用高级模板；ST原生marker本身不会执行此扩展。", entry_id=identifier, severity="info"))
        if language == "ejs" and identifier != "chatHistory":
            issues.append(_issue("EJS_HELPERS_REQUIRE_REVIEW", "已识别EJS语法；社区插件专用helper和渲染钩子需逐项检查。", entry_id=identifier))
        entries.append({"id": identifier, "name": str(prompt.get("name") or identifier), "language": language, "output": output,
                        "content": content, "metadata": {"st_prompt": deepcopy(prompt), "st_marker": identifier if marker else None}})
    definitions = {entry["id"]: entry for entry in entries}
    orders = source.get("prompt_order", [])
    layouts = orders if isinstance(orders, list) else []
    layout = next((item for item in layouts if isinstance(item, dict) and item.get("character_id") == 100001), next((item for item in layouts if isinstance(item, dict)), {}))
    order = layout.get("order", [])
    if not isinstance(order, list):
        raise ValueError("ST活动编排order须为数组。")
    if not layouts:
        issues.append(_issue("ORDER_MISSING", "文件缺少prompt_order；保留定义但不擅自按prompts数组启用。"))
    references = []
    for item in order:
        if not isinstance(item, dict):
            raise ValueError("ST 活动编排 order 的每一项须为对象。")
        identifier = str(item.get("identifier", ""))
        if identifier not in definitions:
            issues.append(_issue("MISSING_PROMPT", "活动编排引用的条目不存在，未伪造正文。", entry_id=identifier, severity="error"))
            continue
        prompt = definitions[identifier]["metadata"]["st_prompt"]
        role = prompt.get("role", "system") or ("system" if prompt.get("marker") else "")
        if role not in {"system", "user", "assistant"}:
            raise ValueError(f"{identifier}消息角色无效。")
        triggers = prompt.get("injection_trigger") or []
        if isinstance(triggers, list):
            unsupported = [trigger for trigger in triggers if trigger not in ("normal", "regenerate", "event")]
            if unsupported:
                issues.append(_issue("UNSUPPORTED_GENERATION_TRIGGER", "已保留触发类型" + "、".join(map(str, unsupported)) + "；本应用目前只产生normal/regenerate事件。", entry_id=identifier))
        references.append({"id": identifier, "enabled": bool(item.get("enabled", True)), "role": role,
                           "position": "in_chat" if prompt.get("injection_position", 0) == 1 else "relative",
                           "depth": prompt.get("injection_depth", 4), "order": prompt.get("injection_order", 100),
                           "triggers": triggers})
    # 原版会隐式追加未编排的非空资料，本应用保存显式布局；导入时说明差异供作者审阅。
    ordered_ids = {reference["id"] for reference in references}
    missing_sources = [key for key in ("charDescription", "charPersonality", "scenario", "worldInfoBefore", "worldInfoAfter", "personaDescription") if key not in ordered_ids]
    if missing_sources:
        issues.append(_issue("IMPLICIT_NATIVE_SOURCE_NOT_PLACED", "缺少显式资料插槽：" + "、".join(missing_sources) + "。ST可能在末尾追加对应非空资料；本应用使用保存的显式编排，请审阅ST兼容副本并补齐所需资料位置。"))
    for entry in entries:
        if entry["metadata"]["st_prompt"].get("system_prompt") is True and entry["id"] not in {*MARKERS, "chatHistory", "main", "nsfw", "jailbreak"}:
            issues.append(_issue("RESERVED_SYSTEM_PROMPT_METADATA", "此自定义条目带ST保留的system_prompt=true；ST可能忽略它，本应用将其作为普通条目，请审阅正文及启用状态。", entry_id=entry["id"]))
    generation = {key: deepcopy(source[key]) for key in SAMPLERS if key in source and source[key] is not None}
    # ST seed=-1表示不指定，而不是强制发送一个不合法负种子；原值仍在原始信息中。
    if generation.get("seed") == -1:
        generation.pop("seed")
    output_tokens = source.get("openai_max_tokens")
    if output_tokens is not None:
        generation["max_output_tokens"] = output_tokens
    context_tokens = source.get("openai_max_context")
    budget = None
    if isinstance(context_tokens, int) and isinstance(output_tokens, int):
        budget = context_tokens - output_tokens
        if budget <= 0:
            raise ValueError("ST总上下文须大于明确的输出预留。")
        issues.append(_issue("CONTEXT_BUDGET_MAPPED", f"总上下文{context_tokens}减输出预留{output_tokens}，输入预算为{budget}；保留两个原值。"))
    elif context_tokens is not None:
        issues.append(_issue("CONTEXT_RESERVE_UNKNOWN", "已保留总上下文；未指定输出预留，未猜测输入预算。"))
    for key in ("stream_openai", "n", "function_calling", "request_images", "enable_web_search"):
        value = source.get(key)
        if value and not (key == "n" and value == 1):
            issues.append(_issue("PRODUCT_FEATURE_NOT_EXECUTED", f"{key}已保留；本产品当前文本非流式单回复流程不执行此选项。"))
    for key in (source.get("extensions") or {}):
        if key not in {"regex_scripts", MARKER_TEMPLATES}:
            issues.append(_issue("EXTENSION_PRESERVED", f"扩展{key}已保留；仅执行已明确映射的功能。"))
    profile = {"entries": references, "generation": generation, "max_input_tokens": budget, "max_context_tokens": context_tokens,
               "depth_reference_id": "chatHistory" if "chatHistory" in [item["id"] for item in references] else None}
    document = {"schema_version": 2, "name": str(source.get("name") or "导入的ST预设"), "entries": entries,
                "profiles": {"wechat": deepcopy(profile), "scene": deepcopy(profile)}, "regex_scripts": _regexes(source, issues),
                "variables": {"local": {}, "global": {}}, "extensions": {"st_source": original, "st_baseline": "1.19.0", "import_issues": issues,
                    "st_chat_completion": import_chat_completion_settings(source)}}
    validated = PresetInput.model_validate(document).model_dump()
    return {"preset": validated, "issues": issues}


def export_document(document: dict, mode: str) -> dict:
    """从已校验的预设中导出所选 ST 布局，保留原始扩展和导出诊断。"""
    profile = document["profiles"][mode]
    source = deepcopy(document["extensions"].get("st_source") or {})
    result = source.get("data") if isinstance(source.get("data"), dict) and "prompts" in source["data"] else source
    prompts, report, marker_templates = [], [], {}
    if profile.get("model_route") is not None:
        report.append({"message": "ST格式不能表达本应用的预设模式模型选择；原生格式可完整保留。"})
    if any("aigirl_origin_id" in entry["metadata"] or "aigirl_slot" in entry["metadata"] for entry in document["entries"]):
        report.append({"message": "ST格式不能表达转换副本的原随机身份和卡槽语义；请使用原生格式完整保留。"})
    references = {entry["id"]: entry for entry in profile["entries"]}
    for entry in document["entries"]:
        prompt = deepcopy(entry["metadata"].get("st_prompt") or {})
        placement = references.get(entry["id"], {})
        marker = entry["metadata"].get("st_marker")
        if marker:
            # ST marker会忽略普通content，自定义源码必须单独保存并明确列入差异报告。
            original_content = str(prompt.get("content") or "")
            expected = {"language": "ejs", "output": "messages", "content": "<% emitHistory(); %>"} if marker == "chatHistory" else {
                "language": "st", "output": "text", "content": MARKERS.get(marker, original_content)}
            custom = {key: entry[key] for key in ("language", "output", "content")}
            if custom != expected:
                marker_templates[entry["id"]] = deepcopy(custom)
                report.append({"entry_id": entry["id"], "message": "此marker已有自定义模板，ST原生不会执行它；源码保存在extensions.aigirl_marker_templates，本应用重导入可恢复。"})
        prompt.update(identifier=entry["id"], name=entry["name"], content="" if marker else entry["content"],
                      role=placement.get("role", prompt.get("role", "system")), marker=bool(marker),
                      injection_position=1 if placement.get("position") == "in_chat" else 0,
                      injection_depth=placement.get("depth", 0), injection_order=placement.get("order", 100), injection_trigger=placement.get("triggers", []))
        if entry["language"] == "ejs" and marker != "chatHistory":
            report.append({"entry_id": entry["id"], "message": "此条使用本应用EJS上下文/helper，ST需要相应扩展与适配。"})
        # 摘要数组属于本应用的伴侣运行素材；导出源码不代表ST拥有该素材或助手。
        if entry["language"] == "ejs" and re.search(r"\b(?:summaries|emitSummaries)\b", entry["content"]):
            report.append({"entry_id": entry["id"], "code": "SUMMARY_RUNTIME_REQUIRED", "message": "此条依赖本应用的 summaries[] 批次摘要素材或 emitSummaries 助手；ST需相应数据来源及模板适配，文件不含伴侣摘要正文。"})
        prompts.append(prompt)
    result.update(prompts=prompts, prompt_order=[{"character_id": 100001, "order": [{"identifier": item["id"], "enabled": item["enabled"]} for item in profile["entries"]]}])
    # 从原始ST文件重建当前采样设置，用户清空的字段不能在导出时复活。
    for key in SAMPLERS | {"openai_max_tokens", "max_tokens", "max_completion_tokens"}:
        result.pop(key, None)
    for key, value in profile["generation"].items():
        result["openai_max_tokens" if key == "max_output_tokens" else key] = deepcopy(value)
    # 当前运行值覆盖导入原件；用户清空的模板也必须完整导出，不能被旧值补回。
    settings = document["extensions"].get("st_chat_completion")
    if settings is not None:
        result.update(deepcopy(settings))
        if mode == "wechat":
            report.append({"message": "ST文件携带情境原生编排设置；微信实际编排由本应用完整格式保留。"})
    if profile["max_context_tokens"] is not None:
        result["openai_max_context"] = profile["max_context_tokens"]
    elif profile["max_input_tokens"] is not None and profile["generation"].get("max_output_tokens") is not None:
        result["openai_max_context"] = profile["max_input_tokens"] + profile["generation"]["max_output_tokens"]
    else:
        result.pop("openai_max_context", None)
    extensions = result.setdefault("extensions", {})
    extensions.pop("aigirl_draft_export", None)
    # 每次从当前定义重建，删除或还原的旧模板不能从st_source扩展复活。
    extensions.pop(MARKER_TEMPLATES, None)
    if marker_templates:
        extensions[MARKER_TEMPLATES] = marker_templates
    extensions.update(regex_scripts=document["regex_scripts"], aigirl_export_report={"mode": mode, "issues": report, "format": "single-profile"})
    return source
