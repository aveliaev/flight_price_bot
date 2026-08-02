"""Тесты инлайн-календаря: перелистывание месяцев и блокировка прошлых дат."""

from datetime import date

import pytest

from calendar_kb import IGNORE, build_calendar, shift_month


@pytest.mark.parametrize("year,month,delta,expected", [
    (2030, 5, 1, (2030, 6)),
    (2030, 5, -1, (2030, 4)),
    (2030, 12, 1, (2031, 1)),      # через новый год вперёд
    (2030, 1, -1, (2029, 12)),     # и назад
])
def test_shift_month(year, month, delta, expected):
    assert shift_month(year, month, delta) == expected


def кнопки(markup):
    return [b for row in markup.inline_keyboard for b in row]


def test_шапка_содержит_месяц_год_и_стрелки():
    markup = build_calendar(2030, 9, min_date=date(2030, 1, 1))
    шапка = markup.inline_keyboard[0]
    assert [b.callback_data for b in шапка] == [
        "cal:prev:2030:9:0", IGNORE, "cal:next:2030:9:0",
    ]
    assert шапка[1].text == "Сентябрь 2030"


def test_вторая_строка_это_дни_недели():
    markup = build_calendar(2030, 9, min_date=date(2030, 1, 1))
    строка = markup.inline_keyboard[1]
    assert [b.text for b in строка] == ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"]
    assert all(b.callback_data == IGNORE for b in строка)


def test_даты_раньше_min_date_заблокированы():
    markup = build_calendar(2030, 9, min_date=date(2030, 9, 15))
    активные = [b.callback_data for b in кнопки(markup) if b.callback_data.startswith("cal:day:")]
    дни = sorted(int(cd.split(":")[-1]) for cd in активные)
    assert дни == list(range(15, 31))       # сентябрь: активны 15–30


def test_заблокированные_дни_показаны_точкой():
    markup = build_calendar(2030, 9, min_date=date(2030, 9, 15))
    точки = [b for b in кнопки(markup) if b.text == "·"]
    assert len(точки) == 14                 # 1–14 сентября
    assert all(b.callback_data == IGNORE for b in точки)


def test_все_дни_активны_если_min_date_в_прошлом():
    markup = build_calendar(2030, 9, min_date=date(2020, 1, 1))
    активные = [b for b in кнопки(markup) if b.callback_data.startswith("cal:day:")]
    assert len(активные) == 30              # в сентябре 30 дней
    assert not [b for b in кнопки(markup) if b.text == "·"]


def test_в_строках_дней_ровно_семь_ячеек():
    markup = build_calendar(2030, 9, min_date=date(2030, 1, 1))
    for строка in markup.inline_keyboard[2:]:
        assert len(строка) == 7


def test_пустые_клетки_месяца_некликабельны():
    """1 сентября 2030 — воскресенье, значит первая неделя почти пустая."""
    markup = build_calendar(2030, 9, min_date=date(2030, 1, 1))
    первая_неделя = markup.inline_keyboard[2]
    assert [b.text for b in первая_неделя[:6]] == [" "] * 6
    assert первая_неделя[6].callback_data == "cal:day:2030:9:1"
