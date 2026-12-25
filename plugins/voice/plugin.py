from base64 import b64encode
from contextlib import contextmanager
import json
import os
from pathlib import Path
from threading import Lock
from time import monotonic
from tomllib import load
from uuid import uuid4

from langchain_core.tools import StructuredTool, ToolException
from pydantic import ConfigDict, Field, PositiveFloat, PositiveInt, TypeAdapter, create_model

from harness_host.sdk import PluginError, Registrar

from . import cloud
from .profiles import TTS, local_profile, validate_options
from .library import FORMATS, Voice, VoiceLibrary, reference_wav
from .recognition import SenseVoice
from .resources import ModelDirectory
from .synthesis import CosyVoice, QwenTTS


def decode_selection(value):
    if isinstance(value, str):
        return {"model": "auto", "voice": value, "options": {}}
    return value


class VoicePlugin:
    def __init__(self, config, worker):
        self.worker = worker
        self.config = config
        self.init_lock = Lock()
        self.engine_lock = Lock()
        self.library = None
        self.external = os.environ.get("HARNESS_VOICE_RESOURCES")
        if self.external:
            self._bind(Path(self.external).resolve())
        count = TypeAdapter(PositiveInt).validate_python
        self.reference = {key: count(config["reference"][key]) for key in ("max_bytes", "min_seconds", "max_seconds")}
        self.preview_text = config["audition"]["text"]
        self.max_text = count(config["max_text_chars"])
        self.last_audition = None
        self.arguments = create_model(
            "VoiceArguments", __config__=ConfigDict(extra="forbid", str_strip_whitespace=True),
            text=(str, Field(min_length=1, max_length=self.max_text)),
            delivery=(str, Field(default="", max_length=count(config["max_delivery_chars"]))),
        )

    def _bind(self, root: Path):
        asr, tts = self.config["asr"], self.config["tts"]
        override = root / "paths.toml"
        if override.is_file():
            with override.open("rb") as file:
                paths = load(file)
            allowed = {"python", "source", "qwen_python"}
            if set(paths) - allowed or any(not isinstance(p, str) or not p.strip() for p in paths.values()):
                raise ValueError("paths.toml 仅支持 python、source 和 qwen_python 路径")
            tts = {**tts, **paths}
        legacy = root / "models/speech" if self.external else None

        def models(section):
            return ModelDirectory(root / section["directory"], section["model"], legacy)

        source = root / tts["source"]
        count = TypeAdapter(PositiveInt).validate_python
        timeout = TypeAdapter(PositiveFloat).validate_python(tts["timeout_seconds"])
        self.asr = SenseVoice(models(asr), count(asr["threads"]), count(asr["max_seconds"]),
                              self.worker, TypeAdapter(PositiveFloat).validate_python(asr["timeout_seconds"]),
                              count(asr["segment_seconds"]))
        self.tts = CosyVoice(root / tts["python"], source, models(tts), count(tts["threads"]), timeout)
        self.qwen = QwenTTS(root / tts["qwen_python"], self.tts.models, self.tts.threads, timeout)

        def definitions(section):
            return {name: Voice.model_validate({**voice, "audio": root / voice["audio"]})
                    for name, voice in self.config.get(section, {}).items()}

        self.library = VoiceLibrary(definitions("voices"), definitions("legacy"))

    def bind(self, context):
        # 插件注册时没有实例路径，首次收到宿主上下文时才能绑定私有资源。
        with self.init_lock:
            if self.library is None:
                self._bind(context.storage.data_dir / self.config["resource_root"])

    def close(self):
        if self.library is not None:
            for worker in self._speech_workers().values():
                worker.close()

    def selection(self, context):
        return decode_selection(context.storage.get(f"voice:{context.session_id}")) if context.session_id else None

    def _speech_workers(self):
        return {"cosyvoice": self.tts, "qwen": self.qwen}

    def models(self, kind):
        if kind == "asr":
            return self.asr.models.scan(kind)
        runtimes = {key: worker.requirements for key, worker in self._speech_workers().items()}
        return self.tts.models.scan(kind, {key: runtimes[spec.runtime] for key, spec in TTS.items()
                                           if spec.runtime != "audio"})

    def model(self, kind, identifier):
        if identifier.startswith("cloud:"):
            row = cloud.profile(identifier, kind)
            item = None
        else:
            item = next((m for m in self.models(kind) if m.id == identifier), None)
            if item is None:
                raise PluginError("voice_model_missing", "指定的本机模型已移走，请重新检查", 409)
            row = local_profile(item, self.config)
        if issue := row["issue"]:
            raise PluginError(issue["code"], issue["reason"], 503)
        return row, item

    def page(self, context):
        self.bind(context)
        candidates = {kind: self.models(kind) for kind in ("asr", "tts")}
        asr = self.asr.models.automatic("asr", candidates["asr"])
        tts = self.tts.models.automatic("tts", candidates["tts"], self.tts.requirements)
        sample = self.last_audition
        catalog = {}
        models = {"asr": asr.page(), "tts": tts.page()}
        for kind, auto in (("asr", asr), ("tts", tts)):
            local = candidates[kind]
            automatic = {"id": "auto", "engine": "auto", "model": auto.selected.name if auto.selected else "",
                         "title": "本机自动" if kind == "asr" else "CosyVoice 3 自动",
                         "issue": auto.issue, "fields": [], "reference": kind == "tts"}
            catalog[kind] = [automatic, *(local_profile(m, self.config) for m in local), *cloud.catalog(kind)]
            models[kind]["candidates"] = [m.path.name for m in local if not m.meta.get("incomplete")]

        storage = context.storage
        cloud_keys = [row["id"] for row in catalog["asr"] if row["id"].startswith("cloud:")]
        keys = ["recognition", *cloud_keys]
        voice_key = f"voice:{context.session_id}" if context.session_id else None
        if voice_key:
            keys.append(voice_key)
        settings = storage.get_many(keys)
        choice = decode_selection(settings[voice_key]) if voice_key else None
        recognition = settings["recognition"] or {"model": "auto", "options": {}}
        cloud_asr = {key: settings[key] or {} for key in cloud_keys}
        for kind, active in (("asr", recognition), ("tts", choice)):
            if active and active["model"] != "auto" and not active["model"].startswith("cloud:"):
                match = next((m for m in candidates[kind] if m.id == active["model"]), None)
                models[kind].update(selected=match.path.name if match else None,
                                    path=str(match.path) if match else None,
                                    issue=match.issue if match else {"code": "voice_model_missing",
                                                                    "reason": "已选模型不存在，请重新检查"})
        return {"selected": choice["voice"] if choice else None,
                "voices": self.library.choices(storage.data_dir), "synthesis_issue": tts.issue,
                "models": models, "catalog": catalog, "recognition": recognition, "cloud_recognition": cloud_asr,
                "synthesis": {k: v for k, v in choice.items() if k != "revision"} if choice else None,
                "reference": {**self.reference, "formats": list(FORMATS)}, "max_text_chars": self.max_text,
                "preview_text": self.preview_text,
                "audition": {k: v for k, v in sample.items() if k != "wav"} if sample else None}

    def save_recognition(self, context, arguments):
        self.bind(context)
        identifier = arguments["model"]
        fields = [] if identifier == "auto" else self.model("asr", identifier)[0]["fields"]
        options = validate_options(fields, arguments.get("options", {}))
        if identifier.startswith("cloud:"):
            cloud.validate_options(identifier.split(":", 1)[1], "asr", options)
            context.storage.set(identifier, options)
        else:
            context.storage.set("recognition", {"model": identifier, "options": options})
        return {"model": identifier}

    def read_sample(self, context, key):
        sample = self.last_audition
        if sample and sample["id"] == key:
            return {"wav": sample["wav"]}
        raise PluginError("audition_missing", "试听已被替换或已过期", 404)

    def require_voice(self, context, name):
        voice = self.library.find(context.storage.data_dir, name)
        if voice is None:
            raise PluginError("voice_missing", "音色不存在，请重新选择", 404)
        if not voice.audio.is_file():
            raise PluginError("voice_reference_missing", "所选音色的参考录音缺失", 503)
        return voice

    def resolve(self, context, settings):
        identifier = settings.get("model", "auto")
        name = settings["voice"]
        if identifier == "auto":
            validate_options([], settings.get("options", {}))
            return self.require_voice(context, name), None, {}
        row, item = self.model("tts", identifier)
        voice = self.require_voice(context, name) if row.get("reference") else None
        if voice is None and name is not None:
            raise PluginError("voice_input_invalid", "该引擎不接受参考录音，请选择预置音色", 422)
        options = validate_options(row["fields"], settings.get("options", {}))
        if item is None:
            if settings.get("target") != row["target"]:
                raise PluginError("cloud_target_changed", "合成服务目标有变化，请重新选择", 409)
            cloud.validate_options(row["engine"], "tts", options)
        return voice, item, options

    def settings(self, context, arguments):
        identifier = arguments.get("model", "auto")
        if identifier.startswith("cloud:") and arguments.get("confirmed") is not True:
            raise PluginError("voice_confirmation_required", "请确认云端合成的目标和费用", 409)
        voice, item, options = self.resolve(context, arguments)
        settings = {"model": identifier, "voice": arguments["voice"], "options": options}
        if identifier.startswith("cloud:"):
            settings["target"] = arguments["target"]
        return settings, voice, item

    def select(self, context, arguments):
        self.bind(context)
        name = arguments["voice"]
        selection = None
        if name is not None or arguments.get("model", "auto") != "auto":
            selection, _, _ = self.settings(context, arguments)
            selection["revision"] = uuid4().hex
        context.storage.set(f"voice:{context.session_id}", selection)
        return {"selected": name, "voices": self.library.choices(context.storage.data_dir)}

    def clone(self, context, arguments):
        self.bind(context)
        title = arguments["title"].strip()
        transcript = arguments.get("transcript", "").strip()
        if not title or "<|" in transcript:
            raise PluginError("voice_input_invalid", "请检查音色名称和录音原文", 422)
        audio = reference_wav(arguments["audio"], self.reference, self.asr, context.check_cancelled)
        if not transcript:
            transcript = self.transcribe(context, audio, "audio/wav")
        context.check_cancelled()
        name = self.library.add(context.storage.data_dir, title, transcript, audio)
        return {"voice": name, "title": title}

    def synthesize(self, context, settings, voice, item, text, delivery, kind):
        identifier, options = settings["model"], settings["options"].copy()
        check = context.check_cancelled
        check()
        remote = cloud.profile(identifier, "tts") if identifier.startswith("cloud:") else None
        if delivery and identifier != "auto":
            row = remote or local_profile(item, self.config)
            if any(field["key"] == "delivery" for field in row["fields"]):
                if item and item.meta.get("variant") == "voice_design":
                    delivery = options["delivery"] + "。" + delivery
                options["delivery"] = delivery
        if identifier != "auto":
            delivery = options.get("delivery", "")
        if remote:
            def authorize():
                check()
                if kind == "synthesis" and self.selection(context) != settings:
                    raise PluginError("voice_selection_changed", "伴侣的语音设置已更改，请重新准备", 409)
            with remote_call(context, kind, remote, authorize) as started:
                return cloud.synthesize(remote["engine"], text, options, started, check,
                                        self.config["cloud"], target=settings["target"])

        def started():
            model = self.tts.model.name if item is None else item.path.name
            record_call(context, kind, model, voice=settings["voice"])

        with self.engine_lock:
            check()
            runtime = TTS[item.engine if item is not None else "cosyvoice3"].runtime
            workers = self._speech_workers()
            for key, worker in workers.items():
                if key != runtime:
                    worker.close()
            if runtime == "audio":
                return self.asr.synthesize(item, options, text, voice, self.tts.threads, started, check, self.tts.timeout)
            cache = context.storage.cache_dir
            if item is None:
                return self.tts.synthesize(text, delivery, voice, cache, started, check)
            return workers[runtime].synthesize(text, delivery, voice, cache, started, check, item=item, options=options)

    def audition(self, context, arguments):
        self.bind(context)
        text = arguments["text"].strip()
        if not text or "<|" in text:
            raise PluginError("voice_input_invalid", "请输入要试听的原话", 422)
        settings, voice, item = self.settings(context, arguments)
        audio = self.synthesize(context, settings, voice, item, text, "", "audition")
        context.check_cancelled()
        self.last_audition = {**settings, "id": context.operation_id, "text": text,
                              "wav": b64encode(audio).decode("ascii")}
        return {"audition_id": context.operation_id, "voice": settings["voice"]}

    def available(self, context):
        if context.mode != "interactive_tool_selection":
            return False
        self.bind(context)
        settings = self.selection(context)
        if not settings:
            return {"code": "voice_missing", "reason": "当前伴侣未选择可用音色"}
        try:
            self.resolve(context, settings)
        except PluginError as error:
            return {"code": error.code, "reason": str(error)}
        if context.trigger == "event" and settings["model"].startswith("cloud:"):
            context.declare_external(settings["target"])
        return (self.tts.detect().issue or True) if settings["model"] == "auto" else True

    def transcribe(self, context, audio, mime):
        self.bind(context)
        start = monotonic()
        selected = context.storage.get("recognition")
        extra = {}
        if selected and selected["model"] != "auto":
            row, item = self.model("asr", selected["model"])
            extra = {"item": item, "options": validate_options(row["fields"], selected["options"])}

        def started():
            record_call(context, "transcription", self.asr.directory.name)

        text = self.asr.transcribe(audio, mime, started, context.check_cancelled, **extra)
        context.event("transcription_completed",
                      {"model": self.asr.directory.name, "chars": len(text), "duration_ms": round((monotonic() - start) * 1000)})
        return text

    def cloud_handler(self, profile):
        def transcribe(context, audio, mime):
            self.bind(context)
            check = context.check_cancelled
            options = validate_options(profile["fields"], context.storage.get(profile["id"]) or {})
            wav = self.asr.cloud_wav(audio, mime, check)
            with remote_call(context, "transcription", profile, check) as started:
                text = cloud.transcribe(profile["engine"], wav, options, started, check, self.config["cloud"],
                                        target=profile["target"])
            context.event("transcription_completed", {"model": profile["model"], "chars": len(text)})
            return text
        return transcribe

    def tool(self, context, description):
        self.bind(context)
        settings = self.selection(context)
        name = settings["voice"] if settings else None

        def prepare(text: str, delivery: str = ""):
            limits = context.turn.limits["steps"]
            if limits["used"] >= limits["max"]:
                raise ToolException('{"code":"voice_step_limit","detail":"本轮没有发送语音所需的后续模型步骤"}')
            started = monotonic()
            try:
                if not settings:
                    raise PluginError("voice_missing", "当前伴侣尚未启用音色", 409)
                if self.selection(context) != settings:
                    raise PluginError("voice_selection_changed", "伴侣的语音设置已更改，请重新准备", 409)
                if "<|" in text or "<|" in delivery:
                    raise PluginError("voice_control_marker", "请提供原话和简短语气", 422)
                voice, item, _ = self.resolve(context, settings)
                audio = self.synthesize(context, settings, voice, item, text, delivery, "synthesis")
                context.check_cancelled()
                part = context.media_from_bytes("audio", text, "audio/wav", audio)
            except (PluginError, OSError, ValueError) as error:
                code = getattr(error, "code", "tts_failed")
                detail = str(error) if isinstance(error, PluginError) else "本地语音合成失败"
                context.event("synthesis_failed", {"code": code, "voice": name,
                              "duration_ms": round((monotonic() - started) * 1000)})
                raise ToolException(json.dumps({"code": code, "detail": detail}, ensure_ascii=False)) from error
            context.event("synthesis_completed", {"voice": name, "bytes": len(audio),
                          "duration_ms": round((monotonic() - started) * 1000)})
            return "语音已准备，请选择是否发送。", [part]

        return StructuredTool.from_function(prepare, name="prepare", description=description,
                                            args_schema=self.arguments, response_format="content_and_artifact",
                                            handle_tool_error=True, handle_validation_error=True)


@contextmanager
def remote_call(context, kind, row, authorize):
    call = uuid4().hex
    counts = {}
    sent = False
    start = monotonic()

    def started():
        nonlocal sent
        authorize()
        if context.trigger == "event":
            context.authorize_external(row["target"], call)
        context.event("speech_inference_started", {"call_id": call, "kind": kind, "model": row["model"],
                                                     "target": row["target"], "provider": row["engine"]})
        sent = True
        return counts

    success = False
    try:
        yield started
        success = True
    finally:
        if sent:
            context.report_usage(call, kind="external", cost_usd=None, input_tokens=counts.get("input_tokens"),
                                 output_tokens=counts.get("output_tokens"))
            context.event("speech_inference_finished", {"call_id": call, "success": success, **counts,
                                                       "duration_ms": round((monotonic() - start) * 1000)})


def record_call(context, kind, model, **details):
    call = uuid4().hex
    context.report_usage(call, kind="external", cost_usd="0")
    context.event("speech_inference_started", {"call_id": call, "kind": kind, "model": model, **details})


def activate(registry: Registrar):
    root = Path(__file__).parent
    with (root / "config.toml").open("rb") as file:
        plugin = VoicePlugin(load(file), registry.python_worker("audio"))
    description = (root / "prompts" / "prepare.md").read_text(encoding="utf-8-sig").strip()
    registry.on_dispose(plugin.close)
    registry.transcriber("sensevoice", "本机转写", plugin.transcribe)
    for row in cloud.catalog("asr"):
        if not row["issue"]:
            registry.transcriber(row["engine"], row["title"] + " · 云端", plugin.cloud_handler(row),
                                 upload_target=row["target"])
    registry.tool("prepare", lambda context: plugin.tool(context, description), description=description,
                  interactive=True, event=True, produces_media=True, available=plugin.available, args_schema=plugin.arguments, title="准备语音",
                  definition_mode="declared", requires_tools={"interactive": ["send_media"]})
    registry.page_data(plugin.page, resource=plugin.read_sample)
    model = {"type": "string", "minLength": 1, "maxLength": 128}
    options = {"type": "object", "maxProperties": 20}
    synthesis = {"voice": {"type": ["string", "null"]}, "model": model, "options": options,
                 "target": {"type": "string", "maxLength": 255}, "confirmed": {"type": "boolean"}}
    registry.command("recognition", "global", plugin.save_recognition, input_schema={
        "type": "object", "required": ["model"], "additionalProperties": False,
        "properties": {"model": model, "options": options},
    })
    registry.command("select", "session", plugin.select, input_schema={
        "type": "object", "required": ["voice"], "additionalProperties": False,
        "properties": synthesis,
    })
    registry.command("clone", "global", plugin.clone, input_schema={
        "type": "object", "required": ["title", "format", "audio"], "additionalProperties": False,
        "properties": {"title": {"type": "string", "minLength": 1, "maxLength": 80},
                       "format": {"enum": list(FORMATS)}, "audio": {"type": "string", "minLength": 1},
                       "transcript": {"type": "string", "maxLength": 2000}},
    })
    registry.command("audition", "global", plugin.audition, input_schema={
        "type": "object", "required": ["voice", "text"], "additionalProperties": False,
        "properties": {**synthesis, "text": {"type": "string", "minLength": 1, "maxLength": plugin.max_text}},
    })
