"""本机语音模型的文件布局与配套元数据。"""

from dataclasses import dataclass
import json
from pathlib import Path
import re
import tomllib


ASR_FILES = ("model.int8.onnx", "tokens.txt")
TTS_FILES = (
    "cosyvoice3.yaml", "campplus.onnx", "speech_tokenizer_v3.onnx", "flow.pt", "hift.pt", "llm.pt",
    "CosyVoice-BlankEN/config.json", "CosyVoice-BlankEN/model.safetensors", "CosyVoice-BlankEN/merges.txt",
    "CosyVoice-BlankEN/vocab.json", "CosyVoice-BlankEN/tokenizer_config.json",
)


def metadata(path, *, toml=False):
    if path.stat().st_size > (8192 if toml else 1024 * 1024):
        raise ValueError("配置过大")
    data = path.read_text("utf-8-sig")
    obj = tomllib.loads(data) if toml else json.loads(data)
    if not isinstance(obj, dict):
        raise ValueError("配置格式无效")
    return obj


@dataclass
class ModelFiles:
    """解析同一目录的相对文件名，并记录由文件决定的模型变体。"""

    path: Path
    names: set[str]
    meta: dict

    def model(self, stem):
        quantized = stem + ".int8.onnx"
        full = stem + ".onnx"
        return full if full in self.names and quantized not in self.names else quantized

    def single_asr(self):
        return {"model": self.model("model"), "tokens": "tokens.txt"}

    def whisper(self):
        stems = {match[1] for name in self.names if (match := re.fullmatch(r"(.*)-encoder(?:\.int8)?\.onnx", name))}
        if len(stems) != 1:
            raise ValueError("请在一个目录中放置一组同前缀的 Whisper encoder、decoder 和 tokens")
        stem, = stems
        self.meta["english"] = stem.endswith(".en")
        return {"encoder": self.model(stem + "-encoder"), "decoder": self.model(stem + "-decoder"),
                "tokens": stem + "-tokens.txt"}

    def zipformer(self):
        suffixes = {re.sub(r"(?:\.int8)?\.onnx$", "", n[7:]) for n in self.names
                    if n.startswith("encoder") and n.endswith(".onnx")}
        if len(suffixes) != 1:
            raise ValueError("请放置一组同版本的 encoder、decoder、joiner 和 tokens.txt")
        suffix, = suffixes
        return {k: self.model(k + suffix) for k in ("encoder", "decoder", "joiner")} | {"tokens": "tokens.txt"}

    def _with_tokenizer(self, parts, folder, config):
        files = {k: self.model(k) for k in parts}
        files["tokenizer"] = folder
        for name in ("vocab.json", "merges.txt", config):
            files[name] = folder + "/" + name
        return files

    def qwen3_asr(self):
        return self._with_tokenizer(("conv_frontend", "encoder", "decoder"), "tokenizer", "tokenizer_config.json")

    def funasr_nano(self):
        return self._with_tokenizer(("encoder_adaptor", "llm", "embedding"), "Qwen3-0.6B", "tokenizer.json")

    def cosyvoice3(self):
        return {name: name for name in TTS_FILES}

    def cosyvoice2(self):
        required = (name.replace("cosyvoice3.", "cosyvoice2.").replace("_v3.", "_v2.") for name in TTS_FILES)
        return {name: name for name in required}

    def qwen3_tts(self):
        files = ("config.json", "generation_config.json", "preprocessor_config.json", "tokenizer_config.json",
                 "model.safetensors", "merges.txt", "vocab.json", "speech_tokenizer/config.json",
                 "speech_tokenizer/preprocessor_config.json", "speech_tokenizer/model.safetensors")
        if "config.json" in self.names:
            cfg = metadata(self.path / "config.json")
            variant, size = cfg.get("tts_model_type"), cfg.get("tts_model_size")
            if (cfg.get("model_type") != "qwen3_tts" or variant not in ("base", "voice_design", "custom_voice")
                    or size not in ("1b7", "0b6")):
                raise ValueError("请核对 Qwen3-TTS config.json 的类型和规格")
            speakers = cfg.get("talker_config", {}).get("spk_id", {})
            if variant == "custom_voice" and (not isinstance(speakers, dict) or not speakers):
                raise ValueError("缺少 CustomVoice 的说话人列表")
            self.meta.update(variant=variant, size=size, speakers=sorted(speakers or {}))
        return {name: name for name in files}

    def zipvoice(self):
        return dict(encoder=self.model("encoder"), decoder=self.model("decoder"), vocoder="vocos_24khz.onnx",
                    lexicon="lexicon.txt", data_dir="espeak-ng-data")

    def speaker_bank(self):
        options = ("model.onnx", "model.fp16.onnx", "model.int8.onnx")
        model = next((name for name in options if name in self.names), options[0])
        return dict(model=model, voices="voices.bin", data_dir="espeak-ng-data")

    def kokoro(self):
        files = self.speaker_bank()
        if "multi-lang" in self.path.name.lower() or self.names & {"lexicon-zh.txt", "lexicon-us-en.txt"}:
            files.update(lexicon_zh="lexicon-zh.txt", lexicon_en="lexicon-us-en.txt")
        return files

    def piper(self):
        options = [name for name in self.names if name.endswith(".onnx")]
        if len(options) != 1:
            raise ValueError("Piper 目录应有一个 sherpa 导出的 .onnx 模型")
        return dict(model=options[0], data_dir="espeak-ng-data")

    def vits(self):
        return dict(model=self.model("model"), lexicon="lexicon.txt")

    def sherpa_tts(self, files):
        files = {"tokens": "tokens.txt", **files}
        for stem in ("phone", "date", "number"):
            if stem + ".fst" in self.names:
                files[stem] = stem + ".fst"
        return files
