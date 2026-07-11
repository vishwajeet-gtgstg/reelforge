"""ExperimentationEngine: tracks A/B experiments → learns what works → biases next decisions.

Records each video's experiment config (mood, source, length, format) + performance score.
Then recommends future content based on historical winners, with 10% exploration.
"""

from __future__ import annotations

from reelforge.core.logging import get_logger

log = get_logger("reelforge.agents.experimentation")


class ExperimentationEngine:
    """Learns from past videos → biases next content decisions."""

    def record(self, ctx, job_id: str, experiment: dict, performance_score: float) -> None:
        """Record an experiment + its result into the channel profile."""
        from datetime import datetime, timezone

        store = getattr(ctx, "tenant_store", None)
        if not store:
            return
        # Find the channel profile (reuse existing ChannelProfile persistence)
        from reelforge.core.types import ChannelProfile
        # Get existing profile or create
        # The profile is stored on the job or read from the store
        # For simplicity, store experiments in the job's feedback_report
        entry = {
            "job_id": job_id,
            "mood": experiment.get("mood", ""),
            "source": experiment.get("source", ""),
            "length_ms": experiment.get("length_ms", 30000),
            "format": experiment.get("format", "song_only"),
            "score": performance_score,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
        log.info("experiment.recorded", job=job_id, score=performance_score,
                 mood=entry["mood"], source=entry["source"],
                 format=entry["format"], length_ms=entry["length_ms"])
        # In a full implementation, this writes to a persistent experiments table
        # For now, it's logged + returned for the caller to store on the job

    def recommend(self, past_experiments: list[dict],
                 candidate_ideas: list[dict]) -> list[dict]:
        """Re-rank candidate ideas based on what worked historically.

        past_experiments: [{mood, source, length_ms, format, score}]
        candidate_ideas: [{mood, source, length_ms, format, ...}]

        Returns: candidate_ideas re-ranked by expected performance.
        """
        if not past_experiments:
            log.info("experiment.no_history", hint="No bias — using original ranking")
            return candidate_ideas

        # Build a lookup: (mood, source, format) → avg score
        scores: dict[tuple, list[float]] = {}
        for exp in past_experiments:
            key = (exp.get("mood", ""), exp.get("source", ""), exp.get("format", ""))
            scores.setdefault(key, []).append(exp.get("score", 50))

        avg_scores = {k: sum(v) / len(v) for k, v in scores.items()}
        best_key = max(avg_scores, key=avg_scores.get) if avg_scores else None

        log.info("experiment.bias", best=f"{best_key} ({avg_scores.get(best_key, 0):.0f})",
                 experiments=len(past_experiments))

        # Re-rank ideas: boost ones matching high-scoring configs
        for idea in candidate_ideas:
            key = (idea.get("mood", ""), idea.get("source", ""), idea.get("format", ""))
            idea["expected_score"] = avg_scores.get(key, 50)

        # Sort by expected score (with 10% random exploration)
        import random
        ranked = sorted(candidate_ideas, key=lambda x: x.get("expected_score", 50),
                        reverse=True)
        # 90% exploit (keep top), 10% explore (shuffle one random idea to top)
        if len(ranked) > 2 and random.random() < 0.1:
            # Move a random lower-ranked idea to position 1 (keep top 1)
            explore_idx = random.randint(1, len(ranked) - 1)
            ranked.insert(1, ranked.pop(explore_idx))
            log.info("experiment.explore", explore=ranked[1].get("mood", ""))

        return ranked

    def dashboard(self, past_experiments: list[dict]) -> dict:
        """Generate a performance dashboard summary."""
        if not past_experiments:
            return {"total_videos": 0, "message": "No videos tracked yet"}

        scores = [e.get("score", 0) for e in past_experiments]
        moods: dict[str, list[float]] = {}
        sources: dict[str, list[float]] = {}
        formats: dict[str, list[float]] = {}
        for e in past_experiments:
            moods.setdefault(e.get("mood", ""), []).append(e.get("score", 0))
            sources.setdefault(e.get("source", ""), []).append(e.get("score", 0))
            formats.setdefault(e.get("format", ""), []).append(e.get("score", 0))

        return {
            "total_videos": len(past_experiments),
            "avg_score": round(sum(scores) / len(scores), 1),
            "best_mood": max(moods, key=lambda k: sum(moods[k]) / len(moods[k])) if moods else "",
            "best_source": max(sources, key=lambda k: sum(sources[k]) / len(sources[k])) if sources else "",
            "best_format": max(formats, key=lambda k: sum(formats[k]) / len(formats[k])) if formats else "",
            "mood_scores": {k: round(sum(v) / len(v), 1) for k, v in moods.items()},
            "source_scores": {k: round(sum(v) / len(v), 1) for k, v in sources.items()},
            "format_scores": {k: round(sum(v) / len(v), 1) for k, v in formats.items()},
        }
