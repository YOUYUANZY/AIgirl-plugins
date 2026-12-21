"""实例音色库。每个克隆音色将参考 WAV 和原文一起提交。"""

from base64 import b64decode
from binascii import Error as Base64Error
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4
import json
import re

from pydantic import BaseModel
from harness_host.sdk import PluginError


FORMATS = {"wav": "wav", "mp3": "mp3", "m4a": "mov", "flac": "flac", "ogg": "ogg", "webm": "webm"}
CUSTOM = re.compile(r"clone_[0-9a-f]{32}")


class Voice(BaseModel):
    title: str
    audio: Path
    transcript: str


def reference_wav(encoded, limits, audio, check_cancelled):
    if len(encoded) > 4 * ((limits["max_bytes"] + 2) // 3):
        raise PluginError("reference_too_large", "参考录音超过大小限制", 413)
    try:
        data = b64decode(encoded, validate=True)
    except (ValueError, Base64Error) as error:
        raise PluginError("reference_invalid", "无法读取上传的音频", 422) from error
    if len(data) > limits["max_bytes"]:
        raise PluginError("reference_too_large", "参考录音超过大小限制", 413)
    return audio.reference(data, limits, ",".join(FORMATS.values()), check_cancelled)


class VoiceLibrary:
    def __init__(self, builtin, legacy):
        self.legacy = legacy
        self.builtin = builtin

    def find(self, directory, name):
        if name in self.builtin:
            return self.builtin[name]
        if name in self.legacy and self.legacy[name].audio.is_file():
            return self.legacy[name]
        if not name or not CUSTOM.fullmatch(name):
            return None
        folder = directory / "voices" / name
        try:
            info = json.loads((folder / "voice.json").read_text(encoding="utf-8"))
            return Voice(title=info["title"], transcript=info["transcript"], audio=folder / "reference.wav")
        except FileNotFoundError:
            return None

    def choices(self, directory):
        voices = {key: val for key, val in self.legacy.items() if val.audio.is_file()}
        voices.update(self.builtin)
        for folder in sorted((directory / "voices").glob("clone_*")):
            voice = self.find(directory, folder.name)
            if voice:
                voices[folder.name] = voice
        return [{"id": name, "title": voice.title, "ready": voice.audio.is_file(), "custom": name not in self.builtin and name not in self.legacy}
                for name, voice in sorted(voices.items(), key=lambda item: item[1].title.casefold())]

    def add(self, directory, title, transcript, audio):
        library = directory / "voices"
        library.mkdir(exist_ok=True)
        identifier = "clone_" + uuid4().hex
        with TemporaryDirectory(dir=library) as staging:
            folder = Path(staging)
            (folder / "reference.wav").write_bytes(audio)
            (folder / "voice.json").write_text(json.dumps({"title": title, "transcript": transcript},
                                                         ensure_ascii=False), encoding="utf-8")
            folder.rename(library / identifier)
        return identifier
