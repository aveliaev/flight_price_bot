"""Тесты работы с API Travelpayouts (реальная сеть не задействуется)."""

from datetime import date, timedelta

import aviasales_api
from aviasales_api import _months_in_range, find_city, search_tickets
from conftest import FakeSession


def api_ticket(price, departure_at, **over):
    """Билет в том виде, в каком его отдаёт API (не в нашем)."""
    t = {
        "price": price,
        "departure_at": departure_at,
        "airline": "SU",
        "flight_number": "1400",
        "transfers": 0,
        "origin_airport": "SVO",
        "destination_airport": "LED",
        "link": "/search/MOW0509LED1",
    }
    t.update(over)
    return t


# ---------- Разбиение диапазона на месяцы ----------

def test_месяцы_внутри_одного_месяца():
    assert _months_in_range(date(2030, 9, 3), date(2030, 9, 20)) == ["2030-09"]


def test_месяцы_через_несколько_месяцев():
    assert _months_in_range(date(2030, 9, 20), date(2030, 11, 5)) == \
        ["2030-09", "2030-10", "2030-11"]


def test_месяцы_через_новый_год():
    assert _months_in_range(date(2030, 12, 20), date(2031, 2, 3)) == \
        ["2030-12", "2031-01", "2031-02"]


# ---------- Поиск города ----------

async def test_find_city_возвращает_код_и_название():
    session = FakeSession([[{"code": "MOW", "name": "Москва"}]])
    assert await find_city(session, "Москва") == {"code": "MOW", "name": "Москва"}


async def test_find_city_пропускает_записи_без_кода():
    session = FakeSession([[{"name": "что-то без кода"}, {"code": "LED", "name": "Санкт-Петербург"}]])
    assert (await find_city(session, "Питер"))["code"] == "LED"


async def test_find_city_на_пустой_выдаче_возвращает_none():
    assert await find_city(FakeSession([[]]), "Нетакогогорода") is None


async def test_find_city_подставляет_запрос_если_имя_пустое():
    session = FakeSession([[{"code": "MOW", "name": None}]])
    assert (await find_city(session, "мск"))["name"] == "мск"


# ---------- Поиск билетов ----------

async def test_search_tickets_приводит_ответ_api_к_нашему_виду():
    session = FakeSession([{"data": [api_ticket(4200, "2030-09-05T07:35:00+03:00")]}])
    tickets = await search_tickets(session, "MOW", "LED", "2030-09-01", "2030-09-30")

    assert len(tickets) == 1
    t = tickets[0]
    assert t["price"] == 4200
    assert t["departure_at"] == "2030-09-05"
    assert t["departure_time"] == "07:35"
    assert t["origin_airport"] == "SVO"
    assert t["link"] == "https://www.aviasales.ru/search/MOW0509LED1"


async def test_search_tickets_отбрасывает_даты_вне_диапазона():
    """API отдаёт весь месяц — лишние дни обязан отсечь наш код."""
    session = FakeSession([{"data": [
        api_ticket(3000, "2030-09-02T07:35:00+03:00"),   # раньше диапазона
        api_ticket(4200, "2030-09-10T07:35:00+03:00"),   # внутри
        api_ticket(3500, "2030-09-25T07:35:00+03:00"),   # позже диапазона
    ]}])
    tickets = await search_tickets(session, "MOW", "LED", "2030-09-05", "2030-09-20")
    assert [t["departure_at"] for t in tickets] == ["2030-09-10"]


async def test_search_tickets_сортирует_по_цене():
    session = FakeSession([{"data": [
        api_ticket(7000, "2030-09-05T07:35:00+03:00"),
        api_ticket(3000, "2030-09-06T07:35:00+03:00"),
        api_ticket(5000, "2030-09-07T07:35:00+03:00"),
    ]}])
    tickets = await search_tickets(session, "MOW", "LED", "2030-09-01", "2030-09-30")
    assert [t["price"] for t in tickets] == [3000, 5000, 7000]


async def test_search_tickets_запрашивает_каждый_месяц_диапазона():
    session = FakeSession([{"data": []}, {"data": []}])
    await search_tickets(session, "MOW", "LED", "2030-09-20", "2030-10-05")
    месяцы = [params["departure_at"] for _, params in session.calls]
    assert месяцы == ["2030-09", "2030-10"]


async def test_search_tickets_передаёт_токен_и_параметры():
    session = FakeSession([{"data": []}])
    await search_tickets(session, "MOW", "LED", "2030-09-01", "2030-09-30")
    _, params = session.calls[0]
    assert params["token"] == aviasales_api.TRAVELPAYOUTS_TOKEN
    assert params["origin"] == "MOW"
    assert params["destination"] == "LED"
    assert params["currency"] == "rub"
    assert params["one_way"] == "true"


async def test_search_tickets_не_ходит_в_api_если_диапазон_целиком_в_прошлом():
    session = FakeSession([])   # любой запрос уронит тест
    позавчера = (date.today() - timedelta(days=2)).isoformat()
    вчера = (date.today() - timedelta(days=1)).isoformat()
    assert await search_tickets(session, "MOW", "LED", позавчера, вчера) == []
    assert session.calls == []


async def test_search_tickets_подтягивает_начало_диапазона_к_сегодня():
    """Прошлое искать бессмысленно: запрос должен начинаться с текущего месяца."""
    session = FakeSession([{"data": []}])
    завтра = date.today() + timedelta(days=1)
    await search_tickets(session, "MOW", "LED", "2020-01-01", завтра.isoformat())

    месяцы = [params["departure_at"] for _, params in session.calls]
    assert месяцы[0] == date.today().strftime("%Y-%m")
    assert len(месяцы) <= 2      # текущий месяц и, если завтра 1-е число, следующий
