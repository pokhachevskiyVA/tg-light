"""Проверки tglight: всё без сети и без токена, кроме раздела с живым сокетом.

Запуск:  python3 tests/test_tglight.py

Эти проверки перенесены из бота «Домового», где слой вырос, и писались
против ещё установленного aiogram: ожидаемые значения снимались с него,
а не придумывались. Поэтому они доказывают не «код делает, что задумано»,
а «код делает ровно то же, что делала прежняя библиотека».
"""
from __future__ import annotations

import json as js
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

OK, FAIL = 0, 0


def check(name: str, cond: bool, detail: str = "") -> None:
    global OK, FAIL
    if cond:
        OK += 1
        print("  ok   {}".format(name))
    else:
        FAIL += 1
        print("  ПАДЕНИЕ {} {}".format(name, detail))


# ────────────────────────────────────────────────────────────────────
# Стенд вместо бота. Проверки ниже писались против настоящих фильтров
# и клавиатур «Домового»; чтобы не тащить сюда весь бот, повторяем их
# здесь дословно. Это и образец того, как слой используют.
# ────────────────────────────────────────────────────────────────────
from tglight import (F, InlineKeyboardButton, InlineKeyboardMarkup,
                     KeyboardButton, ReplyKeyboardMarkup, Router)

BTN_TASKS = "\U0001f9fa Дела"
BTN_SHOP = "\U0001f6d2 Купить"
BTN_CLEAN = "\U0001f9f9 Уборка"
BTN_BALANCE = "\u23f1 Баланс"
BTN_NEW = "\u2795 Новое"
MENU_TEXTS = {BTN_TASKS, BTN_SHOP, BTN_CLEAN, BTN_BALANCE, BTN_NEW}


def menu_word(text):
    """Слово кнопки без эмодзи и невидимых символов.

    Клиент шлёт «Баланс» то с селектором варианта U+FE0F, то без него.
    Точное сравнение из-за этого молча промахивается, и кнопка выглядит
    нерабочей. Сравниваем по буквам.
    """
    if not isinstance(text, str):
        return ""
    return "".join(c for c in text if c.isalpha()).lower()


MENU_WORDS = {menu_word(b): b for b in MENU_TEXTS}


def main_menu():
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text=BTN_TASKS), KeyboardButton(text=BTN_SHOP)],
            [KeyboardButton(text=BTN_CLEAN), KeyboardButton(text=BTN_BALANCE)],
            [KeyboardButton(text=BTN_NEW)],
        ],
        resize_keyboard=True,
        is_persistent=True,   # иначе у клиента она сворачивается
        input_field_placeholder="Напиши, что сделать или купить",
    )


kb = SimpleNamespace(BTN_TASKS=BTN_TASKS, BTN_SHOP=BTN_SHOP,
                     BTN_CLEAN=BTN_CLEAN, BTN_BALANCE=BTN_BALANCE,
                     BTN_NEW=BTN_NEW, MENU_TEXTS=MENU_TEXTS,
                     MENU_WORDS=MENU_WORDS, menu_word=menu_word,
                     main_menu=main_menu)

# Свободный текст: не команда и не кнопка меню.
TYPED = (F.text & ~F.text.startswith("/")
         & ~F.text.func(lambda t: menu_word(t) in MENU_WORDS))
WITH_PHOTO = TYPED | F.photo


def btn(label):
    word = menu_word(label)
    return F.text.func(lambda t, w=word: menu_word(t) == w)


def content(msg):
    """Текст и фото из сообщения, что бы человек ни прислал."""
    photo = msg.photo[-1].file_id if getattr(msg, "photo", None) else None
    return ((msg.text or msg.caption or "").strip(), photo)


_router = Router()


@_router.message(TYPED)
async def _на_текст(m):
    return None


@_router.callback_query(F.data)
async def _на_кнопку(c):
    return None


H = SimpleNamespace(TYPED=TYPED, WITH_PHOTO=WITH_PHOTO, F=F,
                    btn=btn, content=content, router=_router)

# ════════════════════════════════════════════════════════════════════
# Проверки слоя. Нумерация разделов унаследована от бота, из
# которого слой выделен, — пробелы в номерах не ошибка.
# ════════════════════════════════════════════════════════════════════
import asyncio as _aio                                        # noqa: E402
from tglight import net as _net                                   # noqa: E402
import tglight as _tg                                     # noqa: E402
from tglight import bot as _tgbot, dispatch as _tgd, errors as _tge  # noqa: E402
from tglight import types as _tgt                              # noqa: E402


def _run(coro):
    return _aio.run(coro)


print("\n41. Разбор того, что присылает Telegram")
_upd = {
    "update_id": 7,
    "message": {
        "message_id": 11, "date": 1765000000,
        "chat": {"id": 501, "type": "private", "какое_то_новое_поле": 1},
        "from": {"id": 501, "is_bot": False, "first_name": "Иван"},
        "text": "привет", "entities": [{"type": "bold", "offset": 0, "length": 6}],
    },
}
u = _tgt.Update.from_dict(_upd)
check("обновление разобрано", u.update_id == 7 and u.message is not None)
check("незнакомые поля не роняют разбор", u.message.chat.id == 501)
check("человек на месте", u.message.from_user.first_name == "Иван")
check("дата стала временем", hasattr(u.message.date, "year"))
check("тип события определён", u.event()[0] == "message")
_photo = _tgt.Update.from_dict({
    "update_id": 8,
    "message": {"message_id": 12, "date": 1, "chat": {"id": 1, "type": "private"},
                "caption": "вот",
                "photo": [{"file_id": "мал", "file_unique_id": "u", "width": 1, "height": 1},
                          {"file_id": "бол", "file_unique_id": "u2", "width": 9, "height": 9}]}})
check("фото разобрано", _photo.message.photo[-1].file_id == "бол")
check("подпись на месте", _photo.message.caption == "вот")
check("у фото content_type — photo", _photo.message.content_type == "photo")
check("у текста content_type — text", u.message.content_type == "text")
_voice = _tgt.Message.from_dict({"message_id": 1, "date": 1,
                                 "chat": {"id": 1, "type": "private"},
                                 "voice": {"file_id": "г"}})
check("голосовое узнаётся", _voice.content_type == "voice")
_vn = _tgt.Message.from_dict({"message_id": 1, "date": 1,
                              "chat": {"id": 1, "type": "private"},
                              "video_note": {"file_id": "к"}})
check("кружок узнаётся", _vn.content_type == "video_note")
check("совсем незнакомое — unknown",
      _tgt.Message.from_dict({"message_id": 1, "date": 1,
                              "chat": {"id": 1, "type": "private"}}).content_type
      == "unknown")
_cb = _tgt.Update.from_dict({"update_id": 9, "callback_query": {
    "id": "55", "from": {"id": 501, "first_name": "В"}, "chat_instance": "ci",
    "data": "menu:tasks",
    "message": {"message_id": 3, "date": 1, "chat": {"id": 501, "type": "private"},
                "text": "экран"}}})
check("нажатие разобрано", _cb.callback_query.data == "menu:tasks")
check("под нажатием видно сообщение", _cb.callback_query.message.message_id == 3)
check("тип события у нажатия", _cb.event()[0] == "callback_query")
check("чужой тип обновления не ломает разбор",
      _tgt.Update.from_dict({"update_id": 10, "poll": {"id": "1"}}).event()[0] == "poll")

print("\n42. Клавиатуры уходят в Telegram ровно теми же словами")
# Эталон снят с прежней библиотеки (model_dump(exclude_none=True))
# 09.12.2026, до её удаления: байт в байт то, что уходило в Telegram.
check("нижнее меню",
      kb.main_menu().to_dict() == {
          "keyboard": [[{"text": kb.BTN_TASKS}, {"text": kb.BTN_SHOP}],
                       [{"text": kb.BTN_CLEAN}, {"text": kb.BTN_BALANCE}],
                       [{"text": kb.BTN_NEW}]],
          "is_persistent": True, "resize_keyboard": True,
          "input_field_placeholder": "Напиши, что сделать или купить"},
      kb.main_menu().to_dict())
check("инлайн-кнопка",
      _tgt.InlineKeyboardMarkup([[_tgt.InlineKeyboardButton(
          text="✅ Сделал", callback_data="qdone:7")]]).to_dict()
      == {"inline_keyboard": [[{"text": "✅ Сделал", "callback_data": "qdone:7"}]]})
check("пустые поля не уезжают",
      "url" not in _tgt.InlineKeyboardButton(text="а", callback_data="б").to_dict())
check("снимок в альбоме",
      _tgt.InputMediaPhoto(media="ф1", caption="подпись").to_dict()
      == {"type": "photo", "media": "ф1", "caption": "подпись"})
check("команда меню",
      _tgt.BotCommand(command="start", description="войти").to_dict()
      == {"command": "start", "description": "войти"})
_mk = kb.main_menu()
check("клавиатура возвращается из словаря та же",
      _tgt.markup_from_dict(_mk.to_dict()).to_dict() == _mk.to_dict())
_inl = kb.task_card_kb if False else _tgt.InlineKeyboardMarkup(
    [[_tgt.InlineKeyboardButton(text="x", callback_data="y")]])
check("инлайн из словаря — это инлайн",
      isinstance(_tgt.markup_from_dict(_inl.to_dict()), _tgt.InlineKeyboardMarkup))
check("нижнее меню из словаря — это нижнее меню",
      isinstance(_tgt.markup_from_dict(_mk.to_dict()), _tgt.ReplyKeyboardMarkup))
check("каждая клавиатура бота раскладывается в JSON",
      bool(js.dumps(kb.main_menu().to_dict(), ensure_ascii=False)))


class _RecSession:
    """Подменённый транспорт: что ушло бы в сеть и что вернулось."""

    def __init__(self, reply=None):
        self.calls = []
        self.reply = reply

    async def request(self, method, params, timeout=None):
        self.calls.append((method, params, timeout))
        if callable(self.reply):
            return self.reply(method, params)
        return self.reply

    async def close(self):
        pass


def _bot(reply=None):
    ses = _RecSession(reply)
    b = _tgbot.Bot("123456:" + "T" * 30, session=ses,
                   default=_tgbot.DefaultBotProperties(
                       parse_mode=_tgbot.ParseMode.HTML))
    return b, ses


_MSG_REPLY = {"message_id": 1, "date": 1, "chat": {"id": 5, "type": "private"},
              "text": "ответ"}

print("\n43. Клиент Bot API собирает запрос правильно")
_b, _s = _bot(_MSG_REPLY)
_run(_b.send_message(5, "привет", reply_markup=kb.main_menu()))
_m, _p, _ = _s.calls[0]
check("метод назван по-телеграмски", _m == "sendMessage")
check("разметка подставилась из умолчания", _p["parse_mode"] == "HTML")
check("клавиатура разложена в словарь", _p["reply_markup"] == kb.main_menu().to_dict())
check("пустые параметры не уезжают", "reply_to_message_id" not in _p)
_run(_b.send_message(5, "без разметки", parse_mode=""))
check("разметку можно отменить явно", "parse_mode" not in _s.calls[1][1])
_run(_b.send_photo(5, "ф1", caption="<b>жирно</b>"))
check("у подписи тоже есть разметка", _s.calls[2][1]["parse_mode"] == "HTML")
_run(_b.send_photo(5, "ф1"))
check("без подписи разметка не нужна", "parse_mode" not in _s.calls[3][1])
_b2, _s2 = _bot([_MSG_REPLY, _MSG_REPLY])
_run(_b2.send_media_group(5, [_tgt.InputMediaPhoto(media="а", caption="<i>раз</i>"),
                              _tgt.InputMediaPhoto(media="б")]))
_media = _s2.calls[0][1]["media"]
check("альбом разложен в словари", [i["media"] for i in _media] == ["а", "б"])
check("подписи в альбоме размечены", _media[0]["parse_mode"] == "HTML")
check("без подписи разметки в альбоме нет", "parse_mode" not in _media[1])
_b3, _s3 = _bot(True)
_run(_b3.answer_callback_query("55", text="готово", show_alert=True))
check("ответ на нажатие собран",
      _s3.calls[0][1] == {"callback_query_id": "55", "text": "готово",
                          "show_alert": True})
_run(_b3.delete_message(5, 9))
check("удаление собрано",
      _s3.calls[1][1] == {"chat_id": 5, "message_id": 9})
_b4, _s4 = _bot([])
_run(_b4.get_updates(offset=42, timeout=25, allowed_updates=["message"]))
_m4, _p4, _t4 = _s4.calls[0]
check("длинный опрос просит именно то, что нужно",
      _p4 == {"offset": 42, "timeout": 25, "allowed_updates": ["message"]}, _p4)
check("сокет ждёт дольше, чем Telegram держит ответ", _t4 > 25)
check("номер бота берётся из токена", _b4.id == 123456)
try:
    _tgbot.Bot("не-токен")
    check("кривой токен не принимается", False, "исключения не было")
except ValueError:
    check("кривой токен не принимается", True)
_b5, _s5 = _bot({"id": 1, "is_bot": True, "first_name": "Домовой",
                 "username": "domovoy_bot"})
check("getMe разбирается", _run(_b5.get_me()).username == "domovoy_bot")
_b6, _s6 = _bot(True)
_run(_b6.set_my_commands([_tgt.BotCommand(command="start", description="войти")]))
check("команды меню разложены",
      _s6.calls[0][1] == {"commands": [{"command": "start", "description": "войти"}]})

print("\n44. Ошибки Telegram разбираются по кодам")


class _Fake:
    def __init__(self, status, body):
        self.status = status
        self.body = body.encode("utf-8")


_ses = _tgbot.Session("1:x")


def _unpack(status, body):
    return _ses._unpack("sendMessage", _Fake(status, body))


check("удачный ответ отдаёт result",
      _unpack(200, '{"ok":true,"result":{"a":1}}') == {"a": 1})
for code, klass, name in ((400, _tge.TelegramBadRequest, "400"),
                          (401, _tge.TelegramUnauthorizedError, "401"),
                          (403, _tge.TelegramForbiddenError, "403"),
                          (409, _tge.TelegramConflictError, "409"),
                          (500, _tge.TelegramServerError, "500")):
    try:
        _unpack(code, '{"ok":false,"error_code":%d,"description":"беда"}' % code)
        check("код {} поднимает своё исключение".format(name), False, "нет исключения")
    except klass as exc:
        check("код {} поднимает своё исключение".format(name), str(exc) == "беда")
try:
    _unpack(400, '{"ok":false,"error_code":400,"description":'
                 '"Bad Request: message is not modified: тот же текст"}')
    check("«message is not modified» узнаётся", False, "нет исключения")
except _tge.TelegramBadRequest as exc:
    # На этой подстроке держится safe_edit: правка тем же текстом — не ошибка.
    check("«message is not modified» узнаётся",
          "message is not modified" in str(exc))
try:
    _unpack(429, '{"ok":false,"error_code":429,"description":"Too Many Requests",'
                 '"parameters":{"retry_after":17}}')
    check("429 несёт retry_after", False, "нет исключения")
except _tge.TelegramRetryAfter as exc:
    check("429 несёт retry_after", exc.retry_after == 17)
try:
    _unpack(502, "<html>Bad Gateway</html>")
    check("HTML вместо ответа — не крах разбора", False, "нет исключения")
except _tge.TelegramServerError:
    check("HTML вместо ответа — не крах разбора", True)
check("сетевые ошибки — тоже ошибки Bot API",
      issubclass(_tge.TelegramNetworkError, _tge.TelegramAPIError))

print("\n45. Диспетчер: порядок, фильтры, состояния")


def _msg(text=None, uid=501, chat=None, photo=None):
    return _tgt.Message(message_id=1, date=datetime.now(),
                        chat=_tgt.Chat(id=chat if chat is not None else uid,
                                       type="private"),
                        from_user=_tgt.User(id=uid, first_name="кто-то"),
                        text=text, photo=photo)


class _St(_tgd.StatesGroup):
    ждём = _tgd.State()
    другое = _tgd.State()


check("состояние знает своё имя", _St.ждём.state == "_St:ждём")
check("состояния группы перечисляются",
      _St.states_names() == ["_St:ждём", "_St:другое"])

_seen = []
_r = _tgd.Router()


@_r.message(_tgd.Command("помощь"))
async def _h_cmd(m):
    _seen.append("команда")


@_r.message(_St.ждём)
async def _h_state(m, state):
    _seen.append(("состояние", await state.get_data()))


@_r.message(_tgd.F.text == "точно")
async def _h_exact(m):
    _seen.append("точно")


@_r.message(_tgd.F.text)
async def _h_any_text(m):
    _seen.append("любой текст")


@_r.message()
async def _h_rest(m):
    _seen.append("остальное")


_mw = []


@_r.message.outer_middleware()
async def _collect(handler, event, data):
    _mw.append(getattr(event, "text", None))
    return await handler(event, data)


_dp = _tgd.Dispatcher(storage=_tgd.MemoryStorage())
_dp.include_router(_r)
_fakebot = type("_B", (), {"id": 77})()

_run(_dp.feed_update(_fakebot, _tgt.Update(update_id=1, message=_msg("/помощь"))))
check("команда нашла свой обработчик", _seen[-1] == "команда")
_run(_dp.feed_update(_fakebot, _tgt.Update(update_id=2, message=_msg("точно"))))
check("выигрывает первый подошедший", _seen[-1] == "точно")
_run(_dp.feed_update(_fakebot, _tgt.Update(update_id=3, message=_msg("что угодно"))))
check("дальше — общий фильтр", _seen[-1] == "любой текст")
_run(_dp.feed_update(_fakebot, _tgt.Update(update_id=4, message=_msg(photo=[
    _tgt.PhotoSize(file_id="ф", file_unique_id="u", width=1, height=1)]))))
check("без текста — ловушка в конце", _seen[-1] == "остальное")
check("прослойка видела каждое сообщение", len(_mw) == 4)

_key = _tgd.StorageKey(77, 501, 501)
_run(_dp.storage.set_state(_key, _St.ждём))
_run(_dp.storage.set_data(_key, {"что": "ключ"}))
_run(_dp.feed_update(_fakebot, _tgt.Update(update_id=5, message=_msg("ответ"))))
check("состояние перехватывает текст", _seen[-1][0] == "состояние")
check("данные состояния доехали до обработчика", _seen[-1][1] == {"что": "ключ"})
check("состояние важнее общих фильтров",
      _seen[-1][0] == "состояние" and _seen.count("любой текст") == 1)
_run(_dp.storage.set_state(_key, None))
_run(_dp.feed_update(_fakebot, _tgt.Update(update_id=6, message=_msg("ответ"))))
check("сняли состояние — снова общий путь", _seen[-1] == "любой текст")
check("чужое состояние не мешает соседу",
      _run(_dp.storage.get_state(_tgd.StorageKey(77, 502, 502))) is None)
check("слушаем только то, на что есть обработчики",
      _dp.resolve_used_update_types() == ["message"])
check("обновление без наших обработчиков не падает",
      _run(_dp.feed_update(_fakebot, _tgt.Update(update_id=7,
                                                 callback_query=_tgt.CallbackQuery(
                                                     id="1", data="x"))))
      is _tgd.UNHANDLED)

print("\n46. Память разговора")
_st = _tgd.FSMContext(_tgd.MemoryStorage(), _tgd.StorageKey(1, 2, 3))
_run(_st.set_state(_St.ждём))
check("состояние записалось", _run(_st.get_state()) == "_St:ждём")
_run(_st.update_data(a=1))
_run(_st.update_data(b=2))
check("данные накапливаются", _run(_st.get_data()) == {"a": 1, "b": 2})
_run(_st.set_state(_St.другое))
check("смена состояния не трогает данные", _run(_st.get_data()) == {"a": 1, "b": 2})
_d = _run(_st.get_data())
_d["a"] = 99
check("наружу уходит копия, а не само хранилище",
      _run(_st.get_data())["a"] == 1)
_run(_st.set_data(_d))
check("положили обратно — записалось", _run(_st.get_data())["a"] == 99)
_run(_st.clear())
check("clear уносит и состояние, и данные",
      _run(_st.get_state()) is None and _run(_st.get_data()) == {})

print("\n47. Команды разбираются как у Telegram")
_c = _tgd.Command("report")
check("просто команда", bool(_c(_msg("/report"))))
check("команда с упоминанием бота", bool(_c(_msg("/report@domovoy_bot"))))
check("команда с хвостом", _c(_msg("/report неделя"))["command"].args == "неделя")
check("чужая команда мимо", _c(_msg("/reports")) is False)
check("не команда — мимо", _c(_msg("report")) is False)
check("пусто — мимо", _c(_msg(None)) is False)
check("команда через перенос строки",
      bool(_c(_msg("/report\nи ещё текст"))), "Shift+Enter после команды")
check("команда через табуляцию", bool(_c(_msg("/report\tх"))))
check("хвост после переноса строки читается",
      _c(_msg("/report\nнеделя"))["command"].args == "неделя")


class _Named:
    """Сообщение от бота, который уже знает своё имя."""

    def __init__(self, text, username):
        self.text = text
        self.caption = None
        self.bot = type("_B", (), {"username": username})()


check("чужая команда в общем чате не наша",
      _c(_Named("/report@другой_бот", "domovoy_bot")) is False)
check("своя команда с упоминанием — наша",
      bool(_c(_Named("/report@domovoy_bot", "domovoy_bot"))))
check("регистр в упоминании не важен",
      bool(_c(_Named("/report@Domovoy_Bot", "domovoy_bot"))))
check("пока имя не узнано, упоминание принимаем любое",
      bool(_c(_Named("/report@кто_угодно", None))))

_cs = _tgd.CommandStart()
check("/start без кода", bool(_cs(_msg("/start"))))
check("/start с кодовым словом остаётся целым текстом",
      bool(_cs(_msg("/start тест-код"))))
check("кодовое слово читается из текста, а не из фильтра",
      _msg("/start тест-код").text.split(maxsplit=1)[1] == "тест-код")

print("\n48. Длинный опрос переживает сеть")
# Ниже мы нарочно ломаем опрос и обработчики: их жалобы в журнале —
# часть проверки, а не повод пугать читателя выводом.
import logging as _logging                                    # noqa: E402
_logging.getLogger("domovoy.tg").setLevel(_logging.CRITICAL)


_REAL_SLEEP = _aio.sleep


class _PollBot:
    """Боту подсовываем сценарий: что вернуть или чем упасть на каждый вызов.

    Сценарий кончился — поднимаем отмену: так опрос останавливают снаружи.
    Поэтому в списке offsets всегда есть ещё один, последний запрос.
    """

    id = 99

    def __init__(self, script):
        self.script = list(script)
        self.offsets = []

    async def get_updates(self, offset=None, timeout=30, allowed_updates=None):
        # Настоящий вызов ушёл бы в сеть и отдал петлю другим задачам —
        # здесь это нужно повторить руками, иначе фоновые обработчики
        # не получат ни такта.
        await _REAL_SLEEP(0)
        self.offsets.append(offset)
        if not self.script:
            raise _aio.CancelledError
        item = self.script.pop(0)
        if isinstance(item, BaseException):
            raise item
        return item


def _poll(script, handler=None, as_tasks=False):
    """Прокрутить опрос до конца сценария. Возвращает (бот, что обработано, паузы)."""
    handled = []
    router = _tgd.Router()

    @router.message()
    async def _any(m):
        if handler is not None:
            handler(m)
        handled.append(m.text)

    dp = _tgd.Dispatcher(storage=_tgd.MemoryStorage())
    dp.include_router(router)
    bot = _PollBot(script)
    slept = []
    real_sleep = _aio.sleep

    async def fake_sleep(sec, *a, **kw):
        slept.append(sec)
        return await real_sleep(0)

    async def go():
        _aio.sleep = fake_sleep
        try:
            await dp.start_polling(bot, allowed_updates=["message"],
                                   handle_as_tasks=as_tasks)
        except _aio.CancelledError:
            pass
        finally:
            _aio.sleep = real_sleep
            if as_tasks:
                await real_sleep(0)
                await real_sleep(0)

    _run(go())
    return bot, handled, slept


def _u(n, text):
    return _tgt.Update(update_id=n, message=_tgt.Message(
        message_id=n, date=datetime.now(), chat=_tgt.Chat(id=1, type="private"),
        from_user=_tgt.User(id=1, first_name="я"), text=text))


_b, _got, _sl = _poll([[_u(10, "раз"), _u(11, "два")], [_u(12, "три")]])
check("обновления обработаны по порядку", _got == ["раз", "два", "три"], _got)
check("offset двигается за последним обновлением",
      _b.offsets == [None, 12, 13], _b.offsets)
check("на здоровом опросе пауз нет", _sl == [], _sl)

_b, _got, _sl = _poll([[_u(10, "раз")],
                       _tge.TelegramNetworkError("обрыв", "getUpdates"),
                       [_u(11, "два")]])
check("обрыв связи не роняет опрос", _got == ["раз", "два"], _got)
check("после обрыва просим тот же кусок",
      _b.offsets == [None, 11, 11, 12], _b.offsets)
check("после обрыва ждём, а не долбимся", _sl and _sl[0] >= 1, _sl)

_b, _got, _sl = _poll([_tge.TelegramRetryAfter("часто", retry_after=13),
                       [_u(5, "после паузы")]])
check("429 выдерживает названную паузу", _sl[:1] == [13.0], _sl)
check("и обновление всё равно доходит", _got == ["после паузы"])

_b, _got, _sl = _poll([_tge.TelegramConflictError("занято", "getUpdates"),
                       _tge.TelegramConflictError("занято", "getUpdates"),
                       [_u(5, "дожили")]])
check("409 не роняет бота", _got == ["дожили"])
check("409 разводит попытки", len(_sl) == 2 and _sl[0] >= 5, _sl)
check("на 409 offset не трогаем", _b.offsets == [None, None, None, 6], _b.offsets)

_b, _got, _sl = _poll([_tge.TelegramServerError("500", "getUpdates"),
                       _tge.TelegramServerError("500", "getUpdates"),
                       _tge.TelegramServerError("500", "getUpdates"),
                       [_u(5, "ожил")]])
check("пятисотки пережиты", _got == ["ожил"])
check("паузы растут, но не бесконечно",
      _sl == sorted(_sl) and max(_sl) <= _tgd.POLL_MAX_PAUSE, _sl)

_b, _got, _sl = _poll([RuntimeError("что-то совсем неожиданное"),
                       [_u(5, "живы")]])
check("неожиданная ошибка опроса тоже не роняет бота", _got == ["живы"])


def _boom(m):
    if m.text == "мина":
        raise ValueError("обработчик упал")


_b, _got, _sl = _poll([[_u(1, "мина"), _u(2, "целое")]], handler=_boom)
check("падение обработчика не уносит опрос", "целое" in _got, _got)
check("и offset всё равно ушёл вперёд", _b.offsets == [None, 3], _b.offsets)

_b, _got, _sl = _poll([[_u(1, "а"), _u(2, "б")], []], as_tasks=True)
check("обновления можно обрабатывать задачами", sorted(_got) == ["а", "б"], _got)

_b, _got, _sl = _poll([[], [], [_u(9, "наконец")]])
check("пустые ответы — это нормально", _got == ["наконец"])
check("на пустом ответе offset не меняется",
      _b.offsets == [None, None, None, 10], _b.offsets)

_b, _got, _sl = _poll([[_u(7, "второй"), _u(5, "первый")]])
check("offset берётся по наибольшему номеру, а не по последнему",
      _b.offsets == [None, 8], _b.offsets)

try:
    _poll([_tge.TelegramUnauthorizedError("токен не тот", "getUpdates")])
    check("неверный токен останавливает опрос", False, "исключения не было")
except _tge.TelegramUnauthorizedError:
    check("неверный токен останавливает опрос", True)

_b, _got, _sl = _poll([[], [_u(3, "ну наконец")]])
check("мгновенный пустой ответ не даёт крутиться вхолостую",
      _sl and _sl[0] == _tgd.IDLE_GUARD, _sl)

# Непонятное обновление не должно запирать очередь: без сдвига offset
# Telegram будет присылать его снова и снова.
_broken, _bad = [], []
_rec = _logging.getLogger("domovoy.tg")


class _BrokenBot(_tgbot.Bot):
    async def _call(self, method, params, timeout=None):
        return [{"update_id": 40, "message": "это не объект, а строка"},
                {"update_id": 41, "message": {
                    "message_id": 1, "date": 1,
                    "chat": {"id": 1, "type": "private"}, "text": "целое"}}]


_bb = _tgbot.Bot.__new__(_BrokenBot)
_tgbot.Bot.__init__(_bb, "1:" + "x" * 20, session=_RecSession([]))
_ups = _run(_bb.get_updates())
check("битое обновление не роняет разбор куска", len(_ups) == 2, _ups)
check("номер битого обновления сохранён",
      [u.update_id for u in _ups] == [40, 41])
check("целое обновление рядом с битым разобрано",
      _ups[1].message.text == "целое")
check("битое обновление ни во что не превращается",
      _ups[0].event() == (None, None), _ups[0].event())


class _HoldBot(_PollBot):
    """Как _PollBot, но когда сценарий кончился — просто ждёт."""

    async def get_updates(self, offset=None, timeout=30, allowed_updates=None):
        if self.script:
            return await _PollBot.get_updates(self, offset, timeout,
                                              allowed_updates)
        await _REAL_SLEEP(3600)


async def _shutdown(cancel_task):
    """Остановка на ходу: успел ли обработчик договорить."""
    finished = []
    router = _tgd.Router()

    @router.message()
    async def _slow(m):
        await _REAL_SLEEP(0.05)
        finished.append(m.text)

    dp = _tgd.Dispatcher(storage=_tgd.MemoryStorage())
    dp.include_router(router)
    bot = (_HoldBot if cancel_task else _PollBot)([[_u(1, "доделай меня")]])
    if cancel_task:
        task = _aio.ensure_future(dp.start_polling(
            bot, allowed_updates=["message"], handle_as_tasks=True))
        await _REAL_SLEEP(0.01)
        task.cancel()
        try:
            await task
        except _aio.CancelledError:
            pass
    else:
        try:
            await dp.start_polling(bot, allowed_updates=["message"],
                                   handle_as_tasks=True)
        except _aio.CancelledError:
            pass
    return finished


check("при остановке обработчик успевает договорить",
      _run(_shutdown(False)) == ["доделай меня"])
check("и при отмене задачи опроса — тоже",
      _run(_shutdown(True)) == ["доделай меня"])

async def _collect_lines(body):
    return [line async for line in _net.Response(200, "OK", {}, body).content]

print("\n49. Свой HTTP: разбор ответа")
check("строки отдаются с переводом строки",
      _run(_collect_lines(b"a\nb\n")) == [b"a\n", b"b\n"])
check("хвост без перевода строки не теряется",
      _run(_collect_lines(b"a\nb")) == [b"a\n", b"b"])
check("пустое тело — пустой поток", _run(_collect_lines(b"")) == [])
check("JSON разбирается", _run(_net.Response(200, "OK", {}, b'{"a":1}').json()) == {"a": 1})
try:
    _run(_net.Response(200, "OK", {}, b"<html>").json())
    check("мусор вместо JSON — понятная ошибка", False, "исключения не было")
except _net.NetworkError:
    check("мусор вместо JSON — понятная ошибка", True)
check("срок ответа задаётся через total",
      _net.ClientSession(timeout=_net.ClientTimeout(total=7)).timeout == 7)
check("без срока берётся умолчание",
      _net.ClientSession().timeout == _net.DEFAULT_TIMEOUT)


print("\n50. Свой HTTP на живом сокете")
# Самый опасный кусок новой работы: тут настоящие сокеты, keep-alive
# и таймауты. Поднимаем свой сервер на петле — наружу ничего не уходит.
import socket as _socket                                      # noqa: E402
import threading as _threading                                # noqa: E402
import time as _time                                          # noqa: E402
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer  # noqa: E402


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    hits = []

    def log_message(self, *a):
        pass

    def do_POST(self):
        size = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(size)
        _Handler.hits.append((self.path, body, self.connection.fileno()))
        if self.path == "/slow":
            _time.sleep(2)
        if self.path == "/lines":
            payload = b"data: 1\ndata: 2\n"
        else:
            payload = js.dumps({"ok": True, "echo": js.loads(body or b"{}")}
                               ).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        if self.path == "/close":
            self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(payload)
        if self.path == "/close":
            self.close_connection = True


class _Quiet(ThreadingHTTPServer):
    """Клиент ушёл по таймауту — это ожидаемо, ругаться не на что."""

    def handle_error(self, request, client_address):
        pass


try:
    _srv = _Quiet(("127.0.0.1", 0), _Handler)
except OSError as _exc:
    print("  —    сокет на петле не поднялся ({}), HTTP не проверяю".format(_exc))
else:
    _threading.Thread(target=_srv.serve_forever, daemon=True).start()
    _base = "http://127.0.0.1:{}".format(_srv.server_address[1])

    async def _http_checks():
        pool = _net.Pool()
        r = await pool.request("POST", _base + "/echo",
                               _net._json_dumps({"а": "я"}),
                               {"Content-Type": "application/json"}, 5)
        check("запрос доходит и ответ разбирается",
              (await r.json())["echo"] == {"а": "я"}, r.body[:80])
        check("кириллица считается в байтах, а не в буквах",
              _Handler.hits[-1][1].decode("utf-8") == '{"а":"я"}')
        first = _Handler.hits[-1][2]
        await pool.request("POST", _base + "/echo", b"{}", None, 5)
        check("соединение переиспользуется", _Handler.hits[-1][2] == first,
              (first, _Handler.hits[-1][2]))
        r = await pool.request("POST", _base + "/lines", b"{}", None, 5)
        check("поток строк читается до конца",
              [ln async for ln in r.content] == [b"data: 1\n", b"data: 2\n"])
        r = await pool.request("POST", _base + "/close", b"{}", None, 5)
        check("Connection: close переживается", r.status == 200)
        check("и следующий запрос всё равно проходит",
              (await pool.request("POST", _base + "/echo", b"{}", None, 5)).status
              == 200)
        start = _time.monotonic()
        try:
            await pool.request("POST", _base + "/slow", b"{}", None, 1)
            check("таймаут срабатывает", False, "ответ всё-таки пришёл")
        except _net.NetworkError:
            check("таймаут срабатывает", _time.monotonic() - start < 1.9)

        # Протухшее keep-alive: сервер закрыл сокет, пока тот лежал в пуле.
        stale = _net.Pool()
        await stale.request("POST", _base + "/echo", b"{}", None, 5)
        key = list(stale._idle)[0]
        stale._idle[key][0].sock.close()
        before = len(_Handler.hits)
        r = await stale.request("POST", _base + "/echo", b"{}", None, 5)
        check("закрытый сокет в пуле чинится", r.status == 200)
        check("и запрос при этом не задваивается",
              len(_Handler.hits) == before + 1, len(_Handler.hits) - before)
        stale.close()

        # Второй вид того же: описатель цел, но связь уже разорвана —
        # именно так выглядит сокет, который сервер закрыл со своей стороны.
        half = _net.Pool()
        await half.request("POST", _base + "/echo", b"{}", None, 5)
        key = list(half._idle)[0]
        half._idle[key][0].sock.shutdown(_socket.SHUT_RDWR)
        before = len(_Handler.hits)
        r = await half.request("POST", _base + "/echo", b"{}", None, 5)
        check("оборванное keep-alive чинится повтором", r.status == 200)
        check("повтор ровно один",
              len(_Handler.hits) == before + 1, len(_Handler.hits) - before)
        half.close()

        got = await _aio.gather(*[
            pool.request("POST", _base + "/echo", _net._json_dumps({"i": i}),
                         None, 5) for i in range(8)])
        check("восемь одновременных запросов не перепутались",
              sorted([(await x.json())["echo"]["i"] for x in got]) == list(range(8)))
        async with _net.ClientSession(
                timeout=_net.ClientTimeout(total=5)) as http:
            async with http.post(_base + "/echo", json={"z": 1}) as resp:
                check("фасад сессии работает",
                      (await resp.json())["echo"] == {"z": 1})
        pool.close()
        try:
            await _net.Pool().request("POST", "ftp://x/y", b"", None, 1)
            check("чужая схема отвергается", False, "ошибки не было")
        except _net.NetworkError:
            check("чужая схема отвергается", True)
        try:
            await _net.Pool().request("POST", "http://127.0.0.1:1/нет",
                                      b"{}", None, 2)
            check("отказ в соединении — понятная ошибка", False, "ошибки не было")
        except _net.NetworkError:
            check("отказ в соединении — понятная ошибка", True)

    _run(_http_checks())
    _srv.shutdown()

print("\n51. То, что прежняя библиотека делала молча")
# Каждый пункт этого раздела снят дифференциальным прогоном против живой
# прежней библиотеки 09.12.2026, до её удаления: сверялись настоящие тела
# запросов (513 штук), классы и тексты исключений, ответы фильтров и
# разбор типов. Здесь это закреплено эталонами, чтобы не разъехалось.

# ── разметка HTML доезжает не только до текста ──────────────────────
_b7, _s7 = _bot(_MSG_REPLY)
_run(_b7.send_message(5, "<b>жирно</b>"))
check("разметка у текста", _s7.calls[-1][1].get("parse_mode") == "HTML")
_run(_b7.send_photo(5, "ф", caption="<i>подпись</i>"))
check("разметка у подписи к фото",
      _s7.calls[-1][1].get("parse_mode") == "HTML", _s7.calls[-1][1])
_run(_b7.edit_message_text("<b>правка</b>", chat_id=5, message_id=1))
check("разметка у правки", _s7.calls[-1][1].get("parse_mode") == "HTML")
_b8, _s8 = _bot([_MSG_REPLY, _MSG_REPLY, _MSG_REPLY])
_run(_b8.send_media_group(5, [
    _tgt.InputMediaPhoto(media="а", caption="<b>раз</b>"),
    _tgt.InputMediaPhoto(media="б", caption="<b>два</b>"),
    _tgt.InputMediaPhoto(media="в")]))
_mg = _s8.calls[-1][1]["media"]
check("разметка у каждой подписи в альбоме",
      [i.get("parse_mode") for i in _mg] == ["HTML", "HTML", None], _mg)
check("у снимка без подписи разметки нет", "parse_mode" not in _mg[2])
check("порядок снимков в альбоме сохранён",
      [i["media"] for i in _mg] == ["а", "б", "в"])

# ── исключения: дословные описания Telegram ─────────────────────────
_ОШИБКИ = [
    (400, "Bad Request: message is not modified: specified new message content "
          "and reply markup are exactly the same as a current content and reply "
          "markup of the message", _tge.TelegramBadRequest),
    (400, "Bad Request: message to edit not found", _tge.TelegramBadRequest),
    (400, "Bad Request: message can't be edited", _tge.TelegramBadRequest),
    (400, "Bad Request: BUTTON_DATA_INVALID", _tge.TelegramBadRequest),
    (400, "Bad Request: message is too long", _tge.TelegramBadRequest),
    (400, "Bad Request: chat not found", _tge.TelegramBadRequest),
    (403, "Forbidden: bot was blocked by the user", _tge.TelegramForbiddenError),
    (401, "Unauthorized", _tge.TelegramUnauthorizedError),
    (409, "Conflict: terminated by other getUpdates request; make sure that "
          "only one bot instance is running", _tge.TelegramConflictError),
    (429, "Too Many Requests: retry after 12", _tge.TelegramRetryAfter),
    (500, "Internal Server Error", _tge.TelegramServerError),
    (502, "Bad Gateway", _tge.TelegramServerError),
]
for _code, _desc, _klass in _ОШИБКИ:
    _body = {"ok": False, "error_code": _code, "description": _desc}
    if _code == 429:
        _body["parameters"] = {"retry_after": 12}
    try:
        _unpack(_code, js.dumps(_body))
        check("«{}…»".format(_desc[:38]), False, "исключения не было")
    except _tge.TelegramAPIError as _exc:
        check("«{}…» — свой класс и дословный текст".format(_desc[:38]),
              isinstance(_exc, _klass) and _exc.message == _desc and str(_exc) == _desc,
              (type(_exc).__name__, _exc.message))
# На этой подстроке держится safe_edit: повторное нажатие той же кнопки
# не должно показывать человеку ошибку.
try:
    _unpack(400, js.dumps({"ok": False, "error_code": 400,
                           "description": _ОШИБКИ[0][1]}))
except _tge.TelegramBadRequest as _exc:
    check("safe_edit узнаёт «не изменено» по str(исключения)",
          "message is not modified" in str(_exc))
    check("и по полю .message тоже",
          "message is not modified" in _exc.message)

# ── фото, подписи и фильтры: матрица как у прежней библиотеки ───────
def _raw_msg(**fields):
    base = {"message_id": 1, "date": 1700000000,
            "chat": {"id": 501, "type": "private"},
            "from": {"id": 501, "is_bot": False, "first_name": "Иван"}}
    base.update(fields)
    return _tgt.Message.from_dict(base)


_СНИМКИ = [{"file_id": "мал", "file_unique_id": "u1", "width": 90, "height": 90},
           {"file_id": "бол", "file_unique_id": "u2", "width": 1280, "height": 1280}]
# (чем сообщение, TYPED, WITH_PHOTO, F.photo, content_type, content())
_МАТРИЦА = [
    ("обычный текст", dict(text="помыть шкафы"),
     True, True, False, "text", ("помыть шкафы", None)),
    ("команда", dict(text="/report"),
     False, False, False, "text", ("/report", None)),
    ("кнопка меню", dict(text=kb.BTN_TASKS),
     False, False, False, "text", (kb.BTN_TASKS, None)),
    ("кнопка с селектором эмодзи", dict(text="⏱️ Баланс"),
     False, False, False, "text", ("⏱️ Баланс", None)),
    ("фото без подписи", dict(photo=_СНИМКИ),
     False, True, True, "photo", ("", "бол")),
    ("фото с подписью", dict(caption="вот как стало", photo=_СНИМКИ),
     False, True, True, "photo", ("вот как стало", "бол")),
    ("фото с подписью-командой", dict(caption="/report", photo=_СНИМКИ),
     False, True, True, "photo", ("/report", "бол")),
    ("голосовое", dict(voice={"file_id": "г"}),
     False, False, False, "voice", ("", None)),
    ("кружок", dict(video_note={"file_id": "к"}),
     False, False, False, "video_note", ("", None)),
    ("стикер", dict(sticker={"file_id": "с"}),
     False, False, False, "sticker", ("", None)),
]
for _имя, _поля, _typed, _withphoto, _isphoto, _ctype, _content in _МАТРИЦА:
    _m = _raw_msg(**_поля)
    check("TYPED на «{}»".format(_имя), bool(H.TYPED.resolve(_m)) is _typed)
    check("WITH_PHOTO на «{}»".format(_имя),
          bool(H.WITH_PHOTO.resolve(_m)) is _withphoto)
    check("F.photo на «{}»".format(_имя),
          bool(H.F.photo.resolve(_m)) is _isphoto)
    check("content_type у «{}»".format(_имя), _m.content_type == _ctype,
          _m.content_type)
    # Фотографию берём последнюю: порядок размеров задаёт Telegram,
    # последний — самый крупный.
    check("content() у «{}»".format(_имя), H.content(_m) == _content, H.content(_m))
check("кнопка меню доходит до своего фильтра",
      bool(H.btn(kb.BTN_TASKS).resolve(_raw_msg(text=kb.BTN_TASKS))))
check("кнопка с селектором эмодзи — тоже",
      bool(H.btn("⏱ Баланс").resolve(_raw_msg(text="⏱️ Баланс"))))

# ── нижнее меню: без этих трёх полей кнопки «не нажимаются» ─────────
_меню = kb.main_menu().to_dict()
check("у нижнего меню есть is_persistent", _меню.get("is_persistent") is True)
check("у нижнего меню есть resize_keyboard", _меню.get("resize_keyboard") is True)
check("у нижнего меню есть подсказка в поле ввода",
      bool(_меню.get("input_field_placeholder")))

# ── какие обновления вообще запрашиваем ─────────────────────────────
_dp51 = _tgd.Dispatcher(storage=_tgd.MemoryStorage())
_dp51.include_router(H.router)
check("запрашиваем ровно message и callback_query",
      sorted(_dp51.resolve_used_update_types()) == ["callback_query", "message"],
      _dp51.resolve_used_update_types())

# WASM-солвер держит свой Store; если он доживёт до выключения питона,
# ── 60. Что нашли злые тестировщики ────────────────────────────────
print("\n60. Находки тестировщиков закрыты проверками")

import asyncio as _aio
from tglight.dispatch import Command as _Cmd
from tglight.bot import Bot as _Bot

check("команда с пробелом впереди распознаётся",
      _Cmd("start").parse(" /start") is not None)
check("перенос строки впереди — тоже",
      _Cmd("help").parse("\n/help") is not None)
check("а текст с косой чертой внутри командой не становится",
      _Cmd("help").parse("купить 1/2 батона") is None)
check("регистр команде не мешает нарочно",
      _Cmd("help").parse("/HELP") is not None)
check("чужая команда всё равно чужая", _Cmd("help").parse("/report") is None)

class _ОтветСловарём(_Bot):
    """Прокси вместо Telegram: вместо списка прислал что попало."""
    def __init__(self, ответ):
        self.ответ = ответ
    async def _call(self, *a, **k):
        return self.ответ

async def _пачка(ответ):
    return await _ОтветСловарём(ответ).get_updates()

пустышка = _aio.new_event_loop().run_until_complete(_пачка({"ok": True}))
check("не список от getUpdates не превращается в пустышки",
      пустышка == [], пустышка)
битое = _aio.new_event_loop().run_until_complete(_пачка([
    {"update_id": 101, "message": {"chat": {}, "date": 0}},
    {"update_id": 102, "message": {"message_id": 1, "date": 0,
                                   "chat": {"id": 5, "type": "private"},
                                   "text": "живое"}},
]))
check("битое обновление не запирает очередь", len(битое) == 2, битое)
check("и номер у него сохранён, иначе offset не сдвинется",
      [u.update_id for u in битое] == [101, 102], [u.update_id for u in битое])
check("а соседнее целое обновление разобралось",
      битое[1].message is not None and битое[1].message.text == "живое")


print("\n" + "─" * 46)
print("прошло {}, упало {}".format(OK, FAIL))
sys.exit(1 if FAIL else 0)
