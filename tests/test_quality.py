from custom_components.mitsubishi_matouch import quality


def test_rolling_quality(monkeypatch):
    now = 0
    monkeypatch.setattr(quality, "monotonic", lambda: now)
    q = quality.Quality()
    for duration in range(1, 21):
        q.record(True, duration, 1)
    now = 5
    q.record(False, 45000, 3)
    assert q.summary() == {
        "success_percent": 95.24,
        "samples": 21,
        "link_losses": 3,
        "mean_ms": 10,
        "p95_ms": 19,
    }
    now = 86400
    assert q.rate == 0 and q.summary()["link_losses"] == 2
    assert q.summary()["p95_ms"] is None
    now += 5
    assert q.rate is None
