---
id: python-token-bucket-example
title: Python 令牌桶限流示例
role: dev_rel
status: ready
created_at: 2026-12-23
updated_at: 2026-12-23
author: codex
target_repo: Synapse-Network-Growing
---

# Python 令牌桶限流示例

[完整源码](../../examples/rate_limiter.py)仅依赖 Python 标准库。示例通过一个初始装满令牌的桶，演示如何允许短时间突发请求，同时限制长期平均放行速率。

## 运行示例

在仓库根目录执行以下命令。

```bash
python examples/rate_limiter.py
```

预期输出如下。

```text
连续请求： [True, True, True, False, False]
经过 0.5 秒： False
累计经过 1 秒： True
立即再次请求： False
```

示例使用可控时钟推进时间，运行时无需真实等待。

## 令牌桶原理

每个请求需要消耗一个令牌。桶内有至少一个令牌时，`allow_request()` 扣除一个令牌并返回 `True`。余额不足时返回 `False`，保留已有余额，供下一次请求使用。

令牌按固定速率产生。每次请求到达时，通过两次计时之间的时间差计算新增令牌，无需后台线程定时补充。

```text
新增令牌 = 经过秒数 × 每秒补充速率
补充后的余额 = min(桶容量, 原余额 + 新增令牌)
```

桶满后产生的多余令牌会被丢弃。因此，即使空闲很久，也只能一次性放行桶容量允许的请求数。

## 参数说明

| 参数 | 示例值 | 含义 |
| --- | --- | --- |
| `capacity` | `3` | 桶容量，必须是正整数。初始余额等于容量，决定最大突发请求数。 |
| `refill_rate` | `1` | 每秒补充的令牌数，必须是有限正数。允许小数，例如 `0.5` 表示每两秒补充一个令牌。 |
| `clock` | `time.monotonic` | 默认使用单调时钟。可以注入一个无参数函数，返回以秒为单位、不会倒退的时间值。 |

容量或补充速率为零或负数时，构造函数会抛出 `ValueError`。

## 核心代码

以下是 `TokenBucket.allow_request()` 的实现。

```python
def allow_request(self) -> bool:
    now = self._clock()
    elapsed = now - self._last_refill
    self._tokens = min(self.capacity, self._tokens + elapsed * self.refill_rate)
    self._last_refill = now

    if self._tokens < 1:
        return False
    self._tokens -= 1
    return True
```

默认使用 `time.monotonic()` 计算经过的时间，避免系统日期或时间调整影响补充量。每次计算后都更新 `_last_refill`，即使请求被拒绝也一样。这样既能保留不足一个令牌的小数余额，也能避免重复计算同一段时间。

## 调用方法与预期结果

普通调用可以直接使用默认时钟，并在多次请求之间复用同一个实例。

```python
from examples.rate_limiter import TokenBucket

bucket = TokenBucket(capacity=3, refill_rate=1)
if bucket.allow_request():
    print("允许请求")
else:
    print("拒绝请求")
```

下面的交互式示例使用可控时钟。自动化测试会直接执行这些调用并对照预期结果。

```pycon
>>> from examples.rate_limiter import TokenBucket
>>> now = 0.0
>>> bucket = TokenBucket(capacity=3, refill_rate=1, clock=lambda: now)
>>> [bucket.allow_request() for _ in range(5)]
[True, True, True, False, False]
>>> now += 0.5
>>> bucket.allow_request()
False
>>> now += 0.5
>>> bucket.allow_request()
True
>>> bucket.allow_request()
False
>>> now += 3600
>>> [bucket.allow_request() for _ in range(4)]
[True, True, True, False]

```

| 时间 | 请求行为 | 请求后的令牌余额 |
| --- | --- | --- |
| 0 秒 | 连续请求 5 次，前 3 次放行，后 2 次拒绝 | 0 |
| 0.5 秒 | 只恢复半个令牌，请求被拒绝 | 0.5 |
| 1 秒 | 累计恢复一个令牌，放行一次 | 0 |
| 1 秒，同一时刻 | 立即再次请求，被拒绝 | 0 |
| 再空闲 3600 秒 | 恢复至容量上限，连续 4 次请求中放行 3 次 | 0 |

## 测试方法

在已安装 pytest 的开发环境中，从仓库根目录运行[完整测试文件](../../tests/test_rate_limiter_example.py)。

```bash
python -m pytest tests/test_rate_limiter_example.py -q
```

单独验证本文交互式示例及其预期输出时，执行以下命令。

```bash
python -m pytest tests/test_rate_limiter_example.py::test_documented_example -q
```

测试使用可控时钟，无需 `sleep()`。测试覆盖突发请求、拒绝后的余额、分段恢复、容量上限、小数补充速率、非法参数和示例输出。预期所有测试通过。

如果开发环境已安装 Ruff，可以执行静态检查。

```bash
python -m ruff check examples/rate_limiter.py tests/test_rate_limiter_example.py
```

## 适用范围

本示例适用于单进程内串行调用的算法学习和本地实验。每个实例独立持有内存中的令牌余额，进程重启后状态会重置。

示例没有并发同步机制，多线程同时调用时无法保证扣减的原子性。多个进程或服务器也不会共享余额。生产环境需要结合并发模型、共享状态和实际业务策略单独设计限流方案。本示例没有接入现有网关、认证、结算或部署流程。
