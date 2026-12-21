"""本机模型目录。检查文件布局与配置，不导入推理库，也不读取权重。"""

from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from stat import S_ISREG

from .layouts import ASR_FILES, TTS_FILES, ModelFiles, metadata
from .profiles import ASR, TTS


def file_stamp(path: Path):
    try:
        info = path.stat()
    except OSError:
        return None
    if S_ISREG(info.st_mode) and info.st_size:
        return info.st_ino, info.st_size, info.st_mtime_ns
    return None


@dataclass(frozen=True)
class Candidate:
    engine: str
    path: Path
    files: dict[str, str]
    signature: tuple
    meta: dict
    issue: dict | None

    @property
    def id(self):
        return self.engine + ":" + sha256(str(self.path).encode("utf8")).hexdigest()[:20]


@dataclass(frozen=True)
class Detection:
    directory: Path
    candidates: tuple[Path, ...]
    signature: tuple
    issue: dict[str, str] | None

    @property
    def selected(self) -> Path | None:
        return self.candidates[0] if self.candidates else None

    def page(self):
        return {"directory": str(self.directory), "selected": self.selected.name if self.selected else None,
                "path": str(self.selected) if self.selected else None,
                "candidates": [folder.name for folder in self.candidates], "issue": self.issue}


def infer(kind, path, names):
    label = path.name.lower().replace("_", "-")
    if kind == "asr":
        if "streaming" in label and "non-streaming" not in label:
            return ""
        for marker, key in (("funasr-nano", "funasr_nano"), ("qwen3-asr", "qwen3_asr"),
                            ("whisper", "whisper"), ("zipformer-ctc", "zipformer_ctc"),
                            ("zipformer", "zipformer"), ("paraformer", "paraformer"),
                            ("sense-voice", "sensevoice"), ("sensevoice", "sensevoice")):
            if marker in label:
                return key
        if "conv_frontend.onnx" in names:
            return "qwen3_asr"
        if any(n.startswith("encoder_adaptor.") for n in names):
            return "funasr_nano"
        if any(n.endswith("-tokens.txt") for n in names):
            return "whisper"
        if any(n.startswith("joiner") for n in names):
            return "zipformer"
        if names & {"tokens.txt", "model.int8.onnx", "model.onnx"}:
            return "sensevoice"
    else:
        if "cosyvoice3.yaml" in names:
            return "cosyvoice3"
        if "cosyvoice2.yaml" in names:
            return "cosyvoice2"
        if "qwen3-tts" in label or ("config.json" in names and "speech_tokenizer" in names):
            return "qwen3_tts"
        for marker, key in (("zipvoice", "zipvoice"), ("kokoro", "kokoro"), ("kitten", "kitten"),
                            ("piper", "piper"), ("vits", "vits"), ("cosyvoice3", "cosyvoice3"),
                            ("cosyvoice2", "cosyvoice2")):
            if marker in label:
                return key
        if "voices.bin" in names:
            raise ValueError("Kokoro 与 Kitten 的文件相近，请在 voice-model.toml 指定 engine")
        if "vocos_24khz.onnx" in names:
            return "zipvoice"
        if "tokens.txt" in names and "lexicon.txt" in names:
            return "vits"
    return ""


def inspect_folder(kind, path, runtimes, preferred):
    if not path.is_dir():
        return None
    names = {p.name for p in path.iterdir()}
    if not names:
        return None
    if "config.json" in names and not (path / "config.json").resolve().is_relative_to(path.resolve()):
        return None
    override = path / "voice-model.toml"
    engines = ASR if kind == "asr" else TTS
    engine, files, meta = "", {}, {}
    try:
        if override.name in names and not override.resolve().is_relative_to(path.resolve()):
            raise ValueError("模型配置必须在模型目录内")
        declared = metadata(override, toml=True) if override.name in names else {}
        if declared:
            engine = declared.get("engine")
            if not isinstance(engine, str) or engine not in engines:
                engine = ""
                raise ValueError("voice-model.toml 中的 engine 不适用于此目录")
            if engine == "vits" and "num_emotions" in declared:
                n = declared["num_emotions"]
                if type(n) is not int or not 1 <= n <= 256:
                    raise ValueError("请核对模型支持的情绪数量")
                meta["num_emotions"] = n
            meta["hint"] = "已指定类型"
        else:
            engine = infer(kind, path, names)
            if not engine:
                return None
            if engine == "sensevoice" and "sense" not in path.name.lower() and path.name != preferred:
                meta["hint"] = "按旧目录推断，如为其他引擎请指定类型"
        spec = engines[engine]
        folder = ModelFiles(path, names, meta)
        files = spec.layout(folder)
        if kind == "tts" and spec.runtime == "audio":
            files = folder.sherpa_tts(files)
        stamps = [file_stamp(override)]
        absent = []
        for key, value in files.items():
            if key == "tokenizer":
                continue
            item = path / value
            if not item.resolve().is_relative_to(path.resolve()):
                raise ValueError("模型文件必须在模型目录内")
            if key == "data_dir":
                stamp = (file_stamp(item / "phondata"), file_stamp(item / "phontab"))
                if not all(stamp):
                    absent.append(value + "/phondata、phontab")
            else:
                stamp = file_stamp(item)
                if not stamp:
                    absent.append(value)
            stamps.append(stamp)
        if spec.runtime == "cosyvoice":
            stamps.append(file_stamp(path / "CosyVoice-BlankEN/generation_config.json"))
        problems = ["模型配置或文件缺少、为空：" + "、".join(absent)] if absent else []
        for title, part in runtimes.get(engine, ()):
            stamp = file_stamp(part)
            if not stamp:
                problems.append(f"缺少{title}：{part}")
            stamps.append(stamp)
        meta["incomplete"] = bool(absent)
        signature = (engine, str(path), tuple(stamps))
    except (OSError, TypeError, ValueError, AttributeError, RecursionError) as exc:
        problems = [str(exc) if type(exc) is ValueError else "无法解析模型配置，请核对文件"]
        signature = ()
        meta["incomplete"] = True
    issue = {"code": kind + "_resources_missing", "reason": "。".join(problems)} if problems else None
    return Candidate(engine, path, files, signature, meta, issue)


@dataclass(frozen=True)
class ModelDirectory:
    directory: Path
    preferred: str
    legacy: Path | None = None

    def folders(self):
        yield self.directory / self.preferred
        yield self.directory
        try:
            children = sorted(self.directory.iterdir(), key=lambda p: (p.name.casefold(), p.name))
        except OSError:
            children = []
        for child in children:
            if child != self.directory / self.preferred and child.is_dir():
                yield child
        if self.legacy:
            yield self.legacy / self.preferred

    def scan(self, kind, runtimes=None):
        found = []
        for path in self.folders():
            try:
                root = self.legacy if self.legacy and path == self.legacy / self.preferred else self.directory
                if not path.resolve().is_relative_to(root.resolve()):
                    continue
                item = inspect_folder(kind, path, runtimes or {}, self.preferred)
                if item:
                    found.append(item)
            except (OSError, RuntimeError):
                continue
        return found

    def detect(self, kind: str, runtime: tuple[tuple[str, Path], ...] = ()) -> Detection:
        return self.automatic(kind, self.scan(kind, {"cosyvoice3": runtime}), runtime)

    def automatic(self, kind: str, items: list[Candidate], runtime: tuple[tuple[str, Path], ...] = ()) -> Detection:
        if kind == "tts":
            items = [x for x in items if x.engine == "cosyvoice3"]
        usable = [x for x in items if not x.meta.get("incomplete")]
        if usable:
            return Detection(self.directory, tuple(x.path for x in usable), usable[0].signature, usable[0].issue)
        if items:
            issue = items[0].issue
        else:
            names = ASR_FILES if kind == "asr" else TTS_FILES
            reason = "模型配置或文件缺少、为空：" + "、".join(names)
            for name, path in runtime:
                if not file_stamp(path):
                    reason += f"。缺少{name}：{path}"
            issue = {"code": kind + "_resources_missing", "reason": reason}
        return Detection(self.directory, (), (), issue)
