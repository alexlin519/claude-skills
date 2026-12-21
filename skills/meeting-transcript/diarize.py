#!/usr/bin/env python3
"""说话人分离 —— sherpa-onnx（pyannote segmentation 3.0 + NeMo TitaNet 声纹）。

纯 CPU、纯本地、**不需要 HuggingFace token**：模型是 pyannote 官方权重的 ONNX 导出版，
托管在 sherpa-onnx 的 GitHub release 上，没有 gated 授权那一层。
（pyannote.audio 的 pip 版要 HF token + 网页上逐个同意模型条款，走这条路是为了绕开它。）

用法:
  python3 diarize.py <out_dir> [--speakers=2] [--threshold=0.5] [--no-norm]

  out_dir 里要先有 transcribe.py 产出的 audio.wav 和 raw.json。
  --speakers  已知几个人就写死几个（一对一会谈写 2，最准）
  --threshold 不写死人数时用的聚类阈值，越小分出的人越多
  --no-norm   跳过响度归一化直接用原音（当面谈的录音用这个；不写也会在一边倒时自动改用）

产出 (out_dir 下):
  speakers.json   [{start, end, speaker}]  纯声学分段，跟文字无关
  labeled.md      把说话人贴回每一句转写（按时间重叠最多者归属）
                  归属把握不足的那句会带 (?)，别在这一步硬猜

模型放在 ~/.cache/sherpa-diarization/，没有就照 SKILL.md「装一次」下载。
"""
import json
import os
import subprocess
import sys
import wave

import numpy as np
import sherpa_onnx

CACHE = os.path.expanduser("~/.cache/sherpa-diarization")
SEG = f"{CACHE}/sherpa-onnx-pyannote-segmentation-3-0/model.onnx"
EMB = f"{CACHE}/nemo_en_titanet_small.onnx"


def read_wav(path):
    with wave.open(path) as w:
        assert w.getnchannels() == 1 and w.getsampwidth() == 2, "要 16k 单声道 16bit wav"
        sr = w.getframerate()
        data = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)
    return data.astype(np.float32) / 32768.0, sr


def hms(t):
    return f"{int(t // 3600):02d}:{int(t % 3600 // 60):02d}:{int(t % 60):02d}"


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    flags = {a.split("=")[0]: a.split("=", 1)[-1] for a in sys.argv[1:] if a.startswith("--")}
    out_dir = args[0]
    n_spk = int(flags.get("--speakers", 0))
    thr = float(flags.get("--threshold", 0.5))
    global EMB
    if flags.get("--embedding"):
        EMB = os.path.join(CACHE, flags["--embedding"])

    for p in (SEG, EMB):
        if not os.path.exists(p):
            sys.exit(f"缺模型: {p}\n照 reference/setup.md 重下")

    config = sherpa_onnx.OfflineSpeakerDiarizationConfig(
        segmentation=sherpa_onnx.OfflineSpeakerSegmentationModelConfig(
            pyannote=sherpa_onnx.OfflineSpeakerSegmentationPyannoteModelConfig(model=SEG),
            num_threads=4,
        ),
        embedding=sherpa_onnx.SpeakerEmbeddingExtractorConfig(model=EMB, num_threads=4),
        clustering=sherpa_onnx.FastClusteringConfig(
            num_clusters=n_spk if n_spk > 0 else -1,
            threshold=thr,
        ),
        min_duration_on=0.3,    # 短于这个的发声不单独成段
        min_duration_off=0.5,   # 短于这个的停顿不断句
    )
    if not config.validate():
        sys.exit("sherpa-onnx 配置不合法")

    sd = sherpa_onnx.OfflineSpeakerDiarization(config)

    def separate(path, label):
        audio, sr = read_wav(path)
        assert sr == sd.sample_rate, f"采样率对不上: wav {sr} vs 模型 {sd.sample_rate}"
        print(f"分离中（{label}）… {len(audio) / sr / 60:.1f} 分钟", flush=True)
        res = sd.process(audio).sort_by_start_time()
        turns = [{"start": round(s.start, 2), "end": round(s.end, 2),
                  "speaker": f"S{s.speaker}"} for s in res]
        spk_time = {}
        for t in turns:
            spk_time[t["speaker"]] = spk_time.get(t["speaker"], 0) + t["end"] - t["start"]
        print("说话人:", ", ".join(f"{k} {v / 60:.1f}分钟" for k, v in sorted(spk_time.items())),
              flush=True)
        # 话最少的那个人占多少：一对一会谈低于 15% 基本就是没分开
        share = min(spk_time.values()) / sum(spk_time.values()) if len(spk_time) > 1 else 0
        return turns, spk_time, share

    # 🚨 响度归一化救的是 Zoom 外放录音，**当面谈的录音反而会被它搞坏**：
    #   Zoom 外放 + 单麦：原音分不开两个人，归一化后话轮正常交替
    #   当面、同一个麦：归一化后分不开，用原音反而分得清
    # 所以先按归一化跑，一边倒了就自动换原音再跑一遍，留更均衡的那份。--no-norm 直接用原音。
    # 换嵌入模型（TitaNet ↔ CAM++）结果一模一样，说明瓶颈在分段那一层不在声纹。
    raw_wav = os.path.join(out_dir, "audio.wav")
    norm = os.path.join(out_dir, "audio_norm.wav")
    if "--no-norm" in flags:
        turns, spk_time, share = separate(raw_wav, "原音")
    else:
        if not os.path.exists(norm):
            subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-i", raw_wav,
                            "-af", "dynaudnorm=f=150:g=15,highpass=f=80", norm], check=True)
        turns, spk_time, share = separate(norm, "归一化")
        if n_spk == 2 and share < 0.15:
            print(f"⚠️ 一边只占 {share:.0%}，多半没分开 → 换原音再跑一遍", flush=True)
            alt = separate(raw_wav, "原音")
            if alt[2] > share:
                turns, spk_time, share = alt
                print("   用原音那份", flush=True)
    if n_spk == 2 and share < 0.15:
        print("⚠️ 两种都一边倒：说话人只能按内容逐句判（见 SKILL.md）", flush=True)
    json.dump(turns, open(os.path.join(out_dir, "speakers.json"), "w"), ensure_ascii=False)

    # 把说话人贴回转写：每句取时间重叠最多的那个人
    raw = json.load(open(os.path.join(out_dir, "raw.json")))
    lines, prev_spk = [], None
    for seg in raw["segments"]:
        ov = {}
        for t in turns:
            o = min(seg["end"], t["end"]) - max(seg["start"], t["start"])
            if o > 0:
                ov[t["speaker"]] = ov.get(t["speaker"], 0) + o
        dur = max(0.01, seg["end"] - seg["start"])
        if not ov:
            spk, mark = prev_spk or "S?", "(?)"
        else:
            spk = max(ov, key=ov.get)
            # 这一句有两个人抢、或覆盖率太低 → 归属不可靠，打问号
            mark = "(?)" if (ov[spk] / dur < 0.5 or len(ov) > 1 and
                             sorted(ov.values())[-2] > 0.4 * ov[spk]) else ""
        if spk != prev_spk:
            lines.append("")
        lines.append(f"[{hms(seg['start'])}] **{spk}{mark}:** {seg['text']}")
        prev_spk = spk

    with open(os.path.join(out_dir, "labeled.md"), "w") as f:
        f.write(f"# 说话人分离 (sherpa-onnx pyannote-seg-3.0 + TitaNet)\n\n"
                f"{len(turns)} 个发声段 · " +
                " · ".join(f"{k} {v / 60:.1f}分钟" for k, v in sorted(spk_time.items())) +
                "\n\n(?) = 归属把握不足（两人抢同一句，或这句大部分落在无人声区）\n\n---\n" +
                "\n".join(lines) + "\n")
    print("DONE", os.path.join(out_dir, "labeled.md"), flush=True)


if __name__ == "__main__":
    main()
