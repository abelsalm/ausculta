"""Load and validate config/profile.yaml and config/podcast.yaml."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, Field

REPO_ROOT = Path(__file__).resolve().parents[2]
CONFIG_DIR = REPO_ROOT / "config"
DATA_DIR = REPO_ROOT / "data"


class Topic(BaseModel):
    """One thing you look for. Papers are scored on each topic separately."""

    name: str                       # short label, shown in the app's top 10
    description: str                # in English, like the papers


class Profile(BaseModel):
    interests: str
    topics: list[Topic] = Field(default_factory=list)
    categories: list[str]                       # arXiv categories
    biorxiv_categories: list[str] = Field(default_factory=list)  # bioRxiv subject areas
    key_papers: list[str] = Field(default_factory=list)
    boost_keywords: list[str] = Field(default_factory=list)
    block_keywords: list[str] = Field(default_factory=list)
    follow_authors: list[str] = Field(default_factory=list)


class FetchCfg(BaseModel):
    mode: str = "auto"
    lookback_days: int = 3
    max_per_category: int = 400


class FilterCfg(BaseModel):
    embedding_model: str = "sentence-transformers/allenai-specter"
    max_seq_length: int = 256
    keep_top: int = 60
    per_topic: int = 5              # best papers of each topic that always get in
    neighbours: int = 3             # a paper's score = mean similarity to its closest library papers
    keyword_boost: float = 0.05
    author_boost: float = 0.15


class RerankCfg(BaseModel):
    model: str = "claude-haiku-5-5"
    effort: str = "low"
    pick: int = 3


class Host(BaseModel):
    name: str
    role: str = ""                  # who this host is, for the script writer
    voice: str                      # the voice, described in French (tts.method: design)
    # Usual pitch of the voice in Hz: a turn outside it is made again. A voice described in words
    # sometimes comes out as someone else (once, a man for Maya).
    pitch: tuple[float, float] | None = None
    seed: int | None = None         # random draw behind a described voice; default: from the name
    # tts.method: clone — a clean recording of the voice (path in the repo) and its exact words.
    sample: str | None = None
    sample_text: str | None = None


class ScriptCfg(BaseModel):
    model: str = "claude-sonnet-5-5"
    fallback_model: str | None = None          # when the main model is overloaded
    refusal_fallback_model: str | None = None  # when the safety classifier refuses a paper
    effort: str = "medium"
    wrap_effort: str = "low"
    listener_model: str = "claude-haiku-5-5"   # the test listener, who only hears the script
    target_minutes: float = 20
    intro_outro_minutes: float = 2
    min_paper_minutes: float = 3 # the least relevant paper still gets this
    max_paper_minutes: float = 9 # longer, a segment piles up details
    max_abstract_minutes: float = 4.5   # when only the abstract could be read
    words_per_minute: int = 150
    min_minutes: float = 17      # a warning is printed outside [min_minutes, max_minutes]
    max_minutes: float = 23
    max_words_per_paper_input: int = 16000
    hosts: list[Host]

    @property
    def target_words(self) -> int:
        return int(self.target_minutes * self.words_per_minute)


class TtsCfg(BaseModel):
    method: Literal["design", "clone"] = "design"    # see tts/qwen.py
    design_model: str = "Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign"
    clone_model: str = "Qwen/Qwen3-TTS-12Hz-1.7B-Base"
    min_likeness: float = 0.0       # clone: a passage less like the sample (cosine) is made again
    language: str = "French"
    style: str = ""                 # added to every voice description
    tone_template: str = "{tone}"   # how a turn's tone direction is phrased
    pause_between_turns: float = 0.42
    pause_after_question: float = 0.28
    pause_after_reaction: float = 0.2   # after a short reaction ("D'accord.")
    pause_same_speaker: float = 0.35
    pause_between_sections: float = 1.2
    pause_jitter: float = 0.07          # ± random seconds on every pause
    reaction_overlap: float = 0.12      # a short reaction starts this early (seconds)
    reaction_max_words: int = 3
    sample_rate: int = 24000


class BiorxivCfg(BaseModel):
    enabled: bool = True
    lookback_days: int = 2


class ZoteroCfg(BaseModel):
    enabled: bool = True
    api_url: str = "http://localhost:23119/api/users/0"
    sqlite_path: str = "~/Zotero/zotero.sqlite"
    min_similarity: float = 0.80
    top_k: int = 3


class AmbienceCfg(BaseModel):
    enabled: bool = True
    room_db: float = -42.0      # room tone level, dB relative to the speech level
    fire_db: float = -30.0      # crackling fire level, dB relative to the speech level
    focus_db: float = -36.0     # smooth "focus" noise (brown/pink), dB relative to the speech
    fade_s: float = 3.0


class AudioCfg(BaseModel):
    bitrate: str = "96k"
    stereo_pan: float = 0.18    # hosts placed slightly left / right (0 = mono centre)
    compress: bool = True       # gentle compressor on the voices
    reverb: bool = True         # very light shared room reverb on the voices
    loudness_lufs: float = -16.0
    ambience: AmbienceCfg = AmbienceCfg()


class PodcastCfg(BaseModel):
    name: str
    # How the iOS app lists this podcast (one podcast = one topic; see publish.py).
    id: str = "main"              # stable id, used in release tags and the feed
    topic: str | None = None      # section title in the app (default: name)
    frequency: str = "daily"      # shown in the app
    order: int = 0                # position among topics in the app (smaller = higher)
    collapsed: bool = False       # folded by default in the app (less important topics)
    fetch: FetchCfg = FetchCfg()
    biorxiv: BiorxivCfg = BiorxivCfg()
    filter: FilterCfg = FilterCfg()
    zotero: ZoteroCfg = ZoteroCfg()
    rerank: RerankCfg = RerankCfg()
    script: ScriptCfg
    tts: TtsCfg = TtsCfg()
    audio: AudioCfg = AudioCfg()


def _load(path: Path) -> dict:
    with open(path) as f:
        return yaml.safe_load(f)


def load_profile(path: Path | None = None) -> Profile:
    return Profile(**_load(path or CONFIG_DIR / "profile.yaml"))


def load_podcast(path: Path | None = None) -> PodcastCfg:
    return PodcastCfg(**_load(path or CONFIG_DIR / "podcast.yaml"))
