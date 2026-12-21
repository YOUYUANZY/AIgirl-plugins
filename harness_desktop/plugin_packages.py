"""Assemble private Windows libraries from the exact distributions in the build interpreter."""
import argparse
from importlib.metadata import distribution
from pathlib import Path
from shutil import copyfile, copytree
from tempfile import TemporaryDirectory
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED, ZIP_LZMA
import json
import re
import sys
import tomllib
from time import sleep

if __package__:
    from . import voice_ffmpeg
else:
    import voice_ffmpeg

ROOT = Path(__file__).resolve().parents[1]
COMPONENTS = {"presets": ("engine", "requirements.txt"), "voice": ("audio", "requirements-asr.txt")}


def prepare(plugin: str, folder: Path, *, release: bool = False):
    component, requirements = COMPONENTS[plugin]
    versions = dict(line.split("==") for line in (folder / requirements).read_text("utf8").splitlines()
                    if line and not line.startswith("#"))
    if plugin == "voice":
        versions["sherpa-onnx-core"] = versions["sherpa-onnx"]
    libraries = voice_ffmpeg.release_libraries() if release and plugin == "voice" else []
    dest = folder / "workers" / component / "dependencies"
    if dest.exists():
        if release or json.loads((dest / "versions.json").read_text("utf8")) != versions:
            raise ValueError(f"请先移走旧组件目录 {dest}")
        return
    with TemporaryDirectory(dir=dest.parent) as temporary:
        stage = Path(temporary) / "dependencies"
        for name, version in versions.items():
            dist = distribution(name)
            if dist.version != version:
                raise ValueError(f"需要 {name}=={version}，当前为 {dist.version}")
            for path in dist.files:
                if path.is_absolute() or {"..", "__pycache__", "tests", "test"} & set(path.parts):
                    continue
                if libraries and path.parts[0] == "av.libs":
                    continue
                if path.suffix in {".pyc", ".pyi", ".pxd", ".pyx", ".h", ".hpp", ".lib"}:
                    continue
                if path.name in {"RECORD", "direct_url.json", "INSTALLER", "REQUESTED"}:
                    continue
                target = stage / path
                target.parent.mkdir(parents=True, exist_ok=True)
                copyfile(path.locate(), target)
        if libraries:
            libs = stage / "av.libs"
            libs.mkdir()
            for library in libraries:
                copyfile(library, libs / library.name)
            copyfile(voice_ffmpeg.CACHE / "build.json", libs / "build.json")
            versions["ffmpeg-audio"] = voice_ffmpeg.VERSION
        if plugin == "presets":
            # V8 reads its narrow ICU path in the Windows system code page. The component cwd is fixed.
            library = stage / "py_mini_racer/_dll.py"
            src = library.read_text("utf8")
            old = 'str(icu_data_path).encode("utf-8")'
            if src.count(old) != 1:
                raise ValueError("mini-racer ICU 路径接口有变化")
            library.write_text(src.replace(old, 'b"dependencies/py_mini_racer/icudtl.dat"'), "utf8")
        (stage / "versions.json").write_text(json.dumps(versions, indent=2), "utf8")
        # Windows may briefly hold a fresh native DLL open for scanning.
        for attempt in range(8):
            try:
                stage.rename(dest)
                break
            except PermissionError:
                if dest.exists() or attempt == 7:
                    raise
                sleep(0.1 * (attempt + 1))


def package(plugin: str, output: Path, *, source_root: Path = ROOT / "plugins") -> Path:
    if not re.fullmatch(r"[a-z][a-z0-9_]*", plugin):
        raise ValueError("无效的插件 ID")
    output.mkdir(parents=True, exist_ok=True)
    source = source_root / plugin
    # 发布时重新按清单收集组件，避免将开发机上残留的文件和本地配置装入发行库。
    with TemporaryDirectory(dir=output.parent) as tmp:
        def omit(folder, names):
            return {"dependencies", "__pycache__", ".git", ".pytest_cache", "node_modules"} & set(names)

        folder = copytree(source, Path(tmp) / plugin, ignore=omit, symlinks=True)
        return _archive(plugin, output, folder)


def add_file(archive: ZipFile, name: str, payload: bytes, *, compression: int = ZIP_DEFLATED):
    # ZipInfo 使用固定时间，复制或重新装配相同文件不会改变插件摘要。
    archive.writestr(ZipInfo(name), payload, compress_type=compression, compresslevel=7)


def voice_defaults(path: Path) -> bytes:
    """源码导出与 ZIP 均只带公开默认值，不分发开发者本机音色。"""
    text = path.read_text("utf8")
    defaults = text.partition("[voices")[0] + "[voices]\n"
    if tomllib.loads(defaults).get("voices") != {}:
        raise ValueError("语音配置含非空音色")
    return defaults.encode()


def _archive(plugin: str, output: Path, folder: Path) -> Path:
    meta = json.loads((folder / "plugin.json").read_text("utf8"))
    if meta["id"] != plugin or not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+(?:-[a-zA-Z0-9.-]+)?", meta["version"]):
        raise ValueError("插件 ID 或版本不匹配")
    if plugin in COMPONENTS:
        prepare(plugin, folder, release=True)
    output.mkdir(exist_ok=True, parents=True)
    dest = output / f'{plugin}-{meta["version"]}.zip'
    with ZipFile(dest, "w", ZIP_DEFLATED, compresslevel=7) as archive:
        for item in sorted(folder.rglob("*")):
            name = item.relative_to(folder)
            if item.is_symlink() or not item.resolve().is_relative_to(folder.resolve()):
                raise ValueError(name)
            if "__pycache__" in name.parts or item.is_dir():
                continue
            if plugin not in COMPONENTS and item.name == "README.md":
                continue  # 保持已发布的标准插件 ZIP 字节不变。
            if item.suffix.lower() in {".wav", ".onnx", ".pt", ".safetensors", ".mp3",
                                                            ".pyc", ".key", ".pem", ".bak", ".zip", ".db"} or item.name.startswith(".env"):
                raise ValueError(name)
            if plugin == "voice" and name.as_posix() == "config.toml":
                add_file(archive, "config.toml", voice_defaults(item))
            else:
                payload = item.read_bytes()
                large_library = (plugin == "voice" and item.suffix.lower() in {".pyd", ".dll"}
                                 and len(payload) >= 256 * 1024)
                add_file(archive, name.as_posix(), payload, compression=ZIP_LZMA if large_library else ZIP_DEFLATED)
        if plugin == "presets" and not (folder / "LICENSE").exists():
            add_file(archive, "LICENSE", (folder / "vendor/st-macros/upstream/LICENSE").read_bytes())
    return dest


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("plugins", nargs="+", choices=COMPONENTS)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if sys.version_info[:2] != (3, 12) or sys.platform != "win32" or sys.maxsize < 2**32:
        parser.error("需要 Windows CPython 3.12 x64")
    for key in args.plugins:
        prepare(key, ROOT / "plugins" / key)
        if args.output:
            print(package(key, args.output))
