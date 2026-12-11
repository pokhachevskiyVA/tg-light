# tglight

Лёгкий слой Telegram Bot API для Python. Пишется как aiogram, а памяти ест
в четыре-пять раз меньше, потому что не тянет pydantic и aiohttp.

> *A lightweight Telegram Bot API layer for Python: aiogram-shaped API, ~4–5×
> less RSS, no pydantic, no aiohttp. Docs in Russian.*

**Единственная зависимость — `magic_filter` (0.1 МБ). Python 3.9+.**

---

## Зачем

`aiogram` при импорте строит pydantic-модели всех типов и всех методов Bot API.
Это ~70 МБ резидентной памяти **до первого сообщения**, и они никуда не
деваются: бот зовёт десяток методов из нескольких сотен, а платит за все.

На VDS с 2 ГБ, где живут несколько ботов, это видно сразу. Характерная
картина: в самой памяти 56 МБ, а в подкачке 548 МБ — туда ядро вытеснило
валидаторы, к которым после старта никто не обращается.

Замер на боевом сервере (один и тот же бот, один и тот же python 3.12,
одна и та же мерка, сценарий «импорт → работа → живой вызов в Telegram»):

| | aiogram 3.22 | tglight |
|---|---|---|
| RSS живого процесса | **108 МБ** | **37 МБ** |
| `MemoryCurrent` у systemd | 103 МБ | 24 МБ |
| модулей в `sys.modules` | 1007 | 236 |

Бот при этом ведёт себя **дословно так же**: 513 исходящих вызовов одного
и того же сценария прогнаны через оба слоя и сравнены по полным телам
запросов — расхождений ноль. Подробности в [ПРОВЕРКА.md](ПРОВЕРКА.md).

## Установка

Пакет маленький и без сборки — проще всего положить рядом:

```bash
git clone https://github.com/pokhachevskiyVA/tg-light
cp -r tg-light/tglight ваш_проект/
pip install magic-filter
```

Или как пакет:

```bash
pip install git+https://github.com/pokhachevskiyVA/tg-light
```

## Как выглядит

```python
from tglight import Bot, Dispatcher, Router, F, CommandStart, MemoryStorage

router = Router()

@router.message(CommandStart())
async def start(msg):
    await msg.answer("Привет!")

@router.message(F.text)
async def эхо(msg):
    await msg.answer(msg.text)

bot = Bot(TOKEN)
dp = Dispatcher(storage=MemoryStorage())
dp.include_router(router)
await dp.start_polling(bot)
```

Это то же самое, что вы бы написали на aiogram. Рабочий пример —
[`examples/echo_bot.py`](examples/echo_bot.py).

**Переход с aiogram стоит строки импорта.** В боте, из которого слой вырос,
менялись только они; бизнес-логика, тексты, раскладка кнопок и строки
`callback_data` не трогались вообще.

```diff
-from aiogram import Bot, Dispatcher, F, Router
-from aiogram.filters import Command, CommandStart
-from aiogram.fsm.context import FSMContext
-from aiogram.types import Message, InlineKeyboardMarkup
+from tglight import (Bot, Dispatcher, F, Router, Command, CommandStart,
+                     FSMContext, Message, InlineKeyboardMarkup)
```

---

# Что есть и чего нет

**Читайте этот раздел до того, как начнёте переезжать.** Слой покрывает
обычного «кнопочного» бота целиком и намеренно не покрывает всё остальное.

## Есть

| | |
|---|---|
| **Методы Bot API (11)** | `getUpdates`, `sendMessage`, `editMessageText`, `deleteMessage`, `answerCallbackQuery`, `sendPhoto`, `sendMediaGroup`, `getMe`, `setMyCommands`, `setMyDescription`, `setMyShortDescription` |
| **Типы** | `Update`, `Message`, `CallbackQuery`, `User`, `Chat`, `PhotoSize`, `InlineKeyboardMarkup`/`Button`, `ReplyKeyboardMarkup`/`KeyboardButton`, `ReplyKeyboardRemove`, `InputMediaPhoto`, `BotCommand` |
| **Методы сообщения** | `msg.answer()`, `msg.answer_photo()`, `msg.edit_text()`, `msg.delete()`, `msg.content_type`, `cb.answer()` |
| **Маршрутизация** | `Router`, `Dispatcher`, `include_router(s)`, вложенность, «выигрывает первый подошедший», `UNHANDLED` |
| **Фильтры** | весь `magic_filter` (`F.text`, `F.data`, `F.photo`, `.func()`, `&`, `\|`, `~`), `Command`, `CommandStart`, `StateFilter`, свои функции и классы |
| **Middleware** | внешние (`outer_middleware`) и внутренние (`middleware`), на роутере и на диспетчере |
| **Состояния (FSM)** | `State`, `StatesGroup`, `FSMContext`, `MemoryStorage`, `StorageKey` |
| **Подстановка аргументов** | обработчик получает `state`, `bot` и прочее по именам параметров, как в aiogram |
| **Длинный опрос** | `start_polling()`: `offset`, автоматический `allowed_updates` по вашим обработчикам, отступление при сбоях, 409, 429 с `retry_after`, мягкая остановка |
| **Ошибки** | `TelegramBadRequest`, `TelegramRetryAfter`, `TelegramForbiddenError`, `TelegramUnauthorizedError`, `TelegramNotFound`, `TelegramConflictError`, `TelegramServerError`, `TelegramNetworkError` — с дословным описанием от Telegram |
| **`parse_mode` по умолчанию** | `DefaultBotProperties(parse_mode=...)` — подставляется в `text`, **в `caption` у фото и в каждый элемент альбома** |
| **HTTP-клиент** | `tglight.net`: пул keep-alive, таймауты, безопасные повторы. Наружу смотрит фасадом в форме aiohttp (`ClientSession`, `ClientTimeout`), так что им можно заменить aiohttp и в остальном коде проекта |

## Нет

| чего нет | что делать |
|---|---|
| **Загрузки файлов (multipart, `InputFile`)** | фото отправляется только по `file_id` или URL. Это **главный пробел**: multipart-кодировщик придётся писать самому |
| **Скачивания файлов (`getFile`, `download`)** | и приём документов тоже придётся дописать — см. ниже |
| **`sendDocument`, `sendVideo`, `sendAudio`, `sendVoice`, `sendSticker`, `sendLocation`, `sendPoll`, `sendDice`** и ещё ~200 методов | добавляются одной строкой, если без файла — см. «Чего нет, но берётся за минуту» |
| **`editMessageCaption`, `editMessageMedia`, `editMessageReplyMarkup`** | так же, одной строкой |
| **Вебхуков** | только длинный опрос. Вебхук — это HTTP-сервер, его тут нет совсем |
| **Инлайн-режима** (`inline_query`) | не разбирается |
| **Платежей, Telegram Stars, Web Apps, игр** | нет |
| **Администрирования групп и каналов** (бан, права, закрепление, приглашения) | нет |
| **Реакций, тем форума, бизнес-аккаунтов** | нет |
| **Разбора `entities`** | поле доходит сырым словарём, в объекты не разворачивается |
| **Хранилища состояний кроме памяти** | `MemoryStorage` и всё. Redis/Mongo — писать самому (интерфейс в четыре метода) |
| **`CallbackData`-фабрик, сцен, i18n, встроенного троттлинга** | нет. `callback_data` собирается строками |
| **Автоматического подчинения flood-control** | при 429 слой поднимает `TelegramRetryAfter` с `retry_after`; внутри опроса это обрабатывается, при обычной отправке решаете вы |
| **Типов вроде `ReplyParameters`, `LinkPreviewOptions`** | `disable_web_page_preview=True` поддержан и превращается в `link_preview_options`; остального нет |

## Чего нет, но берётся за минуту

Любой метод Bot API, которому **не нужна загрузка файла**, уже работает —
просто у него нет удобной обёртки:

```python
await bot.session.request("sendDocument", {
    "chat_id": 123, "document": "BQACAgIAAx...",   # file_id или URL
    "caption": "отчёт",
})
```

Ответ разбирается, ошибки поднимаются как положено. Обёртка добавляется
в `tglight/bot.py` пятью строками по образцу соседних.

**А вот чего так не сделать — отправить файл с диска и скачать присланный.**
Для этого нужны две вещи, которых в слое нет:

1. **Кодировщик `multipart/form-data`** и потоковая отдача тела из файла.
   Класть 20 МБ целиком в память — ровно то, с чем мы тут боремся.
2. **Скачивание**: `getFile` даёт `file_path`, дальше качать с
   `https://api.telegram.org/file/bot<TOKEN>/<file_path>` и писать
   порциями на диск. Сейчас `tglight.net` читает тело **целиком в память**
   (`_read_body` возвращает `bytes`) — для больших файлов нужен вариант
   с записью порциями.

Если это вам нужно — считайте, что слой закрывает процентов восемьдесят
работы, а оставшееся надо писать. Присылайте PR, приму.

---

## Тесты

```bash
python3 tests/test_tglight.py
```

224 проверки, без сети и без токена (кроме одного раздела, который поднимает
настоящий HTTP-сервер на петле). Проходит на 3.9 и 3.12.

Важное про их происхождение: проверки писались **пока aiogram был ещё
установлен**, и ожидаемые значения снимались с него, а не придумывались.
Поэтому они доказывают не «код делает, что задумано», а «код делает ровно
то же, что делала прежняя библиотека». Если будете дописывать методы —
делайте так же, это единственный надёжный способ.

## Грабли, за которые заплачено

Пять мест, где легко ошибиться. Четыре из пяти **не ловятся тестами бота**:
они не роняют ничего, а тихо портят то, что видит человек.

1. **`parse_mode` из умолчаний нужен не только в `text`.** Он же идёт
   в `caption` у `sendPhoto` и **в каждый элемент `sendMediaGroup`**.
   Забыли — у фотографий поехала разметка, а тесты зелёные.
2. **`socket.shutdown(SHUT_RDWR)` не будит поток, уже висящий в `recv`** —
   ни на Linux, ни на macOS. Из-за этого остановка бота занимала 50 секунд.
   Правильно — держать чтение в потоке-демоне: процесс уходит сразу.
   (Побочно исчезает импорт `concurrent.futures`, это ещё ~5 МБ.)
3. **Повторять запрос после того, как ответ начался, нельзя.** Сервер его
   уже получил и, скорее всего, исполнил: сообщение уйдёт дважды.
   Повтор допустим, только когда запрос точно не уехал.
4. **Ответ `getUpdates` нельзя перебирать, не проверив, что это список.**
   Прокси на 502 отдаёт HTML, заглушка — словарь; из ключей вышли бы
   пустышки, `offset` уехал бы на единицу и застрял навсегда.
5. **Одно непонятное обновление не должно запирать очередь.** Если разбор
   упал — пропускаем пустышкой, но **с сохранённым номером**, иначе
   `offset` не сдвинется и тот же кусок придёт снова.

И общий вывод, который дороже всех пяти: **зелёных тестов мало.** Три
настоящих дефекта в этом коде нашли живые тестировщики, а не проверки
и не ревью.

## Совместимость

- Python **3.9+**. Проверено на 3.9.6 (macOS) и 3.12.3 (Debian).
  Ни `match`, ни `X | Y` в аннотациях времени выполнения — специально,
  чтобы шло и там, и там.
- Имена снаружи повторяют aiogram 3.x. Полной совместимости нет и не
  планируется: совпадает то, чем пользуется обычный бот.

## Откуда это

Выделено из домашнего бота «Домовой» (списки дел, покупки, уборка на
двоих). Там слой работает в проде. Всего 2058 строк, из них 447 — HTTP.

## Лицензия

MIT. Берите, правьте, продавайте — делайте что хотите.
