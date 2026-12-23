"""令牌桶教学示例的确定性行为测试。"""

import doctest
from pathlib import Path

import pytest

from examples.rate_limiter import TokenBucket, main


class FakeClock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def test_burst_limit() -> None:
    clock = FakeClock()
    bucket = TokenBucket(capacity=3, refill_rate=1, clock=clock)

    results = [bucket.allow_request() for _ in range(5)]
    assert results == [True, True, True, False, False]
    assert all(isinstance(result, bool) for result in results)
    assert bucket._tokens == 0

    clock.advance(1)
    assert bucket.allow_request() is True
    assert bucket.allow_request() is False


def test_token_refill() -> None:
    clock = FakeClock()
    bucket = TokenBucket(capacity=3, refill_rate=1, clock=clock)
    assert all(bucket.allow_request() for _ in range(3))

    clock.advance(0.5)
    assert bucket.allow_request() is False
    clock.advance(0.5)
    assert bucket.allow_request() is True
    assert bucket.allow_request() is False


def test_capacity_ceiling() -> None:
    clock = FakeClock()
    bucket = TokenBucket(capacity=3, refill_rate=1, clock=clock)
    assert all(bucket.allow_request() for _ in range(3))

    clock.advance(3600)
    assert [bucket.allow_request() for _ in range(4)] == [True, True, True, False]


def test_fractional_refill_rate() -> None:
    clock = FakeClock()
    bucket = TokenBucket(capacity=1, refill_rate=0.5, clock=clock)
    assert bucket.allow_request() is True
    clock.advance(1)
    assert bucket.allow_request() is False
    clock.advance(1)
    assert bucket.allow_request() is True


@pytest.mark.parametrize("capacity", [0, -1])
def test_invalid_capacity(capacity: int) -> None:
    with pytest.raises(ValueError, match="capacity"):
        TokenBucket(capacity=capacity, refill_rate=1)


@pytest.mark.parametrize("rate", [0, -1, float("inf"), float("nan")])
def test_invalid_refill_rate(rate: float) -> None:
    with pytest.raises(ValueError, match="refill_rate"):
        TokenBucket(capacity=3, refill_rate=rate)


def test_demo_output(capsys: pytest.CaptureFixture) -> None:
    main()
    assert capsys.readouterr().out.splitlines() == [
        "连续请求： [True, True, True, False, False]",
        "经过 0.5 秒： False",
        "累计经过 1 秒： True",
        "立即再次请求： False",
    ]


def test_documented_example() -> None:
    document = Path(__file__).resolve().parents[1] / "docs/examples/rate-limiter.md"
    result = doctest.testfile(str(document), module_relative=False, encoding="utf-8")
    assert result.attempted >= 8
    assert result.failed == 0
