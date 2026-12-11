"""Маленький HTTP-клиент на стандартной библиотеке.

Зачем свой, а не готовый асинхронный клиент: тот стоил 10 МБ резидентной
памяти, а бот делает
десяток запросов в день. Здесь то же самое умеет `http.client`: блокирующий
вызов уезжает в поток через `asyncio.to_thread`, петля событий не замирает.

Соединения живут в пуле с keep-alive — заново пожимать руки TLS на каждое
сообщение дорого и по времени, и по трафику.

Фасад `ClientSession`/`ClientTimeout` намеренно повторяет тот кусочек
прежнего клиента, которым пользуются `app/ai.py` и `app/deepseek.py`:
так переход стоил им одной строки импорта.
"""
from __future__ import annotations

import asyncio
import http.client
import json as _json
import socket
import ssl
import threading
import time
from typing import Any, Dict, List, Optional, Set, Tuple
from urllib.parse import urlsplit

DEFAULT_TIMEOUT = 60.0
IDLE_PER_HOST = 4          # больше одного нужно: длинный опрос занимает своё
READ_CHUNK = 65536


class NetworkError(OSError):
    """До сервера не дошли: обрыв, таймаут, отказ TLS, мусор вместо ответа."""


# Подписи протухшего keep-alive: соединение закрылось до того, как сервер
# что-либо ответил. Только на них разрешён повтор запроса.
STALE = (http.client.RemoteDisconnected, http.client.BadStatusLine,
         ConnectionResetError, ConnectionAbortedError, BrokenPipeError)


def _wrap(exc: BaseException) -> NetworkError:
    if isinstance(exc, NetworkError):
        return exc
    return NetworkError("{}: {}".format(type(exc).__name__, exc))


_ssl_ctx = None
_ssl_lock = threading.Lock()


def _context() -> ssl.SSLContext:
    """Один контекст на процесс: его сборка читает хранилище сертификатов."""
    global _ssl_ctx
    with _ssl_lock:
        if _ssl_ctx is None:
            _ssl_ctx = ssl.create_default_context()
        return _ssl_ctx


class Response:
    """Ответ целиком: тело уже прочитано, сокет уже вернулся в пул."""

    __slots__ = ("status", "reason", "headers", "body")

    def __init__(self, status: int, reason: str,
                 headers: Dict[str, str], body: bytes) -> None:
        self.status = status
        self.reason = reason
        self.headers = headers
        self.body = body

    async def read(self) -> bytes:
        return self.body

    async def text(self, encoding: str = "utf-8") -> str:
        return self.body.decode(encoding, "replace")

    async def json(self) -> Any:
        try:
            return _json.loads(self.body.decode("utf-8"))
        except ValueError as exc:
            raise NetworkError("ответ не разобрать как JSON: {}".format(exc))

    @property
    def content(self) -> "_Lines":
        """Построчный разбор тела — как `resp.content` у прежнего клиента."""
        return _Lines(self.body)

    def __repr__(self) -> str:
        return "<Response {} {} байт>".format(self.status, len(self.body))


class _Lines:
    """Асинхронный проход по строкам тела, вместе с переводом строки."""

    __slots__ = ("_lines", "_i")

    def __init__(self, body: bytes) -> None:
        self._lines = body.splitlines(True)
        self._i = 0

    def __aiter__(self) -> "_Lines":
        return self

    async def __anext__(self) -> bytes:
        if self._i >= len(self._lines):
            raise StopAsyncIteration
        self._i += 1
        return self._lines[self._i - 1]


def _read_body(resp, deadline: Optional[float]) -> bytes:
    """Дочитать тело, следя за общим сроком и за обещанной длиной.

    Таймаут сокета отмеряет паузу между порциями, а не весь ответ: поток,
    который капает по байту, может тянуться бесконечно. Сторожим срок сами.

    Про длину: `read(amt)` при обрыве посреди тела молча отдаёт то, что
    успело прийти, и половина ответа выглядит как целый ответ. Сверяем
    сами с Content-Length.
    """
    chunks: List[bytes] = []
    while True:
        if deadline is not None and time.monotonic() > deadline:
            raise NetworkError("ответ не уложился в отведённое время")
        chunk = resp.read(READ_CHUNK)
        if not chunk:
            break
        chunks.append(chunk)
    data = b"".join(chunks)
    promised = resp.getheader("Content-Length")
    if promised is not None and resp.status not in (204, 304):
        try:
            want = int(promised)
        except (TypeError, ValueError):
            return data
        if len(data) != want:
            raise NetworkError(
                "ответ оборвался: {} байт из обещанных {}".format(len(data), want))
    return data


class Pool:
    """Пул keep-alive соединений, общий для потоков одного владельца."""

    def __init__(self, idle_per_host: int = IDLE_PER_HOST) -> None:
        self._idle: Dict[Tuple[str, str, int], List[Any]] = {}
        # Все созданные и ещё не закрытые — в том числе занятые прямо
        # сейчас. Нужны, чтобы close() разбудил поток длинного опроса.
        self._live: Set[Any] = set()
        self._lock = threading.Lock()
        self._idle_per_host = idle_per_host
        self._closed = False

    # ── сами соединения ──────────────────────────────────────────────
    def _new(self, key: Tuple[str, str, int], timeout: float):
        scheme, host, port = key
        if scheme == "https":
            conn = http.client.HTTPSConnection(host, port, timeout=timeout,
                                               context=_context())
        else:
            conn = http.client.HTTPConnection(host, port, timeout=timeout)
        with self._lock:
            self._live.add(conn)
        return conn

    def _drop(self, conn) -> None:
        """Закрыть насовсем и забыть."""
        with self._lock:
            self._live.discard(conn)
        _shut(conn)

    @staticmethod
    def _set_timeout(conn, deadline: float) -> None:
        """Остаток общего срока — на сокет, а не полный таймаут заново."""
        left = max(0.2, deadline - time.monotonic())
        conn.timeout = left
        if conn.sock is not None:
            try:
                conn.sock.settimeout(left)
            except OSError:
                pass

    def _take(self, key: Tuple[str, str, int], timeout: float,
              fresh: bool = False) -> Tuple[Any, bool]:
        conn = None
        if not fresh:
            with self._lock:
                idle = self._idle.get(key)
                conn = idle.pop() if idle else None
        if conn is None:
            return self._new(key, timeout), False
        try:
            conn.timeout = timeout
            if conn.sock is not None:
                conn.sock.settimeout(timeout)
        except OSError:
            # Сокет успели закрыть, пока он лежал в пуле. Это не повод
            # падать: берём новое соединение.
            self._drop(conn)
            return self._new(key, timeout), False
        return conn, True

    def _give_back(self, key: Tuple[str, str, int], conn) -> None:
        with self._lock:
            if self._closed:
                idle = None
            else:
                idle = self._idle.setdefault(key, [])
            if idle is not None and len(idle) < self._idle_per_host:
                idle.append(conn)
                return
        self._drop(conn)

    # ── запрос ───────────────────────────────────────────────────────
    def request_sync(self, method: str, url: str, body: Optional[bytes] = None,
                     headers: Optional[Dict[str, str]] = None,
                     timeout: Optional[float] = None) -> Response:
        try:
            parts = urlsplit(url)
            port = parts.port or (443 if (parts.scheme or "https") == "https" else 80)
        except ValueError as exc:
            raise NetworkError("не разобрать адрес: {}".format(exc))
        scheme = parts.scheme or "https"
        if scheme not in ("http", "https"):
            raise NetworkError("не умею схему {}".format(scheme))
        key = (scheme, parts.hostname or "", port)
        path = parts.path or "/"
        if parts.query:
            path += "?" + parts.query
        t = float(timeout if timeout is not None else DEFAULT_TIMEOUT)
        deadline = time.monotonic() + t

        head = {"Connection": "keep-alive", "Accept-Encoding": "identity"}
        if headers:
            head.update(headers)
        if body is not None:
            head["Content-Length"] = str(len(body))

        last: Optional[BaseException] = None
        for attempt in (1, 2):
            left = deadline - time.monotonic()
            if left <= 0:
                raise NetworkError("ответ не уложился в отведённое время")
            # Вторая попытка идёт только по свежему соединению: иначе из
            # пула можно вытащить ещё одно протухшее и повторить ошибку.
            conn, reused = self._take(key, left, fresh=(attempt == 2))
            try:
                conn.request(method, path, body=body, headers=head)
                self._set_timeout(conn, deadline)
                raw = conn.getresponse()
            except (http.client.HTTPException, OSError, ValueError) as exc:
                # Сюда попадаем, пока ответа ещё не было. Повтор разрешён
                # в двух случаях, и в обоих запрос точно не уехал:
                #   * соединение не встало вовсе (сокета нет) — отправлять
                #     было некуда, бывает при залпе одновременных запросов;
                #   * соединение взято из пула и оборвалось
                #     «по-керпэлайвовски»: сервер закрыл его молча, пока оно
                #     лежало без дела.
                # Таймаут ни в один из них не входит: ответ мог готовиться.
                nothing_sent = conn.sock is None
                self._drop(conn)
                last = exc
                if attempt == 1 and (nothing_sent
                                     or (reused and isinstance(exc, STALE))):
                    continue
                raise _wrap(exc)
            try:
                data = _read_body(raw, deadline)
            except (http.client.HTTPException, OSError, ValueError) as exc:
                # Ответ уже начался: сервер запрос получил и, скорее всего,
                # исполнил. Повторять нельзя — сообщение уйдёт дважды.
                self._drop(conn)
                raise _wrap(exc)
            if raw.will_close:
                self._drop(conn)
            else:
                self._give_back(key, conn)
            return Response(raw.status, raw.reason or "",
                            {k.lower(): v for k, v in raw.getheaders()}, data)
        raise NetworkError(str(last))      # сюда не попадаем, но пусть будет

    async def request(self, method: str, url: str, body: Optional[bytes] = None,
                      headers: Optional[Dict[str, str]] = None,
                      timeout: Optional[float] = None) -> Response:
        return await _in_thread(
            self.request_sync, method, url, body, headers, timeout)

    def close(self) -> None:
        """Закрыть всё, включая занятые: это и есть остановка.

        Разбудить того, кто уже висит в чтении, отсюда нельзя (см. `_shut`).
        Поэтому поток чтения сделан демоном: он досидит свой таймаут
        никому не мешая, а процесс уйдёт сразу.
        """
        with self._lock:
            self._closed = True
            self._idle = {}
            live, self._live = self._live, set()
        for conn in live:
            _shut(conn)


def _in_thread(fn, *args):
    """Выполнить блокирующий вызов в потоке-демоне.

    `asyncio.to_thread` берёт общий пул, а его потоки интерпретатор
    дожидается при выходе. Длинный опрос висит в чтении до пятидесяти
    секунд, и разбудить его извне нечем (см. `_shut`), — значит,
    остановка бота упиралась бы в эти полминуты на каждом перезапуске.
    Поток-демон такого права не имеет: процесс уходит сразу.
    """
    loop = asyncio.get_event_loop()
    fut = loop.create_future()

    def работа():
        try:
            out = fn(*args)
        except BaseException as exc:        # noqa: BLE001 — отдаём как есть
            loop.call_soon_threadsafe(_set_exc, fut, exc)
        else:
            loop.call_soon_threadsafe(_set_res, fut, out)

    threading.Thread(target=работа, daemon=True,
                     name="net-request").start()
    return fut


def _set_res(fut, value) -> None:
    if not fut.done():
        fut.set_result(value)


def _set_exc(fut, exc) -> None:
    if not fut.done():
        fut.set_exception(exc)


def _shut(conn) -> None:
    """Закрыть соединение и оборвать его для второй стороны.

    Разбудить поток, который УЖЕ висит в `recv`, этим нельзя: на Linux
    `shutdown` read-половины такого читателя не трогает (на macOS тоже —
    проверено прогоном, поток досиживал таймаут целиком). Закрыть сокет
    из чужого потока нельзя тем более: номер освободится и его тут же
    займёт новое соединение. Поэтому читатель — демон (см. `_in_thread`),
    а здесь мы просто отпускаем ресурсы и даём второй стороне FIN.
    """
    sock = getattr(conn, "sock", None)
    if sock is not None:
        try:
            sock.shutdown(socket.SHUT_RDWR)
        except OSError:        # уже закрыт или ещё не подключён
            pass
    try:
        conn.close()
    except Exception:          # закрываем на всякий случай, жалоб не ждём
        pass


# ── фасад в духе прежнего клиента ───────────────────────────────────
class ClientTimeout:
    """Только поле total — большего от нас не просили."""

    __slots__ = ("total",)

    def __init__(self, total: Optional[float] = None) -> None:
        self.total = total


class _Ctx:
    """`async with session.post(...) as resp` — как было раньше."""

    __slots__ = ("_session", "_method", "_url", "_json", "_headers", "_timeout")

    def __init__(self, session: "ClientSession", method: str, url: str,
                 json: Any, headers: Optional[Dict[str, str]],
                 timeout: Optional[float]) -> None:
        self._session = session
        self._method = method
        self._url = url
        self._json = json
        self._headers = headers
        self._timeout = timeout

    async def _run(self) -> Response:
        body = None
        headers = dict(self._headers or {})
        if self._json is not None:
            body = _json_dumps(self._json)
            headers.setdefault("Content-Type", "application/json")
        return await self._session.pool.request(
            self._method, self._url, body, headers,
            self._timeout if self._timeout is not None else self._session.timeout)

    def __await__(self):
        return self._run().__await__()

    async def __aenter__(self) -> Response:
        return await self._run()

    async def __aexit__(self, *exc) -> bool:
        return False


def _json_dumps(obj: Any) -> bytes:
    return _json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


class ClientSession:
    """Горстка соединений с общим сроком ответа."""

    __slots__ = ("pool", "timeout", "_headers")

    def __init__(self, timeout: Any = None,
                 headers: Optional[Dict[str, str]] = None) -> None:
        total = getattr(timeout, "total", timeout)
        self.timeout = float(total) if total else DEFAULT_TIMEOUT
        self.pool = Pool()
        self._headers = dict(headers or {})

    def post(self, url: str, json: Any = None,
             headers: Optional[Dict[str, str]] = None,
             timeout: Optional[float] = None) -> _Ctx:
        return _Ctx(self, "POST", url, json, self._merge(headers), timeout)

    def get(self, url: str, headers: Optional[Dict[str, str]] = None,
            timeout: Optional[float] = None) -> _Ctx:
        return _Ctx(self, "GET", url, None, self._merge(headers), timeout)

    def _merge(self, headers: Optional[Dict[str, str]]) -> Dict[str, str]:
        if not self._headers:
            return dict(headers or {})
        out = dict(self._headers)
        out.update(headers or {})
        return out

    async def close(self) -> None:
        self.pool.close()

    async def __aenter__(self) -> "ClientSession":
        return self

    async def __aexit__(self, *exc) -> bool:
        await self.close()
        return False
