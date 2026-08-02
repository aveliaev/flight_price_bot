"""Тесты хранилища: CRUD подписок, проверка владельца, журнал уведомлений."""

from datetime import date, timedelta

from conftest import OTHER_USER, USER


async def add(database, **over):
    params = dict(
        user_id=USER, origin="MOW", origin_name="Москва",
        destination="LED", destination_name="Санкт-Петербург",
        date_from="2030-09-01", date_to="2030-09-30", max_price=5000,
    )
    params.update(over)
    return await database.add_subscription(**params)


# ---------- Создание и чтение ----------

async def test_добавленная_подписка_попадает_в_список(database):
    sub_id = await add(database)
    subs = await database.list_subscriptions(USER)
    assert len(subs) == 1
    assert subs[0]["id"] == sub_id
    assert subs[0]["origin"] == "MOW"
    assert subs[0]["max_price"] == 5000


async def test_список_не_показывает_чужие_подписки(database):
    await add(database, user_id=USER)
    await add(database, user_id=OTHER_USER)
    assert len(await database.list_subscriptions(USER)) == 1
    assert len(await database.all_subscriptions()) == 2


async def test_чужую_подписку_нельзя_получить_по_id(database):
    sub_id = await add(database, user_id=USER)
    assert await database.get_subscription(sub_id, USER) is not None
    assert await database.get_subscription(sub_id, OTHER_USER) is None


# ---------- Изменение ----------

async def test_обновление_меняет_разрешённые_поля(database):
    sub_id = await add(database)
    assert await database.update_subscription(sub_id, USER, max_price=9000) is True
    sub = await database.get_subscription(sub_id, USER)
    assert sub["max_price"] == 9000


async def test_обновление_игнорирует_запрещённые_поля(database):
    """Меняются только поля из _EDITABLE, остальные молча отбрасываются.

    Владельца (user_id) подменить нельзя и подавно: это позиционный параметр
    функции, он физически не попадает в изменяемые поля.
    """
    sub_id = await add(database)
    await database.update_subscription(sub_id, USER, id=999, max_price=7000)
    sub = await database.get_subscription(sub_id, USER)
    assert sub["id"] == sub_id
    assert sub["user_id"] == USER
    assert sub["max_price"] == 7000


async def test_обновление_без_допустимых_полей_ничего_не_делает(database):
    sub_id = await add(database)
    assert await database.update_subscription(sub_id, USER, что_то_лишнее=1) is False


async def test_чужую_подписку_нельзя_изменить(database):
    sub_id = await add(database, user_id=USER)
    assert await database.update_subscription(sub_id, OTHER_USER, max_price=1) is False
    sub = await database.get_subscription(sub_id, USER)
    assert sub["max_price"] == 5000


async def test_изменение_подписки_сбрасывает_историю_уведомлений(database):
    """Иначе после смены дат/бюджета старые предложения не придут заново."""
    sub_id = await add(database)
    await database.save_notified(sub_id, "2030-09-05", 4200)
    await database.update_subscription(sub_id, USER, max_price=9000)
    assert await database.get_notified_price(sub_id, "2030-09-05") is None


# ---------- Удаление ----------

async def test_удаление_убирает_подписку_и_её_историю(database):
    sub_id = await add(database)
    await database.save_notified(sub_id, "2030-09-05", 4200)
    assert await database.delete_subscription(sub_id, USER) is True
    assert await database.list_subscriptions(USER) == []
    assert await database.get_notified_price(sub_id, "2030-09-05") is None


async def test_чужую_подписку_нельзя_удалить(database):
    sub_id = await add(database, user_id=USER)
    assert await database.delete_subscription(sub_id, OTHER_USER) is False
    assert len(await database.list_subscriptions(USER)) == 1


async def test_повторное_удаление_возвращает_false(database):
    sub_id = await add(database)
    assert await database.delete_subscription(sub_id, USER) is True
    assert await database.delete_subscription(sub_id, USER) is False


async def test_delete_expired_убирает_только_прошедшие(database):
    вчера = (date.today() - timedelta(days=1)).isoformat()
    завтра = (date.today() + timedelta(days=1)).isoformat()
    старая = await add(database, date_from="2020-01-01", date_to=вчера)
    живая = await add(database, date_from="2020-01-01", date_to=завтра)
    await database.save_notified(старая, "2020-01-05", 4200)

    await database.delete_expired()

    остались = [s["id"] for s in await database.list_subscriptions(USER)]
    assert остались == [живая]
    assert await database.get_notified_price(старая, "2020-01-05") is None


async def test_delete_expired_не_трогает_подписку_с_концом_сегодня(database):
    сегодня = date.today().isoformat()
    sub_id = await add(database, date_from="2020-01-01", date_to=сегодня)
    await database.delete_expired()
    assert await database.get_subscription(sub_id, USER) is not None


# ---------- Журнал уведомлений ----------

async def test_о_неизвестной_дате_цены_нет(database):
    sub_id = await add(database)
    assert await database.get_notified_price(sub_id, "2030-09-05") is None


async def test_save_notified_запоминает_цену(database):
    sub_id = await add(database)
    await database.save_notified(sub_id, "2030-09-05", 4200)
    assert await database.get_notified_price(sub_id, "2030-09-05") == 4200


async def test_save_notified_хранит_минимум_а_не_последнюю_цену(database):
    """Подорожавший билет не должен поднимать планку: иначе следующее падение
    цены до значения хуже прежнего будет считаться «подешевело»."""
    sub_id = await add(database)
    await database.save_notified(sub_id, "2030-09-05", 4200)
    await database.save_notified(sub_id, "2030-09-05", 4900)
    assert await database.get_notified_price(sub_id, "2030-09-05") == 4200


async def test_save_notified_понижает_цену_если_подешевело(database):
    sub_id = await add(database)
    await database.save_notified(sub_id, "2030-09-05", 4200)
    await database.save_notified(sub_id, "2030-09-05", 3900)
    assert await database.get_notified_price(sub_id, "2030-09-05") == 3900


async def test_журналы_разных_подписок_не_пересекаются(database):
    первая = await add(database)
    вторая = await add(database)
    await database.save_notified(первая, "2030-09-05", 4200)
    assert await database.get_notified_price(вторая, "2030-09-05") is None
