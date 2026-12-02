# Dementia companion prototype

Try a sample conversation as June, or create a local household and give the companion a familiar name and family details. The household companion can remember personal interests and stories across conversations when the person turns memory on. Use fictional details while testing the prototype.

## Start on Windows

Install Node.js 22 or newer, Python 3.11 and Docker. Household data lives in MongoDB, and the gateway uses multi-document transactions, so MongoDB must run as a replica set. Start a local single-node replica set once:

```powershell
docker run -d --name daylily-mongo -p 27017:27017 mongo:8.0 --replSet rs0 --bind_ip_all
docker exec daylily-mongo mongosh --quiet --eval "rs.initiate({_id:'rs0',members:[{_id:0,host:'localhost:27017'}]})"
```

The gateway connects to `mongodb://127.0.0.1:27017/?directConnection=true` by default. To use MongoDB Atlas or another server instead, set `MONGODB_URI` to its connection string. `MONGODB_DATABASE` chooses the database name and defaults to `daylily`. Then, from the repository root, run the following in PowerShell.

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python -m pip install -r gateway/requirements.txt
npm ci --prefix web
.\.venv\Scripts\python dev.py
```

Open [the companion on localhost](http://127.0.0.1:3000). Choose **Talk** to hear the greeting, then type a question about Maya or June's garden. The default demo plays bundled audio for its scripted replies. Captions work independently of audio playback.

On macOS or Linux, create the environment with `python3.11 -m venv .venv` and use `.venv/bin/python` for the Python commands. The launcher runs both services on loopback. Set `WEB_PORT` or `GATEWAY_PORT` to choose different local ports. Press Ctrl+C to stop.

## Try a household

1. Open [Set up a household](http://127.0.0.1:3000/setup). Choose self-setup or assisted setup, enter the person's preferred name and time zone, and create a sign-in. Profile sharing is optional.
2. In Household settings, add a fictional family member and relationship. You can attach a captioned JPEG, PNG or WebP. Changes persist in MongoDB.
3. With sharing enabled, open [Your companion](http://127.0.0.1:3000/companion). Ask about a person by name or relationship. Household replies use the confirmed household facts and local speech services. The June sample remains available at the homepage.
4. To test a companion device on one computer, create a pairing code and enter it in a separate browser profile. That device can talk and view shared people. Revoke it in Household settings. Caregiver invitations give access to the management view. Store an offline recovery code if you want to reset your password later.

Set `MONGODB_DATABASE` before launching to choose the database. Family facts and normalized photos are stored in MongoDB, so protect the database with the provider's access controls and encryption at rest. Use a fresh database name for automated or shared-device demonstrations. Run one gateway process per database: writes are serialized inside the process.

## Native companion app

The Expo app lives in [mobile](mobile/PLAN.md). Pair it from **Devices** in the household website to use the same companion, memories, family photos and medication reminders on iOS or Android. The mobile plan includes development build instructions and the physical-device acceptance checks.

## Try memory across conversations

1. On the person's [household companion](http://127.0.0.1:3000/companion), open **My memories** and turn memory on. Use the person's self-setup login or their paired companion device. Profile sharing must also be on. Caregiver logins and the public June sample have no access to these notes.
2. Say or type “I love growing tomatoes.” Daylily repeats the note it saved. For other short stories, say “Remember that” followed by the detail.
3. Choose **End**, start a new conversation, and ask “What do I like to grow?” Daylily quotes the saved note and identifies it as something you told it. Notes also survive a gateway restart with the same database.
4. Say “Forget that” immediately after the quoted reply, or open **My memories** to edit or remove a note. Turning memory off pauses both saving and recall. You can still review and delete notes while memory is off.

Each household currently has one person's profile and can hold 200 notes of up to 300 characters each. Notes, timestamps, versions and a fingerprint of the source session stay in MongoDB. The app keeps the recent conversation in RAM and does not archive recordings or full chat transcripts. Anyone with access to an authorized paired browser can use that person's memories. Removing a note takes effect in the live database. Deletion from historical backups still needs an operational policy before a hosted pilot.

Recall matches words, known variants and a small set of topics in the person's own notes. With an embeddings provider configured (see [Configure providers](#configure-providers)), it also matches by meaning, so "What did I drive when I was young?" can find "My first car was a blue Beetle". Weak or tied evidence never becomes an answer: Daylily says it is not sure, or asks which note you mean. Measure recall with `python -m scripts.eval_memory_recall --mode both`, and tune the thresholds on the tuning split with `--sweep` before relying on it. Confirmed family details take precedence. Medication schedules are managed separately from conversation memory.

## Try a medication reminder

1. Sign in as the person or as an authorized caregiver. In [Medication reminders](http://127.0.0.1:3000/household/medications), choose **Add schedule**. Enter a fictional medication, the exact words the person should see and hear, and one or more daily times. Choose the time zone, start date and, if appropriate, an end date or quiet hours. Approve the wording and save.
2. To try delivery now, schedule a time a few minutes ahead. With profile sharing on, keep [Your companion](http://127.0.0.1:3000/companion) open and visible on the person's self-setup account or paired device. For spoken reminders, turn on **Read new reminders aloud on this device**. Captions work independently. Automatic sound depends on browser playback permissions. **Read aloud** can replay a current reminder.
3. At the scheduled time the reminder appears. **I heard you** acknowledges the reminder. **Decline reminder** dismisses it. The caregiver can see the outcome under **Today**. Daylily does not infer whether anyone took medication.
4. Pause, resume, edit or remove a schedule from the same management page. Quiet hours skip a reminder. Times use the schedule's chosen local time zone. A time skipped by the spring clock change is omitted, and a repeated time during the fall change occurs once.

**Browser delivery requires a visible, connected companion page.** An unopened reminder expires after 15 minutes. Browsers that reconnect within that window can still display it. The gateway can also deliver a reminder by phone when Twilio and recipient consent are configured. Approved wording is spoken independently of the conversation model.

Schedules, revisions, and timestamped delivery and response events stay in the household's MongoDB database. A cancellation stops future delivery and retains the schedule history. On access or a schedule change, the gateway reconciles the current and previous seven local dates. Older unclaimed times that nobody observed may have no recorded outcome. Historical backup retention and restore procedures remain part of the hosted pilot work.

## Enable local microphone input

Install the optional speech dependency and point the gateway at a **local CTranslate2 model directory** containing the English Whisper weights and tokenizer. The recognizer uses CPU inference and reads the model from disk. The following example downloads a pinned model into the user's cache on first setup. Skip the download if you already have the model locally.

```powershell
.\.venv\Scripts\python -m pip install -r gateway/requirements-local-speech.txt
$env:DEMO_ASR_PATH = .\.venv\Scripts\python -c "from huggingface_hub import snapshot_download; print(snapshot_download('Systran/faster-whisper-base.en', revision='3d3d5dee26484f91867d81cb899cfcf72b96be6c'))"
.\.venv\Scripts\python dev.py
```

Restart the app after changing the environment. Choose **Talk** to start the session, then **Talk** again to record. Grant microphone permission and choose **Send voice** when you have finished your question. This mode recognizes speech locally and plays the matching prerecorded reply. Microphone capture requires localhost or HTTPS.

The demo clips use the same Piper LJSpeech voice selected for Modal. To regenerate them after editing the scripted replies, install Piper 1.4.1 and FFmpeg on the development machine, then run `python -m scripts.build_demo_voice <path-to-en_US-ljspeech-medium.onnx>` from the project root. Keep the model's JSON configuration beside the ONNX file. The resulting clips and caption mapping ship with the web app. [Pinned voice model and attribution](https://huggingface.co/rhasspy/piper-voices/tree/5ec43b186ef915a195d3ddbcfd9916e76c503c3f/en/en_US/ljspeech/medium)

With the same environment active and the local replica set running, run `python -m unittest discover -s tests -v`. Each test creates and drops its own database. Set `MONGODB_TEST_URI` to use a replica set other than the local default. The spoken demo test passes a synthesized WebM question through the real recognizer and gateway and checks that ending the session clears access.

For personalized household speech, install `gateway/requirements-local-voice.txt` into the same environment and set `PIPER_VOICE_PATH` to the local Piper ONNX voice file beside its matching JSON configuration. Restart the gateway. Without Piper, household replies have captions and can use an available English voice marked as on-device by the browser. The synthetic demo includes its own audio clips.

## Configure providers

Copy [.env.example](.env.example) to `.env` for local development. `dev.py` loads it, and variables already set in your shell win. On Render, set the same variables in the dashboard. `GET /api/health` reports configured providers without revealing credentials or making billable inference requests.

| Area | Variables | Without them |
| --- | --- | --- |
| Database | `MONGODB_URI`, `MONGODB_DATABASE` | Local replica set on port 27017 |
| Conversation model (Modal Model API) | `MODAL_LLM_URL`, `MODAL_PROXY_TOKEN_ID`, `MODAL_PROXY_TOKEN_SECRET`, `LLM_MODEL` (default `deepseek-ai/DeepSeek-V4.1-Flash`), `LLM_MAX_TOKENS`, `LLM_TIMEOUT_SECONDS`, `LLM_PROVIDER` | Rule-based replies only |
| Speech | `STT_PROVIDER=modal`, `TTS_PROVIDER=modal`, `MODAL_STT_URL`, `MODAL_TTS_URL`, `MODAL_PROXY_TOKEN_ID`, `MODAL_PROXY_TOKEN_SECRET` | Captions and typed input remain available. ElevenLabs and local providers are also configurable. |
| Memory recall by meaning | `EMBEDDINGS_PROVIDER=atlas`, `ATLAS_MEMORY_INDEX`, `ATLAS_MEMORY_CREATE_INDEX`. Direct Voyage and local embeddings are also available | Keyword recall only |
| Sample inference | `MODAL_INFERENCE_URL`, `MODAL_KEY`, `MODAL_SECRET` | Scripted sample with prerecorded clips |
| Telephone | `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_PHONE_NUMBER`, `PHONE_PUBLIC_BASE_URL`, `PHONE_ALLOWED_NUMBERS`, `PHONE_OUTBOUND_ENABLED` | No phone line |

**How the model is used.** Household conversations stay rule-based for every turn where precision matters: requests for help and emergencies (trusted contacts and 911), any question about medicine (caregiver or pharmacist), confirmed family facts, the person's name, and memory commands. The model only answers open conversation that those rules cannot, with a prompt that announces the AI identity, keeps to one short thought per turn, never corrects or quizzes, and uses only the confirmed details and the person's own saved notes. If the model times out, refuses, or mentions medicine, the companion falls back to its rule-based reply. The public sample stays scripted.

**Provider data flows.** With a model configured, the turn's text, recent turns in the session, the person's preferred name, confirmed family names and relationships, trusted contact names and, with memory on, the person's saved notes are sent to the Modal Model API (DeepSeek V4.1 Flash by default) to generate the reply. Phone numbers, photos and medication schedules are never sent to the language model. The configured speech provider receives microphone recordings for transcription and reply text or approved reminder wording for synthesis. These speech services run on Modal in the hosted app. With Voyage configured, the person's saved notes and their memory questions are sent to Voyage AI to compute embeddings; the resulting vectors are stored on each note and removed when the note is edited or deleted. Daylily does not persist recordings or complete transcripts. Review each provider's retention terms before enrolling real households.

## Deploy to Render

`render.yaml` deploys one Docker web service. Next.js serves the app on Render's port and proxies `/api` to the gateway on loopback. Set `MONGODB_URI` in the Render dashboard to a MongoDB Atlas connection string, and add the provider secrets above as needed. Atlas clusters, including the free tier, are replica sets and support the gateway's transactions. Allow Render's outbound addresses in the Atlas network access list.

Use `/api/ready` as the Render health check. It checks MongoDB with a bounded, read-only transaction and verifies that an enabled phone worker is running. Run `python -m scripts.smoke_deployment https://dementia-ai.onrender.com` after deploy to check the public demo, MongoDB readiness and access checks with synthetic input.

### MongoDB Atlas Vector Search

The Render blueprint selects Atlas Vector Search with MongoDB-managed Voyage 4 embeddings. It creates the `daylily_memory_v1` index on `memory_search_documents` if the Atlas database role permits search-index management. For a restricted application credential, create the index in Atlas and turn off automatic creation. Use type `vectorSearch` and this definition:

```json
{
  "fields": [
    {"type": "autoEmbed", "modality": "text", "path": "content", "model": "voyage-4", "similarity": "cosine"},
    {"type": "filter", "path": "household_id"}
  ]
}
```

`/api/health` reports whether the index is queryable. Notes are indexed on demand only during authorized recall with memory enabled. Editing or deleting a note invalidates its indexed version. Turning off memory or profile sharing removes the household’s search documents. Atlas processes the permitted note text and associated recall queries to generate embeddings. Keyword recall remains available while Atlas builds the index or when a search fails. Use a synthetic household to check recall and abstention before a pilot. [MongoDB automated embedding](https://www.mongodb.com/docs/vector-search/crud-embeddings/automated-embedding/)

### Verify a telephone pilot

1. Use an always-on Render instance for scheduled calls. Set the Twilio credentials and `PHONE_PUBLIC_BASE_URL` to the app's HTTPS origin. Configure the voice-capable Twilio number to send its incoming-call POST to `/api/phone/incoming` at that origin. Start with `PHONE_OUTBOUND_ENABLED=0`.
2. Use the **Phone settings** page in a synthetic household. Link a staff-owned number and choose a PIN. Call the Twilio number from that phone, enter the PIN, and ask about a fictional detail saved in the browser.
3. Set `PHONE_ALLOWED_NUMBERS` to the approved staff test number, `PHONE_MAX_CALLS_PER_DAY=1`, and `PHONE_OUTBOUND_ENABLED=1`. On a Twilio trial, verify the test recipient in the Twilio console first. Request reminder calls in Phone settings, call in again to verify, and explicitly opt in by keypad. Give the synthetic reminder one time outside both quiet-hours windows and the same start and end date. Close the companion browser and verify the phone rings at the scheduled time.
4. Make sure personal wording follows both the acceptance prompt and PIN. Confirm that a wrong PIN or voicemail hears only generic prompts. Acknowledge once and check Today. Exercise pause and opt-out with another synthetic schedule before involving a household.

[Twilio incoming-call setup](https://www.twilio.com/docs/voice/quickstart/server) · [Twilio trial limits](https://www.twilio.com/docs/usage/tutorials/how-to-use-your-free-trial-account) · [Render free-instance limits](https://render.com/docs/free)

For the Modal phone voice, deploy `inference/phone_speech.py` to Modal and set `MODAL_PHONE_TTS_URL` to its proxy-authenticated speech endpoint on Render. Use `MODAL_PHONE_TTS_KEY` and `MODAL_PHONE_TTS_SECRET` if the speech endpoint uses another Modal token. Modal receives only the text to speak after verification, including approved reminder wording. Twilio plays the WAV through a short-lived, revalidated media URL. Generic verification prompts and speech-service fallback use Twilio’s voice. Twilio Gather still transcribes the caller. [Twilio Play](https://www.twilio.com/docs/voice/twiml/play)

## Use Modal

Deploy `inference/companion_transcription.py` for English Whisper and `inference/phone_speech.py` for the shared Piper voice. Set `MODAL_STT_URL` and `MODAL_TTS_URL` on the gateway to the deployed URLs and select `modal` for both speech providers. The gateway uses its Modal proxy token, or the separate `MODAL_SPEECH_KEY` and `MODAL_SPEECH_SECRET` when set together. The paired browser and Expo app use the same gateway routes. [Modal proxy authentication](https://modal.com/docs/guide/webhook-proxy-auth)

The optional [inference service](inference/README.md) runs speech recognition, language inference and voice synthesis on Modal for the synthetic demo. Set `MODAL_INFERENCE_URL` to the deployed base URL, and set `MODAL_KEY` and `MODAL_SECRET` on the gateway process. Keep these values server-side.

## Milestone scope

A turn consists of a short recording or typed message followed by a complete reply. Use one gateway process for active conversations. The [roadmap](PROJECT_PLAN.md) covers semantic retrieval evaluation, a hosted reminder worker, telephone calls, hosted deployment, and video. The MongoDB data handling and cookie configuration will need a production deployment and privacy review before enrolling real households.
