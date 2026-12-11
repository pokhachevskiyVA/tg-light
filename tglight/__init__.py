"""tglight — лёгкий слой Telegram Bot API вместо тяжёлой библиотеки.

Зачем: aiogram при импорте строит pydantic-модели всех типов и всех методов
Bot API — около 70 МБ резидентной памяти, ещё до первого сообщения. Обычный
бот зовёт десяток методов из нескольких сотен, и столько памяти за это
платить незачем.

Выросло из домашнего бота «Домовой»: 108 → 37 МБ RSS на том же сервере,
при неизменном поведении (сверено дословно по телам запросов). Имена
снаружи повторяют aiogram, поэтому переход стоил строки импорта в каждом
файле и ничего больше.

Что внутри:
    types.py     — структуры Telegram на обычных классах со `__slots__`
    bot.py       — клиент Bot API на `http.client`, без лишних пакетов
    dispatch.py  — роутер, фильтры, состояния, длинный опрос
    errors.py    — исключения Bot API
    net.py       — HTTP-клиент с пулом keep-alive; наружу смотрит фасадом
                   в форме aiohttp (ClientSession/ClientTimeout)

Чего тут НЕТ — см. README: файлы, вебхуки, бо́льшая часть методов Bot API.
Единственная зависимость — magic_filter.
"""
from __future__ import annotations

from .bot import Bot, DefaultBotProperties, ParseMode, Session
from .dispatch import (UNHANDLED, Command, CommandObject, CommandStart,
                       Dispatcher, F, FSMContext, MemoryStorage, Router,
                       State, StateFilter, StatesGroup, StorageKey)
from .errors import (TelegramAPIError, TelegramBadRequest,
                     TelegramConflictError, TelegramForbiddenError,
                     TelegramNetworkError, TelegramNotFound,
                     TelegramRetryAfter, TelegramServerError,
                     TelegramUnauthorizedError)
from .types import (BotCommand, CallbackQuery, Chat, InlineKeyboardButton,
                    InlineKeyboardMarkup, InputMediaPhoto, KeyboardButton,
                    Message, PhotoSize, ReplyKeyboardMarkup,
                    ReplyKeyboardRemove, Update, User)

__all__ = [
    "Bot", "DefaultBotProperties", "ParseMode", "Session",
    "Dispatcher", "Router", "F", "Command", "CommandObject", "CommandStart",
    "State", "StateFilter", "StatesGroup", "FSMContext", "MemoryStorage",
    "StorageKey", "UNHANDLED",
    "TelegramAPIError", "TelegramBadRequest", "TelegramConflictError",
    "TelegramForbiddenError", "TelegramNetworkError", "TelegramNotFound",
    "TelegramRetryAfter", "TelegramServerError", "TelegramUnauthorizedError",
    "BotCommand", "CallbackQuery", "Chat", "InlineKeyboardButton",
    "InlineKeyboardMarkup", "InputMediaPhoto", "KeyboardButton", "Message",
    "PhotoSize", "ReplyKeyboardMarkup", "ReplyKeyboardRemove", "Update",
    "User",
]
