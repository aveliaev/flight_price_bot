"""Общая обвязка для тестов: фейковые токены, временная БД, поддельный HTTP.

Токены выставляются ДО импорта config — модуль читает окружение на импорте.
Настоящая subscriptions.db в тестах не используется никогда: каждый тест
получает свежий файл во временной папке.
"""

import os
import sys

# Проектные модули лежат на уровень выше tests/
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("TELEGRAM_BOT_TOKEN", "test-telegram-token")
os.environ.setdefault("TRAVELPAYOUTS_TOKEN", "test-travelpayouts-token")

import pytest  # noqa: E402

import db  # noqa: E402


# ---------- Временная база ----------

@pytest.fixture
async def database(tmp_path, monkeypatch):
    """Пустая инициализированная БД в tmp_path. Возвращает модуль db."""
    monkeypatch.setattr(db, "DB_PATH", str(tmp_path / "test.db"))
    await db.init()
    return db


@pytest.fixture
async def sub_id(database):
    """Готовая подписка Москва → Санкт-Петербург, до 5000 ₽, id подписки."""
    return await database.add_subscription(
        user_id=USER, origin="MOW", origin_name="Москва",
        destination="LED", destination_name="Санкт-Петербург",
        date_from="2030-09-01", date_to="2030-09-30", max_price=5000,
    )


USER = 111
OTHER_USER = 222


# ---------- Поддельные aiohttp-ответы ----------

class FakeResponse:
    def __init__(self, payload, status: int = 200):
        self._payload = payload
        self.status = status

    def raise_for_status(self):
        if self.status >= 400:
            raise RuntimeError(f"HTTP {self.status}")

    async def json(self):
        return self._payload

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False


class FakeSession:
    """Заменяет aiohttp.ClientSession: отдаёт заготовленные ответы по очереди.

    Все запросы записываются в self.calls как (url, params) — по ним удобно
    проверять, что именно ушло в API.
    """

    def __init__(self, payloads: list):
        self._payloads = list(payloads)
        self.calls: list[tuple[str, dict]] = []

    def get(self, url, params=None, timeout=None):
        self.calls.append((url, params or {}))
        if not self._payloads:
            raise AssertionError(f"Неожиданный запрос к {url}: ответы кончились")
        return FakeResponse(self._payloads.pop(0))


class FakeBot:
    """Заменяет aiogram.Bot: копит отправленные сообщения вместо реальной отправки.

    fail=True — имитация ошибки Telegram (например, пользователь заблокировал бота).
    """

    def __init__(self, fail: bool = False):
        self.sent: list[dict] = []
        self.fail = fail

    async def send_message(self, chat_id, text, **kwargs):
        if self.fail:
            raise RuntimeError("Telegram недоступен")
        self.sent.append({"chat_id": chat_id, "text": text, **kwargs})


def ticket(price: int, departure_at: str, **over) -> dict:
    """Билет в том виде, в каком его отдаёт aviasales_api.search_tickets."""
    t = {
        "price": price,
        "departure_at": departure_at,
        "departure_time": "07:35",
        "airline": "SU",
        "flight_number": "1400",
        "transfers": 0,
        "origin_airport": "SVO",
        "destination_airport": "LED",
        "link": "https://www.aviasales.ru/search/MOW0509LED1",
    }
    t.update(over)
    return t
