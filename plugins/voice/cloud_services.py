"""云语音服务目录。每个方向分别声明模型、选项、协议和音频格式。"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
import os
import re
from typing import Generic, Literal, TypeVar

from harness_host.sdk import PluginError

from . import cloud_cn as cn, cloud_global as intl


Input = TypeVar("Input")
Payload = TypeVar("Payload")
Output = TypeVar("Output")


@dataclass(frozen=True)
class Endpoint(Generic[Input, Payload, Output]):
    model: str
    request: Callable[[str, str, Input, dict], tuple[str, dict]]
    response: Callable[[Payload, Mapping[str, str], dict], Output]
    fields: tuple[dict, ...]
    validate: Callable[[dict], None] | None = None
    audio: Literal["wav", "pcm"] | None = None
    interrupted_counts: Callable[[bytearray, dict], None] | None = None


@dataclass(frozen=True)
class Service:
    title: str
    host: str | Callable[[list[str]], str]
    asr: Endpoint[bytes, dict, str] | None = None
    tts: Endpoint[str, bytes, bytes] | None = None

    def endpoint(self, kind: str) -> Endpoint | None:
        return {"asr": self.asr, "tts": self.tts}.get(kind)


_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")


def _qwen_host(issues):
    region = os.environ.get("HARNESS_VOICE_QWEN_REGION", "")
    space = os.environ.get("HARNESS_VOICE_QWEN_WORKSPACE", "")
    valid_region = region in {"cn-beijing", "ap-southeast-1"}
    valid_space = _LABEL.fullmatch(space)
    if not valid_region:
        issues.append("HARNESS_VOICE_QWEN_REGION")
    if not valid_space:
        issues.append("HARNESS_VOICE_QWEN_WORKSPACE")
    return f"{space}.{region}.maas.aliyuncs.com" if valid_region and valid_space else ""


def _azure_host(issues):
    resource = os.environ.get("HARNESS_VOICE_AZURE_RESOURCE", "")
    if _LABEL.fullmatch(resource):
        return f"{resource}.cognitiveservices.azure.com"
    issues.append("HARNESS_VOICE_AZURE_RESOURCE")
    return ""


def _qwen_itn(options):
    if options.get("itn") and options.get("language") not in (None, "", "zh", "en"):
        raise PluginError("voice_input_invalid", "百炼数字规范化仅适用于中英文录音", 422)


def _elevenlabs_speaker(options):
    if not re.fullmatch(r"[a-zA-Z0-9_-]+", options.get("speaker", "")):
        raise PluginError("voice_input_invalid", "请填写 ElevenLabs 的音色 ID", 422)


def _azure_style(options):
    if not options.get("emotion") and options.get("strength", 1) != 1:
        raise PluginError("voice_input_invalid", "请先选择风格，再调整强度", 422)


def _text(key, label, default="", length=128, required=False):
    return dict(key=key, label=label, default=default, maxlength=length, type="text", required=required)


def _select(key, label, values, default=""):
    return dict(key=key, label=label, default=default, type="select",
                options=[{"value": value, "label": display} for value, display in values.items()])


def _number(key, label, default, low, high, step=1):
    return dict(key=key, label=label, default=default, type="number", min=low, max=high, step=step)


def _check(key, label, default):
    return dict(key=key, label=label, default=default, type="checkbox")


_LANGUAGE = _select("language", "录音语言", {
    "": "自动", "zh": "普通话", "yue": "粤语", "en": "英语", "ja": "日语", "ko": "韩语",
    "fr": "法语", "de": "德语", "es": "西班牙语", "ru": "俄语", "it": "意大利语",
})
_DELIVERY = _text("delivery", "语气指令", length=40)
_SPEED = _number("speed", "语速", 1, 0.5, 2, 0.05)
_AZURE_LANGUAGES = {"zh-CN": "普通话", "zh-HK": "粤语", "en-US": "英语", "ja-JP": "日语",
                    "ko-KR": "韩语", "fr-FR": "法语", "de-DE": "德语", "es-ES": "西班牙语"}
_AZURE_VOICES = {"zh-CN-XiaoxiaoNeural": "晓晓", "zh-CN-YunxiNeural": "云希"}
# 仅列出两款普通话音色共同支持的风格。
_AZURE_STYLES = {"": "默认", "angry": "生气", "chat": "闲聊", "cheerful": "欢快", "disgruntled": "不满",
                 "fearful": "害怕", "newscast": "播报", "sad": "悲伤", "serious": "严肃"}
_MINIMAX_EMOTIONS = {"": "自动", "happy": "高兴", "sad": "悲伤", "angry": "愤怒", "fearful": "害怕",
                     "disgusted": "厌恶", "surprised": "惊讶", "calm": "中性", "fluent": "生动"}


SERVICES = {
    "qwen": Service(
        "阿里云百炼", _qwen_host,
        asr=Endpoint("qwen3-asr-flash", cn.qwen_asr_request, cn.qwen_asr_response,
                     fields=(_LANGUAGE, _check("itn", "数字规范化（仅中英文）", False)), validate=_qwen_itn),
        tts=Endpoint("qwen-audio-3.1-tts-flash", cn.qwen_tts_request, cn.qwen_tts_response,
                     fields=(_text("speaker", "音色 ID", "longanhuan_v3.1", required=True), _DELIVERY, _SPEED,
                             _number("pitch", "音调", 1, 0.5, 2, 0.05), _number("volume", "音量", 50, 0, 100)),
                     audio="pcm", interrupted_counts=cn.qwen_interrupted_counts),
    ),
    "volc": Service(
        "火山豆包", "openspeech.bytedance.com",
        asr=Endpoint("bigmodel", cn.volc_asr_request, cn.volc_asr_response,
                     fields=(_check("itn", "数字规范化", True), _check("punctuation", "自动标点", True))),
        tts=Endpoint("seed-tts-2.0", cn.volc_tts_request, cn.volc_tts_response,
                     fields=(_text("speaker", "2.0 音色 ID", "zh_female_vv_uranus_bigtts", required=True), _DELIVERY,
                             _number("speed", "语速调整", 0, -50, 100), _number("volume", "音量调整", 0, -50, 100)),
                     audio="pcm", interrupted_counts=cn.volc_interrupted_counts),
    ),
    "azure": Service(
        "Azure Speech", _azure_host,
        asr=Endpoint("conversation", intl.azure_asr_request, intl.azure_asr_response,
                     fields=(_select("language", "录音语言", _AZURE_LANGUAGES, "zh-CN"),)),
        tts=Endpoint("neural", intl.azure_tts_request, intl.azure_tts_response,
                     fields=(_select("speaker", "普通话音色", _AZURE_VOICES, "zh-CN-XiaoxiaoNeural"),
                             _select("emotion", "风格", _AZURE_STYLES), _number("strength", "自选风格强度", 1, 0.01, 2, 0.01),
                             _number("speed", "语速调整（%）", 0, -50, 100), _number("pitch", "音调调整（%）", 0, -50, 50),
                             _number("volume", "音量", 100, 0, 100)),
                     audio="wav", validate=_azure_style),
    ),
    "elevenlabs": Service(
        "ElevenLabs", "api.elevenlabs.io",
        asr=Endpoint("scribe_v2", intl.elevenlabs_asr_request, intl.elevenlabs_asr_response, fields=(_LANGUAGE,)),
        tts=Endpoint("eleven_multilingual_v2", intl.elevenlabs_tts_request, intl.elevenlabs_tts_response,
                     fields=(_text("speaker", "音色 ID", required=True), _number("speed", "语速", 1, 0.7, 1.2, 0.05),
                             _number("stability", "稳定度", 0.5, 0, 1, 0.01),
                             _number("similarity_boost", "相似度", 0.75, 0, 1, 0.01),
                             _number("style", "风格夸张度", 0, 0, 1, 0.01),
                             _check("use_speaker_boost", "增强说话人特征", True)),
                     audio="pcm", validate=_elevenlabs_speaker),
    ),
    "minimax": Service(
        "MiniMax 中国站", "api.minimax.cn",
        tts=Endpoint("speech-2.8-hd", cn.minimax_tts_request, cn.minimax_tts_response,
                     fields=(_text("speaker", "音色 ID", "Chinese (Mandarin)_Lyrical_Voice", required=True),
                             _select("emotion", "情绪", _MINIMAX_EMOTIONS), _SPEED,
                             _number("volume", "音量", 1, 0.05, 10, 0.05), _number("pitch", "音调", 0, -12, 12)),
                     audio="wav"),
    ),
    "openai": Service(
        "OpenAI", "api.openai.com",
        asr=Endpoint("gpt-transcribe", intl.openai_asr_request, intl.openai_asr_response,
                     fields=(_LANGUAGE, _text("prompt", "转写提示（如专有名词）", length=256))),
    ),
}
