"""Command line: `ausculta run | redo | tts | assemble | publish | history | voice | usage`."""

from __future__ import annotations

import json
import logging
import os
from collections import defaultdict
from datetime import date
from pathlib import Path

import typer

from . import pipeline
from .config import DATA_DIR, load_podcast, load_profile

app = typer.Typer(add_completion=False, help="Personal daily podcast from new arXiv papers.")


def _setup_logging(verbose: bool) -> None:
    logging.basicConfig(level=logging.INFO if verbose else logging.WARNING,
                        format="%(levelname)s %(name)s: %(message)s")


@app.command()
def run(
    episode: str = typer.Option(None, help="Episode id: a day, or <day>-2, <day>-3… for more that day (default: today)."),
    until: str = typer.Option("assemble", help=f"Stop after this stage: {', '.join(pipeline.STAGES)}."),
    mode: str = typer.Option(None, help="Override fetch mode: auto | rss | api."),
    lookback: int = typer.Option(None, help="Override API lookback in days."),
    verbose: bool = typer.Option(False, "--verbose", "-v"),
    quiet: bool = typer.Option(False, "--quiet", envvar="AUSCULTA_QUIET",
                               help="Hide paper titles and Zotero matches (for public logs)."),
):
    """Run the pipeline (stages already done for this episode are skipped).

    A day with nothing worth an episode ends with exit code 0 and no episode.mp3.
    """
    _setup_logging(verbose)
    if until not in pipeline.STAGES:
        raise typer.BadParameter(f"--until must be one of {pipeline.STAGES}")
    profile, cfg = load_profile(), load_podcast()
    if mode:
        cfg.fetch.mode = mode
    if lookback:
        cfg.fetch.lookback_days = lookback
    try:
        ep = pipeline.run(profile, cfg, episode, until=until, say=typer.echo, quiet=quiet)
    except pipeline.NoEpisode as e:
        typer.echo(f"\nNo episode today: {e}")
        return
    except Exception as e:
        if os.environ.get("GITHUB_ACTIONS"):     # shown on the run's page, without opening the log
            typer.echo(f"::error::{type(e).__name__}: {' '.join(str(e).split())[:400]}")
        raise
    typer.echo(f"\nDone → {ep.name if quiet else ep}")


@app.command()
def redo(
    stage: str = typer.Argument(..., help=f"First stage to redo: {', '.join(pipeline.STAGES)}."),
    episode: str = typer.Option(None, help="Episode id (default: today)."),
    verbose: bool = typer.Option(False, "--verbose", "-v"),
):
    """Delete the outputs of STAGE and every later stage, then run again."""
    _setup_logging(verbose)
    if stage not in pipeline.STAGES:
        raise typer.BadParameter(f"stage must be one of {pipeline.STAGES}")
    episode = episode or date.today().isoformat()
    pipeline.clear_from(DATA_DIR / "episodes" / episode, stage)
    ep = pipeline.run(load_profile(), load_podcast(), episode, say=typer.echo)
    typer.echo(f"\nDone → {ep}")


@app.command()
def tts(
    episode: str = typer.Option(None, help="Episode id (default: today)."),
    part: int = typer.Option(1, min=1, help="Which share of the turns to voice (1 to --parts)."),
    parts: int = typer.Option(1, min=1, help="Number of machines sharing the work."),
):
    """Voice the script of an episode (needs script.json only), or a share of it."""
    if part > parts:
        raise typer.BadParameter("--part must be between 1 and --parts")
    pipeline.voice(load_podcast(), episode or date.today().isoformat(), part, parts, say=typer.echo)


@app.command()
def assemble(episode: str = typer.Option(None, help="Episode id (default: today).")):
    """Join the voiced turns into episode.mp3."""
    pipeline.finish(load_podcast(), episode or date.today().isoformat(), say=typer.echo)


@app.command()
def voice(
    text: str = typer.Argument("Bonjour, et bienvenue. Aujourd'hui, on parle de la façon dont une cellule "
                               "sait où elle se trouve dans un tissu."),
    tone: str = typer.Option("", help="Tone direction, e.g. 'amusée' (tts.method: design)."),
    out: Path = typer.Option(DATA_DIR / "voice_test", help="Output folder."),
):
    """Say a text with each host's voice, to tune the voices."""
    import soundfile as sf

    from .tts import qwen

    cfg = load_podcast()
    out.mkdir(parents=True, exist_ok=True)
    voicer = qwen.Voicer(cfg.tts, cfg.script.hosts)
    for host in cfg.script.hosts:
        audio, sr = voicer.say(host.name, qwen.spoken(text, qwen.load_lexicon()), tone)
        path = out / f"{host.name}_{cfg.tts.method}.wav"
        sf.write(path, audio, sr)
        typer.echo(f"{path}  ({len(audio) / sr:.1f}s)")


@app.command()
def publish(
    episode: str = typer.Option(None, help="Episode id (default: today)."),
    base_url: str = typer.Option(..., help="URL the episode's files are served from "
                                           "(its GitHub release download URL)."),
    feed: Path = typer.Option(..., help="feed.json to update (created if missing)."),
):
    """Write the app files of an episode (publish/entry.json, publish/transcript.json) and add
    it to feed.json. Uploading is done by the GitHub workflow."""
    from . import publish as pub

    episode = episode or date.today().isoformat()
    ep = DATA_DIR / "episodes" / episode
    if not (ep / "episode.json").exists():
        raise typer.BadParameter(f"no finished episode in {ep}")
    entry = pub.publish(ep, load_podcast(), base_url, feed)
    typer.echo(f"Published {entry['podcast']}/{entry['episode']} into {feed}")


@app.command(name="history")
def history_cmd(
    feed: Path = typer.Option(None, help="Rebuild data/history.json from this feed.json if it is missing."),
):
    """Count the papers already shown (data/history.json), which new episodes leave out."""
    from . import history

    if feed and feed.exists() and not history.default_path().exists():
        history.save(history.from_feed(json.loads(feed.read_text())))
    entries = history.load()
    typer.echo(f"{len(entries)} episode(s), {sum(len(e['picked']) for e in entries)} papers presented, "
               f"{sum(len(e['top10']) for e in entries)} in top 10s")


@app.command()
def usage():
    """Summarise Claude usage logged in data/usage.jsonl."""
    log = DATA_DIR / "usage.jsonl"
    if not log.exists():
        typer.echo("No usage logged yet.")
        return
    tot = defaultdict(lambda: defaultdict(float))
    for line in log.read_text().splitlines():
        e = json.loads(line)
        t = tot[f"{e['label']} ({e['model']}, {e['effort']})"]
        t["calls"] += 1
        for k in ("input_tokens", "output_tokens", "thinking_tokens"):
            t[k] += e.get(k) or 0
        t["api_equivalent_usd"] += e.get("api_equivalent_usd") or 0
    for name, t in tot.items():
        typer.echo(f"{name}: {int(t['calls'])} calls, {int(t['input_tokens']):,} in, "
                   f"{int(t['output_tokens']):,} out ({int(t['thinking_tokens']):,} thinking), "
                   f"≈${t['api_equivalent_usd']:.2f} at API prices (not billed on a subscription)")


if __name__ == "__main__":
    app()
