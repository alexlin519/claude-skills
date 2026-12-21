---
name: podcast-transcriber
description: Transcribe episodes already downloaded in Apple Podcasts to full text, locally with whisper.cpp. 把苹果播客 app 里已下载的单集在本机转成全文文字稿。触发 / triggers："播客转文字" "转播客" "把这集转成文字" "transcribe this podcast"。
---

# podcast-transcriber ｜ 播客转文字

读 macOS 播客 app 的本地资料库，把**已下载**的单集转成带节目简介的文字稿。全程本机，不上传。播客资料库和音频只读，不改。

## 装一次

```bash
brew install ffmpeg whisper-cpp
mkdir -p ~/whisper-models
curl -L -o ~/whisper-models/ggml-large-v3-turbo-q5_0.bin \
  https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-large-v3-turbo-q5_0.bin
```

模型放在别处就设 `WHISPER_MODEL`。读播客资料库时 macOS 可能弹窗要权限，给终端点允许。

## 用法

```bash
P=~/.claude/skills/podcast-transcriber/podcast.py
python3 $P list                  # 待转 / 已转 / 跳过
python3 $P run EP89              # 转一集：编号，或标题里的字
python3 $P run --all --hours 3   # 一集接一集；过 3 小时不再开新的
python3 $P skip 白噪音            # 不转；unskip 放回来
python3 $P status
```

- `run` 要在沙盒外跑（GPU、写家目录），放后台，前面加 `caffeinate -i`。
- 中途断了就原样重跑，那一集从头转。
- 不到 10 分钟的单集默认不进待转。
- 点名的那集不在清单里 = 这台 Mac 上还没下载，请用户在播客 app 里点下载。

成品在 `~/Downloads/播客文字稿/<节目> - <标题>.txt`，账本在 `~/.podcast-transcriber/ledger.json`。
