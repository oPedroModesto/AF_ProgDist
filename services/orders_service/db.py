import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Optional, Tuple

from shared.config import ORDERS_DB_PATH

SEED_PRODUCTS = [
    ("SKU-101", "Teclado Mecânico Compacto", "Switch tátil, layout ABNT2 e conexão USB-C", 349.90, 25),
    ("SKU-102", "Mouse Sem Fio Ergonômico", "Sensor óptico 4000 DPI, recarregável", 189.50, 40),
    ("SKU-103", "Monitor IPS 27\" 144Hz", "Resolução QHD com suporte articulado", 1599.00, 12),
    ("SKU-104", "Headset Noise Cancelling", "Microfone removível e áudio espacial", 429.00, 18),
    ("SKU-105", "SSD NVMe 1TB Gen4", "Leitura até 7000 MB/s para alta performance", 519.90, 30),
    ("SKU-106", "Hub USB-C 8-em-1", "HDMI 4K, Ethernet Gigabit e Power Delivery 100W", 239.00, 35),
]


def get_connection() -> sqlite3.Connection:
    Path(ORDERS_DB_PATH).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(ORDERS_DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    with get_connection() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS products (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                sku TEXT NOT NULL UNIQUE,
                name TEXT NOT NULL,
                description TEXT NOT NULL,
                price REAL NOT NULL,
                stock INTEGER NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS orders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                user_email TEXT NOT NULL,
                status TEXT NOT NULL,
                total_amount REAL NOT NULL,
                payment_method TEXT NOT NULL,
                processed_by TEXT NOT NULL DEFAULT '',
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS order_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                order_id INTEGER NOT NULL,
                product_id INTEGER NOT NULL,
                product_name TEXT NOT NULL,
                quantity INTEGER NOT NULL,
                unit_price REAL NOT NULL,
                FOREIGN KEY (order_id) REFERENCES orders(id)
            )
            """
        )
        count = conn.execute("SELECT COUNT(*) AS c FROM products").fetchone()["c"]
        if count == 0:
            conn.executemany(
                "INSERT INTO products (sku, name, description, price, stock) VALUES (?, ?, ?, ?, ?)",
                SEED_PRODUCTS,
            )
        conn.commit()


def list_products() -> List[dict]:
    with get_connection() as conn:
        rows = conn.execute("SELECT id, sku, name, description, price, stock FROM products ORDER BY id").fetchall()
        return [dict(r) for r in rows]


def create_order(
    user_id: int,
    user_email: str,
    payment_method: str,
    items: List[Tuple[int, int]],
) -> Tuple[Optional[dict], Optional[str]]:
    if not items:
        return None, "O pedido precisa conter ao menos um item."

    now = datetime.now(timezone.utc).isoformat()
    with get_connection() as conn:
        resolved_items = []
        total = 0.0

        for product_id, qty in items:
            if qty <= 0:
                return None, "Quantidade deve ser maior que zero."
            prod = conn.execute(
                "SELECT id, name, price, stock FROM products WHERE id = ?",
                (product_id,),
            ).fetchone()
            if not prod:
                return None, f"Produto ID {product_id} não encontrado."
            if prod["stock"] < qty:
                return None, f"Estoque insuficiente para '{prod['name']}' (disponível: {prod['stock']})."
            resolved_items.append(
                {
                    "product_id": prod["id"],
                    "product_name": prod["name"],
                    "quantity": qty,
                    "unit_price": float(prod["price"]),
                }
            )
            total += float(prod["price"]) * qty

        total = round(total, 2)

        for item in resolved_items:
            conn.execute(
                "UPDATE products SET stock = stock - ? WHERE id = ?",
                (item["quantity"], item["product_id"]),
            )

        cur = conn.execute(
            """
            INSERT INTO orders (user_id, user_email, status, total_amount, payment_method, processed_by, notes, created_at, updated_at)
            VALUES (?, ?, 'PENDING', ?, ?, '', 'Aguardando processamento de pagamento na fila ZMQ', ?, ?)
            """,
            (user_id, user_email, total, payment_method, now, now),
        )
        order_id = cur.lastrowid

        for item in resolved_items:
            conn.execute(
                """
                INSERT INTO order_items (order_id, product_id, product_name, quantity, unit_price)
                VALUES (?, ?, ?, ?, ?)
                """,
                (order_id, item["product_id"], item["product_name"], item["quantity"], item["unit_price"]),
            )
        conn.commit()
        return get_order(order_id), None


def _hydrate_order(conn: sqlite3.Connection, row: sqlite3.Row) -> dict:
    order = dict(row)
    items = conn.execute(
        "SELECT product_id, product_name, quantity, unit_price FROM order_items WHERE order_id = ?",
        (order["id"],),
    ).fetchall()
    order["items"] = [dict(i) for i in items]
    return order


def get_order(order_id: int) -> Optional[dict]:
    with get_connection() as conn:
        row = conn.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
        if not row:
            return None
        return _hydrate_order(conn, row)


def list_orders(user_id: int, include_all: bool = False) -> List[dict]:
    with get_connection() as conn:
        if include_all:
            rows = conn.execute("SELECT * FROM orders ORDER BY id DESC LIMIT 100").fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM orders WHERE user_id = ? ORDER BY id DESC LIMIT 100",
                (user_id,),
            ).fetchall()
        return [_hydrate_order(conn, r) for r in rows]


def apply_payment_result(order_id: int, approved: bool, worker_id: str, reason: str) -> Optional[dict]:
    now = datetime.now(timezone.utc).isoformat()
    new_status = "PAID" if approved else "CANCELLED"
    with get_connection() as conn:
        row = conn.execute("SELECT status FROM orders WHERE id = ?", (order_id,)).fetchone()
        if not row:
            return None
        # Idempotência simples: só atualiza se ainda estiver PENDING
        if row["status"] != "PENDING":
            return get_order(order_id)

        conn.execute(
            """
            UPDATE orders
            SET status = ?, processed_by = ?, notes = ?, updated_at = ?
            WHERE id = ?
            """,
            (new_status, worker_id, reason, now, order_id),
        )

        # Compensação distribuída (Saga): estorna estoque em caso de rejeição
        if not approved:
            items = conn.execute(
                "SELECT product_id, quantity FROM order_items WHERE order_id = ?",
                (order_id,),
            ).fetchall()
            for item in items:
                conn.execute(
                    "UPDATE products SET stock = stock + ? WHERE id = ?",
                    (item["quantity"], item["product_id"]),
                )
        conn.commit()
        return get_order(order_id)
