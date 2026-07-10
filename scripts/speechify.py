#!/usr/bin/env python3
"""Claude Voice, powered by Speechify.

Speaks text aloud through the Speechify TTS API, fast and pipelined. Text is
split into sentence chunks, all chunks are synthesized in parallel, and the
first chunk starts playing as soon as it is ready while the rest finish in the
background. Playback is seamless and in order.

Usage:
  speechify.py "text to speak"
  echo "text to speak" | speechify.py
  speechify.py --voice dorian --emotion cheerful "text to speak"

Configuration:
  API key    SPEECHIFY_API_KEY env var, or ~/.claude/voice/speechify_key
  Defaults   ~/.claude/voice/config.json  {"voice_id": "sabrina", "emotion": null}

Get an API key at https://platform.speechify.ai/
"""
import sys, os, re, json, base64, subprocess, tempfile, time, shutil, argparse
import urllib.request, urllib.error
from concurrent.futures import ThreadPoolExecutor

VOICE_DIR = os.path.expanduser("~/.claude/voice")
KEY_FILE = os.path.join(VOICE_DIR, "speechify_key")
CONFIG_FILE = os.path.join(VOICE_DIR, "config.json")
ENDPOINT = "https://api.sws.speechify.com/v1/audio/speech"
AUDIO_FORMAT = "mp3"
CHUNK_TARGET = 160   # chars per chunk; a small first chunk means fast first sound
MAX_PARALLEL = 4

EMOTIONS = ["angry", "cheerful", "sad", "terrified", "relaxed", "fearful",
            "surprised", "calm", "assertive", "energetic", "warm", "direct",
            "bright"]


def api_key():
    key = os.environ.get("SPEECHIFY_API_KEY", "").strip()
    if key:
        return key
    try:
        return open(KEY_FILE).read().strip()
    except OSError:
        sys.exit("No Speechify API key found. Set SPEECHIFY_API_KEY or put "
                 "your key in ~/.claude/voice/speechify_key\n"
                 "Get one at https://platform.speechify.ai/")


def load_config():
    try:
        with open(CONFIG_FILE) as f:
            return json.load(f)
    except Exception:
        return {}


def ssml_escape(text):
    return (text.replace("&", "&amp;").replace("<", "&lt;")
                .replace(">", "&gt;"))


def synthesize(text, voice, emotion, key):
    if emotion:
        text = (f'<speak><speechify:style emotion="{emotion}">'
                f"{ssml_escape(text)}</speechify:style></speak>")
    body = {"input": text, "voice_id": voice, "audio_format": AUDIO_FORMAT}
    payload = json.dumps(body).encode()
    delay = 1
    for attempt in range(4):
        req = urllib.request.Request(
            ENDPOINT, data=payload,
            headers={"Content-Type": "application/json",
                     "Authorization": f"Bearer {key}"})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                data = json.load(r)
            return base64.b64decode(data["audio_data"])
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503) and attempt < 3:
                time.sleep(delay)
                delay = min(delay * 2, 8)
                continue
            if e.code == 401:
                sys.exit("Speechify rejected the API key (401). Check your key "
                         "at https://platform.speechify.ai/")
            raise


def chunk_text(text):
    """Split into sentence boundary chunks of about CHUNK_TARGET chars.
    The first chunk is kept extra small so audio starts fast."""
    sentences = re.split(r"(?<=[.!?…])\s+", text)
    chunks, cur = [], ""
    for s in sentences:
        limit = 90 if not chunks else CHUNK_TARGET
        if cur and len(cur) + len(s) + 1 > limit:
            chunks.append(cur)
            cur = s
        else:
            cur = f"{cur} {s}".strip()
    if cur:
        chunks.append(cur)
    return chunks


def find_player():
    if shutil.which("afplay"):                       # macOS
        return lambda p: subprocess.run(["afplay", p])
    if shutil.which("mpv"):
        return lambda p: subprocess.run(
            ["mpv", "--really-quiet", "--no-video", p])
    if shutil.which("ffplay"):
        return lambda p: subprocess.run(
            ["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet", p])
    sys.exit("No audio player found. Install mpv or ffmpeg, or run on macOS.")


def play(audio, player):
    with tempfile.NamedTemporaryFile(suffix="." + AUDIO_FORMAT,
                                     delete=False) as f:
        f.write(audio)
        path = f.name
    try:
        player(path)
    finally:
        os.unlink(path)


def main():
    ap = argparse.ArgumentParser(description="Speak text with Speechify TTS")
    ap.add_argument("text", nargs="?", help="text to speak (or pipe via stdin)")
    ap.add_argument("--voice", help="Speechify voice id (default from config, "
                                    "else sabrina)")
    ap.add_argument("--emotion", choices=EMOTIONS,
                    help="expression to speak with")
    args = ap.parse_args()

    cfg = load_config()
    voice = args.voice or cfg.get("voice_id") or "sabrina"
    emotion = args.emotion if args.emotion is not None else cfg.get("emotion")

    text = args.text if args.text else sys.stdin.read()
    text = text.strip()
    if not text:
        return

    key = api_key()
    player = find_player()
    chunks = chunk_text(text)
    with ThreadPoolExecutor(max_workers=MAX_PARALLEL) as ex:
        futures = [ex.submit(synthesize, c, voice, emotion, key)
                   for c in chunks]
        for fut in futures:  # play in order; later chunks synth while earlier play
            try:
                play(fut.result(), player)
            except SystemExit:
                raise
            except Exception:
                continue  # skip a failed chunk rather than dying mid reply


if __name__ == "__main__":
    main()
