"""Ошибки Telegram, разложенные по полкам.

`str(ошибки)` — это дословное `description` от Telegram. На этом держится
проверка «message is not modified» в `handlers.safe_edit`, поэтому текст
ничем не украшаем.
"""
from __future__ import annotations

from typing import Any, Optional


class TelegramAPIError(Exception):
    """Telegram ответил «не ок»."""

    def __init__(self, message: str, method: str = "",
                 error_code: int = 0, parameters: Optional[dict] = None) -> None:
        super().__init__(message)
        self.message = message
        self.method = method
        self.error_code = error_code
        self.parameters = parameters or {}

    def __str__(self) -> str:
        return self.message


class TelegramBadRequest(TelegramAPIError):
    """400: просьба не по правилам — текст пустой, клавиатура велика и т.п."""


class TelegramUnauthorizedError(TelegramAPIError):
    """401: токен не тот. Перезапуск не поможет."""


class TelegramForbiddenError(TelegramAPIError):
    """403: человек заблокировал бота или выгнал из чата."""


class TelegramNotFound(TelegramAPIError):
    """404: метода нет — почти всегда опечатка в имени."""


class TelegramConflictError(TelegramAPIError):
    """409: тот же токен опрашивает кто-то ещё."""


class TelegramRetryAfter(TelegramAPIError):
    """429: слишком часто. `retry_after` — сколько секунд молчать."""

    def __init__(self, message: str, retry_after: int = 1, **kw: Any) -> None:
        super().__init__(message, **kw)
        self.retry_after = retry_after


class TelegramServerError(TelegramAPIError):
    """5xx: у них беда, нам остаётся подождать."""


class TelegramNetworkError(TelegramAPIError):
    """До Telegram не дошли вовсе: обрыв, таймаут, отказ TLS."""


def from_response(method: str, code: int, description: str,
                  parameters: Optional[dict]) -> TelegramAPIError:
    """Выбрать класс по коду ответа."""
    params = parameters or {}
    if code == 400:
        return TelegramBadRequest(description, method, code, params)
    if code == 401:
        return TelegramUnauthorizedError(description, method, code, params)
    if code == 403:
        return TelegramForbiddenError(description, method, code, params)
    if code == 404:
        return TelegramNotFound(description, method, code, params)
    if code == 409:
        return TelegramConflictError(description, method, code, params)
    if code == 429:
        return TelegramRetryAfter(description,
                                  retry_after=int(params.get("retry_after") or 1),
                                  method=method, error_code=code,
                                  parameters=params)
    if code >= 500:
        return TelegramServerError(description, method, code, params)
    return TelegramAPIError(description, method, code, params)
