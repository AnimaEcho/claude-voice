<p align="center">
  <img src="assets/hero.png" alt="Claude Voice" width="720">
</p>

<h1 align="center">Claude Voice</h1>

<p align="center"><b>A skill that gives Claude Code a voice. Your AI, now with a voice.</b></p>

<p align="center">
  Powered by <a href="https://platform.speechify.ai/">Speechify</a>
</p>

<p align="center">
  <img alt="macOS" src="https://img.shields.io/badge/macOS-supported-success">
  <img alt="Linux" src="https://img.shields.io/badge/Linux-mpv%20or%20ffmpeg-blue">
  <img alt="License" src="https://img.shields.io/badge/license-MIT-lightgrey">
</p>

---

Type `/claude-voice` and Claude reads its latest reply out loud in a lifelike
voice. Ask a question, hear the answer. Pick from beautiful Speechify voices,
add an expression like cheerful or calm, and keep working while Claude talks
to you.

## Why you'll love it

- **Instant.** Audio starts in a couple of seconds. Long replies are chunked
  and synthesized in parallel, so playback is seamless from start to finish.
- **On demand.** Voice only when you ask for it. No hooks, no background
  daemons, nothing slowing down your other sessions.
- **Expressive.** Thirteen expressions, from `cheerful` to `calm` to
  `energetic`, powered by Speechify's emotion styles.
- **Yours.** Your own Speechify API key, your choice of voice, stored locally
  in your home directory.

## Quickstart

1. Get a Speechify API key at [platform.speechify.ai](https://platform.speechify.ai/)

2. Install from the Claude Code plugin marketplace. Inside Claude Code, run:

   ```
   /plugin marketplace add AnimaEcho/claude-voice
   /plugin install claude-voice@animaecho
   ```

   Then save your API key once (prompts silently with `0600` permissions so
   your key never lands in shell history):

   ```bash
   (umask 077 && mkdir -p ~/.claude/voice && printf 'Speechify API key: ' && IFS= read -rs k && echo && printf '%s' "$k" > ~/.claude/voice/speechify_key && unset k)
   ```

   Prefer a manual install? Clone and run the script instead:

   ```bash
   git clone https://github.com/AnimaEcho/claude-voice.git
   cd claude-voice
   ./install.sh
   ```

   It copies the skill into `~/.claude/skills/claude-voice/`, installs the
   `/read-aloud` command into `~/.claude/commands/`, and asks for your API key.

3. In Claude Code:

   ```
   /claude-voice            read the latest reply out loud
   /read-aloud              same thing, shorter to type
   /claude-voice settings   pick a voice and expression
   /claude-voice hello!     speak any text you give it
   ```

   `/read-aloud` is a convenience alias for `/claude-voice`. You can also just
   say "read that aloud" and Claude will know what to do.

## Voices

Claude Voice ships with a curated top 5. Open `/claude-voice settings` to
preview and switch, or browse the full Speechify catalog of about 1000 voices.

| Voice | Character |
|-------|-----------|
| **Sabrina** | Soft and easygoing, the signature Claude Voice |
| **Marnie** | Warm and gentle |
| **Lexi** | Bright and upbeat |
| **Chase** | Balanced and clear |
| **Dorian** | Deep and resonant |

## Expressions

Give the voice a mood. Set a default in settings, or use one on the fly:

```bash
python3 ~/.claude/skills/claude-voice/speechify.py --voice dorian --emotion cheerful "Ship it!"
```

`cheerful` · `calm` · `warm` · `energetic` · `bright` · `relaxed` ·
`assertive` · `direct` · `surprised` · `sad` · `angry` · `fearful` ·
`terrified`

## How it works

```
you: /claude-voice
      │
      ▼
Claude cleans its last reply into spoken prose
      │
      ▼
speechify.py splits it into sentence chunks
      │
      ▼
all chunks synthesize in parallel via the Speechify API
      │
      ▼
playback starts on the first chunk while the rest finish
```

The skill and the player live side by side in the skill folder. Configuration
is two tiny files in `~/.claude/voice/`: `speechify_key` (your API key) and
`config.json` (voice and expression).

## Requirements

- Claude Code
- Python 3.9 or newer, standard library only, zero dependencies
- A [Speechify API key](https://platform.speechify.ai/)
- An audio player: macOS has one built in, Linux needs `mpv` or `ffmpeg`

## Privacy

Your API key stays on your machine with `600` permissions. Text you choose to
speak is sent to the Speechify API for synthesis and nowhere else. Nothing is
spoken unless you ask.

## License

MIT. Voice synthesis by [Speechify](https://platform.speechify.ai/).
