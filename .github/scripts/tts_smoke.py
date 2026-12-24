"""Voice about 30 s of a French two-host scene with one Qwen3-TTS model, on CPU.

Used by .github/workflows/tts-smoke.yml to see whether the model fits on GitHub's free runner,
how fast it is and how it sounds. Independent from the podcast pipeline.

    python tts_smoke.py 0.6B-CustomVoice out/     # or 1.7B-CustomVoice, 1.7B-VoiceDesign
"""

import os
import platform
import resource
import sys
import time
from pathlib import Path

import numpy as np
import soundfile as sf
import torch
from qwen_tts import Qwen3TTSModel

# (host, text, tone). The 0.6B model has no tone control: it ignores the tone.
SCENE = [
    ("Maya", "Imagine une cellule, perdue au milieu d'un embryon. Comment est-ce qu'elle sait où elle se trouve ?",
     "curieuse et chaleureuse"),
    ("Leo", "Ah, bonne question ! Elle n'a pas de carte. Mais elle peut lire ses gènes, un peu comme on lit une adresse.",
     "enthousiaste, complice"),
    ("Maya", "Attends… une adresse ? Vraiment ?", "surprise, amusée"),
    ("Leo", "Oui, mais une adresse un peu floue. Et ce flou, on sait le mesurer : c'est l'erreur de position. "
            "Plus elle est petite, plus la cellule sait précisément où elle est.",
     "posé, explique calmement une idée importante"),
    ("Maya", "D'accord. Donc les gènes donnent l'adresse, et l'erreur de position dit à quel point on peut s'y fier.",
     "elle vient de comprendre, satisfaite"),
]
# Preset voices (none is a native French speaker), and voices described in words.
PRESET = {"Maya": "Serena", "Leo": "Ryan"}
DESIGN = {
    "Maya": "Voix de femme française native, environ trente ans, timbre chaud et clair, accent parisien neutre, "
            "ton naturel de conversation dans un podcast.",
    "Leo": "Voix d'homme français natif, environ quarante ans, timbre grave et doux, accent parisien neutre, "
           "ton naturel de conversation dans un podcast.",
}
PAUSE_S = 0.35
MAX_TOKENS = 300   # 12.5 tokens = 1 s of audio: stops a line that never ends at 24 s


def cpu_name() -> str:
    try:
        return next(l.split(":")[1].strip() for l in open("/proc/cpuinfo") if l.startswith("model name"))
    except (OSError, StopIteration):
        return platform.processor()


def main(variant: str, out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    torch.manual_seed(0)
    t0 = time.monotonic()
    # float32: most runner CPUs have no fast bfloat16.
    model = Qwen3TTSModel.from_pretrained(f"Qwen/Qwen3-TTS-12Hz-{variant}", device_map="cpu",
                                          dtype=torch.float32)
    load_s = time.monotonic() - t0
    print(f"{variant} loaded in {load_s:.0f} s (download included)", flush=True)

    parts, speech_s, synth_s, sr = [], 0.0, 0.0, 24000
    for i, (host, text, tone) in enumerate(SCENE):
        t0 = time.monotonic()
        common = dict(text=text, language="French", max_new_tokens=MAX_TOKENS)
        if variant.endswith("VoiceDesign"):
            wavs, sr = model.generate_voice_design(instruct=f"{DESIGN[host]} Ici : {tone}.", **common)
        else:
            if variant.startswith("1.7B"):
                common["instruct"] = f"Ton : {tone}."
            wavs, sr = model.generate_custom_voice(speaker=PRESET[host], **common)
        took, length = time.monotonic() - t0, len(wavs[0]) / sr
        speech_s, synth_s = speech_s + length, synth_s + took
        parts += [np.asarray(wavs[0], dtype=np.float32), np.zeros(int(PAUSE_S * sr), np.float32)]
        print(f"line {i + 1}/{len(SCENE)} ({host}): {length:.1f} s of speech in {took:.0f} s", flush=True)
        sf.write(out / f"{variant}.wav", np.concatenate(parts), sr)   # kept even if a later line fails

    ratio = synth_s / speech_s
    peak_gb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1e6   # kB on Linux
    report = (f"### {variant}\n\n| | |\n|---|---|\n"
              f"| Speech made | {speech_s:.0f} s in {synth_s / 60:.1f} min |\n"
              f"| Speed | **{ratio:.1f}× slower than real time** |\n"
              f"| A 20-min episode | about {ratio * 20 / 60:.1f} h on one runner, "
              f"{ratio * 20 / 8:.0f} min split over 8 |\n"
              f"| Peak memory | {peak_gb:.1f} GB |\n"
              f"| Download + load | {load_s:.0f} s |\n"
              f"| CPU | {cpu_name()}, {os.cpu_count()} threads |\n")
    (out / f"{variant}.md").write_text(report)
    print(report)
    if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(summary, "a") as f:
            f.write(report + "\n")


if __name__ == "__main__":
    main(sys.argv[1], Path(sys.argv[2]))
