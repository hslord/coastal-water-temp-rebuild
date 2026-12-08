import time
from types import SimpleNamespace

import pytest
import requests
from helpers import SETTINGS

from coastal_water_temp.adapters import coops, ndbc
from coastal_water_temp.adapters.retry import with_retry


def resp(status):
    return SimpleNamespace(status_code=status, text="{}", content=b"")


@pytest.fixture
def sleeps(monkeypatch):
    seen = []
    monkeypatch.setattr(time, "sleep", seen.append)
    return seen


def sequence(*items):
    items = list(items)

    def call():
        item = items.pop(0)
        if isinstance(item, Exception):
            raise item
        return resp(item)

    return call


def test_a_5xx_is_retried_after_each_pause_until_it_succeeds(sleeps):
    assert with_retry(sequence(504, 502, 200), (5, 15, 45)).status_code == 200
    assert sleeps == [5, 15]


def test_after_the_last_retry_the_5xx_answer_is_returned(sleeps):
    assert with_retry(sequence(504, 504, 504, 504), (5, 15, 45)).status_code == 504
    assert sleeps == [5, 15, 45]


def test_dropped_connection_and_timeout_are_retried_then_raised(sleeps):
    assert with_retry(sequence(requests.ConnectionError(), requests.Timeout(), 200), (5, 15)).status_code == 200
    with pytest.raises(requests.ConnectionError):
        with_retry(sequence(*[requests.ConnectionError()] * 3), (5, 15))


@pytest.mark.parametrize("status", [200, 403, 404, 429])
def test_other_answers_are_never_retried(sleeps, status):
    assert with_retry(sequence(status), (5, 15, 45)).status_code == status
    assert sleeps == []


@pytest.mark.parametrize("module, arg", [(coops, {"station": "x"}), (ndbc, "https://example.test/x")])
def test_both_adapters_retry_through_their_real_get(monkeypatch, sleeps, module, arg):
    answers = [resp(504), resp(200)]
    monkeypatch.setattr(requests, "get", lambda *a, **k: answers.pop(0))
    assert module._make_get(SETTINGS)(arg).status_code == 200
    assert answers == []
