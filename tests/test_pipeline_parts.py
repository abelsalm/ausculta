from pathlib import Path

import numpy as np
import soundfile as sf

from ausculta.audio.assemble import build_waveform, ffmetadata
from ausculta.config import TtsCfg, load_podcast, load_profile
from ausculta.models import Script
from ausculta.rank.rerank import build_prompt
from ausculta.models import ScoredPaper

SCRIPT = Script(
    episode_title="Test episode",
    summary="Two papers.",
    segments=[
        {"title": "Intro", "paper_id": None, "turns": [{"speaker": "Maya", "text": "Hello there."}]},
        {"title": "Paper one", "paper_id": "2612.00001",
         "turns": [{"speaker": "Leo", "text": "One two three."}, {"speaker": "Maya", "text": "Four."}]},
    ],
)


def test_configs_load():
    assert load_profile().categories
    cfg = load_podcast()
    assert len(cfg.script.hosts) == 3
    assert cfg.script.target_words == int(cfg.script.target_minutes * cfg.script.words_per_minute)


def test_word_count():
    assert SCRIPT.word_count() == 6


def test_build_waveform_pauses_and_chapters(tmp_path: Path):
    sr = 1000
    cfg = TtsCfg(sample_rate=sr, pause_between_turns=0.5, pause_between_sections=2.0,
                 pause_jitter=0.0)
    clips = []
    for si, n in enumerate([1, 2]):
        seg = []
        for ti in range(n):
            p = tmp_path / f"{si}_{ti}.wav"
            sf.write(p, np.ones(sr, dtype=np.float32), sr)  # 1 s each
            seg.append(p)
        clips.append(seg)
    wave, starts = build_waveform(clips, cfg)
    # 1 s + 2 s section pause + 1 s + 0.5 s turn pause + 1 s = 5.5 s
    assert len(wave) == int(5.5 * sr)
    assert starts == [0.0, 3.0]
    meta = ffmetadata(SCRIPT, starts, 5.5, "Title; with = specials")
    assert "title=Title\\; with \\= specials" in meta
    assert meta.count("[CHAPTER]") == 2
    assert "START=3000" in meta


def test_rerank_prompt_numbers_candidates():
    papers = [ScoredPaper(id=f"2612.0000{i}", title=f"T{i}", abstract="A", url="u", score=0.5)
              for i in range(1, 4)]
    prompt = build_prompt(load_profile(), papers, 2)
    assert "[1] T1" in prompt and "[3] T3" in prompt
    assert "pick exactly 2" in prompt and "1. Données" in prompt
