from datetime import UTC, datetime, timedelta

from identity.domain.authentication.login_throttle import LoginThrottle, LoginThrottlePolicy


def test_login_throttle_locks_after_policy_limit_and_preserves_lock_until_expiry():
    now = datetime.now(UTC)
    policy = LoginThrottlePolicy(failure_limit=2)
    throttle = LoginThrottle("username-digest", 0, now)

    throttle = throttle.record_failure(now, policy)
    assert not throttle.is_locked(now)
    throttle = throttle.record_failure(now + timedelta(seconds=1), policy)
    assert throttle.is_locked(now + timedelta(seconds=1))
    assert throttle.failed_attempts == 2
    assert throttle.record_failure(now + timedelta(seconds=2), policy) == throttle


def test_login_throttle_resets_after_window_and_success():
    now = datetime.now(UTC)
    policy = LoginThrottlePolicy(
        failure_limit=2,
        failure_window=timedelta(seconds=30),
        lock_duration=timedelta(seconds=30),
    )
    throttle = LoginThrottle("username-digest", 1, now - timedelta(seconds=31))

    reset = throttle.record_failure(now, policy)
    assert reset.failed_attempts == 1
    assert reset.window_started_at == now
    accepted = reset.reset(now + timedelta(seconds=1))
    assert accepted.failed_attempts == 0
    assert accepted.locked_until is None
