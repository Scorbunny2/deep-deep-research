from __future__ import annotations

import secrets
import time
from io import BytesIO
from dataclasses import dataclass

from captcha.image import ImageCaptcha


@dataclass
class CaptchaChallenge:
    answer: str
    client_key: str
    created_at: float
    expires_at: float


class CaptchaStore:
    def __init__(
        self,
        *,
        ttl_seconds: int = 300,
        min_solve_seconds: float = 0.8,
        max_issues_per_minute: int = 20,
    ) -> None:
        self.ttl_seconds = ttl_seconds
        self.min_solve_seconds = min_solve_seconds
        self.max_issues_per_minute = max_issues_per_minute
        self._items: dict[str, CaptchaChallenge] = {}
        self._issues: dict[str, list[float]] = {}

    def create(self, *, client_key: str = "unknown") -> dict[str, str]:
        self._cleanup()
        self._check_issue_rate(client_key)
        now = time.time()
        answer = _random_captcha_text()
        captcha_id = secrets.token_urlsafe(18)
        self._items[captcha_id] = CaptchaChallenge(
            answer=answer,
            client_key=client_key,
            created_at=now,
            expires_at=now + self.ttl_seconds,
        )
        self._issues.setdefault(client_key, []).append(now)
        return {"captchaId": captcha_id, "imageUrl": f"/api/auth/captcha/{captcha_id}"}

    def image_svg(self, captcha_id: str) -> str | None:
        image = self.image_png(captcha_id)
        if image is None:
            return None
        return image.decode("latin1")

    def image_png(self, captcha_id: str) -> bytes | None:
        self._cleanup()
        challenge = self._items.get(captcha_id)
        if challenge is None:
            return None
        return _captcha_png(challenge.answer)

    def verify(self, captcha_id: str | None, answer: str | None, *, client_key: str = "unknown") -> bool:
        self._cleanup()
        if not captcha_id or not answer:
            return False
        challenge = self._items.pop(captcha_id, None)
        if challenge is None or challenge.expires_at < time.time():
            return False
        if challenge.client_key != client_key:
            return False
        if time.time() - challenge.created_at < self.min_solve_seconds:
            return False
        normalized = "".join(answer.split()).casefold()
        expected = challenge.answer.casefold()
        return secrets.compare_digest(expected, normalized)

    def _cleanup(self) -> None:
        now = time.time()
        expired = [key for key, value in self._items.items() if value.expires_at < now]
        for key in expired:
            self._items.pop(key, None)
        for key, issued_at in list(self._issues.items()):
            active = [item for item in issued_at if now - item < 60]
            if active:
                self._issues[key] = active
            else:
                self._issues.pop(key, None)

    def _check_issue_rate(self, client_key: str) -> None:
        issued_at = [
            item for item in self._issues.get(client_key, [])
            if time.time() - item < 60
        ]
        self._issues[client_key] = issued_at
        if len(issued_at) >= self.max_issues_per_minute:
            raise ValueError("验证码刷新过于频繁，请稍后再试。")


def _random_captcha_text(length: int = 5) -> str:
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    return "".join(secrets.choice(alphabet) for _ in range(length))


def _captcha_png(text: str) -> bytes:
    image = ImageCaptcha(width=180, height=62)
    buffer = BytesIO()
    image.write(text, buffer, format="png")
    return buffer.getvalue()


class AuthRateLimiter:
    def __init__(self, *, max_attempts: int = 5, window_seconds: int = 600) -> None:
        self.max_attempts = max_attempts
        self.window_seconds = window_seconds
        self._attempts: dict[str, list[float]] = {}

    def check(self, key: str) -> None:
        now = time.time()
        attempts = [
            item for item in self._attempts.get(key, [])
            if now - item < self.window_seconds
        ]
        self._attempts[key] = attempts
        if len(attempts) >= self.max_attempts:
            raise ValueError("请求过于频繁，请稍后再试。")

    def record_failure(self, key: str) -> None:
        now = time.time()
        attempts = [
            item for item in self._attempts.get(key, [])
            if now - item < self.window_seconds
        ]
        attempts.append(now)
        self._attempts[key] = attempts

    def clear(self, key: str) -> None:
        self._attempts.pop(key, None)
