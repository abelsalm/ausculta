from ausculta.models import Pick, ScoredPaper
from ausculta.pipeline import top10_markdown
from ausculta.rank.rerank import build_top


def _papers(n):
    return [ScoredPaper(id=f"2612.{i:05d}", title=f"T{i}", url=f"https://x/{i}",
                        abstract=f"First sentence {i}. Second sentence. Third.", score=0.5)
            for i in range(n)]


def test_build_top_picks_first_then_by_score_with_fallback_summary():
    c = _papers(15)
    scores = {p.id: float(i % 10) for i, p in enumerate(c)}
    picks = [Pick(id=c[2].id, title="T2", relevance=2, why="w")]
    entries = [{"n": 3, "summary": "S2.", "reason": "R2."},
               {"n": 10, "summary": "S9.", "reason": "Less relevant."}]
    top = build_top(c, picks, scores, entries)
    assert len(top) == 10
    assert top[0].id == c[2].id and top[0].picked and top[0].summary == "S2."
    assert not any(t.picked for t in top[1:])
    assert [t.score for t in top[1:]] == sorted([t.score for t in top[1:]], reverse=True)
    t9 = next(t for t in top if t.id == c[9].id)
    assert t9.reason == "Less relevant."
    other = next(t for t in top if t.id == c[8].id)
    assert other.summary == "First sentence 8. Second sentence."  # abstract fallback


def test_top10_markdown():
    c = _papers(3)
    top = build_top(c, [Pick(id=c[0].id, title="T0", relevance=9, why="w")],
                    {p.id: 5.0 for p in c}, [{"n": 1, "summary": "Sum.", "reason": "Chosen."}])
    md = top10_markdown("2026-12-12", top, {p.id: p for p in c})
    assert "# Top 10 — 2026-12-12" in md and "🎧 **picked**" in md
    assert "*Why chosen:* Chosen." in md and "*Why not chosen:*" in md
    assert "https://x/1" in md
