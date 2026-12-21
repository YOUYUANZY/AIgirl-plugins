"""Qwen3-TTS 0.1.1 的三种本机模型。只从独立环境中的 worker.py 导入。"""


class QwenEngine:
    def __init__(self, model_dir, torch):
        from qwen_tts import Qwen3TTSModel

        cuda = torch.cuda.is_available()
        dtype = torch.float32
        if cuda:
            dtype = torch.bfloat16 if torch.cuda.is_bf16_supported() else torch.float16
        self.model = Qwen3TTSModel.from_pretrained(
            model_dir, local_files_only=True, device_map="cuda:0" if cuda else "cpu", dtype=dtype,
        )
        # 高层接口会把达到 token 上限的结果也解码为波形。检查单句的实际停止标记。
        talker = self.model.model.talker
        generate = talker.generate
        self.ended = False

        def observe(**kwargs):
            result = generate(**kwargs)
            self.ended = int(result.sequences[0, -1]) == kwargs["eos_token_id"]
            return result

        talker.generate = observe

    def synthesize(self, request):
        self.ended = False
        options = request["options"]
        args = {"text": request["text"]}
        if "language" in options:
            args["language"] = options["language"]
        variant = self.model.model.tts_model_type
        if variant == "base":
            wavs, sr = self.model.generate_voice_clone(**args, ref_audio=request["reference_audio"],
                                                      ref_text=request["reference_text"])
        elif variant == "custom_voice":
            if request["delivery"] and self.model.model.tts_model_size == "1b7":
                args["instruct"] = request["delivery"]
            wavs, sr = self.model.generate_custom_voice(**args, speaker=options["speaker"])
        elif variant == "voice_design" and request["delivery"]:
            wavs, sr = self.model.generate_voice_design(**args, instruct=request["delivery"])
        else:
            raise ValueError("voice model or instruction")
        if not self.ended:
            return None
        wave, = wavs
        return wave, sr
