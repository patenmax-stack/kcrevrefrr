import sqlite3
from typing import Any, Optional
from config import DB_PATH


def get_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    with get_connection() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS products (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                category TEXT NOT NULL CHECK(category IN ('username', 'gift')),
                name TEXT NOT NULL,
                price REAL NOT NULL,
                description TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            )
            """
        )
        defaults = {
            "ton_rate": "5.50",
            "requisites": "UQxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx (TON) / ????? ?? ???????",
            "support_contact": "@admin",
            "payments_enabled": "1",
            "payment_provider": "cryptobot",
            "cryptobot_token": "",
            "payment_asset": "TON",
            "custom_gateway_url": "",
        }
        for key, val in defaults.items():
            conn.execute(
                "INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)",
                (key, val),
            )
        conn.commit()


def get_setting(key: str, default: str = "") -> str:
    with get_connection() as conn:
        row = conn.execute(
            "SELECT value FROM settings WHERE key = ?", (key,)
        ).fetchone()
        return str(row["value"]) if row else default


def set_setting(key: str, value: str) -> None:
    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO settings (key, value) VALUES (?, ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value
            """,
            (key, value),
        )
        conn.commit()


def get_all_settings() -> dict[str, str]:
    with get_connection() as conn:
        rows = conn.execute("SELECT key, value FROM settings").fetchall()
        return {str(r["key"]): str(r["value"]) for r in rows}


def add_product(category: str, name: str, price: float, description: str) -> int:
    with get_connection() as conn:
        cur = conn.execute(
            """
            INSERT INTO products (category, name, price, description)
            VALUES (?, ?, ?, ?)
            """,
            (category, name, price, description),
        )
        conn.commit()
        return int(cur.lastrowid)


def list_products(category: Optional[str] = None) -> list[dict[str, Any]]:
    with get_connection() as conn:
        if category:
            rows = conn.execute(
                "SELECT id, category, name, price, description FROM products WHERE category = ? ORDER BY id DESC",
                (category,),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT id, category, name, price, description FROM products ORDER BY id DESC"
            ).fetchall()
        return [dict(r) for r in rows]


def get_product(product_id: int) -> Optional[dict[str, Any]]:
    with get_connection() as conn:
        row = conn.execute(
            "SELECT id, category, name, price, description FROM products WHERE id = ?",
            (product_id,),
        ).fetchone()
        return dict(row) if row else None


def update_product_price(product_id: int, new_price: float) -> bool:
    with get_connection() as conn:
        cur = conn.execute(
            "UPDATE products SET price = ? WHERE id = ?", (new_price, product_id)
        )
        conn.commit()
        return cur.rowcount > 0


def delete_product(product_id: int) -> bool:
    with get_connection() as conn:
        cur = conn.execute("DELETE FROM products WHERE id = ?", (product_id,))
        conn.commit()
        return cur.rowcount > 0