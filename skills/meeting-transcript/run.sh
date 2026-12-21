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
S="$(cd "$(dirname "$0")" && pwd)"
SRC="$1"; RLANG="${2:-en}"; SPK="${3:-2}"
BASE="$(basename "$SRC")"; NAME="${BASE%.*}"
DIR="${TMPDIR:-/tmp}/meeting-$NAME"
OUT="$(dirname "$SRC")"

echo "▸ 转写（45 分钟录音约 6 分钟）"
python3 "$S/transcribe.py" "$SRC" "$DIR" --lang="$RLANG" ${GLOSSARY:+--prompt-file="$GLOSSARY"}

echo "▸ 声纹分离（约 10 分钟）"
python3 "$S/diarize.py" "$DIR" --speakers="$SPK"

echo "▸ 出底稿"
python3 "$S/polish.py" "$DIR" --title="$NAME" --map=S0=A,S1=S --source="$BASE" \
    ${FIXES:+--fixes="$FIXES"} ${OVERRIDES:+--overrides="$OVERRIDES"}

# 只交付「英文原版」。原始版和清理版留在工作目录备查，不往 Downloads 拷。
# 双语版没法脚本生成——中文要逐段翻，见 SKILL.md。
sed -e '1s/— 通读版/— 英文原版/' \
    -e 's/带时间戳的两份在同目录。/中文对照见同目录的「双语」那份。/' \
    "$DIR/readthrough.md" > "$OUT/$NAME · 转写 (英文原版).md"

echo "✓ 英文原版已落在 $OUT"
echo "  还差双语版：拿这份英文，每段后面加〔中〕中文（见 SKILL.md）"
echo "  工作目录 $DIR（原始/清理在这儿备查；改订正就编辑 overrides.tsv 再重跑 polish.py）"
