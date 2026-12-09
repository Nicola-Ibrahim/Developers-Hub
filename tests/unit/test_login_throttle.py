from datetime import UTC, datetime, timedelta

from identity.domain.aggregates.login_throttle import LoginThrottle, LoginThrottlePolicy


def test_login_throttle_locks_after_policy_limit_and_preserves_lock_until_expiry():
    now = datetime.now(UTC)
    policy = LoginThrottlePolicy(failure_limit=2)
    throttle = LoginThrottle("username-digest", 0, now)

    throttle = throttle.reject(now, policy)
    assert not throttle.is_locked(now)
    throttle = throttle.reject(now + timedelta(seconds=1), policy)
    assert throttle.is_locked(now + timedelta(seconds=1))
    assert throttle.failures == 2
    assert throttle.reject(now + timedelta(seconds=2), policy) == throttle


def test_login_throttle_resets_after_window_and_success():
    now = datetime.now(UTC)
    policy = LoginThrottlePolicy(
        failure_limit=2,
        failure_window=timedelta(seconds=30),
        lock_duration=timedelta(seconds=30),
    )
    throttle = LoginThrottle("username-digest", 1, now - timedelta(seconds=31))

    reset = throttle.reject(now, policy)
    assert reset.failures == 1
    assert reset.window_started_at == now
    accepted = reset.accept(now + timedelta(seconds=1))
    assert accepted.failures == 0
    assert accepted.locked_until is None
