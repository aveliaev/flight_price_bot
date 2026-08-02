"""Форматирование сообщений для Telegram: цены, билеты, строки подписок.

Здесь и только здесь решается, как данные выглядят для пользователя.
Логика поиска и отправки живёт в checker.py, работа с БД — в db.py.
"""

from datetime import date

# Сколько билетов показываем в одном сообщении, остальные — счётчиком в конце
MAX_TICKETS_IN_MESSAGE = 5

WEEKDAYS = ["пн", "вт", "ср", "чт", "пт", "сб", "вс"]

# Расшифровка кодов аэропортов, где в одном городе их несколько.
AIRPORT_NAMES = {
    # Москва
    "SVO": "Шереметьево",
    "DME": "Домодедово",
    "VKO": "Внуково",
    "ZIA": "Жуковский",
    # Санкт-Петербург
    "LED": "Пулково",
    # прочие крупные хабы (по желанию можно дополнять)
    "KUF": "Курумоч",
}


def airport_label(code: str) -> str:
    """'SVO' -> 'SVO (Шереметьево)', неизвестный код -> просто 'SVO'."""
    name = AIRPORT_NAMES.get(code)
    return f"{code} ({name})" if name else code


def fmt_price(n: int) -> str:
    return f"{n:,}".replace(",", " ") + " ₽"


def fmt_date(iso: str) -> str:
    """'2026-08-14' -> '14.08.2026'."""
    return date.fromisoformat(iso).strftime("%d.%m.%Y")


def format_ticket(t: dict) -> str:
    d = date.fromisoformat(t["departure_at"])
    day = f"{d.strftime('%d.%m.%Y')} ({WEEKDAYS[d.weekday()]})"
    transfers = "прямой" if t["transfers"] == 0 else f"пересадок: {t['transfers']}"
    route = f"{airport_label(t['origin_airport'])} → {airport_label(t['destination_airport'])}"
    return (
        f"✈️ <b>{day}</b> в {t['departure_time']} — <b>{fmt_price(t['price'])}</b>\n"
        f"🛫 {route}\n"
        f"Рейс {t['airline']} {t['flight_number']}, {transfers}\n"
        f"<a href=\"{t['link']}\">Открыть на Aviasales</a>"
    )


def format_tickets(tickets: list[dict]) -> str:
    """Список билетов одним блоком; лишние сверх лимита — счётчиком в конце."""
    body = "\n\n".join(format_ticket(t) for t in tickets[:MAX_TICKETS_IN_MESSAGE])
    hidden = len(tickets) - MAX_TICKETS_IN_MESSAGE
    if hidden > 0:
        body += f"\n\n…и ещё {hidden} вариант(ов) дешевле лимита."
    return body


def sub_line(sub: dict) -> str:
    """Короткое описание подписки в одну строку."""
    return (
        f"#{sub['id']} {sub['origin_name']} → {sub['destination_name']}, "
        f"{fmt_date(sub['date_from'])}–{fmt_date(sub['date_to'])}, "
        f"до {fmt_price(sub['max_price'])}"
    )
