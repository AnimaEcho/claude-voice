import base64
import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
from contextlib import redirect_stderr
from unittest import mock

# Import speechify from skills/claude-voice/
REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO_ROOT, "skills", "claude-voice"))
import speechify  # noqa: E402


class TestChunkText(unittest.TestCase):
    def test_empty_and_whitespace(self):
        self.assertEqual(speechify.chunk_text(""), [])
        self.assertEqual(speechify.chunk_text("   \n\n  \t "), [])

    def test_normal_sentences_small_first_chunk(self):
        text = (
            "Hello there. This is a quick first sentence. "
            "Now we add a much longer second sentence that should definitely "
            "land in a subsequent chunk so the first audio starts quickly."
        )
        chunks = speechify.chunk_text(text)
        self.assertGreaterEqual(len(chunks), 2)
        self.assertLessEqual(len(chunks[0]), speechify.FIRST_CHUNK_TARGET)
        for c in chunks:
            self.assertLessEqual(len(c), speechify.MAX_CHUNK_LEN)

    def test_paragraph_breaks_split_cleanly(self):
        text = "First paragraph.\n\nSecond paragraph.\n\n\nThird paragraph."
        chunks = speechify.chunk_text(text)
        self.assertEqual(chunks, ["First paragraph.", "Second paragraph.", "Third paragraph."])

    def test_long_unpunctuated_text_splits_on_word_boundaries(self):
        words = [f"word{i}" for i in range(250)]
        text = " ".join(words)
        chunks = speechify.chunk_text(text, max_len=200)
        self.assertGreater(len(chunks), 1)
        for c in chunks:
            self.assertLessEqual(len(c), 200)
            self.assertTrue(c.strip())
        # Rejoining all chunks reproduces every word intact (no mid-word splits)
        self.assertEqual(" ".join(chunks).split(), words)

    def test_long_single_token_hard_slices(self):
        text = "x" * 1250
        chunks = speechify.chunk_text(text, max_len=500)
        self.assertEqual([len(c) for c in chunks], [500, 500, 250])
        self.assertEqual("".join(chunks), text)


class TestSSMLAndValidation(unittest.TestCase):
    def test_ssml_escape_strips_illegal_control_chars(self):
        raw = "Hello\x00\x07\x08\x0b\x0c\x1f <world> & friends\t\n\r!"
        escaped = speechify.ssml_escape(raw)
        self.assertEqual(escaped, "Hello &lt;world&gt; &amp; friends\t\n\r!")

    def test_build_input_ssml_without_emotion_wraps_and_escapes(self):
        ssml = speechify.build_input_ssml("1 < 2 & 3 > 0\x00", emotion=None)
        self.assertEqual(ssml, "<speak>1 &lt; 2 &amp; 3 &gt; 0</speak>")

    def test_build_input_ssml_with_valid_emotion(self):
        ssml = speechify.build_input_ssml("Ship <it>!", emotion="cheerful")
        self.assertEqual(
            ssml,
            '<speak><speechify:style emotion="cheerful">Ship &lt;it&gt;!</speechify:style></speak>',
        )

    def test_validate_emotion_rejects_invalid_and_injection(self):
        for bad in ["happy", 'cheerful"><break/>', "", 123, ["cheerful"]]:
            with self.assertRaises(ValueError):
                speechify.validate_emotion(bad)

    def test_main_rejects_invalid_config_emotion(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = os.path.join(tmp, "config.json")
            with open(cfg_path, "w", encoding="utf-8") as f:
                json.dump({"voice_id": "sabrina", "emotion": 'bad"><tag/>'}, f)
            err = io.StringIO()
            with mock.patch.object(speechify, "CONFIG_FILE", cfg_path), \
                 redirect_stderr(err):
                with self.assertRaises(SystemExit) as ctx:
                    speechify.main(["Hello world"])
            self.assertNotEqual(ctx.exception.code, 0)
            self.assertIn("Invalid emotion", err.getvalue())


class TestApiKeyLoading(unittest.TestCase):
    def test_env_var_takes_precedence(self):
        with mock.patch.dict(os.environ, {"SPEECHIFY_API_KEY": "  env-secret  "}):
            self.assertEqual(speechify.api_key("/nonexistent/path"), "env-secret")

    def test_reads_and_strips_key_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            kf = os.path.join(tmp, "speechify_key")
            with open(kf, "w", encoding="utf-8") as f:
                f.write("  file-secret \n")
            with mock.patch.dict(os.environ, {}, clear=False):
                os.environ.pop("SPEECHIFY_API_KEY", None)
                self.assertEqual(speechify.api_key(kf), "file-secret")

    def test_rejects_empty_key_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            kf = os.path.join(tmp, "speechify_key")
            with open(kf, "w", encoding="utf-8") as f:
                f.write("   \n\t ")
            with mock.patch.dict(os.environ, {}, clear=False):
                os.environ.pop("SPEECHIFY_API_KEY", None)
                with self.assertRaises(SystemExit) as ctx:
                    speechify.api_key(kf)
            self.assertIn("empty", str(ctx.exception).lower())

    def test_rejects_missing_key_file(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("SPEECHIFY_API_KEY", None)
            with self.assertRaises(SystemExit) as ctx:
                speechify.api_key("/nonexistent/path/to/speechify_key")
        self.assertIn("No Speechify API key found", str(ctx.exception))


class TestSynthesizeRetriesAndAuth(unittest.TestCase):
    def _mock_response(self, audio_bytes=b"MP3DATA"):
        payload = json.dumps({
            "audio_data": base64.b64encode(audio_bytes).decode("ascii")
        }).encode("utf-8")
        resp = mock.MagicMock()
        resp.__enter__.return_value = io.BytesIO(payload)
        resp.__exit__.return_value = False
        return resp

    def test_retries_on_504_urlerror_timeout_and_sets_user_agent(self):
        seen_headers = []
        calls = [
            urllib.error.HTTPError(
                speechify.ENDPOINT, 504, "Gateway Timeout", {"Retry-After": "0"}, None
            ),
            urllib.error.URLError("temporary dns failure"),
            TimeoutError("read timed out"),
            self._mock_response(b"OK_AUDIO"),
        ]

        def fake_urlopen(req, timeout=60):
            seen_headers.append(dict(req.header_items()))
            outcome = calls.pop(0)
            if isinstance(outcome, BaseException):
                raise outcome
            return outcome

        with mock.patch("urllib.request.urlopen", side_effect=fake_urlopen), \
             mock.patch.object(speechify, "_wait_backoff", return_value=False) as wait_mock:
            result = speechify.synthesize("Hello", "sabrina", None, "k123")

        self.assertEqual(result, b"OK_AUDIO")
        self.assertEqual(len(seen_headers), 4)
        self.assertEqual(seen_headers[0].get("User-agent"), speechify.USER_AGENT)
        # First retry should honor Retry-After: 0
        self.assertEqual(wait_mock.call_args_list[0][0][0], 0.0)

    def test_401_sets_abort_event_and_raises_auth_error(self):
        abort_event = threading.Event()
        err_401 = urllib.error.HTTPError(
            speechify.ENDPOINT, 401, "Unauthorized", {}, None
        )
        with mock.patch("urllib.request.urlopen", side_effect=err_401):
            with self.assertRaises(speechify.AuthError):
                speechify.synthesize("Hello", "sabrina", None, "bad-key", abort_event=abort_event)
        self.assertTrue(abort_event.is_set())


class TestPipelineErrorPropagation(unittest.TestCase):
    def test_synthesis_failure_logs_stderr_and_returns_nonzero(self):
        played = []

        def fake_synth(text, voice, emotion, key, abort_event):
            if text == "bad":
                raise RuntimeError("boom 500")
            return b"audio"

        def fake_play(audio, player, tracker):
            played.append(audio)

        err = io.StringIO()
        with redirect_stderr(err):
            code = speechify.run_pipeline(
                ["good", "bad"], "sabrina", None, "key", ["true"],
                synth_fn=fake_synth, play_fn=fake_play,
            )
        self.assertEqual(code, 1)
        self.assertIn("Error synthesizing chunk 2/2", err.getvalue())
        self.assertIn("boom 500", err.getvalue())
        self.assertEqual(len(played), 1)

    def test_401_aborts_other_workers_quickly_without_sysexit_in_thread(self):
        started = threading.Event()
        woke_early = threading.Event()

        def fake_synth(text, voice, emotion, key, abort_event):
            if text == "chunk1":
                started.wait(timeout=2.0)
                abort_event.set()
                raise speechify.AuthError("Speechify rejected the API key (401).")
            started.set()
            # Simulate a worker waiting in backoff; must wake immediately on abort_event
            if abort_event.wait(timeout=5.0):
                woke_early.set()
                raise speechify.AbortedError("aborted")
            return b"should-not-finish"

        err = io.StringIO()
        t0 = time.monotonic()
        with redirect_stderr(err):
            code = speechify.run_pipeline(
                ["chunk1", "chunk2"], "sabrina", None, "key", ["true"],
                synth_fn=fake_synth, play_fn=lambda a, p, t: None,
            )
        elapsed = time.monotonic() - t0
        self.assertEqual(code, 1)
        self.assertTrue(woke_early.is_set())
        self.assertLess(elapsed, 2.0)
        self.assertIn("401", err.getvalue())

    def test_playback_failure_reports_stderr_and_cleans_temp_file(self):
        created_paths = []

        def failing_player(path):
            created_paths.append(path)
            self.assertTrue(os.path.exists(path))
            return subprocess.CompletedProcess(args=["mock"], returncode=2)

        tracker = speechify._PlaybackTracker()
        with self.assertRaises(speechify.PlaybackError):
            speechify.play(b"fake-mp3", failing_player, tracker=tracker)

        self.assertEqual(len(created_paths), 1)
        self.assertFalse(os.path.exists(created_paths[0]))

    def test_pipeline_exits_nonzero_on_playback_failure(self):
        err = io.StringIO()
        with redirect_stderr(err):
            code = speechify.run_pipeline(
                ["hello"], "sabrina", None, "key",
                lambda p: subprocess.CompletedProcess(args=["mock"], returncode=1),
                synth_fn=lambda c, v, e, k, ev: b"mp3",
            )
        self.assertEqual(code, 1)
        self.assertIn("Error playing chunk 1/1", err.getvalue())

    def test_401_on_later_chunk_still_reports_error(self):
        played = []

        def fake_synth(text, voice, emotion, key, abort_event):
            if text == "chunk2":
                abort_event.set()
                raise speechify.AuthError("Speechify rejected the API key (401).")
            time.sleep(0.02)
            return b"audio1"

        err = io.StringIO()
        with redirect_stderr(err):
            code = speechify.run_pipeline(
                ["chunk1", "chunk2"], "sabrina", None, "key", ["true"],
                synth_fn=fake_synth, play_fn=lambda a, p, t: played.append(a),
            )
        self.assertEqual(code, 1)
        self.assertIn("401", err.getvalue())
        self.assertEqual(played, [])

    def test_main_exits_nonzero_on_synthesis_error(self):
        err = io.StringIO()
        with mock.patch.object(speechify, "load_config", return_value={}), \
             mock.patch.object(speechify, "api_key", return_value="test-key"), \
             mock.patch.object(speechify, "find_player", return_value=["true"]), \
             mock.patch.object(speechify, "synthesize", side_effect=RuntimeError("network down")), \
             redirect_stderr(err):
            with self.assertRaises(SystemExit) as ctx:
                speechify.main(["Hello world"])
        self.assertEqual(ctx.exception.code, 1)
        self.assertIn("network down", err.getvalue())


if __name__ == "__main__":
    unittest.main()
