from pathlib import Path

import numpy as np
import soundfile as sf

from ausculta.audio.ambience import bed
from ausculta.audio.assemble import _filters, build_waveform, gap
from ausculta.config import AudioCfg, TtsCfg
from ausculta.models import Script, Segment, Turn
from ausculta.tts import qwen

def test_gap_rules():
    cfg, rng = TtsCfg(pause_jitter=0.0), np.random.default_rng(0)
    a = Turn(speaker="Maya", text="This is a long explanation of the method.")
    q = Turn(speaker="Maya", text="So what did they find?")
    r = Turn(speaker="Leo", text="Mm-hm.")
    b = Turn(speaker="Leo", text="They found a lot of things, actually.")
    assert gap(a, r, cfg, rng) == -cfg.reaction_overlap
    assert gap(r, a, cfg, rng) == cfg.pause_after_reaction
    assert gap(q, b, cfg, rng) == cfg.pause_after_question
    assert gap(a, b, cfg, rng) == cfg.pause_between_turns
    assert gap(a, q, cfg, rng) == cfg.pause_same_speaker


def test_build_waveform_stereo_overlap(tmp_path: Path):
    sr = 1000
    cfg = TtsCfg(sample_rate=sr, pause_jitter=0.0)
    script = Script(episode_title="t", summary="s", segments=[Segment(title="S", turns=[
        Turn(speaker="Maya", text="A long sentence here, really long."),
        Turn(speaker="Leo", text="Right.")])])
    clips = []
    for i in range(2):
        p = tmp_path / f"{i}.wav"
        sf.write(p, np.ones(sr, dtype=np.float32), sr)
        clips.append(p)
    wave, starts = build_waveform([clips], cfg, script, AudioCfg(stereo_pan=0.5))
    assert wave.shape == (int((2 - cfg.reaction_overlap) * sr), 2)
    assert wave[100, 0] > wave[100, 1]      # Maya on the left
    assert wave[-100, 1] > wave[-100, 0]    # Leo on the right


def test_bed_level_and_fade():
    sr = 8000
    x = bed(10 * sr, sr, speech_rms=0.1, room_db=-40, fire_db=-34, fade_s=1.0, seed=1)
    assert x.shape == (10 * sr, 2)
    mid = x[3 * sr:7 * sr]
    rms_db = 20 * np.log10(np.sqrt(np.mean(mid ** 2)) / 0.1)
    assert -40 < rms_db < -28           # light, well below the speech
    assert np.abs(x[:10]).max() < np.abs(mid).max() / 10   # faded in


def test_filters():
    f = _filters(AudioCfg(), ambience=True)
    assert "acompressor" in f and "aecho" in f and "amix" in f and "loudnorm=I=-16.0" in f
    assert "amix" not in _filters(AudioCfg(compress=False, reverb=False), ambience=False)


def _script(n=23):
    return Script(episode_title="t", summary="s", segments=[
        Segment(title=str(k), turns=[Turn(speaker="Maya", text="mot " * (1 + (7 * i) % 50)) for i in range(n)])
        for k in range(3)])


def test_split_covers_every_turn_once_and_evenly():
    ls = qwen.lines(_script())
    shares = qwen.split(ls, 8)
    assert sorted(l.name for s in shares for l in s) == sorted(l.name for l in ls)
    load = [sum(len(l.turn.text) for l in s) for s in shares]
    assert max(load) < 1.25 * min(load)
    assert shares == qwen.split(ls, 8)                       # same on every machine
    assert len(qwen.split(ls[:2], 8)) == 8                   # more machines than turns


def test_spoken_applies_lexicon_and_drops_markdown():
    lex = {"GNN": "G N N", "arXiv": "archive"}
    assert qwen.spoken("Un *GNN* sur  arXiv, pas myGNNx.", lex) == "Un G N N sur archive, pas myGNNx."


def test_plausible_length():
    text = "x" * 150                     # about 10 s
    assert qwen.plausible(10, text) and not qwen.plausible(2, text) and not qwen.plausible(24, text)
    assert qwen.plausible(0.6, "Oui.")   # short answers vary a lot


def test_tidy_trims_and_levels():
    sr = 24000
    tone = 0.01 * np.sin(np.arange(sr) * 0.05).astype(np.float32)
    out = qwen.tidy(np.concatenate([np.zeros(sr), tone, np.zeros(2 * sr)]), sr)
    assert 1.0 <= len(out) / sr <= 1.1
    assert 0.02 < np.sqrt(np.mean(out ** 2)) <= 0.081      # quiet clip raised, at most 4 times
    assert np.abs(qwen.tidy(tone * 90, sr)).max() <= 0.99


class FakeVoicer:
    made = []

    def __init__(self, *a):
        pass

    def say(self, host, text, tone=""):
        FakeVoicer.made.append(text)
        return np.full(2400, 0.1, np.float32), 24000


def test_synthesize_resumes_and_parts_complete_each_other(tmp_path, monkeypatch):
    monkeypatch.setattr(qwen, "Voicer", FakeVoicer)
    FakeVoicer.made = []
    script = _script(4)
    shares = qwen.split(qwen.lines(script), 2)
    qwen.synthesize(shares[0], TtsCfg(), [], tmp_path, say=lambda *_: None)
    import pytest
    with pytest.raises(FileNotFoundError):
        qwen.clip_paths(script, tmp_path)
    for share in shares:                                     # the first share is not made again
        qwen.synthesize(share, TtsCfg(), [], tmp_path, say=lambda *_: None)
    assert len(FakeVoicer.made) == 12
    assert [len(s) for s in qwen.clip_paths(script, tmp_path)] == [4, 4, 4]


def test_say_retries_a_clip_of_absurd_length():
    from ausculta.config import load_podcast
    cfg = load_podcast()
    cfg.tts.method = "design"
    v = object.__new__(qwen.Voicer)
    v.cfg, v.hosts, lengths, seeds = cfg.tts, {h.name: h for h in cfg.script.hosts}, iter([40.0, 10.0]), []

    def once(host, text, tone, seed):
        seeds.append(seed)
        return np.zeros(int(next(lengths) * 1000)), 1000

    v._once = once
    assert len(v.say("Jian", "x" * 150)[0]) == 10_000 and seeds[1] == seeds[0] + 1


def test_tone_is_only_added_when_asked():
    from ausculta.config import load_podcast
    cfg = load_podcast()
    cfg.tts.method = "design"
    v = object.__new__(qwen.Voicer)
    v.cfg, v.hosts = cfg.tts, {h.name: h for h in cfg.script.hosts}
    assert "Ici" not in v.instruct("Jian", "") and "amusée" in v.instruct("Jian", "amusée")


def _hum(hz, seconds, sr=24000):
    t = np.arange(int(seconds * sr)) / sr
    return (0.1 * sum(np.sin(2 * np.pi * hz * k * t) / k for k in (1, 2, 3))).astype(np.float32)


def test_median_pitch():
    for hz in (100, 220):
        assert abs(qwen.median_pitch(_hum(hz, 2), 24000) - hz) < 0.05 * hz
    assert qwen.median_pitch(np.zeros(48000, np.float32), 24000) is None


def test_say_rejects_a_voice_that_is_not_the_hosts():
    from ausculta.config import load_podcast
    cfg = load_podcast()
    cfg.tts.method = "design"
    v = object.__new__(qwen.Voicer)
    v.cfg, v.hosts, takes = cfg.tts, {h.name: h for h in cfg.script.hosts}, iter([110, 112, 215])
    v._once = lambda *a: (_hum(next(takes), 10), 24000)
    assert abs(qwen.median_pitch(v.say("Jian", "x" * 150)[0], 24000) - 215) < 10


def test_long_turns_are_cut_between_sentences():
    text = " ".join(f"Voici la phrase numéro {i}, qui dit une chose assez simple à suivre." for i in range(10))
    cut = qwen.pieces(text)
    assert " ".join(cut) == text and len(cut) == 3 and max(map(len, cut)) < 330
    assert qwen.pieces("Oui. Non.") == ["Oui. Non."]


def test_each_piece_is_checked():
    from ausculta.config import load_podcast
    cfg = load_podcast()
    cfg.tts.method = "design"
    v = object.__new__(qwen.Voicer)
    v.cfg, v.hosts, takes = cfg.tts, {h.name: h for h in cfg.script.hosts}, iter([200, 110, 205])
    v._once = lambda host, text, *a: (_hum(next(takes), len(text) / qwen.CHARS_PER_S), 24000)
    text = "Une phrase qui dure un peu, pour voir ce que cela donne au bout du compte. " * 5
    audio, sr = v.say("Jian", text.strip())
    half = len(audio) // 2
    assert all(190 < qwen.median_pitch(x, sr) < 215 for x in (audio[:half], audio[half:]))


def test_a_copied_voice_must_be_like_its_sample():
    from ausculta.config import load_podcast
    cfg = load_podcast()
    cfg.tts.method, cfg.tts.min_likeness = "clone", 0.8
    v = object.__new__(qwen.Voicer)
    v.cfg, v.hosts, takes = cfg.tts, {h.name: h for h in cfg.script.hosts}, iter([200, 201, 202])
    v._once = lambda *a: (_hum(next(takes), 10), 24000)
    likes = iter([0.5, 0.9])
    v.likeness = lambda *a: next(likes)
    assert 200 <= qwen.median_pitch(v.say("Jian", "x" * 150)[0], 24000) and next(takes) == 202


def test_three_hosts_left_right_middle(tmp_path: Path):
    p = tmp_path / "x.wav"
    sf.write(p, np.ones(1000, dtype=np.float32), 1000)
    script = Script(episode_title="t", summary="s", segments=[Segment(title="S", turns=[
        Turn(speaker=n, text="Une phrase assez longue pour ne pas compter.") for n in "ABC"])])
    wave, _ = build_waveform([[p] * 3], TtsCfg(sample_rate=1000, pause_jitter=0.0), script, AudioCfg(stereo_pan=0.5))
    left, right = wave[[100, 1500, -100], 0], wave[[100, 1500, -100], 1]
    assert left[0] > right[0] and left[1] < right[1] and abs(left[2] - right[2]) < 1e-6


def test_every_host_has_a_recording_in_its_own_pitch():
    from ausculta.config import REPO_ROOT, load_podcast
    for h in load_podcast().script.hosts:
        audio, sr = sf.read(REPO_ROOT / h.sample)
        assert sr == 24000 and h.sample_text and h.pitch[0] < qwen.median_pitch(audio, sr) < h.pitch[1]
