"""Teste ponta a ponta do fluxo distribuído OrderFlow (Gateway -> gRPC -> ZeroMQ -> Workers)."""

import os
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest

ROOT_DIR = Path(__file__).resolve().parent.parent


def _wait_until(predicate, timeout: float = 12.0, interval: float = 0.25):
    deadline = time.time() + timeout
    last_exc = None
    while time.time() < deadline:
        try:
            result = predicate()
            if result:
                return result
        except Exception as exc:  # pragma: no cover
            last_exc = exc
        time.sleep(interval)
    if last_exc:
        raise AssertionError(f"Timeout aguardando condição. Último erro: {last_exc}")
    raise AssertionError("Timeout aguardando condição.")


@pytest.fixture(scope="module")
def distributed_cluster(tmp_path_factory):
    data_dir = tmp_path_factory.mktemp("orderflow_data")
    env = os.environ.copy()
    env.update(
        {
            "PYTHONPATH": str(ROOT_DIR),
            "ORDERFLOW_DATA_DIR": str(data_dir),
            "AUTH_GRPC_PORT": "51051",
            "ORDERS_GRPC_PORT": "51052",
            "ZMQ_EVENTS_IN_PORT": "56555",
            "ZMQ_EVENTS_OUT_PORT": "56556",
            "ZMQ_TASKS_IN_PORT": "56557",
            "ZMQ_TASKS_OUT_PORT": "56558",
            "GATEWAY_PORT": "8100",
            "PAYMENT_DELAY_SEC": "0.2",
        }
    )

    procs = []

    def spawn(module: str, extra: dict | None = None):
        proc_env = env.copy()
        if extra:
            proc_env.update(extra)
        p = subprocess.Popen(
            [sys.executable, "-m", module],
            cwd=str(ROOT_DIR),
            env=proc_env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        procs.append(p)
        return p

    try:
        spawn("services.zmq_broker.main")
        time.sleep(0.5)
        spawn("services.auth_service.server")
        spawn("services.orders_service.server")
        spawn("services.payment_worker.worker", {"WORKER_ID": "test-worker-1"})
        spawn("services.payment_worker.worker", {"WORKER_ID": "test-worker-2"})
        spawn("services.notification_worker.worker")
        time.sleep(0.6)
        spawn("services.gateway.main")

        base_url = "http://127.0.0.1:8100"

        def is_healthy():
            r = httpx.get(f"{base_url}/api/health", timeout=2.0)
            return r.status_code == 200 and r.json().get("overall") == "UP"

        _wait_until(is_healthy, timeout=15.0)
        yield base_url
    finally:
        for p in procs:
            p.terminate()
        for p in procs:
            try:
                p.wait(timeout=3)
            except subprocess.TimeoutExpired:
                p.kill()


def test_full_distributed_order_and_saga_flow(distributed_cluster):
    base_url = distributed_cluster
    client = httpx.Client(base_url=base_url, timeout=5.0)

    # 1. Registro via Gateway -> gRPC AuthService
    reg = client.post(
        "/api/auth/register",
        json={"name": "Teste Distribuído", "email": "teste@orderflow.dev", "password": "secret123"},
    )
    assert reg.status_code == 200, reg.text
    token = reg.json()["token"]
    headers = {"Authorization": f"Bearer {token}"}

    # 2. Catálogo via Gateway -> gRPC OrdersService
    prods = client.get("/api/products").json()["products"]
    assert len(prods) >= 1
    target_product = prods[0]
    initial_stock = target_product["stock"]

    # 3. Pedido aprovado (PIX) -> gRPC CreateOrder -> ZMQ Task Queue -> Payment Worker -> ZMQ Event Bus -> PAID
    res_ok = client.post(
        "/api/orders",
        headers=headers,
        json={"payment_method": "PIX", "items": [{"product_id": target_product["id"], "quantity": 2}]},
    )
    assert res_ok.status_code == 201, res_ok.text
    order_ok_id = res_ok.json()["order"]["id"]

    def order_paid():
        r = client.get(f"/api/orders/{order_ok_id}", headers=headers)
        o = r.json()["order"]
        return o if o["status"] == "PAID" else None

    paid_order = _wait_until(order_paid, timeout=10.0)
    assert paid_order["processed_by"] in {"test-worker-1", "test-worker-2"}

    stock_after_paid = next(
        p["stock"] for p in client.get("/api/products").json()["products"] if p["id"] == target_product["id"]
    )
    assert stock_after_paid == initial_stock - 2

    # 4. Pedido recusado (CARD_DECLINED) -> Saga de compensação estorna estoque
    res_fail = client.post(
        "/api/orders",
        headers=headers,
        json={"payment_method": "CARD_DECLINED", "items": [{"product_id": target_product["id"], "quantity": 3}]},
    )
    assert res_fail.status_code == 201, res_fail.text
    order_fail_id = res_fail.json()["order"]["id"]

    def order_cancelled():
        r = client.get(f"/api/orders/{order_fail_id}", headers=headers)
        o = r.json()["order"]
        return o if o["status"] == "CANCELLED" else None

    _wait_until(order_cancelled, timeout=10.0)

    stock_after_cancel = next(
        p["stock"] for p in client.get("/api/products").json()["products"] if p["id"] == target_product["id"]
    )
    assert stock_after_cancel == stock_after_paid

    # 5. Trilha de auditoria gravada pelo Notification Worker via ZMQ SUB
    def has_all_topics():
        evs = client.get("/api/events?limit=30").json()["events"]
        topics = {e["topic"] for e in evs}
        return {"order.created", "payment.approved", "payment.rejected"}.issubset(topics)

    assert _wait_until(has_all_topics, timeout=8.0)
