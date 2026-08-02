"""Тесты форматирования сообщений."""

import pytest

from conftest import ticket
from formatting import (MAX_TICKETS_IN_MESSAGE, airport_label, fmt_date,
                        fmt_price, format_ticket, format_tickets, sub_line)


@pytest.mark.parametrize("value,expected", [
    (0, "0 ₽"),
    (999, "999 ₽"),
    (5000, "5 000 ₽"),
    (15000, "15 000 ₽"),
    (1234567, "1 234 567 ₽"),
])
def test_fmt_price_разделяет_разряды_пробелом(value, expected):
    assert fmt_price(value) == expected


def test_airport_label_расшифровывает_известный_код():
    assert airport_label("SVO") == "SVO (Шереметьево)"


def test_airport_label_оставляет_неизвестный_код_как_есть():
    assert airport_label("JFK") == "JFK"


def test_fmt_date_переводит_iso_в_привычный_вид():
    assert fmt_date("2030-09-05") == "05.09.2030"


def test_format_ticket_содержит_всё_главное():
    text = format_ticket(ticket(4200, "2030-09-05"))
    assert "05.09.2030" in text
    assert "(чт)" in text          # 5 сентября 2030 — четверг
    assert "4 200 ₽" in text
    assert "07:35" in text
    assert "SVO (Шереметьево) → LED (Пулково)" in text
    assert "SU 1400" in text
    assert "прямой" in text
    assert 'href="https://www.aviasales.ru/search/MOW0509LED1"' in text


def test_format_ticket_показывает_число_пересадок():
    text = format_ticket(ticket(4200, "2030-09-05", transfers=2))
    assert "пересадок: 2" in text
    assert "прямой" not in text


def test_format_tickets_без_хвоста_если_влезают_все():
    tickets = [ticket(3000 + i, f"2030-09-0{i + 1}") for i in range(MAX_TICKETS_IN_MESSAGE)]
    text = format_tickets(tickets)
    assert "и ещё" not in text
    assert text.count("✈️") == MAX_TICKETS_IN_MESSAGE


def test_format_tickets_обрезает_список_и_считает_остаток():
    tickets = [ticket(3000 + i, f"2030-09-{i + 1:02d}") for i in range(7)]
    text = format_tickets(tickets)
    assert text.count("✈️") == MAX_TICKETS_IN_MESSAGE
    assert "…и ещё 2 вариант(ов) дешевле лимита." in text


def test_format_tickets_на_пустом_списке_не_падает():
    assert format_tickets([]) == ""


def test_sub_line_собирает_описание_подписки():
    sub = {
        "id": 7, "origin_name": "Москва", "destination_name": "Санкт-Петербург",
        "date_from": "2030-09-01", "date_to": "2030-09-30", "max_price": 5000,
    }
    assert sub_line(sub) == "#7 Москва → Санкт-Петербург, 01.09.2030–30.09.2030, до 5 000 ₽"
