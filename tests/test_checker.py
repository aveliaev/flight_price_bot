"""Тесты логики проверки цен: фильтр по бюджету, антиспам, отправка уведомлений."""

import pytest

import checker
from conftest import USER, FakeBot, ticket


@pytest.fixture
def подписка():
    return {
        "id": 1, "user_id": USER,
        "origin": "MOW", "origin_name": "Москва",
        "destination": "LED", "destination_name": "Санкт-Петербург",
        "date_from": "2030-09-01", "date_to": "2030-09-30",
        "max_price": 5000,
    }


@pytest.fixture
def найденные(monkeypatch):
    """Подменяет поиск в API: подсовывает нужный список билетов."""
    def задать(tickets):
        async def fake_search(session, origin, destination, date_from, date_to):
            return sorted(tickets, key=lambda t: t["price"])
        monkeypatch.setattr(checker, "search_tickets", fake_search)
    return задать


# ---------- Фильтр по бюджету ----------

async def test_tickets_in_budget_делит_на_все_и_подходящие(подписка, найденные):
    найденные([ticket(4200, "2030-09-05"), ticket(5000, "2030-09-06"), ticket(7000, "2030-09-07")])
    все, дешёвые = await checker.tickets_in_budget(None, подписка)
    assert [t["price"] for t in все] == [4200, 5000, 7000]
    # ровно по бюджету — подходит, дороже — нет
    assert [t["price"] for t in дешёвые] == [4200, 5000]


async def test_tickets_in_budget_когда_ничего_не_нашлось(подписка, найденные):
    найденные([])
    все, дешёвые = await checker.tickets_in_budget(None, подписка)
    assert все == [] and дешёвые == []


# ---------- Антиспам ----------

async def test_select_unseen_в_первый_раз_возвращает_всё(database, подписка):
    билеты = [ticket(4200, "2030-09-05"), ticket(4800, "2030-09-07")]
    assert len(await checker.select_unseen(подписка["id"], билеты)) == 2


async def test_select_unseen_молчит_про_уже_показанное(database, подписка):
    билеты = [ticket(4200, "2030-09-05"), ticket(4800, "2030-09-07")]
    await checker.remember_shown(подписка["id"], билеты)
    assert await checker.select_unseen(подписка["id"], билеты) == []


async def test_select_unseen_сообщает_о_подешевевшем(database, подписка):
    await checker.remember_shown(подписка["id"], [ticket(4200, "2030-09-05")])
    новые = await checker.select_unseen(подписка["id"], [ticket(3900, "2030-09-05")])
    assert [t["price"] for t in новые] == [3900]


async def test_select_unseen_молчит_о_подорожавшем(database, подписка):
    await checker.remember_shown(подписка["id"], [ticket(4200, "2030-09-05")])
    assert await checker.select_unseen(подписка["id"], [ticket(4900, "2030-09-05")]) == []


async def test_select_unseen_считает_даты_вылета_независимо(database, подписка):
    await checker.remember_shown(подписка["id"], [ticket(4200, "2030-09-05")])
    новые = await checker.select_unseen(
        подписка["id"], [ticket(4200, "2030-09-05"), ticket(4200, "2030-09-06")]
    )
    assert [t["departure_at"] for t in новые] == ["2030-09-06"]


# ---------- Отправка уведомлений ----------

async def test_check_subscription_шлёт_уведомление_о_новых_билетах(database, подписка, найденные):
    найденные([ticket(4200, "2030-09-05"), ticket(7000, "2030-09-06")])
    bot = FakeBot()
    await checker.check_subscription(bot, None, подписка)

    assert len(bot.sent) == 1
    сообщение = bot.sent[0]
    assert сообщение["chat_id"] == USER
    assert "Москва → Санкт-Петербург" in сообщение["text"]
    assert "4 200 ₽" in сообщение["text"]
    assert "7 000" not in сообщение["text"]     # дороже бюджета — не показываем
    assert сообщение["disable_web_page_preview"] is True


async def test_check_subscription_молчит_если_ничего_в_бюджете(database, подписка, найденные):
    найденные([ticket(9000, "2030-09-05")])
    bot = FakeBot()
    await checker.check_subscription(bot, None, подписка)
    assert bot.sent == []


async def test_check_subscription_не_повторяется_на_втором_прогоне(database, подписка, найденные):
    найденные([ticket(4200, "2030-09-05")])
    bot = FakeBot()
    await checker.check_subscription(bot, None, подписка)
    await checker.check_subscription(bot, None, подписка)
    assert len(bot.sent) == 1


async def test_check_subscription_шлёт_повторно_когда_цена_упала(database, подписка, найденные):
    найденные([ticket(4200, "2030-09-05")])
    bot = FakeBot()
    await checker.check_subscription(bot, None, подписка)

    найденные([ticket(3800, "2030-09-05")])
    await checker.check_subscription(bot, None, подписка)

    assert len(bot.sent) == 2
    assert "3 800 ₽" in bot.sent[1]["text"]


async def test_упавшая_отправка_не_помечает_билет_показанным(database, подписка, найденные):
    """Если Telegram вернул ошибку, билет должен прийти на следующем прогоне,
    а не потеряться молча."""
    найденные([ticket(4200, "2030-09-05")])

    with pytest.raises(RuntimeError):
        await checker.check_subscription(FakeBot(fail=True), None, подписка)

    assert await database.get_notified_price(подписка["id"], "2030-09-05") is None

    рабочий_бот = FakeBot()
    await checker.check_subscription(рабочий_бот, None, подписка)
    assert len(рабочий_бот.sent) == 1
