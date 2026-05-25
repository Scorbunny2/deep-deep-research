from deep_research.auth import AuthStore
from deep_research.auth_security import AuthRateLimiter, CaptchaStore


def test_auth_store_register_login_and_token_lookup(tmp_path):
    store = AuthStore(tmp_path / "auth.db")

    user, token = store.register("tamako", "secret123")

    assert user.username == "tamako"
    assert store.user_for_token(token) == user

    logged_in, login_token = store.login("tamako", "secret123")

    assert logged_in == user
    assert store.user_for_token(login_token) == user

    store.logout(login_token)
    assert store.user_for_token(login_token) is None


def test_auth_store_rejects_duplicate_users(tmp_path):
    store = AuthStore(tmp_path / "auth.db")
    store.register("tamako", "secret123")

    try:
        store.register("tamako", "secret456")
    except ValueError as exc:
        assert "用户名已存在" in str(exc)
    else:
        raise AssertionError("duplicate user should fail")


def test_auth_store_requires_stronger_password(tmp_path):
    store = AuthStore(tmp_path / "auth.db")

    try:
        store.register("tamako", "secret")
    except ValueError as exc:
        assert "8" in str(exc)
    else:
        raise AssertionError("short password should fail")

    try:
        store.register("tamako", "onlyletters")
    except ValueError as exc:
        assert "字母和数字" in str(exc)
    else:
        raise AssertionError("password without digits should fail")


def test_captcha_store_is_one_time():
    store = CaptchaStore(ttl_seconds=60)
    challenge = store.create()
    answer = store._items[challenge["captchaId"]].answer

    assert "imageUrl" in challenge
    assert store.image_png(challenge["captchaId"]).startswith(b"\x89PNG")
    store._items[challenge["captchaId"]].created_at -= 2
    assert store.verify(challenge["captchaId"], answer.lower()) is True
    assert store.verify(challenge["captchaId"], answer) is False

    challenge = store.create()
    answer = store._items[challenge["captchaId"]].answer
    store._items[challenge["captchaId"]].created_at -= 2
    assert store.verify(challenge["captchaId"], answer) is True


def test_auth_rate_limiter_blocks_repeated_failures():
    limiter = AuthRateLimiter(max_attempts=2, window_seconds=60)
    limiter.record_failure("login:local:tamako")
    limiter.record_failure("login:local:tamako")

    try:
        limiter.check("login:local:tamako")
    except ValueError as exc:
        assert "频繁" in str(exc)
    else:
        raise AssertionError("rate limiter should block repeated failures")
