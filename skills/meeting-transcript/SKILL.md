---
name: meeting-transcript
description: Transcribe a local recording (meeting, lecture, interview) with speaker labels, hallucination filtering and an optional bilingual edition; runs entirely on an Apple Silicon Mac. 把本地录音转成带说话人的文字稿和中英双语版，全程本机。触发 / triggers："转录" "把这个录音转成文字" "transcribe this recording" + 音频文件路径。
---

# meeting-transcript ｜ 录音 → 带说话人的文字稿

## 装一次（Apple Silicon）

```bash
brew install ffmpeg
pip3 install mlx-whisper sherpa-onnx numpy
mkdir -p ~/.cache/sherpa-diarization && cd ~/.cache/sherpa-diarization
curl -fsSL -O https://github.com/k2-fsa/sherpa-onnx/releases/download/speaker-segmentation-models/sherpa-onnx-pyannote-segmentation-3-0.tar.bz2
tar xjf sherpa-onnx-pyannote-segmentation-3-0.tar.bz2
curl -fsSL -O https://github.com/k2-fsa/sherpa-onnx/releases/download/speaker-recongition-models/nemo_en_titanet_small.onnx
```

第二个地址里的 `recongition` 是上游的拼写，别改。

## 1. 跑流水线（沙盒外，要 Metal GPU）

```bash
bash ~/.claude/skills/meeting-transcript/run.sh "<录音>" en 2     # 语言、几个人
```

| 脚本 | 做什么 |
|---|---|
| `transcribe.py` | whisper 转全程，标出疑似幻听和转写空洞。每次启动流水线都新建工作目录 |
| `diarize.py` | 声纹分离；归一化后一边倒就自动换原音再跑 |
| `polish.py` | 贴说话人、套误听词典、合并连续发言 |

可选环境变量：`GLOSSARY`（给 whisper 的人名术语）、`FIXES`（误听词典，格式见 `examples/fixes.tsv`）、`OVERRIDES`（逐句修正）。

脚本在音频旁写入 `<文件名>.transcript.md`。同名成品已存在时保留旧稿。工作目录里有音频和底稿，分享之前先核对内容和权限。

## 2. 通读一遍（脚本替不了）

- 认出 S0、S1 各是谁，用 `polish.py --map=S0=A,S1=S` 重贴。
- 听错的词写进 `overrides.tsv`，每行 `时间戳⇥说话人⇥改后的整句`，后两栏留空就是不改。然后重跑 `polish.py`。
- 听不出来就写 `⟨?⟩`，不硬填。改过的词用 `⟨ ⟩` 标出。
- 报告里出现的空洞要告诉用户在第几分钟，别当成没人说话。
- 声纹分不开时，按内容逐句判断说话人，拿不准的标 `(?)`。

## 3. 双语版（用户要才做）

```bash
python3 assemble.py <工作目录>            # 先列出段号
```

逐段翻译，写进 `zh.md`（每段前单独一行 `#段号`），再装配：

```bash
python3 assemble.py <工作目录> --zh=zh.md --out=<目录> --title="Weekly sync" \
    --head-en=head_en.md --head-bi=head_bi.md
```

英文只有一个来源，两份成品的英文逐字一致。别手抄英文。

录音别人也在场的，提醒用户转写和分享前确认对方同意。
