"""模型自己的可调项，同时供插件表单和服务端参数校验使用。"""
from collections.abc import Callable
from dataclasses import dataclass
import math
from typing import Literal

from harness_host.sdk import PluginError

from .layouts import ModelFiles


def number(key, label, low, high, default, step=1):
    return dict(key=key, label=label, type="number", min=low, max=high, step=step, default=default)


def choice(key, label, options):
    return dict(key=key, label=label, type="select", default=options[0],
                options=[{"value": value, "label": value or "自动"} for value in options])


def _speed():
    return number("speed", "语速倍率", 0.5, 2, 1, 0.05)


def _style(config):
    return dict(key="delivery", label="默认语气指令", type="text", maxlength=config["max_delivery_chars"], default="")


def _whisper(meta, config):
    languages = ["en"] if meta.get("english") else [
        "", "zh", "en", "ja", "ko", "fr", "es", "de", "ru", "it", "pt", "vi", "th", "ar"]
    return [choice("language", "语言", languages)]


def _cosyvoice(meta, config):
    return [_speed(), _style(config)]


def _qwen_tts(meta, config):
    fields = [choice("language", "语言", ["Auto", "Chinese", "English", "Japanese", "Korean", "German",
                                         "French", "Russian", "Portuguese", "Spanish", "Italian"])]
    if meta.get("variant") == "custom_voice":
        fields.append(choice("speaker", "预置声音", meta["speakers"]))
        if meta["size"] == "1b7":
            fields.append(_style(config))
    elif meta.get("variant") == "voice_design":
        fields.append({**_style(config), "label": "音色与风格描述", "required": True, "maxlength": config["max_text_chars"]})
    return fields


def _zipvoice(meta, config):
    return [_speed(), number("num_steps", "采样步数", 1, 64, config["tts"]["zipvoice_steps"]),
            number("guidance_scale", "引导强度", 0.1, 10, 1, 0.1)]


def _speakers(meta, config):
    return [number("speaker", "说话人编号（从 0 开始）", 0, 65535, 0),
            _speed(), number("silence_scale", "句间停顿倍率", 0, 3, 1, 0.05)]


def _vits(meta, config):
    fields = [*_speakers(meta, config), number("noise_scale", "发音变化", 0, 2, 0.667, 0.001),
              number("noise_scale_w", "节奏变化", 0, 2, 0.8, 0.01)]
    if meta.get("num_emotions"):
        fields.append(number("emotion_id", "情绪编号", 0, meta["num_emotions"] - 1, 0))
    return fields


@dataclass(frozen=True)
class LocalEngine:
    title: str
    layout: Callable[[ModelFiles], dict[str, str]]
    fields: Callable[[dict, dict], list[dict]] | None = None
    runtime: Literal["audio", "cosyvoice", "qwen"] = "audio"
    reference: bool | Callable[[dict], bool] = False

    def needs_reference(self, meta):
        return self.reference(meta) if callable(self.reference) else self.reference


def _itn():
    return dict(key="itn", label="数字等文本规范化", type="checkbox", default=True)


def _hotwords():
    return dict(key="hotwords", label="热词（英文逗号分隔）", type="text", maxlength=100, default="")


ASR = {
    "sensevoice": LocalEngine("SenseVoice", ModelFiles.single_asr, lambda *_: [
        choice("language", "语言", ["auto", "zh", "en", "ja", "ko", "yue"]), _itn()]),
    "whisper": LocalEngine("Whisper", ModelFiles.whisper, _whisper),
    "paraformer": LocalEngine("Paraformer", ModelFiles.single_asr),
    "zipformer": LocalEngine("Zipformer Transducer", ModelFiles.zipformer),
    "zipformer_ctc": LocalEngine("Zipformer CTC", ModelFiles.single_asr),
    "qwen3_asr": LocalEngine("Qwen3-ASR", ModelFiles.qwen3_asr, lambda *_: [_hotwords()]),
    "funasr_nano": LocalEngine("FunASR Nano", ModelFiles.funasr_nano, lambda *_: [
        choice("language", "语言", ["", "中文", "英文", "日文"]), _itn(), _hotwords()]),
}
TTS = {
    "cosyvoice3": LocalEngine("CosyVoice 3", ModelFiles.cosyvoice3, _cosyvoice, runtime="cosyvoice", reference=True),
    "cosyvoice2": LocalEngine("CosyVoice 2", ModelFiles.cosyvoice2, _cosyvoice, runtime="cosyvoice", reference=True),
    "zipvoice": LocalEngine("ZipVoice", ModelFiles.zipvoice, _zipvoice, reference=True),
    "vits": LocalEngine("VITS", ModelFiles.vits, _vits),
    "piper": LocalEngine("Piper", ModelFiles.piper, _vits),
    "kokoro": LocalEngine("Kokoro", ModelFiles.kokoro, _speakers),
    "kitten": LocalEngine("Kitten", ModelFiles.speaker_bank, _speakers),
    "qwen3_tts": LocalEngine("Qwen3-TTS", ModelFiles.qwen3_tts, _qwen_tts, runtime="qwen",
                            reference=lambda meta: meta.get("variant") == "base"),
}


def local_profile(item, config):
    spec = ASR.get(item.engine) or TTS.get(item.engine)
    name = spec.title if spec else "类型待确认"
    if variant := item.meta.get("variant"):
        name += " " + variant
    fields = spec.fields(item.meta, config) if spec and spec.fields and not item.meta.get("incomplete") else []
    return {"id": item.id, "engine": item.engine, "title": name, "model": item.path.name,
            "hint": item.meta.get("hint", ""), "reference": bool(spec and spec.needs_reference(item.meta)),
            "issue": item.issue, "fields": fields}


def validate_options(fields, values):
    if not isinstance(values, dict) or values.keys() - {f["key"] for f in fields}:
        raise PluginError("voice_option_invalid", "请检查模型支持的选项", 422)
    options = {}
    for field in fields:
        key, kind = field["key"], field["type"]
        value = values.get(key, field.get("default", ""))
        if isinstance(value, str):
            value = value.strip()
        if kind == "checkbox":
            ok = type(value) is bool
        elif kind == "number":
            ok = (type(value) in (int, float) and field["min"] <= value <= field["max"] and math.isfinite(value)
                  and (field["step"] != 1 or type(value) is int))
        elif kind == "select":
            ok = value in [pair["value"] for pair in field["options"]]
        else:
            ok = (isinstance(value, str) and len(value) <= field["maxlength"] and "<|" not in value
                  and not any(ord(ch) < 32 for ch in value))
        if not ok or (field.get("required") and value == ""):
            raise PluginError("voice_option_invalid", "请核对" + field["label"], 422)
        if value != "":
            options[key] = value
    return options
