"""单进程、串行调用的令牌桶限流教学示例。"""

import math
import time
from collections.abc import Callable


class TokenBucket:
    """按需补充令牌，每次放行消耗一个令牌。"""

    def __init__(
        self,
        capacity: int,
        refill_rate: float,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if isinstance(capacity, bool) or not isinstance(capacity, int) or capacity <= 0:
            raise ValueError("capacity 必须是正整数")
        if not math.isfinite(refill_rate) or refill_rate <= 0:
            raise ValueError("refill_rate 必须是有限正数")

        self.capacity = capacity
        self.refill_rate = refill_rate
        self._clock = clock
        self._tokens = float(capacity)
        self._last_refill = clock()

    def allow_request(self) -> bool:
        """补充经过时间内产生的令牌，并尝试消耗一个令牌。"""
        now = self._clock()
        elapsed = now - self._last_refill
        self._tokens = min(self.capacity, self._tokens + elapsed * self.refill_rate)
        self._last_refill = now

        # 保留不足一个令牌的小数余额，拒绝时不扣减。
        if self._tokens < 1:
            return False
        self._tokens -= 1
        return True


def main() -> None:
    """用可控时钟演示突发请求、超额拒绝和令牌恢复。"""
    now = 0.0
    bucket = TokenBucket(capacity=3, refill_rate=1, clock=lambda: now)

    print("连续请求：", [bucket.allow_request() for _ in range(5)])
    now += 0.5
    print("经过 0.5 秒：", bucket.allow_request())
    now += 0.5
    print("累计经过 1 秒：", bucket.allow_request())
    print("立即再次请求：", bucket.allow_request())


if __name__ == "__main__":
    main()
