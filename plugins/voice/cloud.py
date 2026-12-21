"""语音服务目录、目的地核验和单次有界 HTTP 调用。"""

from copy import deepcopy
from io import BytesIO
import json
import math
import os
import re
import struct
from time import monotonic
import wave

import httpx

from harness_host.sdk import PluginError
from .cloud_services import SERVICES, Endpoint, Service


def _connection(engine: str, service: Service):
    variable = f"HARNESS_VOICE_{engine.upper()}_API_KEY"
    key = os.environ.get(variable, "")
    issues = []
    if not re.fullmatch(r"[!-~]+", key):
        issues.append(variable)
        key = ""
    host = service.host(issues) if callable(service.host) else service.host
    issue = {"code": "cloud_configuration", "reason": "请检查环境变量 " + "、".join(issues)} if issues else None
    return host, key, issue


def _profile(engine: str, service: Service, endpoint: Endpoint):
    host, _, issue = _connection(engine, service)
    return {"id": f"cloud:{engine}", "engine": engine, "title": service.title, "model": endpoint.model,
            "target": host, "issue": issue, "fields": deepcopy(list(endpoint.fields))}


def catalog(kind: str):
    return [_profile(engine, service, endpoint) for engine, service in SERVICES.items()
            if (endpoint := service.endpoint(kind))]


def profile(identifier: str, kind: str):
    engine = identifier.removeprefix("cloud:")
    service = SERVICES.get(engine)
    if service is None or not (endpoint := service.endpoint(kind)):
        raise PluginError("voice_model_missing", "请选择可用的语音服务", 404)
    return _profile(engine, service, endpoint)


def _route(engine: str, kind: str) -> tuple[Service, Endpoint]:
    service = SERVICES.get(engine)
    if service is None or not (endpoint := service.endpoint(kind)):
        raise PluginError("cloud_configuration", "请选择支持此操作的语音服务", 422)
    return service, endpoint


def validate_options(engine, kind, options):
    _, endpoint = _route(engine, kind)
    if endpoint.validate:
        endpoint.validate(options)


def _pcm(wav, rate, max_seconds):
    if len(wav) < 44 or wav[:4] != b"RIFF" or int.from_bytes(wav[4:8], "little") != len(wav) - 8:
        raise ValueError
    with wave.open(BytesIO(wav), "rb") as source:
        frames = source.getnframes()
        if (source.getparams()[:3] != (1, 2, rate) or not 0 < frames <= rate * max_seconds
                or source.getcomptype() != "NONE"):
            raise ValueError
        samples = source.readframes(frames)
        if len(samples) != frames * 2:
            raise ValueError
        return samples


def _wav(audio_format, data, max_seconds):
    if audio_format == "wav":
        data = _pcm(data, 24000, max_seconds)
    elif audio_format != "pcm" or data.startswith((b"RIFF", b"OggS", b"ID3", b"fLaC")):
        raise ValueError
    if not data or len(data) % 2 or len(data) > max_seconds * 24000 * 2:
        raise ValueError
    buffer = BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setparams((1, 2, 24000, 0, "NONE", ""))
        wav.writeframes(data)
    return buffer.getvalue()


def _read(response, max_bytes, deadline, check_cancelled, data):
    if response.status_code in (401, 403):
        raise PluginError("cloud_authentication", "请检查语音服务密钥、地域和访问权限", 502)
    if response.status_code == 429:
        raise PluginError("cloud_rate_limit", "语音服务暂时限流，请稍后重试", 502)
    if response.status_code != 200:
        raise PluginError("cloud_rejected", f"语音服务拒绝请求（HTTP {response.status_code}）", 502)
    if response.headers.get("content-encoding", "identity").lower() != "identity":
        raise PluginError("cloud_response_invalid", "语音服务响应编码无效", 502)
    for block in response.iter_bytes():
        check_cancelled()
        if monotonic() >= deadline:
            raise httpx.ReadTimeout("deadline")
        if len(data) + len(block) > max_bytes:
            raise PluginError("cloud_response_limit", "语音服务返回的数据过大", 502)
        data.extend(block)
    expected = response.headers.get("content-length")
    if expected is not None and str(len(data)) != expected:
        raise PluginError("cloud_response_invalid", "语音服务响应不完整", 502)
    return bytes(data)


def _settle_counts(source, usage):
    # 仅接收已知数值，错误响应或畸形计数不得污染账本和诊断。
    for name, value in source.items():
        if type(value) is int and 0 <= value < 2**63:
            usage[name] = value
        elif name == "seconds" and type(value) is float and math.isfinite(value) and value >= 0:
            usage[name] = value


def _invoke(engine, kind, value, options, started, check_cancelled, limits, target):
    check_cancelled()
    service, endpoint = _route(engine, kind)
    host, key, issue = _connection(engine, service)
    if issue:
        raise PluginError(issue["code"], issue["reason"], 409)
    if target is not None and target != host:
        raise PluginError("cloud_target_changed", "语音接收方已变更，请重新选择并确认", 409)
    if endpoint.validate:
        endpoint.validate(options)
    path, kwargs = endpoint.request(endpoint.model, key, value, options)
    try:
        timeout = limits["timeout_seconds"]
        with httpx.Client(timeout=timeout, follow_redirects=False, trust_env=False) as client:
            request = client.build_request("POST", f"https://{host}{path}", **kwargs)
            request.headers["Accept-Encoding"] = "identity"
            check_cancelled()
            deadline = monotonic() + timeout
            usage = started()
            response = client.send(request, stream=True)
            partial = bytearray()
            try:
                raw = _read(response, limits["max_response_bytes"], deadline, check_cancelled, partial)
            except (httpx.HTTPError, PluginError):
                if endpoint.interrupted_counts:
                    known = {}
                    endpoint.interrupted_counts(partial, known)
                    _settle_counts(known, usage)
                raise
            finally:
                response.close()
    except httpx.TimeoutException:
        raise PluginError("cloud_timeout", "语音请求超时，服务端结果和费用可能未知", 504) from None
    except httpx.HTTPError:
        raise PluginError("cloud_connection", "语音服务连接失败，结果和费用可能未知", 502) from None

    counts = {}
    try:
        if kind == "asr":
            data = json.loads(raw)
            if data.get("error"):
                raise ValueError
            result = endpoint.response(data, response.headers, counts)
            if not isinstance(result, str):
                raise ValueError
            if not result.strip():
                raise PluginError("speech_not_recognized", "没有识别到文字", 422)
            result = result.strip()
        else:
            audio = endpoint.response(raw, response.headers, counts)
            result = _wav(endpoint.audio, audio, limits["max_audio_seconds"])
    except (ValueError, KeyError, TypeError, AttributeError, IndexError, RecursionError, OverflowError,
            EOFError, wave.Error, struct.error):
        raise PluginError("cloud_response_invalid", "语音服务返回了无效或未完成的结果，请检查服务设置", 502) from None
    finally:
        _settle_counts(counts, usage)
    check_cancelled()
    return result


def transcribe(engine, wav, options, started, check_cancelled, limits, *, target=None):
    try:
        _pcm(wav, 16000, min(60, limits["max_audio_seconds"]))
    except (ValueError, EOFError, wave.Error, struct.error):
        raise PluginError("recording_invalid", "云端转写需要 60 秒以内的 16 kHz 单声道 PCM 录音", 422) from None
    return _invoke(engine, "asr", wav, options, started, check_cancelled, limits, target)


def synthesize(engine, text, options, started, check_cancelled, limits, *, target=None):
    if not text.strip() or re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff]", text):
        raise PluginError("voice_input_invalid", "请检查语音原话", 422)
    return _invoke(engine, "tts", text, options, started, check_cancelled, limits, target)
