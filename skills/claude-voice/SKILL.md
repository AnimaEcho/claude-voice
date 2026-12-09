---
name: claude-voice
description: Give Claude a voice. Reads the latest reply out loud with lifelike Speechify voices. Use when the user invokes /claude-voice, or asks to "read that aloud", "say that", or "voice that". /claude-voice settings opens voice and expression settings.
---

# Claude Voice, powered by Speechify

Speak text out loud through the Speechify TTS API using the player script
`speechify.py` that ships **next to this SKILL.md**. Build its absolute path
from the "Base directory for this skill" shown when this skill is invoked.
The examples below write that path as `<skill_dir>/speechify.py`.

## Routing

- `/claude-voice` with no argument: speak the **immediately preceding
  assistant reply**, the message you sent just before this skill was invoked.
- `/claude-voice settings`: open the settings flow below.
- `/claude-voice voices`: same as settings.
- `/claude-voice <any other text>`: speak that text.

## Speaking

1. Take the text to speak. Convert it to natural spoken prose: drop code
   blocks, markdown symbols, URLs, tables, and list markers. Keep it as clean
   sentences that sound good read aloud.
2. Run the player, passing the text on **stdin** via a quoted heredoc so
   apostrophes and quotes never break the shell (if the text contains the
   delimiter line, choose a unique delimiter):

   ```bash
   python3 <skill_dir>/speechify.py <<'CLAUDE_VOICE_EOF'
   <the cleaned plain text here>
   CLAUDE_VOICE_EOF
   ```

3. One time overrides: `--voice <voice_id>` and `--emotion <emotion>` flags,
   for example `python3 <skill_dir>/speechify.py --voice dorian --emotion cheerful <<'CLAUDE_VOICE_EOF' ...`.
4. After it finishes, reply with one short confirmation line.

If the script exits with a missing key error, tell the user to get an API key
at https://platform.speechify.ai/ and save it without recording it in shell
history:

```bash
(umask 077 && mkdir -p ~/.claude/voice && printf 'Speechify API key: ' && IFS= read -rs k && echo && printf '%s' "$k" > ~/.claude/voice/speechify_key && unset k)
```

## Settings

Present this menu conversationally and nicely formatted. Read the current
config first (`~/.claude/voice/config.json`, may not exist yet).

**Top 5 voices:**

| Voice | id | Character |
|-------|----|-----------|
| Sabrina | `sabrina` | Soft and easygoing, the signature Claude Voice |
| Marnie | `marnie` | Warm and gentle |
| Lexi | `lexi` | Bright and upbeat |
| Chase | `chase` | Balanced and clear |
| Dorian | `dorian` | Deep and resonant |

**Expressions:** `cheerful`, `calm`, `warm`, `energetic`, `bright`,
`relaxed`, `assertive`, `direct`, `surprised`, `sad`, `angry`, `fearful`,
`terrified`. Default is no expression, which sounds natural.

Flow:

1. Show the voices table and the expressions, marking the current selection.
2. Offer a quick preview: on request, speak one short sample line with a
   candidate voice or expression using the override flags.
3. Save the user's choice to `~/.claude/voice/config.json`:

   ```bash
   mkdir -p ~/.claude/voice && printf '%s' '{"voice_id": "sabrina", "emotion": null}' > ~/.claude/voice/config.json
   ```

   Use the chosen voice id, and either `null` or a quoted emotion string.
4. Confirm the new default out loud in the newly selected voice.

## Notes

- The API key lives in `~/.claude/voice/speechify_key` or the
  `SPEECHIFY_API_KEY` env var. Never print or echo the key.
- Full voice catalog (about 1000 voices) is available via
  `GET https://api.sws.speechify.com/v1/voices` if the user wants more than
  the top 5. Authorization header: `Bearer <key>`.
