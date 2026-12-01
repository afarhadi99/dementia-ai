import wave
from io import BytesIO
from pathlib import Path

import modal

MODEL_DIR = Path("/models")
WHISPER_REPO = "Systran/faster-whisper-base.en"
WHISPER_REVISION = "3d3d5dee26484f91867d81cb899cfcf72b96be6c"
QWEN_REPO = "Qwen/Qwen2.5-1.5B-Instruct"
QWEN_REVISION = "989aa7980e4cf806f80c7fef2b1adb7bc71aa306"
PIPER_REPO = "rhasspy/piper-voices"
PIPER_REVISION = "5ec43b186ef915a195d3ddbcfd9916e76c503c3f"
VOICE_FILE = "en/en_US/ljspeech/medium/en_US-ljspeech-medium.onnx"

app = modal.App("dementia-ai-inference")


def download_models():
    from huggingface_hub import snapshot_download

    snapshot_download(
        WHISPER_REPO,
        revision=WHISPER_REVISION,
        local_dir=MODEL_DIR / "whisper",
        allow_patterns=["*.json", "model.bin", "vocabulary.txt", "README.md"],
    )
    snapshot_download(
        QWEN_REPO,
        revision=QWEN_REVISION,
        local_dir=MODEL_DIR / "qwen",
        allow_patterns=["*.json", "*.safetensors", "merges.txt", "LICENSE"],
    )
    snapshot_download(
        PIPER_REPO,
        revision=PIPER_REVISION,
        local_dir=MODEL_DIR / "piper",
        allow_patterns=[
            VOICE_FILE,
            VOICE_FILE + ".json",
            "en/en_US/ljspeech/medium/MODEL_CARD",
        ],
    )


image = (
    modal.Image.debian_slim(python_version="3.11")
    .uv_pip_install("huggingface-hub==0.36.0")
    .run_function(download_models)
    .uv_pip_install(
        "av==16.1.0",
        "ctranslate2==4.7.1",
        "fastapi==0.136.0",
        "faster-whisper==1.2.1",
        "numpy==2.2.6",
        "piper-tts==1.4.1",
        "python-multipart==0.0.34",
        "starlette==1.0.0",
        "torch==2.8.0",
        "transformers==4.57.6",
    )
    .env({"HF_HUB_OFFLINE": "1", "TOKENIZERS_PARALLELISM": "false"})
    .add_local_python_source("inference")
)


@app.cls(image=image, gpu="L4", cpu=2.0, memory=8192, timeout=120, max_containers=1)
class Inference:
    @modal.enter()
    def load_models(self):
        import torch
        from faster_whisper import WhisperModel
        from piper import PiperVoice, SynthesisConfig
        from transformers import AutoModelForCausalLM, AutoTokenizer

        self.whisper = WhisperModel(
            str(MODEL_DIR / "whisper"), device="cpu", compute_type="int8", cpu_threads=2
        )
        self.voice = PiperVoice.load(MODEL_DIR / "piper" / VOICE_FILE)
        self.voice_config = SynthesisConfig(length_scale=1.12)
        self.tokenizer = AutoTokenizer.from_pretrained(
            MODEL_DIR / "qwen", local_files_only=True
        )
        self.llm = (
            AutoModelForCausalLM.from_pretrained(
                MODEL_DIR / "qwen",
                local_files_only=True,
                use_safetensors=True,
                dtype=torch.bfloat16,
            )
            .to("cuda")
            .eval()
        )

    @modal.asgi_app(label="dementia-inference", requires_proxy_auth=True)
    def web(self):
        from inference.turn import create_app

        return create_app(self)

    def transcribe(self, audio, audio_format):
        from inference.turn import decode_audio

        waveform = decode_audio(audio, audio_format)
        segments, _ = self.whisper.transcribe(
            waveform,
            language="en",
            beam_size=1,
            vad_filter=True,
            condition_on_previous_text=False,
        )
        return " ".join(segment.text.strip() for segment in segments)

    def reply(self, transcript, history):
        import torch

        from inference.turn import SYSTEM_PROMPT

        dialogue = [*history, {"role": "user", "content": transcript}]
        # Keep literal chat delimiters in submitted dialogue from changing its role.
        messages = [{"role": "system", "content": SYSTEM_PROMPT}]
        messages.extend(
            {
                "role": message["role"],
                "content": message["content"].replace("<|", "< |"),
            }
            for message in dialogue
        )
        inputs = self.tokenizer.apply_chat_template(
            messages,
            add_generation_prompt=True,
            tokenize=True,
            return_dict=True,
            return_tensors="pt",
        ).to(self.llm.device)
        with torch.inference_mode():
            output = self.llm.generate(**inputs, do_sample=False, max_new_tokens=110)
        return self.tokenizer.decode(
            output[0, inputs.input_ids.shape[-1] :], skip_special_tokens=True
        )

    def synthesize(self, reply):
        buffer = BytesIO()
        with wave.open(buffer, "wb") as wav:
            self.voice.synthesize_wav(reply, wav, syn_config=self.voice_config)
        audio = buffer.getvalue()
        return audio if len(audio) > 44 else b""
