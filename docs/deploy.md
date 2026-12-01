# Guia de Compilação, Deploy e Testes — OrderFlow Distributed

Este guia cobre a compilação dos contratos gRPC e a execução do sistema **sem necessidade de Docker**, tanto em uma única máquina (múltiplos processos) quanto distribuído em **várias máquinas na rede local**.

---

## Pré-requisitos

- **Python 3.10+** instalado e disponível no `PATH`
- `pip` (gerenciador de pacotes Python)
- Portas TCP livres: `8000` (Gateway), `50051` (Auth gRPC), `50052` (Orders gRPC), `5555`–`5558` (ZeroMQ Broker)

---

## 1. Instalação das Dependências

### Windows (PowerShell)

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### Linux / macOS

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

---

## 2. Compilação dos Contratos gRPC (`.proto`)

Os arquivos `proto/auth.proto` e `proto/orders.proto` precisam ser compilados para gerar os stubs Python em `shared/generated/`.

### Windows (PowerShell)

```powershell
.\scripts\build.ps1
```

### Linux / macOS

```bash
bash scripts/build.sh
```

---

## 3. Deploy Local (Máquina Única com 7 Processos)

### Windows (PowerShell)

```powershell
.\scripts\start_all.ps1
```

O script inicia automaticamente:
1. `zmq-broker` (portas `5555`–`5558`)
2. `auth-service` (gRPC `:50051`)
3. `orders-service` (gRPC `:50052`)
4. `payment-worker-1` (réplica 1 de pagamentos)
5. `payment-worker-2` (réplica 2 de pagamentos)
6. `notification-worker` (auditoria e notificações)
7. `api-gateway` (FastAPI + Web UI `:8000`)

Para encerrar todos os processos:

```powershell
.\scripts\stop_all.ps1
```

### Linux / macOS

```bash
bash scripts/start_all.sh
```
*(Pressione `Ctrl+C` para encerrar todos os processos automaticamente.)*

---

## 4. Deploy Distribuído em Múltiplos Hosts (Rede Local)

Todos os endereços são configuráveis via variáveis de ambiente (`shared/config.py`). Suponha 3 máquinas na mesma rede:

- **Host A (`192.168.1.10`)** — Broker ZeroMQ + Auth Service
- **Host B (`192.168.1.11`)** — Orders Service + Workers
- **Host C (`192.168.1.12`)** — API Gateway & Interface Web

```powershell
# No Host A (192.168.1.10):
$env:ZMQ_BIND_HOST="0.0.0.0"
python -m services.zmq_broker.main
# Em outro terminal do Host A:
python -m services.auth_service.server

# No Host B (192.168.1.11):
$env:ZMQ_BROKER_HOST="192.168.1.10"
python -m services.orders_service.server
# Em outros terminais do Host B (com ZMQ_BROKER_HOST="192.168.1.10"):
$env:WORKER_ID="payment-worker-hostB-1"; python -m services.payment_worker.worker
python -m services.notification_worker.worker

# No Host C (192.168.1.12):
$env:AUTH_GRPC_HOST="192.168.1.10"
$env:ORDERS_GRPC_HOST="192.168.1.11"
$env:ZMQ_BROKER_HOST="192.168.1.10"
$env:GATEWAY_HOST="0.0.0.0"
python -m services.gateway.main
```

---

## 5. Executando os Testes Automatizados

O teste ponta a ponta (`tests/test_distributed_flow.py`) sobe todo o cluster distribuído em portas temporárias isoladas e valida:
- Registro e login via gRPC (`AuthService`)
- Validação de token JWT via gRPC
- Criação de pedido aprovado (`PENDING` → `PAID`) via gRPC + ZeroMQ + Payment Worker
- Criação de pedido recusado (`CARD_DECLINED` → `CANCELLED`) com estorno automático de estoque (Saga)
- Registro de eventos de auditoria pelo `notification-worker`

```powershell
pytest -v
```
