"""百炼、豆包和 MiniMax。只消费当前请求中的音频数据。"""

from base64 import b64decode, b64encode
from collections.abc import Mapping
import json
from uuid import uuid4


def _sse_events(raw):
    name = ""
    fields = []
    for raw_line in raw.splitlines():
        line = raw_line.decode("utf-8-sig")
        if not line:
            if fields:
                yield name, json.loads("\n".join(fields))
            name = ""
            fields.clear()
            continue
        field, sep, value = line.partition(":")
        if sep and field == "event":
            name = value.strip()
        elif sep and field == "data":
            fields.append(value.removeprefix(" "))


def _interrupted_counts(partial, usage, update_counts):
    # 已完整接收的事件仍可能计费。尾帧可能停在半个 UTF-8 字符处。
    try:
        for event, data in _sse_events(partial):
            update_counts(event, data, usage)
    except (ValueError, TypeError, AttributeError, RecursionError):
        pass


def _sse_audio(raw, usage, update_counts, consume):
    audio = bytearray()
    done = False
    for event, data in _sse_events(raw):
        if done or data.get("error"):
            raise ValueError
        update_counts(event, data, usage)
        done = consume(event, data, audio)
    if not done:
        raise ValueError
    return bytes(audio)


def qwen_asr_request(model: str, key: str, value: bytes, options: dict) -> tuple[str, dict]:
    headers = {"Authorization": f"Bearer {key}"}
    data = "data:audio/wav;base64," + b64encode(value).decode("ascii")
    item = {"type": "input_audio", "input_audio": {"data": data}}
    params = {"enable_itn": options.get("itn", False)}
    if options.get("language"):
        params["language"] = options["language"]
    body = {"model": model, "stream": False, "asr_options": params,
            "messages": [{"role": "user", "content": [item]}]}
    return "/compatible-mode/v1/chat/completions", {"headers": headers, "json": body}


def qwen_asr_response(data: dict, headers: Mapping[str, str], usage: dict) -> str:
    used = data.get("usage") or {}
    usage.update(input_tokens=used.get("prompt_tokens"), output_tokens=used.get("completion_tokens"),
                 seconds=used.get("seconds"))
    choice, = data["choices"]
    if choice["finish_reason"] != "stop":
        raise ValueError
    return choice["message"]["content"]


def qwen_tts_request(model: str, key: str, value: str, options: dict) -> tuple[str, dict]:
    headers = {"Authorization": f"Bearer {key}", "X-DashScope-SSE": "enable"}
    input_data = {"text": value, "voice": options["speaker"], "format": "pcm", "sample_rate": 24000,
                  "rate": options["speed"], "volume": options["volume"], "pitch": options["pitch"]}
    if options.get("delivery"):
        input_data["instruction"] = options["delivery"]
    return "/api/v1/services/audio/tts/SpeechSynthesizer", {
        "headers": headers, "json": {"model": model, "input": input_data}}


def _qwen_counts(event, data, usage):
    # 每个字段单独累计。最后一帧可能只给出部分字段。
    used = data.get("usage") or {}
    for key in ("input_tokens", "output_tokens", "characters"):
        value = used.get(key)
        if type(value) is int and 0 <= value < 2**63:
            usage[key] = value


def _qwen_audio_event(event: str, data: dict, audio: bytearray) -> bool:
    if event == "error" or data.get("code"):
        raise ValueError
    output = data["output"]
    reason = output.get("finish_reason")
    if reason not in (None, "null", "stop"):
        raise ValueError
    if output.get("type") == "sentence-synthesis":
        audio.extend(b64decode(output["audio"]["data"], validate=True))
    return reason == "stop"


def qwen_tts_response(data: bytes, headers: Mapping[str, str], usage: dict) -> bytes:
    return _sse_audio(data, usage, _qwen_counts, _qwen_audio_event)


def qwen_interrupted_counts(partial: bytearray, usage: dict) -> None:
    _interrupted_counts(partial, usage, _qwen_counts)


def _volc_headers(key, resource):
    return {"X-Api-Key": key, "X-Api-Request-Id": str(uuid4()), "X-Api-Resource-Id": resource}


def volc_asr_request(model: str, key: str, value: bytes, options: dict) -> tuple[str, dict]:
    headers = _volc_headers(key, "volc.bigasr.auc_turbo")
    headers["X-Api-Sequence"] = "-1"
    body = {"user": {"uid": "aigirl"}, "audio": {"data": b64encode(value).decode("ascii")},
            "request": {"model_name": model, "enable_itn": options["itn"], "enable_punc": options["punctuation"]}}
    return "/api/v3/auc/bigmodel/recognize/flash", {"headers": headers, "json": body}


def volc_asr_response(data: dict, headers: Mapping[str, str], usage: dict) -> str:
    if headers.get("X-Api-Status-Code") != "20000000":
        raise ValueError
    duration = (data.get("audio_info") or {}).get("duration")
    if type(duration) is int and duration >= 0:
        usage["seconds"] = duration / 1000
    return data["result"]["text"]


def volc_tts_request(model: str, key: str, value: str, options: dict) -> tuple[str, dict]:
    headers = _volc_headers(key, model)
    headers["X-Control-Require-Usage-Tokens-Return"] = "text_words"
    audio = {"format": "pcm", "sample_rate": 24000, "speech_rate": options["speed"],
             "loudness_rate": options["volume"]}
    params = {"text": value, "speaker": options["speaker"], "audio_params": audio}
    if options.get("delivery"):
        params["additions"] = json.dumps({"context_texts": [options["delivery"]]}, ensure_ascii=False)
    body = {"user": {"uid": "aigirl"}, "req_params": params}
    return "/api/v3/tts/unidirectional/sse", {"headers": headers, "json": body}


def _volc_counts(event, data, usage):
    used = data.get("usage") or {}
    if event == "152" and data.get("code") == 20000000:
        usage["characters"] = used.get("text_words")


def _volc_audio_event(event: str, data: dict, audio: bytearray) -> bool:
    code = data["code"]
    if type(code) is not int:
        raise ValueError
    if event == "152" and code == 20000000:
        return True
    if code == 0 and event == "352":
        audio.extend(b64decode(data["data"], validate=True))
    elif code != 0 or event not in ("350", "351", "150"):
        raise ValueError
    return False


def volc_tts_response(data: bytes, headers: Mapping[str, str], usage: dict) -> bytes:
    return _sse_audio(data, usage, _volc_counts, _volc_audio_event)


def volc_interrupted_counts(partial: bytearray, usage: dict) -> None:
    _interrupted_counts(partial, usage, _volc_counts)


def minimax_tts_request(model: str, key: str, value: str, options: dict) -> tuple[str, dict]:
    voice = {"voice_id": options["speaker"], "speed": options["speed"],
             "vol": options["volume"], "pitch": options["pitch"]}
    if options.get("emotion"):
        voice["emotion"] = options["emotion"]
    body = {"model": model, "text": value, "stream": False, "output_format": "hex",
            "voice_setting": voice, "audio_setting": {"format": "wav", "sample_rate": 24000, "channel": 1}}
    return "/v1/t2a_v2", {"headers": {"Authorization": f"Bearer {key}"}, "json": body}


def minimax_tts_response(data: bytes, headers: Mapping[str, str], usage: dict) -> bytes:
    result = json.loads(data)
    info = result.get("extra_info") or {}
    usage.update(characters=info.get("usage_characters"), voice_count=info.get("usage_voice_count"))
    length = info.get("audio_length")
    if type(length) is int and length >= 0:
        usage["seconds"] = length / 1000
    code = result["base_resp"]["status_code"]
    if type(code) is not int or code != 0 or result["data"]["status"] != 2:
        raise ValueError
    return bytes.fromhex(result["data"]["audio"])
