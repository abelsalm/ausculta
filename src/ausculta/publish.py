"""Publish an episode for the iOS app: per-episode files + the shared feed.json.

The daily GitHub Actions run uploads the MP3 and the files written here to a GitHub Release
(`episode-<podcast id>-<episode id>`), and feed.json to the rolling `feed` release, which the app
reads. The format is the app's contract: ios/Ausculta/Models/Feed.swift (snake_case keys).

    entry.json       this episode as it appears in feed.json (+ audio and transcript URLs)
    transcript.json  the conversation by chapter, speech markup removed
    feed.json        all topics (podcasts) and all episodes, newest first
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

from .config import PodcastCfg
from .episodes import parse
from .tts.markup import plain


def _read(path: Path):
    return json.loads(path.read_text())


def podcast_meta(cfg: PodcastCfg) -> dict:
    return {"id": cfg.id, "name": cfg.topic or cfg.name, "frequency": cfg.frequency,
            "order": cfg.order, "collapsed": cfg.collapsed}


def transcript(ep: Path) -> dict:
    script = _read(ep / "script.json")
    return {"segments": [
        {"title": s["title"], "paper_id": s.get("paper_id"),
         "turns": [{"speaker": t["speaker"], "text": plain(t["text"])} for t in s["turns"]]}
        for s in script["segments"]]}


def top10(ep: Path) -> list[dict]:
    """The reranker's top 10, with each paper's link and source (from filtered.json)."""
    if not (ep / "ranked.json").exists():
        return []
    papers = {p["id"]: p for p in _read(ep / "filtered.json")} if (ep / "filtered.json").exists() else {}
    out = []
    for t in _read(ep / "ranked.json").get("top", []):
        p = papers.get(t["id"], {})
        out.append({**t, "url": p.get("url"), "source": p.get("source")})
    return out


def episode_entry(ep: Path, cfg: PodcastCfg, base_url: str) -> dict:
    """feed.json entry for the episode in folder `ep`; files are served under `base_url`."""
    meta = _read(ep / "episode.json")
    base_url = base_url.rstrip("/")
    return {
        "podcast": cfg.id,
        "episode": meta["episode"],
        "title": meta["title"],
        "summary": meta["summary"],
        "duration_s": meta["duration_s"],
        "audio_url": f"{base_url}/episode.mp3",
        # Changes when the episode is remade, so that the app downloads the new audio.
        "audio_version": hashlib.sha256((ep / "episode.mp3").read_bytes()).hexdigest()[:12],
        "transcript_url": f"{base_url}/transcript.json",
        "chapters": _read(ep / "chapters.json") if (ep / "chapters.json").exists() else [],
        "papers": meta["papers"],
        "top10": top10(ep),
    }


def merge_feed(feed: dict | None, entry: dict, podcast: dict, now: datetime | None = None) -> dict:
    """Add (or replace) `entry` and its podcast's description in `feed`."""
    feed = dict(feed or {})
    podcasts = [p for p in feed.get("podcasts", []) if p["id"] != podcast["id"]] + [podcast]
    episodes = [e for e in feed.get("episodes", [])
                if (e.get("podcast"), e["episode"]) != (entry["podcast"], entry["episode"])] + [entry]
    episodes.sort(key=lambda e: (*parse(e["episode"]), e.get("podcast") or ""), reverse=True)
    now = now or datetime.now(timezone.utc)
    return {"podcasts": sorted(podcasts, key=lambda p: (p.get("order", 100), p["name"])),
            "updated": now.isoformat(timespec="seconds"),
            "episodes": episodes}


def publish(ep: Path, cfg: PodcastCfg, base_url: str, feed_path: Path) -> dict:
    """Write ep/publish/{entry,transcript}.json and merge the entry into feed_path (created
    if missing). Returns the entry."""
    out = ep / "publish"
    out.mkdir(exist_ok=True)
    entry = episode_entry(ep, cfg, base_url)
    (out / "entry.json").write_text(json.dumps(entry, indent=1, ensure_ascii=False))
    (out / "transcript.json").write_text(json.dumps(transcript(ep), indent=1, ensure_ascii=False))
    feed = _read(feed_path) if feed_path.exists() else None
    feed_path.parent.mkdir(parents=True, exist_ok=True)
    feed_path.write_text(json.dumps(merge_feed(feed, entry, podcast_meta(cfg)), indent=1, ensure_ascii=False))
    return entry
