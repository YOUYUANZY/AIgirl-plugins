"""语音插件的独立音频进程。宿主确认计量起点后才允许推理。"""
from base64 import b64encode, b64decode
import json
from queue import Queue, Empty
from threading import Lock, Thread
from time import monotonic

from harness_host.sdk import PluginError

from .resources import ModelDirectory


def exchange(process, payload, events):
    try:
        view = memoryview(payload)
        while view:
            written = process.stdin.write(view)
            if not written:
                raise EOFError
            view = view[written:]
        while True:
            result = bytearray()
            while not result.endswith(b"\n"):
                chunk = process.stdout.read(65536)
                if not chunk:
                    raise EOFError
                result.extend(chunk)
            reply = json.loads(result)
            events.put(reply)
            if not reply.get("started"):
                return
    except (EOFError, OSError, ValueError, AttributeError):
        events.put(None)


class SenseVoice:
    def __init__(self, models: ModelDirectory, threads: int, max_seconds: int, worker, timeout: float, segment_seconds: int | None = None):
        self.models = models
        self.directory = models.directory / models.preferred
        self.threads = threads
        self.max_seconds = max_seconds
        self.segment_seconds = segment_seconds
        self.worker = worker
        self.timeout = timeout
        self.lock = Lock()

    def detect(self):
        return self.models.detect("asr")

    def reference(self, data, limits, formats, check_cancelled):
        result = self._call(data, {"action": "reference", "limits": limits, "formats": formats},
                            None, check_cancelled)
        return b64decode(result, validate=True)

    def cloud_wav(self, data, mime, check_cancelled):
        result = self._call(data, {"action": "wav", "mime": mime, "max_seconds": self.max_seconds},
                            None, check_cancelled)
        return b64decode(result, validate=True)

    def synthesize(self, item, options, text, voice, threads, started, check_cancelled, timeout):
        request = {"action": "synthesis", "engine": item.engine, "folder": str(item.path),
                   "files": item.files, "signature": item.signature, "threads": threads, "text": text,
                   "reference_audio": str(voice.audio) if voice else "",
                   "reference_text": voice.transcript if voice else "", "options": options}
        result = self._call(b"", request, started, check_cancelled, timeout=timeout)
        return b64decode(result, validate=True)

    def transcribe(self, data: bytes, mime: str, started, check_cancelled, *, item=None, options=None) -> str:
        return self._call(data, {"action": "transcribe", "mime": mime, "max_seconds": self.max_seconds,
                                 "threads": self.threads, "segment_seconds": self.segment_seconds,
                                 "options": options or {}}, started, check_cancelled, item=item)

    def _call(self, data, request, started, check_cancelled, *, item=None, timeout=None):
        deadline = monotonic() + (timeout or self.timeout)

        def interval():
            check_cancelled()
            remaining = deadline - monotonic()
            if remaining <= 0:
                raise PluginError("tts_timeout" if request["action"] == "synthesis" else "asr_timeout",
                                  "音频处理超时", 504)
            return min(0.1, remaining)

        while not self.lock.acquire(timeout=interval()):
            pass
        try:
            interval()
            if request["action"] == "transcribe":
                if item is None:
                    candidates = self.models.scan("asr")
                    item = next((entry for entry in candidates if not entry.issue), None)
                if item:
                    self.directory = item.path
                    request.update(folder=str(item.path), issue=item.issue, signature=item.signature,
                                   engine=item.engine, files=item.files)
                else:
                    request["issue"] = self.detect().issue or {"code": "asr_resources_missing", "reason": "缺少转写模型"}
            request["data"] = b64encode(data).decode("ascii")
            payload = (json.dumps(request, default=str) + "\n").encode()
            process = self.worker.start()
            events = Queue()
            thread = Thread(target=exchange, args=(process, payload, events), daemon=True)
            thread.start()
            try:
                while True:
                    try:
                        event = events.get(timeout=interval())
                    except Empty:
                        continue
                    interval()
                    if not event:
                        raise PluginError("tts_worker_exited" if request["action"] == "synthesis" else "asr_worker_exited",
                                          "语音组件异常退出，请检查语音插件", 503)
                    if not event.get("started"):
                        break
                    started()
                    process.stdin.write(b"continue\n")
            except BaseException:
                self.worker.stop()
                raise
            finally:
                thread.join()
            if "error" in event:
                raise PluginError(*event["error"])
            return event["value"]
        finally:
            self.lock.release()
