"""Клиент Bot API: ровно те методы, которые Домовой зовёт.

Их одиннадцать из нескольких сотен. Остальные нам не нужны, а каждый
лишний стоит памяти — ради этого всё и затевалось.

Файлы с диска никуда не уходят: фотографии живут у Telegram, мы носим
только `file_id`. Поэтому multipart не нужен, весь обмен — JSON.
"""
from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional, Sequence

from . import net
from . import errors
from .types import (BotCommand, InlineKeyboardMarkup, Message, Update, User,
                    markup_from_dict)

log = logging.getLogger("domovoy.tg")

API_URL = "https://api.telegram.org"
# Запас поверх длинного опроса: сокет должен ждать дольше, чем Telegram
# держит соединение, иначе каждый пустой опрос выглядит обрывом.
TIMEOUT_SLACK = 20.0
DEFAULT_TIMEOUT = 60.0


class ParseMode:
    """Строки, а не enum: в JSON всё равно уезжает строка."""

    HTML = "HTML"
    MARKDOWN = "Markdown"
    MARKDOWN_V2 = "MarkdownV2"


class DefaultBotProperties:
    """То, что подставляется в каждый вызов, если не сказано иначе."""

    __slots__ = ("parse_mode",)

    def __init__(self, parse_mode: Optional[str] = None) -> None:
        # Только разметка: больше умолчаний бот не задаёт, а молча
        # принимать и игнорировать остальные — хуже, чем не принимать.
        self.parse_mode = parse_mode


class Session:
    """Транспорт: пул keep-alive соединений и разбор ответа Bot API."""

    def __init__(self, token: str, api_url: str = API_URL,
                 timeout: float = DEFAULT_TIMEOUT) -> None:
        self._token = token
        self._api_url = api_url.rstrip("/")
        self.timeout = timeout
        self._pool = net.Pool()

    async def request(self, method: str, params: Dict[str, Any],
                      timeout: Optional[float] = None) -> Any:
        url = "{}/bot{}/{}".format(self._api_url, self._token, method)
        body = net._json_dumps(params)
        try:
            resp = await self._pool.request(
                "POST", url, body, {"Content-Type": "application/json"},
                timeout if timeout is not None else self.timeout)
        except net.NetworkError as exc:
            # Токен лежит прямо в адресе, а сообщения об ошибках сокета
            # любят адрес процитировать. В журнал он попасть не должен.
            raise errors.TelegramNetworkError(
                str(exc).replace(self._token, "<токен>"), method)
        return self._unpack(method, resp)

    def _unpack(self, method: str, resp: "net.Response") -> Any:
        try:
            payload = net._json.loads(resp.body.decode("utf-8"))
        except ValueError:
            # Между нами и Telegram бывает прокси, который на 502 отдаёт
            # HTML. Это не ответ Bot API, и разбирать там нечего.
            raise errors.TelegramServerError(
                "HTTP {}: ответ не похож на JSON".format(resp.status), method,
                resp.status)
        if not isinstance(payload, dict):
            raise errors.TelegramServerError(
                "HTTP {}: ответ не похож на ответ Bot API".format(resp.status),
                method, resp.status)
        if payload.get("ok"):
            return payload.get("result")
        raise errors.from_response(
            method, int(payload.get("error_code") or resp.status),
            str(payload.get("description") or "HTTP {}".format(resp.status)),
            payload.get("parameters") if isinstance(payload.get("parameters"), dict) else None)

    async def close(self) -> None:
        self._pool.close()


def _clean(params: Dict[str, Any]) -> Dict[str, Any]:
    """Выбросить None и разложить наши объекты в словари."""
    out: Dict[str, Any] = {}
    for key, value in params.items():
        if value is None:
            continue
        out[key] = _plain(value)
    return out


def _plain(value: Any) -> Any:
    if hasattr(value, "to_dict"):
        return value.to_dict()
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    return value


class Bot:
    """Одиннадцать методов Bot API и ничего сверх того."""

    def __init__(self, token: str, session: Any = None,
                 default: Optional[DefaultBotProperties] = None,
                 parse_mode: Optional[str] = None,
                 api_url: str = API_URL) -> None:
        token = (token or "").strip()
        if not token or ":" not in token:
            raise ValueError("токен Telegram выглядит не как токен")
        self.token = token
        self.username: Optional[str] = None
        self.default = default or DefaultBotProperties(parse_mode=parse_mode)
        self.parse_mode = self.default.parse_mode
        self.session = session if session is not None else Session(token, api_url)

    @property
    def id(self) -> int:
        """Номер бота — первая часть токена. Нужен ключу состояния."""
        head = self.token.split(":", 1)[0]
        return int(head) if head.isdigit() else 0

    # ── единственная точка, через которую уходит всё ────────────────
    async def _call(self, method: str, params: Dict[str, Any],
                    timeout: Optional[float] = None) -> Any:
        return await self.session.request(method, _clean(params), timeout)

    def _mode(self, parse_mode: Any) -> Optional[str]:
        """Явное значение важнее умолчания; пустая строка его отменяет."""
        if parse_mode is not None:
            return parse_mode or None
        return self.parse_mode

    # ── получение обновлений ────────────────────────────────────────
    async def get_updates(self, offset: Optional[int] = None,
                          limit: Optional[int] = None,
                          timeout: int = 30,
                          allowed_updates: Optional[Sequence[str]] = None
                          ) -> List[Update]:
        data = await self._call(
            "getUpdates",
            {"offset": offset, "limit": limit, "timeout": timeout,
             "allowed_updates": list(allowed_updates) if allowed_updates is not None else None},
            timeout=float(timeout) + TIMEOUT_SLACK)
        out: List[Update] = []
        if data is not None and not isinstance(data, list):
            # Telegram отдаёт список. Если пришло что-то другое — это
            # не Telegram (прокси, страница-заглушка), и перебирать его
            # нельзя: из ключей словаря вышли бы пустышки с номером 0,
            # а offset уехал бы на единицу и застрял.
            log.error("getUpdates вернул не список, а %s — пропускаю",
                      type(data).__name__)
            data = []
        for item in data or []:
            try:
                out.append(Update.from_dict(item, self))
            except Exception:
                # Одно непонятное обновление не должно запирать очередь:
                # без него offset не двинется и тот же кусок будет
                # приходить вечно. Пропускаем пустышкой — её никто не
                # поймает, а номер зачтётся.
                number = item.get("update_id") if isinstance(item, dict) else 0
                log.exception("обновление %s не разобралось, пропускаю", number)
                out.append(Update(update_id=int(number or 0)))
        return out

    # ── отправка ────────────────────────────────────────────────────
    async def send_message(self, chat_id: Any, text: str,
                           reply_markup: Any = None,
                           parse_mode: Any = None,
                           disable_notification: Optional[bool] = None,
                           disable_web_page_preview: Optional[bool] = None,
                           reply_to_message_id: Optional[int] = None) -> Message:
        data = await self._call("sendMessage", {
            "chat_id": chat_id, "text": text,
            "parse_mode": self._mode(parse_mode),
            "reply_markup": reply_markup,
            "disable_notification": disable_notification,
            "link_preview_options": ({"is_disabled": True}
                                     if disable_web_page_preview else None),
            "reply_to_message_id": reply_to_message_id})
        return Message.from_dict(data, self)

    async def edit_message_text(self, text: str, chat_id: Any = None,
                                message_id: Optional[int] = None,
                                reply_markup: Any = None,
                                parse_mode: Any = None,
                                disable_web_page_preview: Optional[bool] = None
                                ) -> Any:
        data = await self._call("editMessageText", {
            "chat_id": chat_id, "message_id": message_id, "text": text,
            "parse_mode": self._mode(parse_mode),
            "reply_markup": reply_markup,
            "link_preview_options": ({"is_disabled": True}
                                     if disable_web_page_preview else None)})
        # На сообщение бота Telegram возвращает Message, на чужое — true.
        return Message.from_dict(data, self) if isinstance(data, dict) else data

    async def delete_message(self, chat_id: Any, message_id: int) -> Any:
        return await self._call("deleteMessage",
                                {"chat_id": chat_id, "message_id": message_id})

    async def answer_callback_query(self, callback_query_id: str,
                                    text: Optional[str] = None,
                                    show_alert: Optional[bool] = None,
                                    url: Optional[str] = None,
                                    cache_time: Optional[int] = None) -> Any:
        return await self._call("answerCallbackQuery", {
            "callback_query_id": callback_query_id, "text": text,
            "show_alert": show_alert, "url": url, "cache_time": cache_time})

    async def send_photo(self, chat_id: Any, photo: str,
                         caption: Optional[str] = None,
                         reply_markup: Any = None,
                         parse_mode: Any = None,
                         disable_notification: Optional[bool] = None) -> Message:
        data = await self._call("sendPhoto", {
            "chat_id": chat_id, "photo": photo, "caption": caption,
            # Подписи у нас тоже размечены HTML (`esc()` в handlers),
            # поэтому умолчание распространяется и на них.
            "parse_mode": self._mode(parse_mode) if caption else None,
            "reply_markup": reply_markup,
            "disable_notification": disable_notification})
        return Message.from_dict(data, self)

    async def send_media_group(self, chat_id: Any, media: Sequence[Any],
                               disable_notification: Optional[bool] = None
                               ) -> List[Message]:
        items = []
        for item in media:
            d = _plain(item)
            if isinstance(d, dict):
                d = dict(d)          # не правим то, что дал вызывающий
                if d.get("caption") and not d.get("parse_mode") \
                        and self.parse_mode:
                    d["parse_mode"] = self.parse_mode
            items.append(d)
        data = await self._call("sendMediaGroup", {
            "chat_id": chat_id, "media": items,
            "disable_notification": disable_notification})
        return [Message.from_dict(d, self) for d in (data or [])]

    # ── про себя ────────────────────────────────────────────────────
    async def get_me(self) -> User:
        me = User.from_dict(await self._call("getMe", {}))
        # Имя нужно фильтру команд: в общем чате `/report@чужой_бот`
        # не наше дело.
        self.username = me.username
        return me

    async def set_my_commands(self, commands: Sequence[BotCommand]) -> Any:
        return await self._call("setMyCommands", {"commands": list(commands)})

    async def set_my_description(self, description: str) -> Any:
        return await self._call("setMyDescription", {"description": description})

    async def set_my_short_description(self, short_description: str) -> Any:
        return await self._call("setMyShortDescription",
                                {"short_description": short_description})
