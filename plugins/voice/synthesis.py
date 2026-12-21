"""串行调用本机独立合成环境。每个工作进程只加载一个指定的模型。"""

from io import BytesIO
import json
import os
from pathlib import Path
from queue import Empty, Queue
import subprocess
from tempfile import TemporaryDirectory
from threading import Lock, Thread
from time import monotonic
import wave

from harness_host.sdk import PluginError

from .profiles import TTS
from .resources import ModelDirectory, file_stamp


def _environment(cache: Path):
    # 运行库需要系统路径、CPU 和 GPU 设置，语音及聊天服务的凭据留在宿主。
    inherited = ("SystemRoot", "WINDIR", "PATH", "PATHEXT", "COMSPEC", "SystemDrive",
                 "USERPROFILE", "HOMEDRIVE", "HOMEPATH", "APPDATA", "LOCALAPPDATA", "ProgramData",
                 "ProgramFiles", "ProgramFiles(x86)", "NUMBER_OF_PROCESSORS", "PROCESSOR_ARCHITECTURE",
                 "CUDA_VISIBLE_DEVICES", "CUDA_PATH", "CUDA_HOME", "LD_LIBRARY_PATH")
    return {**{key: os.environ[key] for key in inherited if key in os.environ},
            "PYTHONNOUSERSITE": "1", "PYTHONIOENCODING": "utf-8", "HF_HUB_OFFLINE": "1",
            "TRANSFORMERS_OFFLINE": "1", "MPLBACKEND": "Agg", "HF_HOME": str(cache / "hf"),
            "TORCH_HOME": str(cache / "torch"), "MODELSCOPE_CACHE": str(cache / "modelscope"),
            "MPLCONFIGDIR": str(cache / "matplotlib"), "XDG_CACHE_HOME": str(cache),
            "TEMP": str(cache), "TMP": str(cache)}


def _read_wav(path: Path) -> bytes:
    try:
        data = path.read_bytes()
        with wave.open(BytesIO(data)) as wav:
            frames = wav.getnframes()
            if (not frames or wav.getsampwidth() != 2 or wav.getnchannels() != 1
                    or wav.getframerate() <= 0 or len(wav.readframes(frames)) != frames * 2):
                raise ValueError
        return data
    except (OSError, ValueError, EOFError, wave.Error) as error:
        raise PluginError("tts_invalid_audio", "本地合成未生成完整的 PCM 语音", 502) from error


class _SpeechWorker:
    source = None

    def __init__(self, python: Path, models: ModelDirectory, threads: int, timeout: float):
        self.python = python
        self.models = models
        self.model = models.directory / models.preferred
        self.signature = None
        self.threads = threads
        self.timeout = timeout
        self.lock = Lock()
        self.process = None
        self.reader = None
        self.responses = None

    def _start(self, cache: Path, item):
        if item is None:
            current = self.detect()
            folder, engine = current.selected, "cosyvoice3"
        else:
            current = item
            folder, engine = item.path, item.engine
        if current.issue:
            raise PluginError(current.issue["code"], current.issue["reason"], 503)
        signature = (engine, folder, current.signature, file_stamp(self.python))
        if self.process is not None and self.process.poll() is None and signature == self.signature:
            return
        self._stop()
        self.model = folder
        self.signature = signature
        process = subprocess.Popen(
            [str(self.python), "-B", "-s", "-u", str(Path(__file__).with_name("worker.py")), engine,
             str(self.source or ""), str(folder), str(self.threads)],
            cwd=cache, env=_environment(cache), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, encoding="utf-8", errors="replace",
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        responses = Queue()

        def drain():
            try:
                for line in process.stdout:
                    if line.startswith("VOICE "):
                        responses.put(json.loads(line[6:]))
            except (OSError, ValueError):
                pass
            finally:
                responses.put(None)

        self.process, self.responses = process, responses
        self.reader = Thread(target=drain, daemon=True)
        self.reader.start()

    def _stop(self):
        process = self.process
        if process is None:
            return
        try:
            process.stdin.close()
        except OSError:
            pass
        try:
            process.wait(timeout=2)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
        self.reader.join()
        process.stdout.close()
        self.process = self.reader = self.responses = None

    def close(self):
        with self.lock:
            self._stop()

    def synthesize(self, text, delivery, voice, cache, started, check_cancelled, *, item=None, options=None) -> bytes:
        deadline = monotonic() + self.timeout

        def interval():
            check_cancelled()
            remaining = deadline - monotonic()
            if remaining <= 0:
                raise PluginError("tts_timeout", "本地语音合成超时", 504)
            return min(0.1, remaining)

        clone = item is None or TTS[item.engine].needs_reference(item.meta)
        if clone and (voice is None or not voice.audio.is_file()):
            raise PluginError("voice_reference_missing", "已选音色的参考录音缺失", 503)
        with TemporaryDirectory(dir=cache) as temporary:
            output = Path(temporary) / "voice.wav"
            request = {"text": text, "delivery": delivery, "options": options or {}, "output": str(output)}
            if clone:
                request.update(reference_audio=str(voice.audio), reference_text=voice.transcript)
            while not self.lock.acquire(timeout=interval()):
                pass
            try:
                self._start(cache, item)
                self.process.stdin.write(json.dumps(request) + "\n")
                self.process.stdin.flush()
                while True:
                    try:
                        event = self.responses.get(timeout=interval())
                    except Empty:
                        continue
                    interval()
                    if event is None:
                        raise PluginError("tts_worker_exited", "合成进程退出，请核对环境与模型文件", 503)
                    if event["state"] == "started":
                        started()
                        self.process.stdin.write("continue\n")
                        self.process.stdin.flush()
                    elif event["state"] == "done":
                        return _read_wav(output)
                    elif event["state"] == "length_limit":
                        raise PluginError("tts_length_limit", "语音生成未正常收尾，请缩短这句话", 422)
                    else:
                        raise PluginError("tts_failed", "本地语音合成失败，请核对模型和音色设置", 502)
            except OSError as error:
                self._stop()
                raise PluginError("tts_worker_exited", "无法运行合成进程，请核对独立环境", 503) from error
            except BaseException:
                self._stop()
                raise
            finally:
                self.lock.release()


class CosyVoice(_SpeechWorker):
    def __init__(self, python: Path, source: Path, models: ModelDirectory, threads: int, timeout: float):
        super().__init__(python, models, threads, timeout)
        self._source = source

    @property
    def source(self):
        legacy = self.models.legacy
        if legacy and not self._source.exists() and (legacy / self._source.name).is_dir():
            return legacy / self._source.name
        return self._source

    @property
    def requirements(self):
        return (
            ("独立 Python", self.python),
            ("源码入口", self.source / "cosyvoice/cli/cosyvoice.py"),
            ("Matcha-TTS", self.source / "third_party/Matcha-TTS/matcha/utils/audio.py"),
        )

    def detect(self):
        return self.models.detect("tts", self.requirements)


class QwenTTS(_SpeechWorker):
    @property
    def requirements(self):
        return (("Qwen3-TTS 独立 Python", self.python),)

    def detect(self):
        raise PluginError("tts_resources_missing", "请先指定 Qwen3-TTS 模型", 503)
