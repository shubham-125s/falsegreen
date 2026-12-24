"""Other patches for the same instance, for the consensus signal (M5).

They are drawn from all leaderboard entries WITHOUT reading any official result. That result
comes from the hidden tests, so a vote among "resolved" patches only would leak it (hard rule 1).
"""

from __future__ import annotations

import random
import threading
from pathlib import Path

from falsegreen.data import leaderboard as lb
from falsegreen.data.labels import normalise
from falsegreen.data.models import Candidate


class PeerPool:
    """The first `n` distinct patches in a seeded random order of entries, per instance."""

    def __init__(self, cache: Path, n: int, seed: int, get: lb.Fetch = lb.http_get) -> None:
        self.cache, self.n, self.seed, self.get = cache, n, seed, get
        self._drawn: dict[str, list[Candidate]] = {}
        self._lock = threading.Lock()

    def _draw(self, instance_id: str) -> list[Candidate]:
        """One more than needed, so that a candidate found among them can be left out."""
        logs = lb.s3_entries(self.cache, self.get)
        entries = sorted(logs)
        random.Random(f"{self.seed}:peers:{instance_id}").shuffle(entries)
        distinct: dict[str, Candidate] = {}
        for name in entries:
            if len(distinct) > self.n:
                break
            for c in lb.candidates(self.cache, instance_id, [name], self.get, logs):
                if key := normalise(c.patch):
                    distinct.setdefault(key, c)
        return list(distinct.values())

    def peers(self, instance_id: str, candidate: Candidate) -> list[Candidate]:
        with self._lock:
            if instance_id not in self._drawn:
                self._drawn[instance_id] = self._draw(instance_id)
        own = normalise(candidate.patch)
        return [c for c in self._drawn[instance_id] if normalise(c.patch) != own][: self.n]
