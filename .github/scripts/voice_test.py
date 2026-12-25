"""Cast the hosts' voices: make one sample per host from its description (config/podcast.yaml),
then voice a scene where every turn copies these samples, as in the episodes.

    python voice_test.py out D   → set-D.mp3 (the scene), D-<host>.wav (samples), set-D.txt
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

# A copied voice also copies the way of speaking of its sample: so the samples are casual talk.
STYLE = ("Conversation spontanée entre collègues, enregistrée sur le vif, à la pause café. Ton ordinaire, "
         "intonation peu marquée. Pas de lecture, pas de voix de comédien, de doublage ou de publicité.")
SAMPLES = {
    "Jian": "Ouais, alors moi j'ai regardé vite fait hier soir. En fait c'est assez simple, ils prennent les "
            "mêmes données que d'habitude, et puis ils changent juste la façon de comparer. Bon, je sais pas "
            "si ça change grand-chose, mais au moins on comprend ce qu'ils font.",
    "Lewis": "Bah écoute, moi je suis pas complètement convaincu. Enfin, l'idée est bonne, hein, mais ils ont "
             "regardé trois embryons, et puis c'est tout. Du coup, je sais pas trop ce qu'on peut en dire. Il "
             "faudrait refaire la manip, je pense.",
    "Sony": "Ah oui, non mais ça, c'est le truc classique. Tu lances l'analyse, tout a l'air bien, et en fait la "
            "moitié des cellules sont au mauvais endroit. Moi j'ai passé une semaine là-dessus le mois dernier, "
            "donc maintenant je vérifie toujours avant.",
}
SEEDS = {"D": 200, "E": 400, "F": 500}
# Hz, tighter than in the episodes: three voices that are easy to tell apart.
SAMPLE_PITCH = {"Jian": (165, 220), "Lewis": (75, 118), "Sony": (128, 175)}
SCENE = [
    ("Jian", "Salut, moi c'est Jian. Je suis avec Lewis et Sony, et aujourd'hui on parle d'un truc tout bête : "
             "comment une cellule sait où elle est."),
    ("Lewis", "Salut. Bon, elle a pas de carte, hein. Elle lit ses gènes, un peu comme une adresse."),
    ("Sony", "Une adresse, genre, vraiment précise ?"),
    ("Lewis", "Pas toujours. Il y a un flou, et ce flou, on sait le mesurer. C'est l'erreur de position. Si elle "
              "est petite, la cellule sait bien où elle est."),
    ("Jian", "Et chez la mouche, c'est assez précis. Avec quatre gènes, on tombe à un pour cent de la longueur de "
             "l'embryon, donc à peu près une cellule. Mais là, on compare des dizaines d'embryons bien alignés. "
             "Dans un tissu compliqué, on a une seule coupe, et du coup on sait pas ce qui varie d'un individu à "
             "l'autre. On peut regarder les cellules voisines à la place, mais c'est pas pareil, parce qu'une "
             "voisine, elle est déjà un peu ailleurs."),
    ("Sony", "Ouais, et puis en pratique les voisines, elles sont pas toujours bien segmentées. Moi c'est le "
             "premier truc que je regarderais."),
    ("Lewis", "Je suis d'accord avec Sony. Avant de parler de précision, il faut savoir ce qu'on a mesuré."),
    ("Jian", "Oui. Donc on garde l'idée, mais on fait attention à ce qu'on appelle une répétition."),
]


def main(out: Path, which: str) -> None:
    out.mkdir(parents=True, exist_ok=True)
    cfg = load_podcast()
    t0, report, lexicon = time.monotonic(), [], qwen.load_lexicon()
    cfg.tts.method, cfg.tts.style = "design", STYLE
    voicer = qwen.Voicer(cfg.tts, cfg.script.hosts)
    for h in cfg.script.hosts:
        h.seed, usual, h.pitch = SEEDS[which], h.pitch, SAMPLE_PITCH[h.name]
        audio, sr = voicer._piece(h.name, SAMPLES[h.name], "")     # in one go: one voice
        path = out / f"{which}-{h.name}.wav"
        sf.write(path, audio, sr)
        h.pitch = usual
        h.sample, h.sample_text = str(path.resolve()), SAMPLES[h.name]
        report.append(f"sample {h.name}: {len(audio) / sr:.1f} s, {qwen.median_pitch(audio, sr) or 0:.0f} Hz")
        print(report[-1], flush=True)
    del voicer
    gc.collect()

    cfg.tts.method = "clone"
    voicer, clips, speech = qwen.Voicer(cfg.tts, cfg.script.hosts), out / "clips", 0.0
    clips.mkdir(exist_ok=True)
    script = Script(episode_title="Test", summary="", segments=[
        Segment(title="Scène", turns=[Turn(speaker=s, text=t) for s, t in SCENE])])
    for line in qwen.lines(script):
        audio, sr = voicer.say(line.turn.speaker, qwen.spoken(line.turn.text, lexicon))
        sf.write(clips / line.name, audio, sr)
        speech += len(audio) / sr
        like = " ".join(f"{h.name} {voicer.likeness(h.name, audio, sr):.2f}" for h in cfg.script.hosts)
        report.append(f"{line.turn.speaker}: {len(audio) / sr:.1f} s, {qwen.median_pitch(audio, sr) or 0:.0f} Hz, "
                      f"like {like}")
        print(report[-1], flush=True)
    wave, _ = build_waveform(qwen.clip_paths(script, clips), cfg.tts, script, cfg.audio)
    sf.write(out / f"set-{which}.mp3", np.clip(wave, -1, 1), cfg.tts.sample_rate)
    report.append(f"{speech:.0f} s of speech, {script.word_count() / (len(wave) / cfg.tts.sample_rate) * 60:.0f} "
                  f"words per minute, {(time.monotonic() - t0) / 60:.1f} min in all")
    (out / f"set-{which}.txt").write_text("\n".join(report) + "\n")


if __name__ == "__main__":
    main(Path(sys.argv[1]), sys.argv[2])
