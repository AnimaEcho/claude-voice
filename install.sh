#!/bin/bash
# Claude Voice installer, powered by Speechify.
# Copies the skill, command, and player into ~/.claude and stores your Speechify API key.
set -euo pipefail

REPO_DIR="$(cd "$(dirname "$0")" && pwd)"
SKILL_DIR="$HOME/.claude/skills/claude-voice"
CMD_DIR="$HOME/.claude/commands"
VOICE_DIR="$HOME/.claude/voice"

echo "🎙  Claude Voice, powered by Speechify"
echo

mkdir -p "$SKILL_DIR" "$CMD_DIR"
(umask 077 && mkdir -p "$VOICE_DIR")
chmod 700 "$VOICE_DIR"

cp "$REPO_DIR/skills/claude-voice/SKILL.md" "$SKILL_DIR/SKILL.md"
cp "$REPO_DIR/skills/claude-voice/speechify.py" "$SKILL_DIR/speechify.py"
chmod +x "$SKILL_DIR/speechify.py"
echo "✓ Skill and player installed to $SKILL_DIR"

cp "$REPO_DIR/commands/read-aloud.md" "$CMD_DIR/read-aloud.md"
echo "✓ Command installed to $CMD_DIR/read-aloud.md"

if [ -s "$VOICE_DIR/speechify_key" ]; then
  chmod 600 "$VOICE_DIR/speechify_key"
  echo "✓ Existing Speechify API key found, keeping it"
else
  echo
  echo "You need a Speechify API key. Get one at https://platform.speechify.ai/"
  printf "Paste your API key (input hidden): "
  IFS= read -rs API_KEY
  echo
  if [ -z "$API_KEY" ]; then
    echo "No key entered. Add it later without saving it in shell history:"
    echo "  (umask 077 && mkdir -p ~/.claude/voice && printf 'Speechify API key: ' && IFS= read -rs k && echo && printf '%s' \"\$k\" > ~/.claude/voice/speechify_key && unset k)"
  else
    (umask 077 && printf '%s' "$API_KEY" > "$VOICE_DIR/speechify_key")
    chmod 600 "$VOICE_DIR/speechify_key"
    unset API_KEY
    echo "✓ API key saved to $VOICE_DIR/speechify_key"
  fi
fi

if [ ! -s "$VOICE_DIR/config.json" ]; then
  printf '%s' '{"voice_id": "sabrina", "emotion": null}' > "$VOICE_DIR/config.json"
  echo "✓ Default voice set to Sabrina"
fi

echo
echo "Done. Open Claude Code and try:"
echo "  /claude-voice            read the latest reply out loud"
echo "  /read-aloud              short alias for /claude-voice"
echo "  /claude-voice settings   pick a voice and expression"
