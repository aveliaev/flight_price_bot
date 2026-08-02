"""Тесты вспомогательной логики бота и настроек."""

from datetime import date

import pytest

import config
from bot import parse_user_date


@pytest.mark.parametrize("текст,ожидаем", [
    ("05.09.2030", date(2030, 9, 5)),
    ("5.9.2030", date(2030, 9, 5)),
    ("05.09.30", date(2030, 9, 5)),
    ("2030-09-05", date(2030, 9, 5)),
    ("  05.09.2030  ", date(2030, 9, 5)),
])
def test_parse_user_date_понимает_основные_форматы(текст, ожидаем):
    assert parse_user_date(текст) == ожидаем


@pytest.mark.parametrize("текст", ["завтра", "", "32.01.2030", "09/05/2030", "05.13.2030"])
def test_parse_user_date_возвращает_none_на_мусоре(текст):
    assert parse_user_date(текст) is None


# ---------- Настройки ----------

@pytest.mark.parametrize("грязный", [
    " token ",           # обычные пробелы
    "to ken",            # пробел внутри
    " token",       # неразрывный пробел
    "token​",       # zero-width space
    "﻿token",       # BOM
    "\ntoken\t",
])
def test_clean_убирает_невидимые_символы(грязный):
    """Такие символы прилипают при копировании токена и ломают авторизацию."""
    assert config._clean(грязный) == "token"


def test_require_tokens_ругается_на_пустой_токен(monkeypatch):
    monkeypatch.setattr(config, "TELEGRAM_BOT_TOKEN", "")
    with pytest.raises(SystemExit) as e:
        config.require_tokens()
    assert "TELEGRAM_BOT_TOKEN" in str(e.value)


def test_require_tokens_молчит_когда_всё_задано(monkeypatch):
    monkeypatch.setattr(config, "TELEGRAM_BOT_TOKEN", "a")
    monkeypatch.setattr(config, "TRAVELPAYOUTS_TOKEN", "b")
    config.require_tokens()
