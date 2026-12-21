"""每个请求在全新的 V8 中执行。宿主端负责截止时间与停止。"""
import json
from pathlib import Path
import sys

from py_mini_racer import JSEvalException, mini_racer


def source(projection):
    files = ["vendor/ejs-3.1.10.min.js", "vendor/moment-2.30.1.min.js"]
    if projection:
        files.append("vendor/st-macros/deps/seedrandom.js")
    else:
        files.extend(["vendor/st-macros/st-macros.bundle.js", "engine/macros.js"])
    files.append("engine/runtime.js")
    root = Path(__file__).resolve().parents[2]
    return "\n".join((root / file).read_text("utf8") for file in files)


scripts = {key: source(key) for key in (True, False)}
for line in sys.stdin:
    request = json.loads(line)
    memory = request.pop("heap")
    code = scripts[request["action"] == "project"] + "\n;JSON.stringify(AIGirlPreset.evaluate(" + json.dumps(request) + "))"
    try:
        with mini_racer() as engine:
            engine.set_hard_memory_limit(memory)
            result = engine.eval(code)
    except JSEvalException as exc:
        result = json.dumps({"error": {"message": f"本机预设运行失败（{type(exc).__name__}）",
                                       "code": "preset_script_error"}})
    print(result, flush=True)
