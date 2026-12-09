---
description: Read the latest reply out loud in a lifelike Speechify voice (alias of /claude-voice)
argument-hint: "[optional text to speak instead of the last reply]"
---

# Read Aloud, powered by Speechify

Speak text out loud through the Speechify TTS API using the player script that
ships with this plugin at `${CLAUDE_PLUGIN_ROOT}/skills/claude-voice/speechify.py`,
falling back to `~/.claude/skills/claude-voice/speechify.py` for manual installs.

This is a convenience alias for the Claude Voice skill. It behaves exactly like
`/claude-voice`.

## Routing

- `/read-aloud` with no argument: speak the **immediately preceding assistant
  reply**, the message you sent just before this command was invoked.
- `/read-aloud <any other text>`: speak that text instead.

## Speaking

1. Take the text to speak. Convert it to natural spoken prose: drop code
   blocks, markdown symbols, URLs, tables, and list markers. Keep it as clean
   sentences that sound good read aloud.
2. Run the player, passing the text on **stdin** via a quoted heredoc so
   apostrophes and quotes never break the shell (if the text contains the
   delimiter line, choose a unique delimiter):

   ```bash
   PLAYER="${CLAUDE_PLUGIN_ROOT:+$CLAUDE_PLUGIN_ROOT/skills/claude-voice/speechify.py}"
   [ -n "$PLAYER" ] && [ -f "$PLAYER" ] || PLAYER="$HOME/.claude/skills/claude-voice/speechify.py"
   python3 "$PLAYER" <<'CLAUDE_VOICE_EOF'
   <the cleaned plain text here>
   CLAUDE_VOICE_EOF
   ```

3. The player reads the saved voice and expression from
   `~/.claude/voice/config.json`. One time overrides are available with the
   `--voice <voice_id>` and `--emotion <emotion>` flags.
4. After it finishes, reply with one short confirmation line.

If the script exits with a missing key error, tell the user to get an API key
at https://platform.speechify.ai/ and save it without recording it in shell
history:

```bash
(umask 077 && mkdir -p ~/.claude/voice && printf 'Speechify API key: ' && IFS= read -rs k && echo && printf '%s' "$k" > ~/.claude/voice/speechify_key && unset k)
```

## Notes

- The API key lives in `~/.claude/voice/speechify_key` or the
  `SPEECHIFY_API_KEY` env var. Never print or echo the key.
- To change the default voice or expression, use `/claude-voice settings`.
