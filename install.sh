#!/bin/bash
# Claude Voice installer, powered by Speechify.
# Copies the skill and player into ~/.claude and stores your Speechify API key.
set -euo pipefail

REPO_DIR="$(cd "$(dirname "$0")" && pwd)"
SKILL_DIR="$HOME/.claude/skills/claude-voice"
VOICE_DIR="$HOME/.claude/voice"

echo "🎙  Claude Voice, powered by Speechify"
echo

mkdir -p "$SKILL_DIR" "$VOICE_DIR"
cp "$REPO_DIR/skill/claude-voice/SKILL.md" "$SKILL_DIR/SKILL.md"
cp "$REPO_DIR/scripts/speechify.py" "$VOICE_DIR/speechify.py"
chmod +x "$VOICE_DIR/speechify.py"
echo "✓ Skill installed to $SKILL_DIR"
echo "✓ Player installed to $VOICE_DIR/speechify.py"

if [ -s "$VOICE_DIR/speechify_key" ]; then
  echo "✓ Existing Speechify API key found, keeping it"
else
  echo
  echo "You need a Speechify API key. Get one at https://platform.speechify.ai/"
  printf "Paste your API key (input hidden): "
  read -rs API_KEY
  echo
  if [ -z "$API_KEY" ]; then
    echo "No key entered. Add it later with:"
    echo "  printf '%s' 'YOUR_KEY' > $VOICE_DIR/speechify_key && chmod 600 $VOICE_DIR/speechify_key"
  else
    printf '%s' "$API_KEY" > "$VOICE_DIR/speechify_key"
    chmod 600 "$VOICE_DIR/speechify_key"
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
echo "  /claude-voice settings   pick a voice and expression"
