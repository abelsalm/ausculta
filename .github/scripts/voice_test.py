"""Compare descriptions of Maya's voice, on a scene with one long turn (where a voice drifts).

    python voice_test.py out 1   → Maya-1.mp3, Maya-1.txt (pitch of each turn)
"""

import sys
import time
from pathlib import Path

import numpy as np
import soundfile as sf

from ausculta.audio.assemble import build_waveform
from ausculta.config import load_podcast
from ausculta.models import Script, Segment, Turn
from ausculta.tts import qwen

VOICES = {
    "1": None,      # as in config/podcast.yaml
    "2": "Voix de femme française native, environ quarante ans, timbre médium légèrement voilé, "
         "calme et assurée, accent parisien neutre.",
}
SCENE = [
    ("Maya", "Bonjour, c'est Maya. Aujourd'hui, on se demande comment une cellule sait où elle se trouve.", ""),
    ("Prométhée", "Et moi c'est Prométhée. Bonjour. Elle n'a pas de carte, mais elle peut lire ses gènes, un peu "
                  "comme on lit une adresse.", ""),
    ("Maya", "Attends… une adresse ? Vraiment ?", "surprise"),
    ("Prométhée", "Oui, mais une adresse un peu floue. Et ce flou, on sait le mesurer : c'est l'erreur de position.", ""),
    ("Maya", "D'accord. Alors imagine une gare, photographiée le matin, à midi et le soir. Ce ne sont jamais les "
             "mêmes voyageurs. Tu veux pourtant deviner les trajets. Il te faut une règle pour relier les photos. "
             "La plus simple, c'est de choisir les trajets les plus économes. Pour des cellules, c'est pareil : on "
             "les détruit pour lire leurs gènes, donc on ne revoit jamais la même. On relie alors des populations, "
             "pas des individus. Et il faut garder en tête que c'est une hypothèse, pas une loi de la biologie.", ""),
    ("Prométhée", "Voilà. Une hypothèse utile, mais une hypothèse.", ""),
]


def main(out: Path, which: str) -> None:
    out.mkdir(parents=True, exist_ok=True)
    cfg = load_podcast()
    if VOICES[which]:
        cfg.script.hosts[0].voice = VOICES[which]
    script = Script(episode_title="Test", summary="", segments=[
        Segment(title="Scène", turns=[Turn(speaker=s, text=t, tone=tone) for s, t, tone in SCENE])])
    voicer, clips, t0 = qwen.Voicer(cfg.tts, cfg.script.hosts), out / "clips", time.monotonic()
    clips.mkdir(exist_ok=True)
    report, speech = [cfg.script.hosts[0].voice], 0.0
    for line in qwen.lines(script):
        audio, sr = voicer.say(line.turn.speaker, line.turn.text, line.turn.tone)
        sf.write(clips / line.name, audio, sr)
        speech += len(audio) / sr
        report.append(f"{line.turn.speaker}: {len(audio) / sr:.1f} s, {qwen.median_pitch(audio, sr) or 0:.0f} Hz")
        print(report[-1], flush=True)
    report.append(f"{speech:.0f} s of speech in {(time.monotonic() - t0) / 60:.1f} min")
    wave, _ = build_waveform(qwen.clip_paths(script, clips), cfg.tts, script, cfg.audio)
    sf.write(out / f"Maya-{which}.mp3", np.clip(wave, -1, 1), cfg.tts.sample_rate)
    (out / f"Maya-{which}.txt").write_text("\n".join(report) + "\n")


if __name__ == "__main__":
    main(Path(sys.argv[1]), sys.argv[2])
