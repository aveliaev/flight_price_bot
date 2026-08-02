from datetime import date

import aiosqlite

from config import DB_PATH

CREATE_SQL = """
CREATE TABLE IF NOT EXISTS subscriptions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    origin TEXT NOT NULL,
    origin_name TEXT NOT NULL,
    destination TEXT NOT NULL,
    destination_name TEXT NOT NULL,
    date_from TEXT NOT NULL,
    date_to TEXT NOT NULL,
    max_price INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS notified (
    subscription_id INTEGER NOT NULL,
    departure_at TEXT NOT NULL,
    price INTEGER NOT NULL,
    PRIMARY KEY (subscription_id, departure_at)
);
"""


async def init() -> None:
    async with aiosqlite.connect(DB_PATH) as conn:
        await conn.executescript(CREATE_SQL)
        await conn.commit()


async def add_subscription(
    user_id: int,
    origin: str,
    origin_name: str,
    destination: str,
    destination_name: str,
    date_from: str,
    date_to: str,
    max_price: int,
) -> int:
    async with aiosqlite.connect(DB_PATH) as conn:
        cur = await conn.execute(
            "INSERT INTO subscriptions "
            "(user_id, origin, origin_name, destination, destination_name, date_from, date_to, max_price) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (user_id, origin, origin_name, destination, destination_name,
             date_from, date_to, max_price),
        )
        await conn.commit()
        return cur.lastrowid


async def list_subscriptions(user_id: int) -> list[dict]:
    async with aiosqlite.connect(DB_PATH) as conn:
        conn.row_factory = aiosqlite.Row
        cur = await conn.execute(
            "SELECT * FROM subscriptions WHERE user_id = ? ORDER BY id", (user_id,)
        )
        return [dict(r) for r in await cur.fetchall()]


async def all_subscriptions() -> list[dict]:
    async with aiosqlite.connect(DB_PATH) as conn:
        conn.row_factory = aiosqlite.Row
        cur = await conn.execute("SELECT * FROM subscriptions ORDER BY id")
        return [dict(r) for r in await cur.fetchall()]


async def get_subscription(sub_id: int, user_id: int) -> dict | None:
    async with aiosqlite.connect(DB_PATH) as conn:
        conn.row_factory = aiosqlite.Row
        cur = await conn.execute(
            "SELECT * FROM subscriptions WHERE id = ? AND user_id = ?", (sub_id, user_id)
        )
        row = await cur.fetchone()
        return dict(row) if row else None


# Поля подписки, которые разрешено менять
_EDITABLE = {
    "origin", "origin_name", "destination", "destination_name",
    "date_from", "date_to", "max_price",
}


async def update_subscription(sub_id: int, user_id: int, **fields) -> bool:
    """Обновляет указанные поля подписки. Возвращает True, если строка изменена."""
    fields = {k: v for k, v in fields.items() if k in _EDITABLE}
    if not fields:
        return False
    set_clause = ", ".join(f"{k} = ?" for k in fields)
    params = list(fields.values()) + [sub_id, user_id]
    async with aiosqlite.connect(DB_PATH) as conn:
        cur = await conn.execute(
            f"UPDATE subscriptions SET {set_clause} WHERE id = ? AND user_id = ?", params
        )
        # После изменения сбрасываем историю уведомлений, чтобы прислать заново
        await conn.execute("DELETE FROM notified WHERE subscription_id = ?", (sub_id,))
        await conn.commit()
        return cur.rowcount > 0


async def delete_subscription(sub_id: int, user_id: int) -> bool:
    async with aiosqlite.connect(DB_PATH) as conn:
        cur = await conn.execute(
            "DELETE FROM subscriptions WHERE id = ? AND user_id = ?", (sub_id, user_id)
        )
        await conn.execute("DELETE FROM notified WHERE subscription_id = ?", (sub_id,))
        await conn.commit()
        return cur.rowcount > 0


async def delete_expired() -> None:
    """Удаляет подписки, у которых весь диапазон дат уже в прошлом."""
    today = date.today().isoformat()
    async with aiosqlite.connect(DB_PATH) as conn:
        await conn.execute(
            "DELETE FROM notified WHERE subscription_id IN "
            "(SELECT id FROM subscriptions WHERE date_to < ?)",
            (today,),
        )
        await conn.execute("DELETE FROM subscriptions WHERE date_to < ?", (today,))
        await conn.commit()


async def get_notified_price(sub_id: int, departure_at: str) -> int | None:
    async with aiosqlite.connect(DB_PATH) as conn:
        cur = await conn.execute(
            "SELECT price FROM notified WHERE subscription_id = ? AND departure_at = ?",
            (sub_id, departure_at),
        )
        row = await cur.fetchone()
        return row[0] if row else None


async def save_notified(sub_id: int, departure_at: str, price: int) -> None:
    """Запоминает минимальную цену, о которой уже сообщали по этой дате вылета.

    Именно минимум: правило «уведомить повторно, только если цена упала» должно
    сравниваться с самым дешёвым показанным вариантом, иначе подорожавший билет
    поднимет планку и пользователь получит уведомление о цене хуже прежней.
    """
    async with aiosqlite.connect(DB_PATH) as conn:
        await conn.execute(
            "INSERT INTO notified (subscription_id, departure_at, price) VALUES (?, ?, ?) "
            "ON CONFLICT (subscription_id, departure_at) DO UPDATE "
            "SET price = MIN(notified.price, excluded.price)",
            (sub_id, departure_at, price),
        )
        await conn.commit()
