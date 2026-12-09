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
import argparse
import base64
import email.utils
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import CancelledError, ThreadPoolExecutor

VOICE_DIR = os.path.expanduser("~/.claude/voice")
KEY_FILE = os.path.join(VOICE_DIR, "speechify_key")
CONFIG_FILE = os.path.join(VOICE_DIR, "config.json")
ENDPOINT = "https://api.sws.speechify.com/v1/audio/speech"
AUDIO_FORMAT = "mp3"
FIRST_CHUNK_TARGET = 90
CHUNK_TARGET = 160    # soft target chars per chunk; small first chunk means fast first sound
MAX_CHUNK_LEN = 500   # hard max chars per chunk, safely below Speechify's per-request limit
MAX_PARALLEL = 4
MAX_RETRY_AFTER = 30.0
USER_AGENT = "claude-voice/1.0"

EMOTIONS = [
    "angry", "cheerful", "sad", "terrified", "relaxed", "fearful",
    "surprised", "calm", "assertive", "energetic", "warm", "direct",
    "bright",
]

# XML 1.0 forbids C0 control chars except TAB (0x09), LF (0x0A), and CR (0x0D).
XML_ILLEGAL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")

RETRYABLE_HTTP_CODES = {429, 500, 502, 503, 504}


class AuthError(RuntimeError):
    """Raised when Speechify rejects the API key (HTTP 401)."""


class AbortedError(RuntimeError):
    """Raised when synthesis stops early due to a shared abort signal."""


class PlaybackError(RuntimeError):
    """Raised when the local audio player fails."""


class _PlaybackTracker:
    """Tracks active player process and temp audio files for signal cleanup."""

    def __init__(self):
        self._lock = threading.Lock()
        self._proc = None
        self._temp_paths = set()

    def register_temp(self, path):
        with self._lock:
            self._temp_paths.add(path)

    def unregister_temp(self, path):
        with self._lock:
            self._temp_paths.discard(path)

    def set_proc(self, proc):
        with self._lock:
            self._proc = proc

    def clear_proc(self, proc):
        with self._lock:
            if self._proc is proc:
                self._proc = None

    def cleanup(self):
        with self._lock:
            proc = self._proc
            self._proc = None
            paths = list(self._temp_paths)
            self._temp_paths.clear()

        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
                try:
                    proc.wait(timeout=1.0)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=1.0)
            except OSError:
                pass

        for path in paths:
            try:
                os.unlink(path)
            except OSError:
                pass


def api_key(key_file=None):
    key = os.environ.get("SPEECHIFY_API_KEY", "").strip()
    if key:
        return key
    path = KEY_FILE if key_file is None else key_file
    try:
        with open(path, encoding="utf-8") as f:
            key = f.read().strip()
    except OSError:
        sys.exit(
            "No Speechify API key found. Set SPEECHIFY_API_KEY or put "
            "your key in ~/.claude/voice/speechify_key\n"
            "Get one at https://platform.speechify.ai/"
        )
    if not key:
        sys.exit(
            f"Speechify API key file is empty ({path}). "
            "Set SPEECHIFY_API_KEY or write a valid key to "
            "~/.claude/voice/speechify_key\n"
            "Get one at https://platform.speechify.ai/"
        )
    return key


def load_config(config_file=None):
    path = CONFIG_FILE if config_file is None else config_file
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        return {}
    except (OSError, json.JSONDecodeError) as e:
        print(f"Warning: could not read {path}: {e}", file=sys.stderr)
        return {}
    if not isinstance(data, dict):
        print(f"Warning: ignoring invalid config in {path} (expected JSON object).",
              file=sys.stderr)
        return {}
    return data


def validate_emotion(emotion):
    if emotion is None:
        return None
    if not isinstance(emotion, str) or emotion not in EMOTIONS:
        allowed = ", ".join(EMOTIONS)
        raise ValueError(
            f"Invalid emotion {emotion!r}. Allowed emotions: {allowed}"
        )
    return emotion


def ssml_escape(text):
    cleaned = XML_ILLEGAL_RE.sub("", text)
    return (
        cleaned.replace("&", "&amp;")
               .replace("<", "&lt;")
               .replace(">", "&gt;")
    )


def build_input_ssml(text, emotion=None):
    emotion = validate_emotion(emotion)
    escaped = ssml_escape(text)
    if emotion is not None:
        return (
            f'<speak><speechify:style emotion="{emotion}">'
            f"{escaped}</speechify:style></speak>"
        )
    return f"<speak>{escaped}</speak>"


def _parse_retry_after(headers):
    if not headers:
        return None
    raw = headers.get("Retry-After")
    if not raw:
        return None
    raw = raw.strip()
    try:
        seconds = float(raw)
        if seconds >= 0:
            return min(seconds, MAX_RETRY_AFTER)
    except ValueError:
        pass
    try:
        dt = email.utils.parsedate_to_datetime(raw)
        if dt is not None:
            delta = dt.timestamp() - time.time()
            return min(max(0.0, delta), MAX_RETRY_AFTER)
    except (TypeError, ValueError, OverflowError):
        pass
    return None


def _wait_backoff(seconds, abort_event):
    if abort_event is not None:
        return abort_event.wait(seconds)
    time.sleep(seconds)
    return False


def synthesize(text, voice, emotion, key, abort_event=None):
    if abort_event is not None and abort_event.is_set():
        raise AbortedError("Synthesis aborted")

    ssml = build_input_ssml(text, emotion)
    body = {"input": ssml, "voice_id": voice, "audio_format": AUDIO_FORMAT}
    payload = json.dumps(body).encode("utf-8")
    delay = 1.0

    for attempt in range(4):
        if abort_event is not None and abort_event.is_set():
            raise AbortedError("Synthesis aborted")

        req = urllib.request.Request(
            ENDPOINT,
            data=payload,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {key}",
                "User-Agent": USER_AGENT,
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                data = json.load(r)
            if not isinstance(data, dict) or "audio_data" not in data:
                raise RuntimeError("Speechify response missing 'audio_data'")
            return base64.b64decode(data["audio_data"])
        except urllib.error.HTTPError as e:
            if e.code == 401:
                if abort_event is not None:
                    abort_event.set()
                raise AuthError(
                    "Speechify rejected the API key (401). Check your key "
                    "at https://platform.speechify.ai/"
                ) from e
            if e.code in RETRYABLE_HTTP_CODES and attempt < 3:
                retry_after = _parse_retry_after(e.headers)
                wait_for = retry_after if retry_after is not None else delay
                if _wait_backoff(wait_for, abort_event):
                    raise AbortedError("Synthesis aborted") from e
                delay = min(delay * 2, 8.0)
                continue
            raise
        except (urllib.error.URLError, TimeoutError) as e:
            if attempt < 3:
                if _wait_backoff(delay, abort_event):
                    raise AbortedError("Synthesis aborted") from e
                delay = min(delay * 2, 8.0)
                continue
            raise


def _split_long_piece(piece, max_len):
    """Split a piece exceeding max_len on whitespace first, then hard-slice."""
    if len(piece) <= max_len:
        return [piece]

    parts = []
    cur = ""
    for word in piece.split():
        if len(word) > max_len:
            if cur:
                parts.append(cur)
                cur = ""
            for i in range(0, len(word), max_len):
                parts.append(word[i:i + max_len])
        elif not cur:
            cur = word
        elif len(cur) + 1 + len(word) <= max_len:
            cur = f"{cur} {word}"
        else:
            parts.append(cur)
            cur = word
    if cur:
        parts.append(cur)
    return parts


def chunk_text(text, first_limit=FIRST_CHUNK_TARGET, target=CHUNK_TARGET,
               max_len=MAX_CHUNK_LEN):
    """Split into paragraph and sentence chunks with a hard max-length cap.

    The first chunk is kept extra small so audio starts fast. Paragraphs
    separated by blank lines are split cleanly, and any single sentence
    longer than max_len is split on word boundaries (or hard-sliced).
    """
    text = text.strip()
    if not text:
        return []

    paragraphs = [p.strip() for p in re.split(r"\n\s*\n+", text) if p.strip()]
    chunks = []

    for para in paragraphs:
        normalized = re.sub(r"\s+", " ", para)
        raw_sentences = re.split(r"(?<=[.!?…])\s+", normalized)
        sentences = []
        for s in raw_sentences:
            s = s.strip()
            if not s:
                continue
            sentences.extend(_split_long_piece(s, max_len))

        cur = ""
        for s in sentences:
            limit = min(first_limit if not chunks else target, max_len)
            if cur and len(cur) + 1 + len(s) > limit:
                chunks.append(cur)
                cur = s
            elif not cur:
                cur = s
            elif len(cur) + 1 + len(s) <= max_len:
                cur = f"{cur} {s}"
            else:
                chunks.append(cur)
                cur = s
        if cur:
            chunks.append(cur)

    return chunks


def find_player():
    if shutil.which("afplay"):                       # macOS
        return ["afplay"]
    if shutil.which("mpv"):
        return ["mpv", "--really-quiet", "--no-video"]
    if shutil.which("ffplay"):
        return ["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet"]
    sys.exit("No audio player found. Install mpv or ffmpeg, or run on macOS.")


def play(audio, player, tracker=None):
    with tempfile.NamedTemporaryFile(
        suffix="." + AUDIO_FORMAT, delete=False
    ) as f:
        f.write(audio)
        path = f.name

    if tracker is not None:
        tracker.register_temp(path)

    try:
        if callable(player):
            res = player(path)
            rc = getattr(res, "returncode", 0)
            if rc != 0:
                raise PlaybackError(f"Audio player failed with exit code {rc}")
        else:
            proc = subprocess.Popen(list(player) + [path])
            if tracker is not None:
                tracker.set_proc(proc)
            try:
                rc = proc.wait()
            finally:
                if tracker is not None:
                    tracker.clear_proc(proc)
            if rc != 0:
                raise PlaybackError(
                    f"Audio player '{player[0]}' failed with exit code {rc}"
                )
    finally:
        if tracker is not None:
            tracker.unregister_temp(path)
        try:
            os.unlink(path)
        except FileNotFoundError:
            pass


def run_pipeline(chunks, voice, emotion, key, player, abort_event=None,
                 tracker=None, synth_fn=None, play_fn=None):
    """Synthesize chunks in parallel and play in order.

    Returns 0 on full success, or 1 if any synthesis or playback error occurs.
    Errors are reported clearly to sys.stderr.
    """
    if abort_event is None:
        abort_event = threading.Event()
    if synth_fn is None:
        synth_fn = synthesize
    if play_fn is None:
        play_fn = play

    total = len(chunks)
    had_error = False

    with ThreadPoolExecutor(max_workers=MAX_PARALLEL) as ex:
        futures = [
            ex.submit(synth_fn, c, voice, emotion, key, abort_event)
            for c in chunks
        ]
        try:
            for idx, fut in enumerate(futures, 1):
                try:
                    audio = fut.result()
                except AuthError as e:
                    abort_event.set()
                    for pending in futures:
                        pending.cancel()
                    print(f"Error: {e}", file=sys.stderr)
                    return 1
                except (AbortedError, CancelledError):
                    had_error = True
                    continue
                except Exception as e:
                    had_error = True
                    print(
                        f"Error synthesizing chunk {idx}/{total}: {e}",
                        file=sys.stderr,
                    )
                    continue

                if abort_event.is_set():
                    had_error = True
                    continue

                try:
                    play_fn(audio, player, tracker)
                except Exception as e:
                    abort_event.set()
                    for pending in futures:
                        pending.cancel()
                    print(
                        f"Error playing chunk {idx}/{total}: {e}",
                        file=sys.stderr,
                    )
                    return 1
        finally:
            if abort_event.is_set():
                for pending in futures:
                    pending.cancel()

    return 1 if had_error else 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="Speak text with Speechify TTS")
    ap.add_argument("text", nargs="?", help="text to speak (or pipe via stdin)")
    ap.add_argument(
        "--voice",
        help="Speechify voice id (default from config, else sabrina)",
    )
    ap.add_argument(
        "--emotion",
        choices=EMOTIONS,
        help="expression to speak with",
    )
    args = ap.parse_args(argv)

    cfg = load_config()
    voice = args.voice or cfg.get("voice_id") or "sabrina"
    raw_emotion = args.emotion if args.emotion is not None else cfg.get("emotion")
    try:
        emotion = validate_emotion(raw_emotion)
    except ValueError as e:
        print(f"Error in configuration: {e}", file=sys.stderr)
        sys.exit(1)

    text = args.text if args.text is not None else sys.stdin.read()
    text = text.strip()
    if not text:
        return

    key = api_key()
    player = find_player()
    chunks = chunk_text(text)
    if not chunks:
        return

    abort_event = threading.Event()
    tracker = _PlaybackTracker()
    interrupted_sig = []

    def _handle_signal(signum, _frame):
        interrupted_sig.append(signum)
        abort_event.set()
        tracker.cleanup()
        raise SystemExit(128 + signum)

    prev_sigint = signal.getsignal(signal.SIGINT)
    prev_sigterm = signal.getsignal(signal.SIGTERM)
    signal.signal(signal.SIGINT, _handle_signal)
    signal.signal(signal.SIGTERM, _handle_signal)

    try:
        exit_code = run_pipeline(
            chunks, voice, emotion, key, player,
            abort_event=abort_event, tracker=tracker,
        )
    finally:
        tracker.cleanup()
        signal.signal(signal.SIGINT, prev_sigint)
        signal.signal(signal.SIGTERM, prev_sigterm)

    if exit_code != 0:
        sys.exit(exit_code)


if __name__ == "__main__":
    main()
