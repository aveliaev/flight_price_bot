"""Работа с данными Aviasales через официальный API Travelpayouts.

Прямой парсинг HTML aviasales.ru не работает: цены подгружаются JavaScript'ом,
а парсеры блокируются. Travelpayouts — официальная партнёрская платформа
Aviasales, отдаёт те же цены в JSON бесплатно.
"""

from datetime import date, datetime

import aiohttp

from config import TRAVELPAYOUTS_TOKEN

PRICES_URL = "https://api.travelpayouts.com/aviasales/v3/prices_for_dates"
AUTOCOMPLETE_URL = "https://autocomplete.travelpayouts.com/places2"


async def find_city(session: aiohttp.ClientSession, query: str) -> dict | None:
    """Ищет город по названию, возвращает {'code': 'MOW', 'name': 'Москва'} или None."""
    params = {"term": query, "locale": "ru", "types[]": "city"}
    async with session.get(AUTOCOMPLETE_URL, params=params, timeout=aiohttp.ClientTimeout(total=15)) as resp:
        resp.raise_for_status()
        data = await resp.json()
    for place in data:
        if place.get("code"):
            return {"code": place["code"], "name": place.get("name") or query}
    return None


def _months_in_range(d_from: date, d_to: date) -> list[str]:
    """Список месяцев 'YYYY-MM', покрывающих диапазон дат."""
    months = []
    cur = date(d_from.year, d_from.month, 1)
    while cur <= d_to:
        months.append(cur.strftime("%Y-%m"))
        cur = date(cur.year + cur.month // 12, cur.month % 12 + 1, 1)
    return months


async def search_tickets(
    session: aiohttp.ClientSession,
    origin: str,
    destination: str,
    date_from: str,
    date_to: str,
) -> list[dict]:
    """Возвращает билеты с вылетом в диапазоне [date_from, date_to] (даты ISO, YYYY-MM-DD).

    Каждый билет: {'price': int, 'departure_at': 'YYYY-MM-DD', 'airline': str,
    'flight_number': str, 'transfers': int, 'link': str}
    """
    d_from = date.fromisoformat(date_from)
    d_to = date.fromisoformat(date_to)
    today = date.today()
    if d_from < today:
        d_from = today
    if d_to < d_from:
        return []

    tickets = []
    for month in _months_in_range(d_from, d_to):
        params = {
            "origin": origin,
            "destination": destination,
            "departure_at": month,
            "one_way": "true",
            "unique": "false",
            "sorting": "price",
            "direct": "false",
            "currency": "rub",
            "limit": 1000,
            "token": TRAVELPAYOUTS_TOKEN,
        }
        async with session.get(PRICES_URL, params=params, timeout=aiohttp.ClientTimeout(total=30)) as resp:
            resp.raise_for_status()
            payload = await resp.json()
        for item in payload.get("data", []):
            dep = datetime.fromisoformat(item["departure_at"]).date()
            if not (d_from <= dep <= d_to):
                continue
            tickets.append({
                "price": int(item["price"]),
                "departure_at": dep.isoformat(),
                "departure_time": datetime.fromisoformat(item["departure_at"]).strftime("%H:%M"),
                "airline": item.get("airline", ""),
                "flight_number": item.get("flight_number", ""),
                "transfers": item.get("transfers", 0),
                # Конкретные аэропорты (у Москвы их 4: SVO, DME, VKO, ZIA)
                "origin_airport": item.get("origin_airport", origin),
                "destination_airport": item.get("destination_airport", destination),
                "link": "https://www.aviasales.ru" + item.get("link", ""),
            })
    tickets.sort(key=lambda t: t["price"])
    return tickets
