"""Unit tests for the weekly scheduler's due-date logic."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app.infrastructure.scheduler import is_due

NOW = datetime(2026, 6, 9, 12, 0, tzinfo=timezone.utc)


def test_never_run_is_due():
    assert is_due(None, NOW, 7) is True


def test_older_than_interval_is_due():
    assert is_due(NOW - timedelta(days=8), NOW, 7) is True


def test_within_interval_is_not_due():
    assert is_due(NOW - timedelta(days=3), NOW, 7) is False


def test_exactly_interval_is_due():
    assert is_due(NOW - timedelta(days=7), NOW, 7) is True


def test_naive_timestamp_is_treated_as_utc():
    naive = (NOW - timedelta(days=10)).replace(tzinfo=None)
    assert is_due(naive, NOW, 7) is True
