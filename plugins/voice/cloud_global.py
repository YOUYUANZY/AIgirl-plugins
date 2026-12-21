"""OpenAI、Azure Speech 与 ElevenLabs 的文件转写、预置音色合成。"""

from collections.abc import Mapping
from xml.sax.saxutils import escape


def _multipart_audio(headers, fields, wav):
    return {"headers": headers, "data": fields, "files": {"file": ("recording.wav", wav, "audio/wav")}}


def openai_asr_request(model: str, key: str, value: bytes, options: dict) -> tuple[str, dict]:
    args = {"model": model}
    if options.get("language"):
        args["languages[]"] = options["language"]
    if options.get("prompt"):
        args["prompt"] = options["prompt"]
    return "/v1/audio/transcriptions", _multipart_audio({"Authorization": f"Bearer {key}"}, args, value)


def openai_asr_response(data: dict, headers: Mapping[str, str], usage: dict) -> str:
    used = data.get("usage") or {}
    usage.update(input_tokens=used.get("input_tokens"), output_tokens=used.get("output_tokens"),
                 seconds=used.get("seconds"))
    return data["text"]


def azure_asr_request(model: str, key: str, value: bytes, options: dict) -> tuple[str, dict]:
    headers = {"Ocp-Apim-Subscription-Key": key, "Content-Type": "audio/wav; codecs=audio/pcm; samplerate=16000"}
    return "/stt/speech/recognition/conversation/cognitiveservices/v1", {
        "headers": headers, "params": {"language": options["language"], "format": "simple"}, "content": value}


def azure_asr_response(data: dict, headers: Mapping[str, str], usage: dict) -> str:
    if data["RecognitionStatus"] != "Success":
        raise ValueError
    return data["DisplayText"]


def azure_tts_request(model: str, key: str, value: str, options: dict) -> tuple[str, dict]:
    headers = {"Ocp-Apim-Subscription-Key": key, "Content-Type": "application/ssml+xml", "User-Agent": "AIgirl",
               "X-Microsoft-OutputFormat": "riff-24khz-16bit-mono-pcm"}
    phrase = (f'<prosody rate="{options["speed"]:+d}%" pitch="{options["pitch"]:+d}%" '
              f'volume="{options["volume"]}">{escape(value)}</prosody>')
    if options.get("emotion"):
        phrase = (f'<mstts:express-as style="{options["emotion"]}" styledegree="{options["strength"]}">'
                  f'{phrase}</mstts:express-as>')
    body = ('<speak version="1.0" xmlns="http://www.w3.org/2001/10/synthesis" '
            'xmlns:mstts="https://www.w3.org/2001/mstts" xml:lang="zh-CN">'
            f'<voice name="{options["speaker"]}">{phrase}</voice></speak>')
    return "/tts/cognitiveservices/v1", {"headers": headers, "content": body.encode("utf-8")}


def azure_tts_response(data: bytes, headers: Mapping[str, str], usage: dict) -> bytes:
    return data


def elevenlabs_asr_request(model: str, key: str, value: bytes, options: dict) -> tuple[str, dict]:
    args = {"model_id": model, "tag_audio_events": "false"}
    if options.get("language"):
        args["language_code"] = options["language"]
    return "/v1/speech-to-text", _multipart_audio({"xi-api-key": key}, args, value)


def elevenlabs_asr_response(data: dict, headers: Mapping[str, str], usage: dict) -> str:
    return data["text"]


def elevenlabs_tts_request(model: str, key: str, value: str, options: dict) -> tuple[str, dict]:
    controls = ("speed", "stability", "similarity_boost", "style", "use_speaker_boost")
    settings = {name: options[name] for name in controls}
    return "/v1/text-to-speech/" + options["speaker"], {
        "headers": {"xi-api-key": key}, "params": {"output_format": "pcm_24000"},
        "json": {"text": value, "model_id": model, "voice_settings": settings}}


def elevenlabs_tts_response(data: bytes, headers: Mapping[str, str], usage: dict) -> bytes:
    if headers.get("Content-Type", "").partition(";")[0].strip().lower() not in (
            "audio/pcm", "audio/x-pcm", "audio/raw", "audio/l16", "application/octet-stream"):
        raise ValueError
    count = headers.get("character-cost", "")
    if count.isdecimal():
        usage["characters"] = int(count)
    return data
