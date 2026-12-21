"""在 CosyVoice 或 Qwen3-TTS 独立环境中串行合成，模型只加载一次。"""

import json
import os
from pathlib import Path
from queue import Queue
import sys
from threading import Thread


class CosyEngine:
    def __init__(self, engine, model_dir, torch):
        if engine == "cosyvoice2":
            from cosyvoice.cli.cosyvoice import CosyVoice2 as Backend
            self.prefix = ""
        elif engine == "cosyvoice3":
            from cosyvoice.cli.cosyvoice import CosyVoice3 as Backend
            self.prefix = (Path(__file__).parent / "prompts" / "cosyvoice.md").read_text(encoding="utf-8-sig").strip()
        else:
            raise ValueError("unknown engine")
        self.model = Backend(model_dir=model_dir, fp16=torch.cuda.is_available(), load_trt=False, load_vllm=False)
        # 上游只返回波形。计数区分正常停止与耗尽长度上限，后者整段丢弃。
        decode = self.model.model.llm.inference_wrapper
        self.ended = []

        def observed(lm_input, sampling, min_len, max_len, uuid):
            count = 0
            for token in decode(lm_input, sampling, min_len, max_len, uuid):
                count += 1
                yield token
            self.ended.append(count < max_len)

        self.model.model.llm.inference_wrapper = observed

    def synthesize(self, request):
        import numpy as np
        self.ended.clear()
        text, audio = request["text"], request["reference_audio"]
        options = {"stream": False, "text_frontend": False}
        if "speed" in request["options"]:
            options["speed"] = request["options"]["speed"]
        if request["delivery"]:
            prompt = f"{self.prefix} {request['delivery']}".strip() + "<|endofprompt|>"
            inference = self.model.inference_instruct2(text, prompt, audio, **options)
        else:
            prompt = (self.prefix + "<|endofprompt|>" if self.prefix else "") + request["reference_text"]
            inference = self.model.inference_zero_shot(text, prompt, audio, **options)
        chunks = [item["tts_speech"].detach().float().cpu().numpy().reshape(-1) for item in inference]
        if not self.ended or not all(self.ended):
            return None
        return np.concatenate(chunks), self.model.sample_rate


def main():
    engine, source, model_dir, threads = sys.argv[1:]
    if source:
        sys.path[:0] = [source, str(Path(source) / "third_party" / "Matcha-TTS")]
    protocol = sys.stdout
    sys.stdout = sys.stderr
    requests = Queue()

    def read_requests():
        for line in sys.stdin:
            requests.put(line)
        # 父宿主关闭管道时，原生推理线程也必须释放显存。
        os._exit(0)

    def reply(state):
        print("VOICE " + json.dumps({"state": state}), file=protocol, flush=True)

    import numpy as np
    import soundfile as sf
    import torch

    # Windows 数值库初始化可能访问标准输入，完成 DLL 加载后再启动管道读取。
    Thread(target=read_requests, daemon=True).start()
    torch.set_num_threads(int(threads))
    # 上游构造器可能把不存在的目录解释为在线模型标识。
    if not Path(model_dir).is_dir():
        raise FileNotFoundError(model_dir)
    if engine == "qwen3_tts":
        from qwen_worker import QwenEngine
        model = QwenEngine(model_dir, torch)
    else:
        model = CosyEngine(engine, model_dir, torch)
    while True:
        request = json.loads(requests.get())
        reply("started")
        if requests.get().strip() != "continue":
            return
        try:
            result = model.synthesize(request)
            if result is None:
                reply("length_limit")
                continue
            samples, rate = result
            samples = np.asarray(samples)
            if (samples.ndim != 1 or not samples.size or not np.isfinite(samples).all()
                    or not np.any(np.abs(samples) > 1 / 32768) or rate <= 0):
                raise ValueError("invalid waveform")
            sf.write(request["output"], samples, rate, subtype="PCM_16")
            reply("done")
        except Exception:
            reply("failed")


if __name__ == "__main__":
    main()
