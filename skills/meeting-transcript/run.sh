#!/bin/bash
# 一句话跑完整条流水线。
#   bash run.sh "<录音路径>" [语言] [几个人]
#   bash run.sh ~/Downloads/meeting.m4a en 2
#
# 转写 → 声纹分离 → 出底稿，中间产物丢在 $TMPDIR，成品落在录音同目录。
# 之后再读一遍、把订正写进 overrides.tsv、重跑最后一步——那步是判断，脚本替不了。
# 可选环境变量：
#   GLOSSARY=名词表.txt     给 whisper 的提示词（人名、术语）
#   FIXES=fixes.tsv         误听词典
#   OVERRIDES=overrides.tsv 逐句修正
set -e
umask 077
[ -n "$1" ] && [ -f "$1" ] || { echo "Expected an audio file" >&2; exit 2; }
S="$(cd "$(dirname "$0")" && pwd)"
SRC="$1"; RLANG="${2:-en}"; SPK="${3:-2}"
BASE="$(basename "$SRC")"; NAME="${BASE%.*}"
DIR="$(mktemp -d "${TMPDIR:-/tmp}/meeting.XXXXXXXX")"
echo "Work folder: $DIR"
OUT="$(dirname "$SRC")"

echo "▸ 转写"
python3 "$S/transcribe.py" "$SRC" "$DIR" --lang="$RLANG" ${GLOSSARY:+--prompt-file="$GLOSSARY"}

echo "▸ 声纹分离"
python3 "$S/diarize.py" "$DIR" --speakers="$SPK"

echo "▸ 出底稿"
python3 "$S/polish.py" "$DIR" --title="$NAME" --map=S0=A,S1=S --source="$BASE" \
    ${FIXES:+--fixes="$FIXES"} ${OVERRIDES:+--overrides="$OVERRIDES"}

# Keep earlier transcripts intact and point back to the exact working files.
DEST="$OUT/$NAME.transcript.md"
( set -C; cat "$DIR/readthrough.md" > "$DEST" ) || {
  echo "Could not create $DEST. Draft preserved at $DIR/readthrough.md" >&2
  exit 1
}
echo "Transcript: $DEST"
