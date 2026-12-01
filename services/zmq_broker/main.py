"""Broker ZeroMQ (ZMQ) do OrderFlow Distributed.

Fornece dois canais de mensageria distribuída simultâneos:
1. Event Bus (XSUB -> XPUB): difusão de eventos de domínio (order.created, payment.approved, payment.rejected).
2. Task Queue (PULL -> PUSH): distribuição balanceada (round-robin) de tarefas de pagamento entre workers.
"""

import logging
import os
import signal
import sys
import threading
import time

import zmq

from shared.config import (
    ZMQ_EVENTS_IN_PORT,
    ZMQ_EVENTS_OUT_PORT,
    ZMQ_TASKS_IN_PORT,
    ZMQ_TASKS_OUT_PORT,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [ZMQ-BROKER] %(levelname)s %(message)s",
)
logger = logging.getLogger("zmq_broker")


def run_event_bus(ctx: zmq.Context, bind_host: str) -> None:
    frontend = ctx.socket(zmq.XSUB)
    backend = ctx.socket(zmq.XPUB)
    frontend.bind(f"tcp://{bind_host}:{ZMQ_EVENTS_IN_PORT}")
    backend.bind(f"tcp://{bind_host}:{ZMQ_EVENTS_OUT_PORT}")
    logger.info(
        "Event Bus ativo: XSUB=tcp://%s:%d -> XPUB=tcp://%s:%d",
        bind_host,
        ZMQ_EVENTS_IN_PORT,
        bind_host,
        ZMQ_EVENTS_OUT_PORT,
    )
    try:
        zmq.proxy(frontend, backend)
    except zmq.ContextTerminated:
        pass
    finally:
        frontend.close(linger=0)
        backend.close(linger=0)


def run_task_queue(ctx: zmq.Context, bind_host: str) -> None:
    frontend = ctx.socket(zmq.PULL)
    backend = ctx.socket(zmq.PUSH)
    frontend.bind(f"tcp://{bind_host}:{ZMQ_TASKS_IN_PORT}")
    backend.bind(f"tcp://{bind_host}:{ZMQ_TASKS_OUT_PORT}")
    logger.info(
        "Task Queue ativa: PULL=tcp://%s:%d -> PUSH=tcp://%s:%d",
        bind_host,
        ZMQ_TASKS_IN_PORT,
        bind_host,
        ZMQ_TASKS_OUT_PORT,
    )
    try:
        zmq.proxy(frontend, backend)
    except zmq.ContextTerminated:
        pass
    finally:
        frontend.close(linger=0)
        backend.close(linger=0)


def main() -> None:
    bind_host = os.getenv("ZMQ_BIND_HOST", "*")
    ctx = zmq.Context()

    t_events = threading.Thread(target=run_event_bus, args=(ctx, bind_host), daemon=True)
    t_tasks = threading.Thread(target=run_task_queue, args=(ctx, bind_host), daemon=True)
    t_events.start()
    t_tasks.start()

    stop_event = threading.Event()

    def handle_signal(signum, frame):
        logger.info("Sinal %s recebido. Encerrando ZMQ Broker...", signum)
        stop_event.set()

    signal.signal(signal.SIGINT, handle_signal)
    signal.signal(signal.SIGTERM, handle_signal)

    logger.info("ZMQ Broker pronto e aguardando conexões.")
    try:
        while not stop_event.is_set():
            time.sleep(0.5)
    finally:
        ctx.term()
        logger.info("ZMQ Broker encerrado.")


if __name__ == "__main__":
    main()
