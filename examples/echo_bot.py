"""Самый маленький бот на tglight: отвечает на /start и повторяет текст.

Запуск:  TOKEN=123:abc python3 examples/echo_bot.py
"""
import asyncio
import os

from tglight import (Bot, CommandStart, DefaultBotProperties, Dispatcher, F,
                     InlineKeyboardButton, InlineKeyboardMarkup, MemoryStorage,
                     Message, ParseMode, Router)

router = Router()


@router.message(CommandStart())
async def start(msg: Message):
    кнопки = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="Нажми меня", callback_data="нажал"),
    ]])
    await msg.answer("Привет, <b>{}</b>!".format(msg.from_user.first_name),
                     reply_markup=кнопки)


@router.callback_query(F.data == "нажал")
async def нажатие(cb):
    # Отвечать на нажатие надо первым делом: пока ответа нет, у человека
    # на кнопке крутится часик.
    await cb.answer("Готово")
    await cb.message.edit_text("Кнопка нажата.")


@router.message(F.text)
async def эхо(msg: Message):
    await msg.answer(msg.text)


async def main():
    bot = Bot(os.environ["TOKEN"],
              default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dp = Dispatcher(storage=MemoryStorage())
    dp.include_router(router)
    try:
        await dp.start_polling(bot)
    finally:
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
