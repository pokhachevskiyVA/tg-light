"""Типы Telegram, которые нужны Домовому.

Обычные классы со `__slots__`, а не модели pydantic: граф моделей на все
типы и все методы Bot API стоил прежней библиотеке 70 МБ резидентной
памяти, нам же нужна дюжина структур.

Два правила, из-за которых здесь всё как есть:

* `from_dict` **молча пропускает незнакомые ключи**. Telegram добавляет поля
  когда хочет, и падать на них нельзя.
* `to_dict` выбрасывает `None` — ровно как `model_dump(exclude_none=True)`
  у pydantic. На это опирается сравнение клавиатур в тестах.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

__all__ = [
    "User", "Chat", "PhotoSize", "Message", "CallbackQuery", "Update",
    "InlineKeyboardButton", "InlineKeyboardMarkup",
    "KeyboardButton", "ReplyKeyboardMarkup", "ReplyKeyboardRemove",
    "InputMediaPhoto", "BotCommand", "markup_from_dict",
]


def _drop_none(d: Dict[str, Any]) -> Dict[str, Any]:
    return {k: v for k, v in d.items() if v is not None}


def _dict(value: Any) -> Any:
    """Разложить объект в то, что переживёт json.dumps."""
    if hasattr(value, "to_dict"):
        return value.to_dict()
    if isinstance(value, (list, tuple)):
        return [_dict(v) for v in value]
    if isinstance(value, dict):
        return {k: _dict(v) for k, v in value.items()}
    return value


class _Obj:
    """Общий repr: в падениях тестов видно, что именно приехало."""

    __slots__ = ()

    def _fields(self):
        for cls in type(self).__mro__:
            for name in getattr(cls, "__slots__", ()):
                if not name.startswith("_") and name != "bot":
                    yield name, getattr(self, name, None)

    def __repr__(self) -> str:
        inside = ", ".join("{}={!r}".format(k, v)
                           for k, v in self._fields() if v is not None)
        return "{}({})".format(type(self).__name__, inside)


# ── люди и чаты ─────────────────────────────────────────────────────
class User(_Obj):
    __slots__ = ("id", "is_bot", "first_name", "last_name", "username",
                 "language_code")

    def __init__(self, id: int, is_bot: bool = False, first_name: str = "",
                 last_name: Optional[str] = None, username: Optional[str] = None,
                 language_code: Optional[str] = None) -> None:
        self.id = id
        self.is_bot = is_bot
        self.first_name = first_name
        self.last_name = last_name
        self.username = username
        self.language_code = language_code

    @property
    def full_name(self) -> str:
        return " ".join(x for x in (self.first_name, self.last_name) if x)

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "User":
        return cls(id=d["id"], is_bot=bool(d.get("is_bot")),
                   first_name=d.get("first_name") or "",
                   last_name=d.get("last_name"), username=d.get("username"),
                   language_code=d.get("language_code"))

    def to_dict(self) -> Dict[str, Any]:
        return _drop_none({"id": self.id, "is_bot": self.is_bot,
                           "first_name": self.first_name,
                           "last_name": self.last_name,
                           "username": self.username,
                           "language_code": self.language_code})


class Chat(_Obj):
    __slots__ = ("id", "type", "title", "username", "first_name", "last_name")

    def __init__(self, id: int, type: str = "private",
                 title: Optional[str] = None, username: Optional[str] = None,
                 first_name: Optional[str] = None,
                 last_name: Optional[str] = None) -> None:
        self.id = id
        self.type = type
        self.title = title
        self.username = username
        self.first_name = first_name
        self.last_name = last_name

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "Chat":
        return cls(id=d["id"], type=d.get("type") or "private",
                   title=d.get("title"), username=d.get("username"),
                   first_name=d.get("first_name"), last_name=d.get("last_name"))

    def to_dict(self) -> Dict[str, Any]:
        return _drop_none({"id": self.id, "type": self.type,
                           "title": self.title, "username": self.username,
                           "first_name": self.first_name,
                           "last_name": self.last_name})


class PhotoSize(_Obj):
    __slots__ = ("file_id", "file_unique_id", "width", "height", "file_size")

    def __init__(self, file_id: str, file_unique_id: str = "",
                 width: int = 0, height: int = 0,
                 file_size: Optional[int] = None) -> None:
        self.file_id = file_id
        self.file_unique_id = file_unique_id
        self.width = width
        self.height = height
        self.file_size = file_size

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "PhotoSize":
        return cls(file_id=d.get("file_id") or "",
                   file_unique_id=d.get("file_unique_id") or "",
                   width=d.get("width") or 0, height=d.get("height") or 0,
                   file_size=d.get("file_size"))

    def to_dict(self) -> Dict[str, Any]:
        return _drop_none({"file_id": self.file_id,
                           "file_unique_id": self.file_unique_id,
                           "width": self.width, "height": self.height,
                           "file_size": self.file_size})


# ── клавиатуры ──────────────────────────────────────────────────────
class InlineKeyboardButton(_Obj):
    __slots__ = ("text", "callback_data", "url", "switch_inline_query",
                 "switch_inline_query_current_chat")

    def __init__(self, text: str, callback_data: Optional[str] = None,
                 url: Optional[str] = None,
                 switch_inline_query: Optional[str] = None,
                 switch_inline_query_current_chat: Optional[str] = None) -> None:
        self.text = text
        self.callback_data = callback_data
        self.url = url
        self.switch_inline_query = switch_inline_query
        self.switch_inline_query_current_chat = switch_inline_query_current_chat

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "InlineKeyboardButton":
        return cls(text=d.get("text") or "",
                   callback_data=d.get("callback_data"), url=d.get("url"),
                   switch_inline_query=d.get("switch_inline_query"),
                   switch_inline_query_current_chat=d.get(
                       "switch_inline_query_current_chat"))

    def to_dict(self) -> Dict[str, Any]:
        return _drop_none({
            "text": self.text, "url": self.url,
            "callback_data": self.callback_data,
            "switch_inline_query": self.switch_inline_query,
            "switch_inline_query_current_chat":
                self.switch_inline_query_current_chat})


class InlineKeyboardMarkup(_Obj):
    __slots__ = ("inline_keyboard",)

    def __init__(self, inline_keyboard: List[List[InlineKeyboardButton]]) -> None:
        self.inline_keyboard = inline_keyboard

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "InlineKeyboardMarkup":
        return cls(inline_keyboard=[
            [InlineKeyboardButton.from_dict(b) for b in row]
            for row in (d.get("inline_keyboard") or [])])

    def to_dict(self) -> Dict[str, Any]:
        return {"inline_keyboard": [[b.to_dict() for b in row]
                                    for row in self.inline_keyboard]}


class KeyboardButton(_Obj):
    __slots__ = ("text", "request_contact", "request_location")

    def __init__(self, text: str, request_contact: Optional[bool] = None,
                 request_location: Optional[bool] = None) -> None:
        self.text = text
        self.request_contact = request_contact
        self.request_location = request_location

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "KeyboardButton":
        return cls(text=d.get("text") or "",
                   request_contact=d.get("request_contact"),
                   request_location=d.get("request_location"))

    def to_dict(self) -> Dict[str, Any]:
        return _drop_none({"text": self.text,
                           "request_contact": self.request_contact,
                           "request_location": self.request_location})


class ReplyKeyboardMarkup(_Obj):
    __slots__ = ("keyboard", "is_persistent", "resize_keyboard",
                 "one_time_keyboard", "input_field_placeholder", "selective")

    def __init__(self, keyboard: List[List[KeyboardButton]],
                 is_persistent: Optional[bool] = None,
                 resize_keyboard: Optional[bool] = None,
                 one_time_keyboard: Optional[bool] = None,
                 input_field_placeholder: Optional[str] = None,
                 selective: Optional[bool] = None) -> None:
        self.keyboard = keyboard
        self.is_persistent = is_persistent
        self.resize_keyboard = resize_keyboard
        self.one_time_keyboard = one_time_keyboard
        self.input_field_placeholder = input_field_placeholder
        self.selective = selective

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "ReplyKeyboardMarkup":
        return cls(keyboard=[[KeyboardButton.from_dict(b) for b in row]
                             for row in (d.get("keyboard") or [])],
                   is_persistent=d.get("is_persistent"),
                   resize_keyboard=d.get("resize_keyboard"),
                   one_time_keyboard=d.get("one_time_keyboard"),
                   input_field_placeholder=d.get("input_field_placeholder"),
                   selective=d.get("selective"))

    def to_dict(self) -> Dict[str, Any]:
        return _drop_none({
            "keyboard": [[b.to_dict() for b in row] for row in self.keyboard],
            "is_persistent": self.is_persistent,
            "resize_keyboard": self.resize_keyboard,
            "one_time_keyboard": self.one_time_keyboard,
            "input_field_placeholder": self.input_field_placeholder,
            "selective": self.selective})


class ReplyKeyboardRemove(_Obj):
    __slots__ = ("remove_keyboard", "selective")

    def __init__(self, remove_keyboard: bool = True,
                 selective: Optional[bool] = None) -> None:
        self.remove_keyboard = remove_keyboard
        self.selective = selective

    def to_dict(self) -> Dict[str, Any]:
        return _drop_none({"remove_keyboard": self.remove_keyboard,
                           "selective": self.selective})


def markup_from_dict(d: Optional[Dict[str, Any]]) -> Optional[Any]:
    """Назад из словаря — тем классом, которому словарь принадлежит."""
    if not isinstance(d, dict):
        return None
    if "inline_keyboard" in d:
        return InlineKeyboardMarkup.from_dict(d)
    if "keyboard" in d:
        return ReplyKeyboardMarkup.from_dict(d)
    if d.get("remove_keyboard"):
        return ReplyKeyboardRemove(remove_keyboard=True,
                                   selective=d.get("selective"))
    return None


# ── прочее исходящее ────────────────────────────────────────────────
class InputMediaPhoto(_Obj):
    __slots__ = ("type", "media", "caption", "parse_mode")

    def __init__(self, media: str, caption: Optional[str] = None,
                 parse_mode: Optional[str] = None, type: str = "photo") -> None:
        self.type = type
        self.media = media
        self.caption = caption
        self.parse_mode = parse_mode

    def to_dict(self) -> Dict[str, Any]:
        return _drop_none({"type": self.type, "media": self.media,
                           "caption": self.caption,
                           "parse_mode": self.parse_mode})


class BotCommand(_Obj):
    __slots__ = ("command", "description")

    def __init__(self, command: str, description: str) -> None:
        self.command = command
        self.description = description

    def to_dict(self) -> Dict[str, Any]:
        return {"command": self.command, "description": self.description}


# ── входящее ────────────────────────────────────────────────────────
# Порядок как в Bot API: content_type — первое непустое поле из этого списка.
_CONTENT_KEYS = (
    "text", "animation", "audio", "document", "paid_media", "photo", "sticker",
    "story", "video", "video_note", "voice", "contact", "dice", "game", "poll",
    "venue", "location", "new_chat_members", "left_chat_member",
    "new_chat_title", "new_chat_photo", "delete_chat_photo",
    "group_chat_created", "supergroup_chat_created", "channel_chat_created",
    "migrate_to_chat_id", "migrate_from_chat_id", "pinned_message", "invoice",
    "successful_payment", "web_app_data",
)


def _when(value: Any) -> Any:
    """Дата из Telegram приходит числом; наружу отдаём datetime."""
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(value, tz=timezone.utc)
    return value


class Message(_Obj):
    __slots__ = ("message_id", "date", "chat", "from_user", "text", "caption",
                 "photo", "reply_markup", "media_group_id", "bot", "_extra")

    def __init__(self, message_id: int = 0, date: Any = None,
                 chat: Optional[Chat] = None, from_user: Optional[User] = None,
                 text: Optional[str] = None, caption: Optional[str] = None,
                 photo: Optional[List[PhotoSize]] = None,
                 reply_markup: Optional[InlineKeyboardMarkup] = None,
                 media_group_id: Optional[str] = None,
                 bot: Any = None, extra: Optional[Dict[str, Any]] = None) -> None:
        self.message_id = message_id
        self.date = date
        self.chat = chat
        self.from_user = from_user
        self.text = text
        self.caption = caption
        self.photo = photo
        self.reply_markup = reply_markup
        self.media_group_id = media_group_id
        self.bot = bot
        self._extra = extra or {}

    @classmethod
    def from_dict(cls, d: Dict[str, Any], bot: Any = None) -> "Message":
        chat = d.get("chat")
        user = d.get("from")
        photo = d.get("photo")
        return cls(
            message_id=d.get("message_id") or 0,
            date=_when(d.get("date")),
            chat=Chat.from_dict(chat) if isinstance(chat, dict) else None,
            from_user=User.from_dict(user) if isinstance(user, dict) else None,
            text=d.get("text"), caption=d.get("caption"),
            photo=[PhotoSize.from_dict(p) for p in photo] if photo else None,
            reply_markup=markup_from_dict(d.get("reply_markup")),
            media_group_id=d.get("media_group_id"),
            bot=bot,
            # Неразобранное держим рядом: по нему вычисляется content_type,
            # и ни одно новое поле Telegram не роняет разбор.
            extra={k: v for k, v in d.items() if k not in _KNOWN_MESSAGE})

    @property
    def content_type(self) -> str:
        # Проверяем на непустоту, а не на «не None»: пустой текст Telegram
        # не присылает, но прежняя библиотека считала такое сообщение
        # непонятным, и расходиться тут незачем.
        if self.text:
            return "text"
        if self.photo:
            return "photo"
        for key in _CONTENT_KEYS:
            if self._extra.get(key) is not None:
                return key
        return "unknown"

    def _need_bot(self):
        if self.bot is None:
            raise RuntimeError(
                "сообщение не привязано к боту: отвечать нечем")
        return self.bot

    async def answer(self, text: str, reply_markup: Any = None,
                     **kwargs: Any) -> "Message":
        return await self._need_bot().send_message(
            self.chat.id, text, reply_markup=reply_markup, **kwargs)

    async def answer_photo(self, photo: str, caption: Optional[str] = None,
                           reply_markup: Any = None, **kwargs: Any) -> "Message":
        return await self._need_bot().send_photo(
            self.chat.id, photo, caption=caption,
            reply_markup=reply_markup, **kwargs)

    async def edit_text(self, text: str, reply_markup: Any = None,
                        **kwargs: Any) -> Any:
        return await self._need_bot().edit_message_text(
            text, chat_id=self.chat.id, message_id=self.message_id,
            reply_markup=reply_markup, **kwargs)

    async def delete(self) -> Any:
        return await self._need_bot().delete_message(
            self.chat.id, self.message_id)

    def to_dict(self) -> Dict[str, Any]:
        out = dict(self._extra)
        out.update(_drop_none({
            "message_id": self.message_id,
            "chat": _dict(self.chat), "from": _dict(self.from_user),
            "text": self.text, "caption": self.caption,
            "photo": _dict(self.photo),
            "reply_markup": _dict(self.reply_markup),
            "media_group_id": self.media_group_id}))
        if isinstance(self.date, datetime):
            out["date"] = int(self.date.timestamp())
        elif self.date is not None:
            out["date"] = self.date
        return out


_KNOWN_MESSAGE = frozenset((
    "message_id", "date", "chat", "from", "text", "caption", "photo",
    "reply_markup", "media_group_id"))


class CallbackQuery(_Obj):
    __slots__ = ("id", "from_user", "chat_instance", "data", "message",
                 "inline_message_id", "bot")

    def __init__(self, id: str = "", from_user: Optional[User] = None,
                 chat_instance: str = "", data: Optional[str] = None,
                 message: Optional[Message] = None,
                 inline_message_id: Optional[str] = None,
                 bot: Any = None) -> None:
        self.id = id
        self.from_user = from_user
        self.chat_instance = chat_instance
        self.data = data
        self.message = message
        self.inline_message_id = inline_message_id
        self.bot = bot

    @classmethod
    def from_dict(cls, d: Dict[str, Any], bot: Any = None) -> "CallbackQuery":
        user = d.get("from")
        msg = d.get("message")
        return cls(id=str(d.get("id") or ""),
                   from_user=User.from_dict(user) if isinstance(user, dict) else None,
                   chat_instance=d.get("chat_instance") or "",
                   data=d.get("data"),
                   message=Message.from_dict(msg, bot) if isinstance(msg, dict) else None,
                   inline_message_id=d.get("inline_message_id"),
                   bot=bot)

    async def answer(self, text: Optional[str] = None,
                     show_alert: Optional[bool] = None, **kwargs: Any) -> Any:
        if self.bot is None:
            raise RuntimeError("нажатие не привязано к боту: отвечать нечем")
        return await self.bot.answer_callback_query(
            self.id, text=text, show_alert=show_alert, **kwargs)


class Update(_Obj):
    __slots__ = ("update_id", "message", "callback_query", "edited_message",
                 "_extra")

    def __init__(self, update_id: int = 0, message: Optional[Message] = None,
                 callback_query: Optional[CallbackQuery] = None,
                 edited_message: Optional[Message] = None,
                 extra: Optional[Dict[str, Any]] = None) -> None:
        self.update_id = update_id
        self.message = message
        self.callback_query = callback_query
        self.edited_message = edited_message
        self._extra = extra or {}

    @classmethod
    def from_dict(cls, d: Dict[str, Any], bot: Any = None) -> "Update":
        msg = d.get("message")
        edited = d.get("edited_message")
        cb = d.get("callback_query")
        return cls(
            update_id=d.get("update_id") or 0,
            message=Message.from_dict(msg, bot) if isinstance(msg, dict) else None,
            edited_message=Message.from_dict(edited, bot) if isinstance(edited, dict) else None,
            callback_query=CallbackQuery.from_dict(cb, bot) if isinstance(cb, dict) else None,
            extra={k: v for k, v in d.items()
                   if k not in ("update_id", "message", "edited_message",
                                "callback_query")})

    def event(self):
        """(имя события, сам объект) — или (None, None), если тип нам чужой."""
        if self.message is not None:
            return "message", self.message
        if self.callback_query is not None:
            return "callback_query", self.callback_query
        if self.edited_message is not None:
            return "edited_message", self.edited_message
        for name, value in self._extra.items():
            if value is not None:
                return name, value
        return None, None
