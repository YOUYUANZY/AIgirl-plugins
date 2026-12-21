"""通过预设插件的独立 V8 进程执行模板。"""
from functools import cached_property
import json
from queue import Empty, Queue
from threading import Lock, Thread
from time import monotonic

from harness_host.sdk import PluginError


class PresetScriptError(ValueError):
    def __init__(self, message, *, code="preset_script_error", diagnostics=()):
        super().__init__(message)
        self.code = code
        self.diagnostics = [dict(item) for item in diagnostics]


def exchange(process, request, response):
    try:
        view = memoryview(request)
        while view:
            written = process.stdin.write(view)
            if not written:
                raise EOFError
            view = view[written:]
        result = bytearray()
        while not result.endswith(b"\n"):
            chunk = process.stdout.read(65536)
            if not chunk:
                raise EOFError
            result.extend(chunk)
        response.put(json.loads(result))
    except (EOFError, OSError, ValueError):
        response.put(None)


class TemplateRuntime:
    def __init__(self, timeout_seconds, heap_bytes, worker):
        self.timeout_seconds = timeout_seconds
        self.heap_bytes = heap_bytes
        self.worker = worker
        self.lock = Lock()

    @cached_property
    def bindings(self):
        return self.evaluate("catalog", {})

    def evaluate(self, action, payload, *, deadline=None, check_cancelled=None):
        deadline = deadline if deadline is not None else monotonic() + self.timeout_seconds

        def interval():
            if check_cancelled:
                check_cancelled()
            remaining = deadline - monotonic()
            if remaining <= 0:
                raise PresetScriptError("预设编译超时", code="preset_script_timeout")
            return min(remaining, 0.1)

        request = (json.dumps({"action": action, "payload": payload, "heap": self.heap_bytes},
                              allow_nan=False) + "\n").encode()
        while not self.lock.acquire(timeout=interval()):
            pass
        try:
            interval()
            response = Queue()
            process = self.worker.start()
            thread = Thread(target=exchange, args=(process, request, response), daemon=True)
            thread.start()
            try:
                while True:
                    try:
                        output = response.get(timeout=interval())
                        break
                    except Empty:
                        continue
                if not isinstance(output, dict):
                    raise PluginError("preset_runtime_missing", "预设引擎异常退出，请检查插件是否完整", 503)
                interval()
            except BaseException:
                self.worker.stop()
                raise
            finally:
                thread.join()
        finally:
            self.lock.release()
        if "error" in output:
            diagnostic = output["error"]
            raise PresetScriptError(diagnostic["message"], code=diagnostic["code"],
                                    diagnostics=output.get("diagnostics", ()))
        return output
