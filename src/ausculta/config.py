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


class ScriptCfg(BaseModel):
    model: str = "claude-sonnet-5-5"
    fallback_model: str | None = None          # when the main model is overloaded
    refusal_fallback_model: str | None = None  # when the safety classifier refuses a paper
    effort: str = "medium"
    wrap_effort: str = "low"
    target_minutes: float = 15
    words_per_minute: int = 140
    max_words_per_paper_input: int = 12000
    hosts: list[Host]

    @property
    def target_words(self) -> int:
        return int(self.target_minutes * self.words_per_minute)


class TtsCfg(BaseModel):
    lang_code: str = "a"
    speed: float = 0.88
    pause_between_turns: float = 0.45
    pause_between_sections: float = 1.2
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


class AudioCfg(BaseModel):
    bitrate: str = "64k"


class PodcastCfg(BaseModel):
    name: str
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
