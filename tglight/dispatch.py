"""Диспетчер: фильтры, состояния и длинный опрос.

Устроено так же, как в прежней библиотеке, потому что от этого зависит поведение
сотни обработчиков:

* выигрывает **первый подошедший** обработчик, порядок регистрации — это
  порядок в файле;
* внешняя прослойка (`outer_middleware`) срабатывает один раз на событие,
  до фильтров, и даже если ни один обработчик не подошёл;
* в обработчик передаются только те именованные параметры, которые он
  объявил (`state`), — остальное не навязываем.

Фильтры `F` остались от `magic_filter`: пакет весит 0.1 МБ и ничего
лишнего при импорте не строит.
"""
from __future__ import annotations

import asyncio
import inspect
import logging
import time
from typing import Any, Callable, Dict, List, Optional, Sequence, Set, Tuple

from magic_filter import F, MagicFilter

from . import errors
from .types import CallbackQuery, Message, Update

log = logging.getLogger("domovoy.tg")

__all__ = ["F", "Router", "Dispatcher", "Command", "CommandObject",
           "CommandStart", "StateFilter", "State", "StatesGroup",
           "FSMContext", "MemoryStorage", "StorageKey", "UNHANDLED"]

POLL_TIMEOUT = 30          # сколько Telegram держит пустой getUpdates
POLL_MAX_PAUSE = 30.0      # потолок отступления при сбоях сети
CONFLICT_PAUSE = 5.0       # 409: тем же токеном опрашивает кто-то ещё
SHUTDOWN_GRACE = 5.0       # сколько ждём обработчики при остановке
IDLE_GUARD = 1.0           # защита от горячей петли на мгновенных ответах


class _Unhandled:
    """Метка «ни один обработчик не взялся». Отличается от None."""

    __slots__ = ()

    def __repr__(self) -> str:
        return "UNHANDLED"

    def __bool__(self) -> bool:
        return False


UNHANDLED = _Unhandled()


# ── состояния ───────────────────────────────────────────────────────
class State:
    """Одно состояние разговора. Имя получает от класса-группы."""

    __slots__ = ("_name", "_group")

    def __init__(self, state: Optional[str] = None,
                 group_name: Optional[str] = None) -> None:
        self._name = state
        self._group = group_name

    def __set_name__(self, owner: type, name: str) -> None:
        # Срабатывает при создании класса-группы: ловим и имя, и группу,
        # метакласс для этого не нужен.
        if self._name is None:
            self._name = name
        if self._group is None:
            self._group = owner.__name__

    @property
    def state(self) -> Optional[str]:
        if self._name == "*":
            return "*"
        if self._group is None:
            return self._name
        return "{}:{}".format(self._group, self._name)

    @property
    def group_name(self) -> Optional[str]:
        return self._group

    def __call__(self, event: Any = None, raw_state: Any = None) -> bool:
        return self.state == "*" or raw_state == self.state

    def __str__(self) -> str:
        return "<State {}>".format(self.state)

    __repr__ = __str__


class StatesGroup:
    """Набор состояний. Имена проставляются сами, через `__set_name__`."""

    @classmethod
    def all_states(cls) -> List[State]:
        out: List[State] = []
        for klass in reversed(cls.__mro__):
            for value in vars(klass).values():
                if isinstance(value, State) and value not in out:
                    out.append(value)
        return out

    @classmethod
    def states_names(cls) -> List[Optional[str]]:
        return [s.state for s in cls.all_states()]


class StateFilter:
    """Фильтр по состоянию: принимает State, строку, None или группу."""

    __slots__ = ("_wanted",)

    def __init__(self, *states: Any) -> None:
        self._wanted = states

    def __call__(self, event: Any = None, raw_state: Any = None) -> bool:
        for want in self._wanted:
            if want is None and raw_state is None:
                return True
            if isinstance(want, State) and want(event, raw_state):
                return True
            if isinstance(want, str) and (want == "*" or want == raw_state):
                return True
            if isinstance(want, type) and issubclass(want, StatesGroup) \
                    and raw_state in want.states_names():
                return True
        return False


class StorageKey:
    """Чей это разговор: бот, чат, человек."""

    __slots__ = ("bot_id", "chat_id", "user_id")

    def __init__(self, bot_id: int, chat_id: Any, user_id: Any) -> None:
        self.bot_id = bot_id
        self.chat_id = chat_id
        self.user_id = user_id

    def _tuple(self) -> Tuple[Any, Any, Any]:
        return (self.bot_id, self.chat_id, self.user_id)

    def __hash__(self) -> int:
        return hash(self._tuple())

    def __eq__(self, other: Any) -> bool:
        return isinstance(other, StorageKey) and self._tuple() == other._tuple()

    def __repr__(self) -> str:
        return "StorageKey{}".format(self._tuple())


class MemoryStorage:
    """Состояния живут в памяти процесса — как и было раньше."""

    def __init__(self) -> None:
        self._state: Dict[StorageKey, Optional[str]] = {}
        self._data: Dict[StorageKey, Dict[str, Any]] = {}

    async def set_state(self, key: StorageKey, state: Any = None) -> None:
        if state is None:
            self._state.pop(key, None)
        else:
            self._state[key] = state.state if isinstance(state, State) else str(state)

    async def get_state(self, key: StorageKey) -> Optional[str]:
        return self._state.get(key)

    async def set_data(self, key: StorageKey, data: Dict[str, Any]) -> None:
        if data:
            self._data[key] = dict(data)
        else:
            self._data.pop(key, None)

    async def get_data(self, key: StorageKey) -> Dict[str, Any]:
        # Копия верхнего уровня: обработчики правят полученный словарь и
        # кладут обратно через set_data. Вложенные списки и словари при
        # этом общие — как и было раньше; в данных состояния у нас лежат
        # только числа, строки и плоские списки.
        return dict(self._data.get(key) or {})

    async def update_data(self, key: StorageKey,
                          data: Dict[str, Any]) -> Dict[str, Any]:
        merged = await self.get_data(key)
        merged.update(data)
        await self.set_data(key, merged)
        return merged

    async def close(self) -> None:
        self._state.clear()
        self._data.clear()


class FSMContext:
    """Состояние и данные одного разговора."""

    __slots__ = ("storage", "key")

    def __init__(self, storage: MemoryStorage, key: StorageKey) -> None:
        self.storage = storage
        self.key = key

    async def set_state(self, state: Any = None) -> None:
        await self.storage.set_state(self.key, state)

    async def get_state(self) -> Optional[str]:
        return await self.storage.get_state(self.key)

    async def set_data(self, data: Dict[str, Any]) -> None:
        await self.storage.set_data(self.key, data)

    async def get_data(self) -> Dict[str, Any]:
        return await self.storage.get_data(self.key)

    async def update_data(self, data: Optional[Dict[str, Any]] = None,
                          **kwargs: Any) -> Dict[str, Any]:
        merged = dict(data or {})
        merged.update(kwargs)
        return await self.storage.update_data(self.key, merged)

    async def clear(self) -> None:
        await self.set_state(None)
        await self.set_data({})


# ── команды ─────────────────────────────────────────────────────────
class CommandObject:
    __slots__ = ("prefix", "command", "mention", "args")

    def __init__(self, prefix: str = "/", command: str = "",
                 mention: Optional[str] = None,
                 args: Optional[str] = None) -> None:
        self.prefix = prefix
        self.command = command
        self.mention = mention
        self.args = args

    @property
    def text(self) -> str:
        out = self.prefix + self.command
        if self.mention:
            out += "@" + self.mention
        if self.args:
            out += " " + self.args
        return out

    def __repr__(self) -> str:
        return "CommandObject({!r})".format(self.text)


class Command:
    """`/help`, `/report` и прочие.

    Упоминание (`/help@кто-то`) сверяется с именем самого бота, если оно
    уже известно: в общем чате рядом могут жить чужие боты, и чужая
    команда — не наша. Пока имя не узнано, принимаем любое упоминание.
    """

    __slots__ = ("commands", "prefix", "ignore_case")

    def __init__(self, *commands: Any, prefix: str = "/",
                 ignore_case: bool = True) -> None:
        names: List[str] = []
        for item in commands:
            if isinstance(item, (list, tuple, set, frozenset)):
                names.extend(str(x) for x in item)
            else:
                names.append(str(item))
        # Расхождение с aiogram нарочное: там по умолчанию регистр важен,
        # и «/Help» уходил в свободный текст — то есть заводил дело
        # с названием «/Help». Команд у бота пять, спутать их не с чем.
        self.ignore_case = ignore_case
        self.commands = [n.lower() if ignore_case else n for n in names]
        self.prefix = prefix

    def parse(self, text: Optional[str]) -> Optional[CommandObject]:
        if not text:
            return None
        # Пробел перед командой: клиенты Telegram его срезают, но команду
        # могут и вставить из буфера вместе с ним. aiogram такое принимал,
        # и терять команду на пустом месте незачем.
        text = text.lstrip()
        if not text or text[0] not in self.prefix:
            return None
        # Режем по любому пробельному, а не только по пробелу: человек
        # вполне может набрать «/report» и Shift+Enter.
        parts = text.split(None, 1)
        if not parts:
            return None
        name, _, mention = parts[0][1:].partition("@")
        args = parts[1] if len(parts) > 1 else ""
        if not name:
            return None
        if (name.lower() if self.ignore_case else name) not in self.commands:
            return None
        return CommandObject(prefix=text[0], command=name,
                             mention=mention or None,
                             args=args.strip() or None)

    def __call__(self, event: Any = None, **kw: Any) -> Any:
        text = getattr(event, "text", None) or getattr(event, "caption", None)
        found = self.parse(text)
        if found is None:
            return False
        if found.mention is not None:
            # В группе рядом могут жить другие боты. Имя своё бот узнаёт
            # при старте (getMe); пока не узнал — принимаем любое, иначе
            # команда не сработает вовсе.
            mine = getattr(getattr(event, "bot", None), "username", None)
            if mine and found.mention.lower() != mine.lower():
                return False
        return {"command": found}


class CommandStart(Command):
    """`/start`, с кодовым словом или без."""

    def __init__(self, deep_link: bool = False, **kw: Any) -> None:
        super().__init__("start", **kw)


# ── обработчики и фильтры ───────────────────────────────────────────
def _accepted(callback: Callable) -> Tuple[Set[str], bool]:
    """Какие именованные параметры обработчик готов принять."""
    try:
        params = list(inspect.signature(callback).parameters.values())
    except (TypeError, ValueError):
        return set(), False
    names: Set[str] = set()
    takes_all = False
    for p in params[1:]:          # первый параметр — само событие
        if p.kind == p.VAR_KEYWORD:
            takes_all = True
        elif p.kind in (p.POSITIONAL_OR_KEYWORD, p.KEYWORD_ONLY):
            names.add(p.name)
    return names, takes_all


class HandlerObject:
    __slots__ = ("callback", "filters", "names", "takes_all")

    def __init__(self, callback: Callable, filters: Sequence[Any]) -> None:
        self.callback = callback
        self.filters = tuple(filters)
        self.names, self.takes_all = _accepted(callback)

    def __repr__(self) -> str:
        return "<handler {}>".format(getattr(self.callback, "__name__", "?"))


async def _run_filter(flt: Any, event: Any, data: Dict[str, Any]) -> Any:
    """Один фильтр. Возвращает то же, что вернул он сам."""
    if isinstance(flt, MagicFilter):
        return flt.resolve(event)
    if isinstance(flt, State):
        return flt(event, data.get("raw_state"))
    if isinstance(flt, type) and issubclass(flt, StatesGroup):
        return data.get("raw_state") in flt.states_names()
    if isinstance(flt, StateFilter):
        return flt(event, data.get("raw_state"))
    if callable(flt):
        result = flt(event)
        if inspect.isawaitable(result):
            result = await result
        return result
    return bool(flt)


async def _check(handler: HandlerObject, event: Any,
                 data: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Подошёл ли обработчик.

    None — нет. Словарь — да; в нём то, что фильтры просили добавить
    в данные обработчика (пустой словарь — значит, добавлять нечего).
    Фильтр, вернувший ложное значение, считается непрошедшим.
    """
    extra: Dict[str, Any] = {}
    for flt in handler.filters:
        result = await _run_filter(flt, event, data)
        if not result:
            return None
        if isinstance(result, dict):
            extra.update(result)
    return extra


class EventObserver:
    """Обработчики одного типа событий у одного роутера."""

    __slots__ = ("event_name", "handlers", "outer_middlewares", "middlewares")

    def __init__(self, event_name: str) -> None:
        self.event_name = event_name
        self.handlers: List[HandlerObject] = []
        self.outer_middlewares: List[Callable] = []
        self.middlewares: List[Callable] = []

    def register(self, callback: Callable, *filters: Any) -> Callable:
        self.handlers.append(HandlerObject(callback, filters))
        return callback

    def __call__(self, *filters: Any) -> Callable:
        def decorator(callback: Callable) -> Callable:
            self.register(callback, *filters)
            return callback
        return decorator

    def outer_middleware(self, middleware: Optional[Callable] = None) -> Callable:
        if middleware is None:
            def decorator(func: Callable) -> Callable:
                self.outer_middlewares.append(func)
                return func
            return decorator
        self.outer_middlewares.append(middleware)
        return middleware

    def middleware(self, middleware: Optional[Callable] = None) -> Callable:
        if middleware is None:
            def decorator(func: Callable) -> Callable:
                self.middlewares.append(func)
                return func
            return decorator
        self.middlewares.append(middleware)
        return middleware

    async def trigger(self, event: Any, data: Dict[str, Any]) -> Any:
        for handler in self.handlers:
            extra = await _check(handler, event, data)
            if extra is None:
                continue
            full = dict(data)
            full.update(extra)
            call = _chain(handler, self.middlewares)
            return await call(event, full)
        return UNHANDLED


def _chain(handler: HandlerObject, middlewares: Sequence[Callable]) -> Callable:
    """Обработчик, обёрнутый внутренними прослойками.

    У Домового их нет, но подпись та же, что у внешних: (handler, event, data).
    """

    async def call(event: Any, data: Dict[str, Any]) -> Any:
        kwargs = data if handler.takes_all else {
            k: data[k] for k in handler.names if k in data}
        return await handler.callback(event, **kwargs)

    wrapped = call
    for middleware in reversed(middlewares):
        wrapped = _wrap_outer(middleware, wrapped)
    return wrapped


def _wrap_outer(middleware: Callable, nxt: Callable) -> Callable:
    async def wrapped(event: Any, data: Dict[str, Any]) -> Any:
        return await middleware(nxt, event, data)
    return wrapped


class Router:
    """Ветка обработчиков. У Домового она одна, но вложенность поддержана."""

    EVENTS = ("message", "edited_message", "callback_query")

    def __init__(self, name: Optional[str] = None) -> None:
        self.name = name or hex(id(self))
        self.parent_router: Optional["Router"] = None
        self.sub_routers: List["Router"] = []
        self.observers: Dict[str, EventObserver] = {
            event: EventObserver(event) for event in self.EVENTS}
        self.message = self.observers["message"]
        self.edited_message = self.observers["edited_message"]
        self.callback_query = self.observers["callback_query"]

    def include_router(self, router: "Router") -> "Router":
        if not isinstance(router, Router):
            raise TypeError("включать можно только Router")
        if router is self:
            raise RuntimeError("роутер не может включать сам себя")
        if router.parent_router is not None:
            raise RuntimeError("роутер уже включён в другой")
        parent = self
        while parent is not None:
            if parent is router:
                raise RuntimeError("круг из роутеров")
            parent = parent.parent_router
        router.parent_router = self
        self.sub_routers.append(router)
        return router

    def include_routers(self, *routers: "Router") -> None:
        for router in routers:
            self.include_router(router)

    def __repr__(self) -> str:
        return "<Router {}>".format(self.name)


def _state_key(bot: Any, event: Any) -> StorageKey:
    """Ключ разговора: чат и человек — ровно так же, как было раньше.

    У нажатия чат берётся из сообщения, под которым оно случилось, — там же,
    где его видит человек. Если сообщение недоступно (слишком старое),
    остаётся личка.
    """
    chat_id = None
    user_id = None
    user = getattr(event, "from_user", None)
    if user is not None:
        user_id = user.id
    if isinstance(event, Message):
        if event.chat is not None:
            chat_id = event.chat.id
    elif isinstance(event, CallbackQuery):
        msg = event.message
        if msg is not None and msg.chat is not None:
            chat_id = msg.chat.id
    if chat_id is None:
        chat_id = user_id
    if user_id is None:
        user_id = chat_id
    return StorageKey(getattr(bot, "id", 0), chat_id, user_id)


class Dispatcher(Router):
    """Корень дерева роутеров плюс длинный опрос."""

    def __init__(self, storage: Optional[MemoryStorage] = None,
                 name: str = "dispatcher", **workflow_data: Any) -> None:
        super().__init__(name=name)
        self.storage = storage if storage is not None else MemoryStorage()
        self.workflow_data = workflow_data

    # ── разбор одного обновления ────────────────────────────────────
    async def feed_update(self, bot: Any, update: Any, **kwargs: Any) -> Any:
        if isinstance(update, dict):
            update = Update.from_dict(update, bot)
        _bind(bot, update)
        name, event = update.event()
        if event is None:
            return UNHANDLED
        state = FSMContext(self.storage, _state_key(bot, event))
        data: Dict[str, Any] = {
            "bot": bot, "dispatcher": self, "event_update": update,
            "event_router": self, "state": state, "fsm_storage": self.storage,
            "raw_state": await state.get_state(),
        }
        data.update(self.workflow_data)
        data.update(kwargs)
        return await self._propagate(self, name, event, data)

    async def _propagate(self, router: Router, name: str, event: Any,
                         data: Dict[str, Any]) -> Any:
        observer = router.observers.get(name)

        async def run(ev: Any, d: Dict[str, Any]) -> Any:
            d["event_router"] = router
            if observer is not None:
                result = await observer.trigger(ev, d)
                if result is not UNHANDLED:
                    return result
            for sub in router.sub_routers:
                result = await self._propagate(sub, name, ev, d)
                if result is not UNHANDLED:
                    return result
            return UNHANDLED

        call = run
        if observer is not None:
            for middleware in reversed(observer.outer_middlewares):
                call = _wrap_outer(middleware, call)
        return await call(event, data)

    # ── какие типы обновлений нам вообще нужны ──────────────────────
    def resolve_used_update_types(self) -> List[str]:
        found: List[str] = []

        def walk(router: Router) -> None:
            for name, observer in router.observers.items():
                if observer.handlers and name not in found:
                    found.append(name)
            for sub in router.sub_routers:
                walk(sub)

        walk(self)
        return found

    # ── длинный опрос ───────────────────────────────────────────────
    async def start_polling(self, bot: Any,
                            allowed_updates: Optional[Sequence[str]] = None,
                            polling_timeout: int = POLL_TIMEOUT,
                            handle_as_tasks: bool = True) -> None:
        """Крутится, пока задачу не отменят.

        Что здесь важнее красоты:

        * `offset` двигается только по настоящему ответу Telegram. Любой
          сбой — и мы просим тот же кусок заново, ничего не теряя.
        * 409 (тем же токеном опрашивает кто-то ещё), 429 с `retry_after`,
          обрыв связи и пятисотки не роняют бота, а разводят попытки.
        * Каждое обновление обрабатывается своей задачей: долгий разбор
          текста у одного жильца не замораживает второго.
        """
        offset: Optional[int] = None
        pause = 0.0
        running: Set[Any] = set()
        stop_grace = SHUTDOWN_GRACE
        if allowed_updates is None:
            allowed_updates = self.resolve_used_update_types()
        log.info("длинный опрос запущен, слушаю %s", ", ".join(allowed_updates))
        try:
            while True:
                if pause:
                    await asyncio.sleep(pause)
                started = time.monotonic()
                try:
                    updates = await bot.get_updates(
                        offset=offset, timeout=polling_timeout,
                        allowed_updates=allowed_updates)
                except asyncio.CancelledError:
                    raise
                except errors.TelegramRetryAfter as exc:
                    pause = max(1.0, float(exc.retry_after))
                    log.warning("Telegram просит подождать %s с", pause)
                    continue
                except errors.TelegramConflictError as exc:
                    # Второй экземпляр бота с тем же токеном. Сам не пройдёт,
                    # но и падать нельзя: старый процесс может ещё догорать.
                    pause = min(max(pause * 2, CONFLICT_PAUSE), POLL_MAX_PAUSE)
                    log.warning("тем же токеном опрашивает кто-то ещё: %s", exc)
                    continue
                except errors.TelegramUnauthorizedError as exc:
                    log.error("Telegram не принял токен: %s", exc)
                    raise
                except errors.TelegramAPIError as exc:
                    pause = min(max(pause * 2, 1.0), POLL_MAX_PAUSE)
                    log.warning("опрос не удался (%s), повтор через %s с",
                                exc, pause)
                    continue
                except Exception as exc:     # не роняем бота из-за неожиданного
                    pause = min(max(pause * 2, 1.0), POLL_MAX_PAUSE)
                    log.exception("опрос сорвался (%s), повтор через %s с",
                                  exc, pause)
                    continue
                pause = 0.0
                if not updates:
                    # Telegram держит пустой ответ весь timeout. Если ответ
                    # прилетел мгновенно и пустой — на пути что-то не то
                    # (например, прокси), и крутиться без передышки нельзя.
                    if polling_timeout and time.monotonic() - started < 1.0:
                        pause = IDLE_GUARD
                    continue
                # Подтверждаем весь кусок сразу: следующий getUpdates с этим
                # offset — и Telegram больше его не пришлёт.
                offset = max(u.update_id for u in updates) + 1
                for update in updates:
                    if handle_as_tasks:
                        task = asyncio.ensure_future(self._handle(bot, update))
                        running.add(task)
                        task.add_done_callback(running.discard)
                    else:
                        await self._handle(bot, update)
        finally:
            # Обновления этого куска уже подтверждены перед Telegram:
            # если сейчас всё оборвать, человек не получит ответа на то,
            # что уже записано в базу. Даём обработчикам доработать.
            if running:
                try:
                    await asyncio.wait(list(running), timeout=stop_grace)
                except asyncio.CancelledError:
                    pass
                except Exception:
                    log.exception("не дождался обработчиков при остановке")
            for task in list(running):
                task.cancel()

    async def _handle(self, bot: Any, update: Update) -> None:
        try:
            await self.feed_update(bot, update)
        except asyncio.CancelledError:
            raise
        except Exception:
            # Одно кривое обновление не должно уносить опрос целиком.
            log.exception("обновление %s не обработано", update.update_id)


def _bind(bot: Any, update: Update) -> None:
    """Привязать бота к объектам: без него `message.answer` отвечать нечем."""
    for msg in (update.message, update.edited_message):
        if msg is not None:
            msg.bot = bot
    cb = update.callback_query
    if cb is not None:
        cb.bot = bot
        if cb.message is not None:
            cb.message.bot = bot
