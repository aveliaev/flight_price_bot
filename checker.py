"""Проверка цен: поиск билетов по подписке и фоновый цикл с уведомлениями.

Функции `tickets_in_budget` / `remember_shown` используются и фоновым циклом,
и командой /check в боте — чтобы правила были в одном месте и не разъезжались.
"""

import asyncio
import logging

import aiohttp
from aiogram import Bot

import db
from aviasales_api import search_tickets
from config import CHECK_INTERVAL
from formatting import fmt_price, format_tickets

log = logging.getLogger(__name__)


async def tickets_in_budget(
    session: aiohttp.ClientSession, sub: dict
) -> tuple[list[dict], list[dict]]:
    """Возвращает (все найденные билеты, билеты не дороже max_price).

    Оба списка отсортированы по возрастанию цены.
    """
    tickets = await search_tickets(
        session, sub["origin"], sub["destination"], sub["date_from"], sub["date_to"]
    )
    return tickets, [t for t in tickets if t["price"] <= sub["max_price"]]


async def select_unseen(sub_id: int, tickets: list[dict]) -> list[dict]:
    """Оставляет билеты, о которых ещё не сообщали или которые подешевели."""
    fresh = []
    for t in tickets:
        prev = await db.get_notified_price(sub_id, t["departure_at"])
        if prev is None or t["price"] < prev:
            fresh.append(t)
    return fresh


async def remember_shown(sub_id: int, tickets: list[dict]) -> None:
    """Запоминает показанные билеты, чтобы не присылать их повторно."""
    for t in tickets:
        await db.save_notified(sub_id, t["departure_at"], t["price"])


async def check_subscription(bot: Bot, session: aiohttp.ClientSession, sub: dict) -> None:
    """Проверяет одну подписку и уведомляет, если появилось что-то новое."""
    _, cheap = await tickets_in_budget(session, sub)
    fresh = await select_unseen(sub["id"], cheap)
    if not fresh:
        return

    header = (
        f"🔔 Найдены билеты <b>{sub['origin_name']} → {sub['destination_name']}</b> "
        f"до {fmt_price(sub['max_price'])} (подписка #{sub['id']}):"
    )
    await bot.send_message(
        sub["user_id"], f"{header}\n\n{format_tickets(fresh)}", disable_web_page_preview=True
    )
    # Запоминаем только после успешной отправки, иначе билет пропадёт молча
    await remember_shown(sub["id"], fresh)


async def run_checker(bot: Bot) -> None:
    """Бесконечный цикл: раз в CHECK_INTERVAL секунд проверяет все подписки."""
    while True:
        try:
            await db.delete_expired()
            subs = await db.all_subscriptions()
            log.info("Проверяю %d подписок", len(subs))
            async with aiohttp.ClientSession() as session:
                for sub in subs:
                    try:
                        await check_subscription(bot, session, sub)
                    except Exception:
                        log.exception("Ошибка при проверке подписки #%s", sub["id"])
                    await asyncio.sleep(1)  # не долбим API
        except Exception:
            log.exception("Ошибка в цикле проверки")
        await asyncio.sleep(CHECK_INTERVAL)
