"""Per-entry rolling communication metrics. Never store identifiers or payloads."""

from collections import deque
from math import ceil
from time import monotonic


class Quality:
    def __init__(self):
        self.samples = deque()
        self.successes = 0
        self.phases = {}
        self._losses = 0

    def _expire(self, now):
        while self.samples and self.samples[0][0] <= now - 86400:
            self.successes -= self.samples.popleft()[1]

    def record(self, success, duration, losses):
        now = monotonic()
        self._expire(now)
        self.samples.append((now, success, duration, losses - self._losses))
        self._losses = losses
        self.successes += success

    @property
    def rate(self):
        self._expire(monotonic())
        if not self.samples:
            return None
        return round(100 * self.successes / len(self.samples), 2)

    def summary(self):
        rate = self.rate
        times = sorted(s[2] for s in self.samples if s[1])
        return {
            "samples": len(self.samples),
            "success_percent": rate,
            "link_losses": sum(s[3] for s in self.samples),
            "mean_ms": round(sum(times) / len(times)) if times else None,
            "p95_ms": times[ceil(len(times) * 0.95) - 1] if times else None,
        }
