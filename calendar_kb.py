"""Инлайн-календарь для удобного выбора даты в Telegram.

Callback data: "cal:<action>:<year>:<month>:<day>"
  action: day | prev | next | ignore
"""

import calendar as _calendar
from datetime import date

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

RU_MONTHS = [
    "", "Январь", "Февраль", "Март", "Апрель", "Май", "Июнь",
    "Июль", "Август", "Сентябрь", "Октябрь", "Ноябрь", "Декабрь",
]
RU_WEEKDAYS = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"]

IGNORE = "cal:ignore:0:0:0"


def build_calendar(year: int, month: int, min_date: date | None = None) -> InlineKeyboardMarkup:
    """Клавиатура-календарь на указанный месяц.

    Даты раньше min_date показываются неактивными (·).
    """
    if min_date is None:
        min_date = date.today()

    rows: list[list[InlineKeyboardButton]] = []

    # Шапка: ‹  Месяц Год  ›
    rows.append([
        InlineKeyboardButton(text="‹", callback_data=f"cal:prev:{year}:{month}:0"),
        InlineKeyboardButton(text=f"{RU_MONTHS[month]} {year}", callback_data=IGNORE),
        InlineKeyboardButton(text="›", callback_data=f"cal:next:{year}:{month}:0"),
    ])

    # Дни недели
    rows.append([InlineKeyboardButton(text=w, callback_data=IGNORE) for w in RU_WEEKDAYS])

    # Числа
    for week in _calendar.Calendar().monthdayscalendar(year, month):
        row = []
        for day in week:
            if day == 0:
                row.append(InlineKeyboardButton(text=" ", callback_data=IGNORE))
                continue
            d = date(year, month, day)
            if d < min_date:
                row.append(InlineKeyboardButton(text="·", callback_data=IGNORE))
            else:
                row.append(InlineKeyboardButton(
                    text=str(day), callback_data=f"cal:day:{year}:{month}:{day}"
                ))
        rows.append(row)

    return InlineKeyboardMarkup(inline_keyboard=rows)


def shift_month(year: int, month: int, delta: int) -> tuple[int, int]:
    """Сдвиг месяца на delta (±1) с переходом через год."""
    idx = (year * 12 + (month - 1)) + delta
    return idx // 12, idx % 12 + 1
