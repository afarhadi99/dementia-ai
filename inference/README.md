# Modal inference for the synthetic browser demo

The gateway submits one typed message or one recording, along with recent turns. Modal returns the transcript, a reply grounded in June's synthetic profile, and a spoken WAV. Recognized medication questions and dose-related follow-ups receive a fixed reply that directs June to a caregiver or pharmacist. The service processes recordings and dialogue for the active request.

## Deploy and connect the gateway

Use Python 3.11 and a Modal workspace with GPU access. From the repository root, install the Modal CLI in the project's Python environment, authenticate, and deploy. The first build downloads the pinned public weights into the image. Each running container reserves one L4 GPU and can scale down to zero when idle. [Modal GPU configuration](https://modal.com/docs/guide/gpu) · [Modal image model weights](https://modal.com/docs/guide/model-weights#storing-weights-in-the-modal-image)

```powershell
.\.venv\Scripts\python -m pip install -r inference/requirements.txt
.\.venv\Scripts\modal setup
.\.venv\Scripts\modal deploy -m inference.modal_app
```

Create a Modal Proxy Token for the environment you deployed to. Set the base URL printed by `modal deploy` and the proxy credentials in the gateway's environment, then restart the gateway. [Modal Proxy Tokens](https://modal.com/docs/guide/webhook-proxy-auth)

```powershell
$env:MODAL_INFERENCE_URL = 'https://your-workspace--dementia-inference.modal.run'
$env:MODAL_KEY = '<proxy token ID>'
$env:MODAL_SECRET = '<proxy token secret>'
```

## Turn endpoint

`POST /turn` accepts `multipart/form-data` with `text` or an `audio` file and an optional `history` field. History is a JSON string containing up to ten `user` or `assistant` messages with `role` and `content` fields. Text and individual messages are limited to 1,000 characters. Audio can be WebM, MP4, Ogg, or WAV, up to 10 MiB and 60 seconds. PyAV decodes samples to 16 kHz mono for Whisper.

The response contains `transcript`, `reply`, `audio_base64`, and `audio_type`. If synthesis fails, the reply still returns as a caption with both audio fields set to `null`. A `422` on an audio turn lets the gateway offer another recording or typed input. `413` signals that the recording exceeded a size or duration limit.

Once deployed, this synthetic smoke test prints the reply and its audio type.

```powershell
$response = curl.exe --fail-with-body --silent --show-error `
  -H "Modal-Key: $env:MODAL_KEY" `
  -H "Modal-Secret: $env:MODAL_SECRET" `
  --form-string 'text=Who is my granddaughter?' `
  --form-string 'history=[]' `
  "$env:MODAL_INFERENCE_URL/turn" | ConvertFrom-Json
$response.reply
$response.audio_type
```

## Models and local checks

| Stage | Model and license |
| --- | --- |
| English speech recognition on CPU | [Whisper base.en for CTranslate2, MIT](https://huggingface.co/Systran/faster-whisper-base.en/tree/3d3d5dee26484f91867d81cb899cfcf72b96be6c) |
| Reply generation on GPU | [Qwen2.5-1.5B-Instruct, Apache-2.0](https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct/tree/989aa7980e4cf806f80c7fef2b1adb7bc71aa306) |
| US English WAV synthesis on CPU | [Piper runtime, GPL-3.0](https://github.com/OHF-Voice/piper1-gpl/tree/v1.4.1) and [LJSpeech voice model card](https://huggingface.co/rhasspy/piper-voices/blob/5ec43b186ef915a195d3ddbcfd9916e76c503c3f/en/en_US/ljspeech/medium/MODEL_CARD) |

Run the route tests without starting Modal or downloading model weights.

```powershell
uv run --no-project --python 3.11 --with 'fastapi==0.136.0' --with 'starlette==1.0.0' --with 'python-multipart==0.0.34' --with 'av==16.1.0' --with 'numpy==2.2.6' --with 'httpx==0.28.1' python -m unittest inference.test_turn -v
```

The current service returns a complete reply after synthesis and uses the recent session turns supplied by the gateway. Evaluate actual model replies against the synthetic family, unknown facts, and medication scenarios, and measure warm and cold spoken turns before a pilot. The small reply model and keyword-based medication routing have limited coverage. Keep use to fictional profiles during this milestone.
