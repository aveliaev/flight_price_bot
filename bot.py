"""Телеграм-бот: следит за ценами на авиабилеты (данные Aviasales).

Запуск: python bot.py
"""

import asyncio
import logging
from datetime import date, datetime

import aiohttp
from aiogram import Bot, Dispatcher, F, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (CallbackQuery, InlineKeyboardButton,
                           InlineKeyboardMarkup, KeyboardButton, Message,
                           ReplyKeyboardMarkup)

import db
from aviasales_api import find_city
from calendar_kb import build_calendar, shift_month
from checker import remember_shown, run_checker, tickets_in_budget
from config import CHECK_INTERVAL, TELEGRAM_BOT_TOKEN, require_tokens
from formatting import fmt_price, format_tickets, sub_line

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)

router = Router()


class AddSub(StatesGroup):
    origin = State()
    destination = State()
    date_from = State()
    date_to = State()
    budget = State()


class EditSub(StatesGroup):
    origin = State()
    destination = State()
    date_from = State()
    date_to = State()
    budget = State()


HELP_TEXT = (
    "Я слежу за ценами на авиабилеты (данные Aviasales) и присылаю уведомление, "
    "когда появляется билет в вашем диапазоне дат и не дороже вашего бюджета.\n\n"
    "Пользуйтесь кнопками внизу экрана или командами:\n"
    "/add — создать подписку на направление\n"
    "/list — мои подписки (там же кнопки изменения и удаления)\n"
    "/check — проверить цены прямо сейчас\n"
    "/cancel — прервать создание подписки\n\n"
    f"Цены проверяются автоматически каждые {CHECK_INTERVAL // 60} мин."
)

# Постоянные кнопки внизу экрана
BTN_ADD = "➕ Добавить подписку"
BTN_LIST = "📋 Мои подписки"
BTN_CHECK = "🔍 Проверить сейчас"
BTN_HELP = "❓ Помощь"

MAIN_KB = ReplyKeyboardMarkup(
    keyboard=[
        [KeyboardButton(text=BTN_ADD)],
        [KeyboardButton(text=BTN_LIST), KeyboardButton(text=BTN_CHECK)],
        [KeyboardButton(text=BTN_HELP)],
    ],
    resize_keyboard=True,
    is_persistent=True,
    input_field_placeholder="Выберите действие или введите команду",
)


def parse_user_date(text: str) -> date | None:
    for fmt in ("%d.%m.%Y", "%d.%m.%y", "%Y-%m-%d"):
        try:
            return datetime.strptime(text.strip(), fmt).date()
        except ValueError:
            continue
    return None


async def ask_date(target: Message, state: FSMContext, st: State,
                   title: str, min_date: date | None = None) -> None:
    """Ставит FSM-состояние и показывает календарь для выбора даты."""
    if min_date is None:
        min_date = date.today()
    await state.set_state(st)
    kb = build_calendar(min_date.year, min_date.month, min_date=min_date)
    await target.answer(
        f"{title}\nВыберите дату на календаре 👇 или введите вручную (ДД.ММ.ГГГГ):",
        reply_markup=kb,
    )


@router.message(CommandStart())
@router.message(Command("help"))
async def cmd_start(message: Message):
    await message.answer("Привет! 👋\n\n" + HELP_TEXT, reply_markup=MAIN_KB)


@router.message(Command("cancel"))
async def cmd_cancel(message: Message, state: FSMContext):
    await state.clear()
    await message.answer("Ок, отменил.", reply_markup=MAIN_KB)


# ---------- Кнопки главного экрана ----------
# Зарегистрированы до FSM-шагов, чтобы работали в любой момент.

@router.message(F.text == BTN_ADD)
async def btn_add(message: Message, state: FSMContext):
    await cmd_add(message, state)


@router.message(F.text == BTN_LIST)
async def btn_list(message: Message):
    await cmd_list(message)


@router.message(F.text == BTN_CHECK)
async def btn_check(message: Message):
    await cmd_check(message)


@router.message(F.text == BTN_HELP)
async def btn_help(message: Message):
    await message.answer(HELP_TEXT, reply_markup=MAIN_KB)


# ---------- Мастер создания подписки ----------

@router.message(Command("add"))
async def cmd_add(message: Message, state: FSMContext):
    await state.set_state(AddSub.origin)
    await message.answer("Откуда летим? Напишите город (например: Москва)")


@router.message(AddSub.origin, F.text)
async def step_origin(message: Message, state: FSMContext):
    async with aiohttp.ClientSession() as session:
        city = await find_city(session, message.text)
    if not city:
        await message.answer("Не нашёл такой город 🤔 Попробуйте ещё раз.")
        return
    await state.update_data(origin=city["code"], origin_name=city["name"])
    await state.set_state(AddSub.destination)
    await message.answer(f"Вылет из: <b>{city['name']}</b> ({city['code']})\n\nКуда летим?")


@router.message(AddSub.destination, F.text)
async def step_destination(message: Message, state: FSMContext):
    async with aiohttp.ClientSession() as session:
        city = await find_city(session, message.text)
    if not city:
        await message.answer("Не нашёл такой город 🤔 Попробуйте ещё раз.")
        return
    data = await state.get_data()
    if city["code"] == data["origin"]:
        await message.answer("Город назначения совпадает с городом вылета. Куда летим?")
        return
    await state.update_data(destination=city["code"], destination_name=city["name"])
    await message.answer(f"Летим в: <b>{city['name']}</b> ({city['code']})")
    await ask_date(message, state, AddSub.date_from, "С какой даты искать вылет?")


async def apply_add_date_from(target: Message, state: FSMContext, d: date) -> None:
    if d < date.today():
        await target.answer("Эта дата уже в прошлом 🙂 Выберите дату начиная с сегодняшней.")
        return
    await state.update_data(date_from=d.isoformat())
    await ask_date(target, state, AddSub.date_to, "По какую дату?", min_date=d)


async def apply_add_date_to(target: Message, state: FSMContext, d: date) -> None:
    data = await state.get_data()
    if d < date.fromisoformat(data["date_from"]):
        await target.answer("Конечная дата раньше начальной. Выберите дату ещё раз.")
        return
    await state.update_data(date_to=d.isoformat())
    await state.set_state(AddSub.budget)
    await target.answer("Максимальная цена билета в рублях? (например: 15000)")


@router.message(AddSub.date_from, F.text)
async def step_date_from(message: Message, state: FSMContext):
    d = parse_user_date(message.text)
    if not d:
        await message.answer("Не понял дату. Формат: ДД.ММ.ГГГГ, или выберите на календаре.")
        return
    await apply_add_date_from(message, state, d)


@router.message(AddSub.date_to, F.text)
async def step_date_to(message: Message, state: FSMContext):
    d = parse_user_date(message.text)
    if not d:
        await message.answer("Не понял дату. Формат: ДД.ММ.ГГГГ, или выберите на календаре.")
        return
    await apply_add_date_to(message, state, d)


@router.message(AddSub.budget, F.text)
async def step_budget(message: Message, state: FSMContext):
    try:
        budget = int(message.text.replace(" ", "").replace("₽", ""))
        if budget <= 0:
            raise ValueError
    except ValueError:
        await message.answer("Введите число, например: 15000")
        return

    data = await state.get_data()
    await state.clear()

    sub_id = await db.add_subscription(
        user_id=message.from_user.id,
        origin=data["origin"],
        origin_name=data["origin_name"],
        destination=data["destination"],
        destination_name=data["destination_name"],
        date_from=data["date_from"],
        date_to=data["date_to"],
        max_price=budget,
    )
    d_from = date.fromisoformat(data["date_from"]).strftime("%d.%m.%Y")
    d_to = date.fromisoformat(data["date_to"]).strftime("%d.%m.%Y")
    await message.answer(
        f"✅ Подписка #{sub_id} создана:\n"
        f"<b>{data['origin_name']} → {data['destination_name']}</b>\n"
        f"Вылет: {d_from} — {d_to}\n"
        f"Бюджет: до {fmt_price(budget)}\n\n"
        f"Проверю цены прямо сейчас…"
    )
    # Сразу показываем, что есть на данный момент
    await check_now_for_user(message, message.from_user.id, only_sub_id=sub_id)


# ---------- Список и удаление ----------

@router.message(Command("list"))
async def cmd_list(message: Message):
    subs = await db.list_subscriptions(message.from_user.id)
    if not subs:
        await message.answer("Подписок пока нет. Создайте первую: /add")
        return
    rows = []
    for s in subs:
        rows.append([InlineKeyboardButton(text=sub_line(s), callback_data="noop")])
        rows.append([
            InlineKeyboardButton(text="✏️ Изменить", callback_data=f"edit:{s['id']}"),
            InlineKeyboardButton(text="❌ Удалить", callback_data=f"del:{s['id']}"),
        ])
    kb = InlineKeyboardMarkup(inline_keyboard=rows)
    await message.answer("Ваши подписки:", reply_markup=kb)


@router.callback_query(F.data == "noop")
async def cb_noop(callback: CallbackQuery):
    await callback.answer()


@router.callback_query(F.data.startswith("del:"))
async def cb_delete(callback: CallbackQuery):
    sub_id = int(callback.data.split(":")[1])
    ok = await db.delete_subscription(sub_id, callback.from_user.id)
    await callback.answer("Удалено" if ok else "Уже удалена")
    if ok:
        await callback.message.answer(f"Подписка #{sub_id} удалена.")


# ---------- Изменение подписки ----------

@router.callback_query(F.data.startswith("edit:"))
async def cb_edit_menu(callback: CallbackQuery):
    sub_id = int(callback.data.split(":")[1])
    sub = await db.get_subscription(sub_id, callback.from_user.id)
    if not sub:
        await callback.answer("Подписка не найдена")
        return
    await callback.answer()
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📅 Даты", callback_data=f"ef:dates:{sub_id}")],
        [InlineKeyboardButton(text="💰 Бюджет", callback_data=f"ef:budget:{sub_id}")],
        [InlineKeyboardButton(text="🧭 Направление", callback_data=f"ef:route:{sub_id}")],
    ])
    await callback.message.answer(
        f"Что изменить в подписке #{sub_id}?\n{sub_line(sub)}", reply_markup=kb
    )


@router.callback_query(F.data.startswith("ef:"))
async def cb_edit_field(callback: CallbackQuery, state: FSMContext):
    _, field, sid = callback.data.split(":")
    sub_id = int(sid)
    sub = await db.get_subscription(sub_id, callback.from_user.id)
    if not sub:
        await callback.answer("Подписка не найдена")
        return
    await callback.answer()
    await state.clear()
    await state.update_data(edit_id=sub_id)
    if field == "budget":
        await state.set_state(EditSub.budget)
        await callback.message.answer(
            f"Текущий бюджет: {fmt_price(sub['max_price'])}\n"
            "Введите новую максимальную цену в рублях (например: 20000):"
        )
    elif field == "dates":
        await ask_date(callback.message, state, EditSub.date_from, "Новая дата начала диапазона?")
    elif field == "route":
        await state.set_state(EditSub.origin)
        await callback.message.answer("Откуда летим? Напишите новый город вылета:")


@router.message(EditSub.budget, F.text)
async def edit_budget(message: Message, state: FSMContext):
    try:
        budget = int(message.text.replace(" ", "").replace("₽", ""))
        if budget <= 0:
            raise ValueError
    except ValueError:
        await message.answer("Введите число, например: 20000")
        return
    data = await state.get_data()
    await state.clear()
    await db.update_subscription(data["edit_id"], message.from_user.id, max_price=budget)
    await _finish_edit(message, data["edit_id"], message.from_user.id)


async def apply_edit_date_from(target: Message, state: FSMContext, d: date) -> None:
    if d < date.today():
        await target.answer("Эта дата уже в прошлом. Выберите дату начиная с сегодняшней.")
        return
    await state.update_data(new_date_from=d.isoformat())
    await ask_date(target, state, EditSub.date_to, "Новая конечная дата?", min_date=d)


async def apply_edit_date_to(target: Message, state: FSMContext, d: date, user_id: int) -> None:
    data = await state.get_data()
    if d < date.fromisoformat(data["new_date_from"]):
        await target.answer("Конечная дата раньше начальной. Выберите дату ещё раз.")
        return
    await state.clear()
    await db.update_subscription(
        data["edit_id"], user_id,
        date_from=data["new_date_from"], date_to=d.isoformat(),
    )
    await _finish_edit(target, data["edit_id"], user_id)


@router.message(EditSub.date_from, F.text)
async def edit_date_from(message: Message, state: FSMContext):
    d = parse_user_date(message.text)
    if not d:
        await message.answer("Не понял дату. Формат: ДД.ММ.ГГГГ, или выберите на календаре.")
        return
    await apply_edit_date_from(message, state, d)


@router.message(EditSub.date_to, F.text)
async def edit_date_to(message: Message, state: FSMContext):
    d = parse_user_date(message.text)
    if not d:
        await message.answer("Не понял дату. Формат: ДД.ММ.ГГГГ, или выберите на календаре.")
        return
    await apply_edit_date_to(message, state, d, message.from_user.id)


@router.message(EditSub.origin, F.text)
async def edit_origin(message: Message, state: FSMContext):
    async with aiohttp.ClientSession() as session:
        city = await find_city(session, message.text)
    if not city:
        await message.answer("Не нашёл такой город 🤔 Попробуйте ещё раз.")
        return
    await state.update_data(new_origin=city["code"], new_origin_name=city["name"])
    await state.set_state(EditSub.destination)
    await message.answer(f"Вылет из: <b>{city['name']}</b> ({city['code']})\n\nКуда летим?")


@router.message(EditSub.destination, F.text)
async def edit_destination(message: Message, state: FSMContext):
    async with aiohttp.ClientSession() as session:
        city = await find_city(session, message.text)
    if not city:
        await message.answer("Не нашёл такой город 🤔 Попробуйте ещё раз.")
        return
    data = await state.get_data()
    if city["code"] == data["new_origin"]:
        await message.answer("Город назначения совпадает с городом вылета. Куда летим?")
        return
    await state.clear()
    await db.update_subscription(
        data["edit_id"], message.from_user.id,
        origin=data["new_origin"], origin_name=data["new_origin_name"],
        destination=city["code"], destination_name=city["name"],
    )
    await _finish_edit(message, data["edit_id"], message.from_user.id)


async def _finish_edit(target: Message, sub_id: int, user_id: int):
    sub = await db.get_subscription(sub_id, user_id)
    if not sub:
        await target.answer("Подписка не найдена.")
        return
    await target.answer(
        f"✅ Подписка обновлена:\n{sub_line(sub)}\n\nПроверю цены прямо сейчас…",
        reply_markup=MAIN_KB,
    )
    await check_now_for_user(target, user_id, only_sub_id=sub_id)


# ---------- Обработка календаря ----------

async def _min_date_for_state(state: FSMContext) -> date:
    """Минимально допустимая дата для текущего шага (для второй даты — первая)."""
    cur = await state.get_state()
    data = await state.get_data()
    if cur == AddSub.date_to.state and data.get("date_from"):
        return date.fromisoformat(data["date_from"])
    if cur == EditSub.date_to.state and data.get("new_date_from"):
        return date.fromisoformat(data["new_date_from"])
    return date.today()


@router.callback_query(F.data.startswith("cal:"))
async def cb_calendar(callback: CallbackQuery, state: FSMContext):
    _, action, y, m, d = callback.data.split(":")
    if action == "ignore":
        await callback.answer()
        return

    min_date = await _min_date_for_state(state)

    if action in ("prev", "next"):
        year, month = shift_month(int(y), int(m), -1 if action == "prev" else 1)
        # не листаем в месяцы полностью раньше минимальной даты
        if (year, month) < (min_date.year, min_date.month):
            await callback.answer("Раньше нельзя")
            return
        await callback.message.edit_reply_markup(
            reply_markup=build_calendar(year, month, min_date=min_date)
        )
        await callback.answer()
        return

    # action == "day": дата выбрана
    picked = date(int(y), int(m), int(d))
    await callback.answer(picked.strftime("%d.%m.%Y"))
    await callback.message.edit_text(f"📅 Выбрано: <b>{picked.strftime('%d.%m.%Y')}</b>")

    cur = await state.get_state()
    if cur == AddSub.date_from.state:
        await apply_add_date_from(callback.message, state, picked)
    elif cur == AddSub.date_to.state:
        await apply_add_date_to(callback.message, state, picked)
    elif cur == EditSub.date_from.state:
        await apply_edit_date_from(callback.message, state, picked)
    elif cur == EditSub.date_to.state:
        await apply_edit_date_to(callback.message, state, picked, callback.from_user.id)


# ---------- Проверить сейчас ----------

async def check_now_for_user(target: Message, user_id: int, only_sub_id: int | None = None):
    subs = await db.list_subscriptions(user_id)
    if only_sub_id is not None:
        subs = [s for s in subs if s["id"] == only_sub_id]
    if not subs:
        await target.answer("Подписок пока нет. Создайте первую: /add")
        return

    async with aiohttp.ClientSession() as session:
        for sub in subs:
            try:
                tickets, cheap = await tickets_in_budget(session, sub)
            except Exception:
                logging.exception("Ошибка поиска по подписке #%s", sub["id"])
                await target.answer(f"⚠️ Не удалось проверить подписку #{sub['id']}, попробую позже.")
                continue
            if cheap:
                # Показываем всё, что есть в бюджете прямо сейчас, даже если уже
                # присылали раньше: пользователь спросил сам.
                await target.answer(
                    f"По подписке #{sub['id']} ({sub['origin_name']} → {sub['destination_name']}) "
                    f"сейчас есть {len(cheap)} вариант(ов) в бюджете:\n\n{format_tickets(cheap)}",
                    disable_web_page_preview=True,
                )
                await remember_shown(sub["id"], cheap)
            else:
                cheapest = tickets[0]["price"] if tickets else None
                extra = (
                    f"Самый дешёвый сейчас — {fmt_price(cheapest)}."
                    if cheapest else "Данных о ценах на эти даты пока нет."
                )
                await target.answer(
                    f"По подписке #{sub['id']} билетов в бюджете пока нет. {extra}\n"
                    "Буду следить и пришлю уведомление, как только появятся 👀"
                )


@router.message(Command("check"))
async def cmd_check(message: Message):
    await message.answer("Проверяю цены…")
    await check_now_for_user(message, message.from_user.id)


@router.message(F.text)
async def fallback(message: Message):
    await message.answer(HELP_TEXT, reply_markup=MAIN_KB)


async def main():
    require_tokens()
    await db.init()
    bot = Bot(
        token=TELEGRAM_BOT_TOKEN,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    dp = Dispatcher()
    dp.include_router(router)

    asyncio.create_task(run_checker(bot))
    logging.info("Бот запущен")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
