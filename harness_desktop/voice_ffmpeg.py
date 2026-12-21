"""为语音发行包构建 PyAV 所需的 Windows x64 FFmpeg 共享库。"""
import argparse
from hashlib import file_digest, sha256
from importlib.metadata import distribution
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tarfile
from tempfile import TemporaryDirectory


VERSION = "8.1.2"
SOURCE_SHA256 = "464beb5e7bf0c311e68b45ae2f04e9cc2af88851abb4082231742a74d97b524c"
CACHE = Path(__file__).resolve().parents[1] / "runtime/release-tools" / f"voice-ffmpeg-{VERSION}"
OPTIONS = (
    "--disable-autodetect", "--disable-everything", "--disable-programs", "--disable-debug",
    "--disable-doc", "--disable-static", "--enable-shared", "--disable-x86asm", "--disable-network",
    "--enable-small", "--enable-demuxer=matroska,mov,wav,mp3,flac,ogg",
    "--enable-decoder=opus,vorbis,aac,aac_latm,alac,mp3float,mp3adufloat,mp3on4float,mp2float,"
    "mp1float,flac,pcm_*,adpcm_*,wmav1,wmav2,ac3,eac3,amrnb,amrwb,speex,wavpack,ape",
    "--enable-parser=aac,aac_latm,ac3,flac,mpegaudio,opus,vorbis",
    "--enable-filter=aresample,aformat,anull", "--enable-protocol=pipe",
    "--extra-ldflags=-static-libgcc -Wl,--no-insert-timestamp,-s",
)


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def library_names() -> dict[str, str]:
    # PyAV wheel 的扩展模块按完整 DLL 文件名导入，包括 delvewheel 生成的后缀。
    av = distribution("av")
    if av.version != "18.1.0":
        raise ValueError("需要 Windows x64 PyAV 18.1.0")
    names = {}
    for name in ("avcodec", "avdevice", "avfilter", "avformat", "avutil", "swresample", "swscale"):
        dll, = [p.name for p in av.files if p.parts[0] == "av.libs"
                and re.fullmatch(rf"{name}-[0-9]+-[0-9a-f]{{32}}\.dll", p.name)]
        names[name] = dll
    return names


def manifest(folder: Path) -> dict:
    names = [*library_names().values(), "libwinpthread-1.dll"]
    if {p.name for p in folder.glob("*.dll")} != set(names):
        raise ValueError(f"语音 FFmpeg 库不完整或有额外依赖，请重新构建 {folder}")
    script = Path(__file__).read_bytes().replace(b"\r\n", b"\n")
    return {"build": sha256(script).hexdigest(), "source": SOURCE_SHA256, "version": VERSION,
            "libraries": {name: digest(folder / name) for name in names}}


def release_libraries() -> list[Path]:
    record = CACHE / "build.json"
    if not record.is_file():
        raise ValueError("请先按语音插件构建说明运行 harness_desktop/voice_ffmpeg.py")
    data = manifest(CACHE)
    if json.loads(record.read_text("utf8")) != data:
        raise ValueError(f"语音 FFmpeg 库或构建参数已变，请重新构建 {CACHE}")
    return [CACHE / name for name in data["libraries"]]


def build(archive: Path, msys: Path, jobs: int):
    if digest(archive) != SOURCE_SHA256:
        raise ValueError(f"需要官方 ffmpeg-{VERSION}.tar.xz，SHA-256 不符")
    if CACHE.exists():
        raise FileExistsError(f"请先检查并移走已有的生成目录 {CACHE}")
    names = library_names()
    ucrt, tools = msys / "ucrt64/bin", msys / "usr/bin"
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=CACHE.parent) as work:
        root = Path(work)
        with tarfile.open(archive, "r:xz") as source:
            source.extractall(root, filter="data")
        src = root / f"ffmpeg-{VERSION}"
        env = dict(os.environ, MSYSTEM="UCRT64", LC_ALL="C", SOURCE_DATE_EPOCH="1704067200",
                   PATH=os.pathsep.join(map(str, (ucrt, tools, Path(os.environ["SystemRoot"]) / "System32"))),
                   TMP=work, TEMP=work, HOME=work)
        subprocess.run([tools / "bash.exe", "./configure", *OPTIONS], env=env, cwd=src, check=True)
        targets = [f"DLL_{name}={dll}" for name, dll in names.items()]
        subprocess.run([tools / "make.exe", f"-j{jobs}", "SLIBNAME_WITH_MAJOR=$(DLL_$(NAME))", *targets],
                       env=env, cwd=src, check=True)
        output = root / "audio"
        output.mkdir()
        for name, dll in names.items():
            shutil.copyfile(src / f"lib{name}" / dll, output / dll)
        shutil.copyfile(ucrt / "libwinpthread-1.dll", output / "libwinpthread-1.dll")
        (output / "build.json").write_text(json.dumps(manifest(output), indent=2), "utf8", newline="\n")
        output.rename(CACHE)
    print(CACHE)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path, help=f"ffmpeg-{VERSION}.tar.xz")
    parser.add_argument("--msys2", type=Path, required=True, help="MSYS2 根目录")
    parser.add_argument("--jobs", type=int, default=4)
    args = parser.parse_args()
    if args.jobs < 1:
        parser.error("--jobs 需要正整数")
    build(args.archive, args.msys2.resolve(), args.jobs)
