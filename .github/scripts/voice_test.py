"""Compare the two ways of keeping the hosts' voices (see src/ausculta/tts/qwen.py), with the
podcast's own settings, on a scene long enough to hear whether a voice drifts.

    python voice_test.py out/   → A-design.mp3, B-clone.mp3, sample-<host>.wav, report.md
"""

import gc
import sys
import time
from pathlib import Path

import numpy as np
import soundfile as sf

from ausculta.audio.assemble import build_waveform
from ausculta.config import load_podcast
from ausculta.models import Script, Segment, Turn
from ausculta.tts import qwen

SCENE = [
    ("Maya", "Imagine une cellule, perdue au milieu d'un embryon. Comment est-ce qu'elle sait où elle se trouve ?", ""),
    ("Leo", "Ah, bonne question. Elle n'a pas de carte. Mais elle peut lire ses gènes, un peu comme on lit une adresse.", ""),
    ("Maya", "Attends… une adresse ? Vraiment ?", "surprise"),
    ("Leo", "Oui, mais une adresse un peu floue. Et ce flou, on sait le mesurer : c'est l'erreur de position. "
            "Plus elle est petite, plus la cellule sait précisément où elle est.", ""),
    ("Maya", "D'accord. Donc les gènes donnent l'adresse, et l'erreur de position dit à quel point on peut s'y fier.", ""),
    ("Leo", "Voilà. Et chez la mouche, c'est assez fou : avec quatre gènes seulement, une cellule se repère "
            "à un pour cent près de la longueur de l'embryon.", "admiratif"),
    ("Maya", "Un pour cent… c'est à peu près la largeur d'une cellule, non ?", ""),
    ("Leo", "Exactement. Par contre, là, on compare des dizaines d'embryons bien alignés. Dans un tissu "
            "complexe, avec une seule coupe, on n'a plus ce luxe.", ""),
]
SAMPLE = {
    "Maya": "Bonjour à tous, et bienvenue. Aujourd'hui, on va prendre notre temps, parce que le sujet est "
            "passionnant. On parle de cellules, de gènes, et de la façon dont un tissu se construit.",
    "Leo": "Alors, commençons par le début. Quand on regarde un embryon au microscope, on voit surtout des "
           "cellules qui bougent. La vraie question, c'est de savoir ce qui les guide.",
}


def main(out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    cfg = load_podcast()
    script = Script(episode_title="Test", summary="", segments=[
        Segment(title="Scène", turns=[Turn(speaker=s, text=t, tone=tone) for s, t, tone in SCENE])])
    words = script.word_count()
    report = ["| Method | Speech | Time to voice | Slower than real time | Words per minute |", "|---|---|---|---|---|"]
    for label, method in (("A", "design"), ("B", "clone")):
        cfg.tts.method = method
        voicer = qwen.Voicer(cfg.tts, cfg.script.hosts)
        clips, took, speech = out / f"clips-{method}", 0.0, 0.0
        clips.mkdir(exist_ok=True)
        for line in qwen.lines(script):
            t0 = time.monotonic()
            audio, sr = voicer.say(line.turn.speaker, line.turn.text, line.turn.tone)
            took, speech = took + time.monotonic() - t0, speech + len(audio) / sr
            sf.write(clips / line.name, audio, sr)
            print(f"{method} {line.name}: {len(audio) / sr:.1f} s", flush=True)
        wave, _ = build_waveform(qwen.clip_paths(script, clips), cfg.tts, script, cfg.audio)
        sf.write(out / f"{label}-{method}.mp3", np.clip(wave, -1, 1), cfg.tts.sample_rate)
        report.append(f"| {label} {method} | {speech:.0f} s | {took / 60:.1f} min | {took / speech:.1f}× | "
                      f"{words / (len(wave) / cfg.tts.sample_rate) * 60:.0f} |")
        (out / "report.md").write_text("\n".join(report) + "\n")
        if method == "design":     # the samples that B copies
            for h in cfg.script.hosts:
                audio, sr = voicer.say(h.name, SAMPLE[h.name])
                sf.write(out / f"sample-{h.name}.wav", audio, sr)
                h.sample, h.sample_text = str((out / f"sample-{h.name}.wav").resolve()), SAMPLE[h.name]
        del voicer
        gc.collect()
    print("\n".join(report))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
