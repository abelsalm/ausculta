from pathlib import Path

import numpy as np
import soundfile as sf

from ausculta.audio.ambience import bed
from ausculta.audio.assemble import _filters, build_waveform, gap
from ausculta.config import AudioCfg, TtsCfg
from ausculta.models import Script, Segment, Turn
from ausculta.tts.kokoro_tts import turn_speed
from ausculta.tts.markup import display, plain, to_tts, valid_phonemes

LEX = {"GNN": "G N N", "Kokoro": "[Kokoro](/kˈOkəɹO/)"}


def test_markup_to_tts():
    t = "It's the *variance,* not the mean. {Tkačik|/tkˈɑʧɪk/} used a GNN."
    out = to_tts(t, LEX)
    assert "[variance](+2)," in out
    assert "[Tkačik](/tkˈɑʧɪk/)" in out
    assert "G N N" in out and "*" not in out


def test_markup_bad_phonemes_fall_back_to_word():
    assert to_tts("{Tkačik|/tkačik/}") == "Tkačik"       # no stress mark, unknown symbol
    assert not valid_phonemes("tkɑʧɪk") and valid_phonemes("tkˈɑʧɪk")


def test_lexicon_does_not_touch_links():
    assert to_tts("{Kokoro|/kˈOkəɹO/} and Kokoro", LEX) == \
        "[Kokoro](/kˈOkəɹO/) and [Kokoro](/kˈOkəɹO/)"


def test_plain_and_display():
    t = "The *key* is {Tkačik|/tkˈɑʧɪk/}."
    assert plain(t) == "The key is Tkačik."
    assert display(t) == "The *key* is Tkačik."
    assert Turn(speaker="A", text=t).plain == "The key is Tkačik."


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


def test_turn_speed_pace_and_determinism():
    cfg = TtsCfg(speed=1.0, speed_jitter=0.0)
    assert turn_speed(Turn(speaker="A", text="x", pace="lively"), "0:0", cfg) == 1.05
    cfg = TtsCfg(speed=1.0)
    t = Turn(speaker="A", text="hello")
    s = turn_speed(t, "0:1", cfg)
    assert s == turn_speed(t, "0:1", cfg) and 0.98 <= s <= 1.02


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


def test_find_pauses_middle_only():
    from ausculta.audio.assemble import find_pauses
    sr = 1000
    a = np.ones(10 * sr, np.float32)
    a[1000:1300] = 0     # too early (10 %)
    a[5000:5300] = 0     # middle: kept
    a[7000:7050] = 0     # too short
    assert find_pauses(a, sr) == [5000 + 30]


def test_choose_blend_deterministic_and_in_range():
    from ausculta.config import Host
    from ausculta.tts.kokoro_tts import choose_blend
    h = Host(name="Maya", voice="af_heart", blend_with=["af_bella", "af_kore"])
    b1, b2 = choose_blend(h, "Episode title"), choose_blend(h, "Episode title")
    assert b1 == b2 and b1.partner in h.blend_with and 0.15 <= b1.share <= 0.35
    assert choose_blend(Host(name="X", voice="am_michael"), "t").partner is None


def test_backchannel_overlaid_in_long_turn(tmp_path: Path):
    sr = 1000
    cfg = TtsCfg(sample_rate=sr, pause_jitter=0.0, backchannel_prob=1.0,
                 backchannel_min_turn_s=5)
    script = Script(episode_title="t", summary="s", segments=[Segment(title="S", turns=[
        Turn(speaker="Maya", text="A long explanation. With two sentences, at least."),
        Turn(speaker="Leo", text="And a long answer from the other host, too.")])])
    long = np.ones(10 * sr, np.float32)
    long[5000:5300] = 0
    clips = []
    for i in range(2):
        p = tmp_path / f"{i}.wav"
        sf.write(p, long, sr)
        clips.append(p)
    bank = {"Leo": [(np.full(200, 0.5, np.float32), 1.0)],
            "Maya": [(np.full(200, 0.5, np.float32), 1.0)]}
    with_bc, _ = build_waveform([clips], cfg, script, AudioCfg(stereo_pan=0.5), bank=bank)
    without, _ = build_waveform([clips], cfg, script, AudioCfg(stereo_pan=0.5))
    assert with_bc.shape == without.shape
    assert np.abs(with_bc[5030:5230]).sum() > 0 == np.abs(without[5030:5230]).sum()


def test_host_language_matches_voices():
    """Kokoro voice names start with the language letter (a…, b…): a host's voice and blend
    partners must all match its lang_code (British voices with American G2P sound wrong)."""
    from ausculta.config import load_podcast
    from ausculta.tts.kokoro_tts import host_lang
    cfg = load_podcast()
    for h in cfg.script.hosts:
        lang = host_lang(h, cfg.tts)
        assert all(v[0] == lang for v in [h.voice, *h.blend_with]), h.name
