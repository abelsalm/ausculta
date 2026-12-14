"""Load and validate config/profile.yaml and config/podcast.yaml."""

from __future__ import annotations

from pathlib import Path

import yaml
from pydantic import BaseModel, Field

REPO_ROOT = Path(__file__).resolve().parents[2]
CONFIG_DIR = REPO_ROOT / "config"
DATA_DIR = REPO_ROOT / "data"


class Profile(BaseModel):
    interests: str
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
    keep_top: int = 30
    keyword_boost: float = 0.05
    author_boost: float = 0.15


class RerankCfg(BaseModel):
    model: str = "claude-haiku-5-5"
    effort: str = "low"
    pick: int = 3


class Host(BaseModel):
    name: str
    voice: str
    # Each episode mixes a little of one of these voices into the main one (random choice
    # and share within blend_share), so the host sounds slightly different every day.
    blend_with: list[str] = Field(default_factory=list)
    blend_share: tuple[float, float] = (0.15, 0.35)
    # Kokoro language of this host (a = American, b = British English); default tts.lang_code.
    # A British voice (bf_*/bm_*) needs "b" to get British pronunciations; blend it only with
    # voices of the same language.
    lang_code: str | None = None


class ScriptCfg(BaseModel):
    model: str = "claude-sonnet-5-5"
    fallback_model: str | None = None          # when the main model is overloaded
    refusal_fallback_model: str | None = None  # when the safety classifier refuses a paper
    effort: str = "medium"
    wrap_effort: str = "low"
    target_minutes: float = 17.5
    words_per_minute: int = 134
    min_minutes: float = 15      # a warning is printed outside [min_minutes, max_minutes]
    max_minutes: float = 20
    max_words_per_paper_input: int = 12000
    hosts: list[Host]

    @property
    def target_words(self) -> int:
        return int(self.target_minutes * self.words_per_minute)


class TtsCfg(BaseModel):
    lang_code: str = "a"
    speed: float = 0.924
    blend_jitter: float = 0.04          # ± change of the blend share from turn to turn
    pace_factors: dict[str, float] = {"slow": 0.95, "normal": 1.0, "lively": 1.05}
    speed_jitter: float = 0.02          # ± random speed change per turn (fraction)
    pause_between_turns: float = 0.42
    pause_after_question: float = 0.28
    pause_after_reaction: float = 0.2   # after a short reaction ("Mm-hm.")
    pause_same_speaker: float = 0.35
    pause_between_sections: float = 1.2
    pause_jitter: float = 0.07          # ± random seconds on every pause
    reaction_overlap: float = 0.12      # a short reaction starts this early (seconds)
    reaction_max_words: int = 3
    # Backchannels: short "mm-hm"/"yeah" from the listening host, slipped into a natural
    # pause inside the other host's long turns (played quieter, on the listener's side).
    backchannels: dict[str, float] = {
        "[Mm-hm](/ˌəmhˈəm/).": 3.0, "Yeah.": 3.0, "Right.": 2.0, "[Hmm](/hˈʌm/).": 1.5,
        "Uh-huh.": 1.5, "Okay.": 1.0, "Exactly.": 0.7, "Yes!": 0.5, "Oh, wow.": 0.4}
    backchannel_prob: float = 0.5       # chance per long turn
    backchannel_min_turn_s: float = 8.0
    backchannel_min_spacing_s: float = 15.0
    backchannel_gain_db: float = -3.0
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
