"""录音转换、转写和语音合成，模型仅在转写时按文件版本加载。"""
from base64 import b64decode, b64encode
from collections.abc import Callable
from dataclasses import dataclass
from io import BytesIO
import json
from pathlib import Path
import sys
import wave


class AudioError(Exception):
    pass


def decode_recording(data: bytes, mime: str, max_seconds: int):
    return decode_audio(data, {"audio/webm": "webm", "audio/wav": "wav"}[mime], max_seconds, 16000)


def decode_audio(data: bytes, allowed_containers: str, max_seconds: int, rate: int):
    import av
    import numpy as np

    chunks = []
    count = 0
    resampler = av.AudioResampler(format="fltp", layout="mono", rate=rate)

    def collect(frame):
        nonlocal count
        for part in resampler.resample(frame):
            count += part.samples
            if count > max_seconds * rate:
                raise AudioError("recording_too_long", f"录音超过 {max_seconds} 秒", 413)
            chunks.append(part.to_ndarray().reshape(-1))

    try:
        with av.open(BytesIO(data), options={"format_whitelist": allowed_containers, "protocol_whitelist": "pipe"}) as source:
            if not source.streams.audio:
                raise AudioError("recording_invalid", "录音缺少音轨", 422)
            for frame in source.decode(audio=0):
                frame.pts = None
                collect(frame)
            collect(None)
    except av.FFmpegError as error:
        raise AudioError("recording_invalid", "无法解码这段录音", 422) from error
    if not count:
        raise AudioError("recording_empty", "录音为空", 422)
    return rate, np.concatenate(chunks)


def reference_wav(data, limits, formats):
    import numpy as np
    rate, samples = decode_audio(data, formats, limits["max_seconds"], 24000)
    if len(samples) < rate * limits["min_seconds"]:
        raise AudioError("reference_too_short", f"参考录音至少需要 {limits['min_seconds']} 秒", 422)
    if not np.isfinite(samples).all() or not np.any(np.abs(samples) > 1 / 32768):
        raise AudioError("reference_silent", "参考录音没有可用的声音", 422)
    return pcm_wav(rate, samples)


def pcm_wav(rate, samples):
    import numpy as np
    if not np.isfinite(samples).all():
        raise AudioError("recording_invalid", "录音无效", 422)
    buffer = BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setparams((1, 2, rate, 0, "NONE", ""))
        wav.writeframes(np.rint(np.clip(samples, -1, 1) * 32767).astype("<i2").tobytes())
    return buffer.getvalue()


@dataclass(frozen=True)
class RecognizerSpec:
    factory: str
    files: dict[str, str]
    options: Callable[[dict], dict] | None = None
    segmented: bool = False

    def build(self, request):
        import sherpa_onnx

        factory = getattr(sherpa_onnx.OfflineRecognizer, self.factory)
        folder = Path(request["folder"])
        paths = {arg: str(folder / request["files"][key]) for arg, key in self.files.items()}
        params = self.options(request["options"]) if self.options else {}
        return factory(**paths, provider="cpu", num_threads=request["threads"], **params)


def _files(*keys):
    return {key: key for key in keys}


# 只传工厂接受的文件路径。分词器目录内的配套文件只参与完整性检查。
RECOGNIZERS = {
    "sensevoice": RecognizerSpec(
        "from_sense_voice", _files("model", "tokens"),
        lambda o: dict(language=o.get("language", "auto"), use_itn=o.get("itn", True))),
    "whisper": RecognizerSpec(
        "from_whisper", _files("encoder", "decoder", "tokens"),
        lambda o: dict(task="transcribe", language=o.get("language", "")), segmented=True),
    "zipformer": RecognizerSpec("from_transducer", _files("encoder", "decoder", "joiner", "tokens")),
    "paraformer": RecognizerSpec("from_paraformer", {"paraformer": "model", "tokens": "tokens"}),
    "zipformer_ctc": RecognizerSpec("from_zipformer_ctc", _files("model", "tokens")),
    "qwen3_asr": RecognizerSpec(
        "from_qwen3_asr", _files("conv_frontend", "encoder", "decoder", "tokenizer"),
        lambda o: dict(hotwords=o.get("hotwords", "")), segmented=True),
    "funasr_nano": RecognizerSpec(
        "from_funasr_nano", _files("encoder_adaptor", "llm", "embedding", "tokenizer"),
        lambda o: dict(language=o.get("language", ""), itn=o.get("itn", True),
                       hotwords=o.get("hotwords", "")), segmented=True),
}


class Recognizer:
    def __init__(self):
        self.signature = None
        self.engine = None

    def transcribe(self, request, data):
        rate, samples = decode_recording(data, request["mime"], request["max_seconds"])
        if request["issue"]:
            raise AudioError(request["issue"]["code"], request["issue"]["reason"], 503)
        spec = RECOGNIZERS.get(request["engine"])
        if not spec:
            raise AudioError("asr_unknown", "无法识别转写模型类型", 422)
        signature = request["signature"], request["options"], request["threads"]
        if signature != self.signature:
            self.engine = self.signature = None
            self.engine = spec.build(request)
            self.signature = signature
        size = len(samples)
        if spec.segmented:
            # Whisper 的原生入口会裁掉 2950 帧后的音频。均分也避免尾段过短。
            limit = min(29, request["segment_seconds"] or request["max_seconds"]) * rate
            chunks = (size + limit - 1) // limit
            size = (size + chunks - 1) // chunks
        segments = []
        for offset in range(0, len(samples), size):
            stream = self.engine.create_stream()
            stream.accept_waveform(rate, samples[offset:offset + size])
            print('{"started":true}', flush=True)
            if sys.stdin.readline().strip() != "continue":
                raise SystemExit
            self.engine.decode_stream(stream)
            if text := stream.result.text.strip():
                segments.append(text)
        if not segments:
            raise AudioError("speech_not_recognized", "没有识别到文字", 422)
        return "\n".join(segments)


def main():
    from engines import SynthesisError, Synthesizer

    recognizer, synth = Recognizer(), Synthesizer()
    for line in sys.stdin:
        request = json.loads(line)
        action = request["action"]
        try:
            data = b64decode(request["data"], validate=True)
            if action == "reference":
                value = b64encode(reference_wav(data, request["limits"], request["formats"])).decode("ascii")
            elif action == "synthesis":
                value = b64encode(synth.synthesize(request)).decode("ascii")
            elif action == "wav":
                rate, samples = decode_recording(data, request["mime"], request["max_seconds"])
                value = b64encode(pcm_wav(rate, samples)).decode("ascii")
            else:
                value = recognizer.transcribe(request, data)
            result = {"value": value}
        except (AudioError, SynthesisError) as error:
            result = {"error": error.args}
        except (ImportError, OSError):
            code = "tts_dependency_missing" if action == "synthesis" else "asr_dependency_missing"
            result = {"error": [code, "无法加载音频组件，请重新安装语音插件", 503]}
        except Exception:
            result = {"error": ["tts_failed" if action == "synthesis" else "asr_failed", "本地音频处理失败", 502]}
        print(json.dumps(result), flush=True)


if __name__ == "__main__":
    main()
