"""音频工作进程内的 sherpa-onnx 离线合成。模型加载与推理计量分开。"""

from io import BytesIO
from pathlib import Path
import sys
import wave


class SynthesisError(Exception):
    pass


def _load(request):
    import sherpa_onnx as s

    engine = request["engine"]
    folder = Path(request["folder"])
    paths = {key: str(folder / name) for key, name in request["files"].items()}
    rules = ",".join(paths[name] for name in ("phone", "date", "number") if name in paths)
    args = {"tokens": paths["tokens"]}
    if "data_dir" in paths:
        args["data_dir"] = paths["data_dir"]
    if engine == "zipvoice":
        spec = s.OfflineTtsZipvoiceModelConfig(
            **args, encoder=paths["encoder"], decoder=paths["decoder"], vocoder=paths["vocoder"],
            lexicon=paths["lexicon"],
        )
    elif engine == "kokoro":
        lexicons = [paths[name] for name in ("lexicon", "lexicon_en", "lexicon_zh") if name in paths]
        spec = s.OfflineTtsKokoroModelConfig(
            **args, model=paths["model"], voices=paths["voices"], lexicon=",".join(lexicons),
        )
    elif engine == "kitten":
        spec = s.OfflineTtsKittenModelConfig(**args, model=paths["model"], voices=paths["voices"])
    elif engine in ("vits", "piper"):
        engine = "vits"
        for key in ("noise_scale", "noise_scale_w"):
            if key in request["options"]:
                args[key] = request["options"][key]
        spec = s.OfflineTtsVitsModelConfig(**args, model=paths["model"], lexicon=paths.get("lexicon", ""))
    else:
        raise SynthesisError("tts_engine_invalid", "请选择可用的本机合成引擎", 422)
    model = s.OfflineTtsModelConfig(**{engine: spec}, provider="cpu", num_threads=request["threads"])
    config = s.OfflineTtsConfig(model=model, rule_fsts=rules)
    if not config.validate():
        raise SynthesisError("tts_resources_missing", "请核对离线合成模型和配套文件", 503)
    return s.OfflineTts(config)


def _reference(config, request):
    import numpy as np

    try:
        with wave.open(request["reference_audio"]) as wav:
            frames = wav.getnframes()
            rate = wav.getframerate()
            if not frames or wav.getnchannels() != 1 or wav.getsampwidth() != 2 or rate <= 0:
                raise ValueError
            samples = np.frombuffer(wav.readframes(frames), dtype="<i2")
            if samples.size != frames or not np.any(samples) or not request["reference_text"].strip():
                raise ValueError
            config.reference_audio = samples.astype(np.float32) / 32768
            config.reference_sample_rate = rate
            config.reference_text = request["reference_text"]
    except (OSError, ValueError, EOFError, wave.Error) as error:
        raise SynthesisError("voice_reference_missing", "请核对音色参考录音和原文", 422) from error


def _wav(audio):
    import numpy as np

    samples = np.asarray(audio.samples)
    if (samples.ndim != 1 or not samples.size or not np.isfinite(samples).all()
            or audio.sample_rate <= 0 or not np.any(np.abs(samples) > 1 / 32768)):
        raise SynthesisError("tts_invalid_audio", "合成结果没有可用的声音", 502)
    buffer = BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setparams((1, 2, audio.sample_rate, 0, "NONE", ""))
        wav.writeframes(np.rint(np.clip(samples, -1, 1) * 32767).astype("<i2").tobytes())
    return buffer.getvalue()


class Synthesizer:
    def __init__(self):
        self.signature = None
        self.model = None

    def synthesize(self, request: dict) -> bytes:
        import sherpa_onnx

        options = request["options"]
        # VITS 噪声项在加载时生效，语速、音色和参考录音可逐句切换。
        signature = (request["engine"], request["folder"], request["signature"], request["threads"],
                     options.get("noise_scale"), options.get("noise_scale_w"))
        if signature != self.signature:
            self.model = self.signature = None
            self.model = _load(request)
            self.signature = signature
        config = sherpa_onnx.GenerationConfig()
        if "speed" in options:
            config.speed = options["speed"]
        if "silence_scale" in options:
            config.silence_scale = options["silence_scale"]
        if request["engine"] == "zipvoice":
            _reference(config, request)
            config.num_steps = options["num_steps"]
            if "guidance_scale" in options:
                config.extra = {"guidance_scale": str(options["guidance_scale"])}
        else:
            sid = options.get("speaker", 0)
            if not 0 <= sid < max(1, self.model.num_speakers):
                raise SynthesisError("tts_speaker_invalid", "说话人编号超出模型范围", 422)
            config.sid = sid
            if "emotion_id" in options:
                config.extra = {"emotion_id": str(options["emotion_id"])}

        print('{"started":true}', flush=True)
        if sys.stdin.readline().strip() != "continue":
            raise SystemExit
        return _wav(self.model.generate(request["text"], config))
