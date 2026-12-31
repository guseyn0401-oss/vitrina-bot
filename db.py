import os
from datetime import datetime, timedelta, timezone

import aiosqlite

DB_PATH = os.environ.get("DB_PATH", os.path.join("data", "bot.db"))

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY,
    username TEXT,
    first_name TEXT,
    referrer_id INTEGER,
    created_at TEXT NOT NULL,
    blocked INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS admins (
    user_id INTEGER PRIMARY KEY
);
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS products (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL,
    title TEXT NOT NULL,
    description TEXT NOT NULL,
    price INTEGER NOT NULL DEFAULT 0,
    file_type TEXT,
    file_id TEXT,
    body TEXT,
    active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS ads (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    category TEXT NOT NULL,
    title TEXT NOT NULL,
    text TEXT NOT NULL,
    photo_id TEXT,
    status TEXT NOT NULL,
    price_paid INTEGER NOT NULL DEFAULT 0,
    pinned_until TEXT,
    created_at TEXT NOT NULL,
    expires_at TEXT
);
CREATE TABLE IF NOT EXISTS orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    kind TEXT NOT NULL,
    product_id INTEGER,
    ad_id INTEGER,
    amount INTEGER NOT NULL,
    status TEXT NOT NULL,
    charge_id TEXT UNIQUE,
    payload TEXT UNIQUE,
    created_at TEXT NOT NULL,
    paid_at TEXT
);
CREATE TABLE IF NOT EXISTS leads (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    product_id INTEGER,
    phone TEXT NOT NULL,
    comment TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ad_id INTEGER NOT NULL,
    from_id INTEGER NOT NULL,
    to_id INTEGER NOT NULL,
    text TEXT NOT NULL,
    created_at TEXT NOT NULL
);
"""

DEFAULTS = {
    "city": "",
    "shop_info": "",
    "ad_price": "15",
    "pin_price": "30",
    "ad_days": "14",
    "pin_days": "7",
}


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def plus_days(days: int) -> str:
    return (datetime.now(timezone.utc) + timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")


def _conn():
    os.makedirs(os.path.dirname(DB_PATH) or ".", exist_ok=True)
    return aiosqlite.connect(DB_PATH)


async def init() -> None:
    async with _conn() as db:
        await db.executescript(SCHEMA)
        for key, value in DEFAULTS.items():
            await db.execute(
                "INSERT OR IGNORE INTO settings(key, value) VALUES(?, ?)",
                (key, value),
            )
        await db.commit()


async def ensure_user(user_id: int, username: str | None, first_name: str | None) -> None:
    async with _conn() as db:
        await db.execute(
            """
            INSERT INTO users(id, username, first_name, created_at)
            VALUES(?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                username=excluded.username,
                first_name=excluded.first_name,
                blocked=0
            """,
            (user_id, username, first_name, now()),
        )
        await db.commit()


async def set_referrer(user_id: int, referrer_id: int) -> None:
    if user_id == referrer_id:
        return
    async with _conn() as db:
        await db.execute(
            "UPDATE users SET referrer_id=? WHERE id=? AND referrer_id IS NULL",
            (referrer_id, user_id),
        )
        await db.commit()


async def has_admins() -> bool:
    async with _conn() as db:
        cur = await db.execute("SELECT 1 FROM admins LIMIT 1")
        return await cur.fetchone() is not None


async def add_admin(user_id: int) -> None:
    async with _conn() as db:
        await db.execute("INSERT OR IGNORE INTO admins(user_id) VALUES(?)", (user_id,))
        await db.commit()


async def admin_ids() -> list[int]:
    async with _conn() as db:
        cur = await db.execute("SELECT user_id FROM admins")
        return [row[0] for row in await cur.fetchall()]


async def is_admin(user_id: int) -> bool:
    async with _conn() as db:
        cur = await db.execute("SELECT 1 FROM admins WHERE user_id=?", (user_id,))
        return await cur.fetchone() is not None


async def get_setting(key: str, default: str = "") -> str:
    async with _conn() as db:
        cur = await db.execute("SELECT value FROM settings WHERE key=?", (key,))
        row = await cur.fetchone()
        return row[0] if row else default


async def set_setting(key: str, value: str) -> None:
    async with _conn() as db:
        await db.execute(
            "INSERT INTO settings(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, value),
        )
        await db.commit()


async def add_product(kind, title, description, price, file_type, file_id, body) -> int:
    async with _conn() as db:
        cur = await db.execute(
            """
            INSERT INTO products(kind, title, description, price, file_type, file_id, body, created_at)
            VALUES(?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (kind, title, description, price, file_type, file_id, body, now()),
        )
        await db.commit()
        return cur.lastrowid


async def list_products(active_only: bool = True) -> list[dict]:
    sql = "SELECT * FROM products"
    if active_only:
        sql += " WHERE active=1"
    sql += " ORDER BY id DESC"
    async with _conn() as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(sql)
        return [dict(row) for row in await cur.fetchall()]


async def get_product(product_id: int) -> dict | None:
    async with _conn() as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute("SELECT * FROM products WHERE id=?", (product_id,))
        row = await cur.fetchone()
        return dict(row) if row else None


async def set_product_active(product_id: int, active: int) -> None:
    async with _conn() as db:
        await db.execute("UPDATE products SET active=? WHERE id=?", (active, product_id))
        await db.commit()


async def delete_product(product_id: int) -> None:
    async with _conn() as db:
        await db.execute("DELETE FROM products WHERE id=?", (product_id,))
        await db.commit()


async def create_ad(user_id, category, title, text, photo_id, status="draft") -> int:
    async with _conn() as db:
        cur = await db.execute(
            """
            INSERT INTO ads(user_id, category, title, text, photo_id, status, created_at)
            VALUES(?, ?, ?, ?, ?, ?, ?)
            """,
            (user_id, category, title, text, photo_id, status, now()),
        )
        await db.commit()
        return cur.lastrowid


async def get_ad(ad_id: int) -> dict | None:
    async with _conn() as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute("SELECT * FROM ads WHERE id=?", (ad_id,))
        row = await cur.fetchone()
        return dict(row) if row else None


async def expire_ads() -> None:
    async with _conn() as db:
        await db.execute(
            "UPDATE ads SET status='expired' WHERE status='active' AND expires_at IS NOT NULL AND expires_at < ?",
            (now(),),
        )
        await db.commit()


async def list_ads(category: str | None, limit: int, offset: int) -> list[dict]:
    await expire_ads()
    sql = "SELECT * FROM ads WHERE status='active'"
    args: list = []
    if category:
        sql += " AND category=?"
        args.append(category)
    sql += " ORDER BY CASE WHEN pinned_until IS NOT NULL AND pinned_until > ? THEN 1 ELSE 0 END DESC, id DESC LIMIT ? OFFSET ?"
    args.extend([now(), limit, offset])
    async with _conn() as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(sql, args)
        return [dict(row) for row in await cur.fetchall()]


async def count_ads(category: str | None = None) -> int:
    await expire_ads()
    sql = "SELECT COUNT(*) FROM ads WHERE status='active'"
    args: list = []
    if category:
        sql += " AND category=?"
        args.append(category)
    async with _conn() as db:
        cur = await db.execute(sql, args)
        row = await cur.fetchone()
        return row[0]


async def my_ads(user_id: int) -> list[dict]:
    async with _conn() as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            "SELECT * FROM ads WHERE user_id=? ORDER BY id DESC LIMIT 20",
            (user_id,),
        )
        return [dict(row) for row in await cur.fetchall()]


async def activate_ad(ad_id: int, days: int, price_paid: int) -> None:
    async with _conn() as db:
        await db.execute(
            """
            UPDATE ads SET status='active', price_paid=?, expires_at=?
            WHERE id=?
            """,
            (price_paid, plus_days(days), ad_id),
        )
        await db.commit()


async def pin_ad(ad_id: int, days: int) -> None:
    async with _conn() as db:
        await db.execute(
            "UPDATE ads SET pinned_until=? WHERE id=? AND status='active'",
            (plus_days(days), ad_id),
        )
        await db.commit()


async def set_ad_status(ad_id: int, status: str) -> None:
    async with _conn() as db:
        await db.execute("UPDATE ads SET status=? WHERE id=?", (status, ad_id))
        await db.commit()


async def create_order(user_id, kind, amount, product_id=None, ad_id=None) -> int:
    async with _conn() as db:
        cur = await db.execute(
            """
            INSERT INTO orders(user_id, kind, product_id, ad_id, amount, status, created_at)
            VALUES(?, ?, ?, ?, ?, 'pending', ?)
            """,
            (user_id, kind, product_id, ad_id, amount, now()),
        )
        order_id = cur.lastrowid
        payload = f"o{order_id}"
        await db.execute("UPDATE orders SET payload=? WHERE id=?", (payload, order_id))
        await db.commit()
        return order_id


async def get_order(order_id: int) -> dict | None:
    async with _conn() as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute("SELECT * FROM orders WHERE id=?", (order_id,))
        row = await cur.fetchone()
        return dict(row) if row else None


async def get_order_by_payload(payload: str) -> dict | None:
    async with _conn() as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute("SELECT * FROM orders WHERE payload=?", (payload,))
        row = await cur.fetchone()
        return dict(row) if row else None


async def mark_paid(order_id: int, charge_id: str) -> bool:
    async with _conn() as db:
        cur = await db.execute(
            """
            UPDATE orders SET status='paid', charge_id=?, paid_at=?
            WHERE id=? AND status='pending'
            """,
            (charge_id, now(), order_id),
        )
        await db.commit()
        return cur.rowcount == 1


async def mark_refunded(charge_id: str) -> None:
    async with _conn() as db:
        await db.execute(
            "UPDATE orders SET status='refunded' WHERE charge_id=?",
            (charge_id,),
        )
        await db.commit()


async def charge_exists(charge_id: str) -> bool:
    async with _conn() as db:
        cur = await db.execute("SELECT 1 FROM orders WHERE charge_id=?", (charge_id,))
        return await cur.fetchone() is not None


async def user_orders(user_id: int) -> list[dict]:
    async with _conn() as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            """
            SELECT * FROM orders
            WHERE user_id=? AND status='paid' AND kind='digital'
            ORDER BY id DESC LIMIT 15
            """,
            (user_id,),
        )
        return [dict(row) for row in await cur.fetchall()]


async def recent_paid(user_id: int, limit: int = 5) -> list[dict]:
    async with _conn() as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            """
            SELECT * FROM orders
            WHERE user_id=? AND status='paid' AND charge_id IS NOT NULL
            ORDER BY id DESC LIMIT ?
            """,
            (user_id, limit),
        )
        return [dict(row) for row in await cur.fetchall()]


async def recent_charges(limit: int = 8) -> list[dict]:
    async with _conn() as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            """
            SELECT * FROM orders
            WHERE status='paid' AND charge_id IS NOT NULL
            ORDER BY id DESC LIMIT ?
            """,
            (limit,),
        )
        return [dict(row) for row in await cur.fetchall()]


async def pending_recent(user_id: int, minutes: int = 60) -> int:
    since = (datetime.now(timezone.utc) - timedelta(minutes=minutes)).strftime("%Y-%m-%dT%H:%M:%SZ")
    async with _conn() as db:
        cur = await db.execute(
            "SELECT COUNT(*) FROM orders WHERE user_id=? AND status='pending' AND created_at>?",
            (user_id, since),
        )
        row = await cur.fetchone()
        return row[0]


async def stats() -> dict:
    async with _conn() as db:
        users = (await (await db.execute("SELECT COUNT(*) FROM users")).fetchone())[0]
        ads = (await (await db.execute("SELECT COUNT(*) FROM ads WHERE status='active'")).fetchone())[0]
        cur = await db.execute(
            """
            SELECT
                COUNT(*),
                COALESCE(SUM(amount), 0),
                COALESCE(SUM(CASE WHEN paid_at >= ? THEN amount ELSE 0 END), 0),
                COALESCE(SUM(CASE WHEN paid_at >= ? THEN 1 ELSE 0 END), 0)
            FROM orders WHERE status='paid'
            """,
            (now()[:10], now()[:10]),
        )
        row = await cur.fetchone()
        by_kind = await db.execute(
            "SELECT kind, COUNT(*), COALESCE(SUM(amount), 0) FROM orders WHERE status='paid' GROUP BY kind"
        )
        kinds = {r[0]: {"count": r[1], "stars": r[2]} for r in await by_kind.fetchall()}
        return {
            "users": users,
            "ads": ads,
            "paid_count": row[0],
            "stars": row[1],
            "stars_today": row[2],
            "paid_today": row[3],
            "kinds": kinds,
        }


async def all_user_ids() -> list[int]:
    async with _conn() as db:
        cur = await db.execute("SELECT id FROM users WHERE blocked=0")
        return [row[0] for row in await cur.fetchall()]


async def set_blocked(user_id: int) -> None:
    async with _conn() as db:
        await db.execute("UPDATE users SET blocked=1 WHERE id=?", (user_id,))
        await db.commit()


async def add_lead(user_id, product_id, phone, comment) -> int:
    async with _conn() as db:
        cur = await db.execute(
            "INSERT INTO leads(user_id, product_id, phone, comment, created_at) VALUES(?, ?, ?, ?, ?)",
            (user_id, product_id, phone, comment, now()),
        )
        await db.commit()
        return cur.lastrowid


async def log_msg(ad_id: int, from_id: int, to_id: int, text: str) -> None:
    async with _conn() as db:
        await db.execute(
            "INSERT INTO messages(ad_id, from_id, to_id, text, created_at) VALUES(?, ?, ?, ?, ?)",
            (ad_id, from_id, to_id, text[:800], now()),
        )
        await db.commit()


async def has_msg(ad_id: int, from_id: int, to_id: int) -> bool:
    async with _conn() as db:
        cur = await db.execute(
            "SELECT 1 FROM messages WHERE ad_id=? AND from_id=? AND to_id=? LIMIT 1",
            (ad_id, from_id, to_id),
        )
        return await cur.fetchone() is not None


async def user_brief(user_id: int) -> dict | None:
    async with _conn() as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute("SELECT * FROM users WHERE id=?", (user_id,))
        row = await cur.fetchone()
        return dict(row) if row else None
