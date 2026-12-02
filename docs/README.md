# OrderFlow Distributed — Sistema Distribuído Multi-Tier de Gestão e Processamento de Pedidos

## Integrantes

| # | Nome Completo | RA / Matrícula |
|---|---------------|----------------|
| 1 | *Eduardo Senciati Piratello* | *212199* |
| 2 | *Juliane Zaetum de Oliveira* | *212146* |
| 3 | *Larissa Cezar Eringer* | *212109* |
| 4 | *Pedro Henrique Cavalheiro Modesto* | *222255* |
| 5 | *Guilherme Grossi de Almeida* | *222707* |

---

## Vídeo de Demonstração (< 5 min)

- **Link do vídeo:** https://youtu.be/YXzqLjh_rpI

---

## Resumo da Solução

O **OrderFlow Distributed** é uma aplicação distribuída **multi-tier** para gestão de catálogo, autenticação de usuários e processamento assíncrono de pedidos e pagamentos. O objetivo é demonstrar, de forma prática e executável em qualquer máquina sem depender de Docker, os principais padrões de sistemas distribuídos modernos:

- **Comunicação síncrona fortemente tipada via gRPC (HTTP/2 + Protocol Buffers)** entre o API Gateway e os microsserviços de domínio (`auth-service` e `orders-service`).
- **Mensageria assíncrona desacoplada via ZeroMQ (ZMQ)** com dois canais simultâneos:
  - **Task Queue (`PULL`/`PUSH`)** para distribuição balanceada em *round-robin* de pagamentos entre múltiplas réplicas de workers (`payment-worker-1`, `payment-worker-2`, ...).
  - **Event Bus (`XSUB`/`XPUB`)** para difusão de eventos de domínio (`order.created`, `payment.approved`, `payment.rejected`).
- **Persistência isolada por microsserviço** (*Database per Service* com SQLite: `auth.db`, `orders.db` e `audit.db`).
- **Consistência eventual com compensação (Saga Pattern)**: quando um pagamento é rejeitado por um worker assíncrono, o `orders-service` recebe o evento `payment.rejected` via ZeroMQ, marca o pedido como `CANCELLED` e estorna automaticamente o estoque reservado.

### Quantidade de Módulos e Funcionamento

A solução é composta por **6 módulos distribuídos** (executados como **7 processos independentes**, pois o worker de pagamentos sobe por padrão com 2 réplicas para demonstrar balanceamento de carga):

| # | Módulo | Protocolo / Papel | Resumo de Funcionamento |
|---|--------|-------------------|-------------------------|
| 1 | **API Gateway & Web UI** (`services/gateway`) | HTTP/REST + Cliente gRPC (porta `8000`) | Ponto único de entrada para o navegador. Serve a interface web, traduz requisições REST para chamadas gRPC ao `auth-service` e `orders-service`, verifica saúde dos nós (`/api/health`) e exibe a trilha de eventos distribuídos (`/api/events`). |
| 2 | **Auth Service** (`services/auth_service`) | Servidor gRPC (porta `50051`) + `auth.db` | Responsável por cadastro (`Register`), login (`Login`) com hash PBKDF2-HMAC-SHA256, emissão e validação de tokens JWT (`ValidateToken`) e verificação de saúde (`HealthCheck`). |
| 3 | **Orders Service** (`services/orders_service`) | Servidor gRPC (porta `50052`) + ZMQ `PUB`/`PUSH`/`SUB` + `orders.db` | Gerencia o catálogo de produtos, estoque e pedidos. Ao criar um pedido (`CreateOrder`), reserva estoque, grava com status `PENDING`, envia a tarefa para a fila ZMQ e publica `order.created`. Também escuta `payment.approved`/`payment.rejected` para finalizar o pedido ou estornar estoque. |
| 4 | **ZMQ Broker** (`services/zmq_broker`) | ZeroMQ TCP (portas `5555`–`5558`) | Atua como intermediário de mensageria com dois proxies: `XSUB:5555 → XPUB:5556` (barramento de eventos) e `PULL:5557 → PUSH:5558` (fila balanceada de tarefas para workers). |
| 5 | **Payment Worker** (`services/payment_worker`) | ZeroMQ `PULL` + `PUB` (escalável em *N* réplicas) | Consome tarefas de pagamento da fila ZMQ em *round-robin*, aplica validação simulada de antifraude/adquirente e publica o resultado (`payment.approved` ou `payment.rejected`) identificando qual réplica (`WORKER_ID`) processou o pedido. |
| 6 | **Notification & Audit Worker** (`services/notification_worker`) | ZeroMQ `SUB` + `audit.db` | Assina todos os tópicos do Event Bus ZeroMQ, grava a trilha completa de auditoria distribuída no banco `audit.db` e registra o envio de notificações aos clientes. |

Para diagramas completos de arquitetura e sequência, consulte [arquitetura.md](arquitetura.md).

---

## Recursos Utilizados (Bibliotecas e Versões)

Todas as dependências estão fixadas em [`requirements.txt`](../requirements.txt). O projeto requer **Python 3.10 ou superior** (não requer Docker nem brokers externos instalados no sistema operacional).

| Biblioteca | Versão | Finalidade |
|------------|--------|------------|
| `fastapi` | `0.115.6` | Framework web/API REST do API Gateway |
| `uvicorn` | `0.34.0` | Servidor ASGI para executar o API Gateway |
| `grpcio` | `1.68.1` | Runtime gRPC (HTTP/2) para servidores e clientes RPC |
| `grpcio-tools` | `1.68.1` | Compilador `protoc` para gerar stubs Python a partir de `.proto` |
| `protobuf` | `5.29.2` | Serialização binária Protocol Buffers usada pelo gRPC |
| `pyzmq` | `26.2.0` | Bindings Python para ZeroMQ (mensageria `XSUB/XPUB` e `PULL/PUSH`) |
| `PyJWT` | `2.10.1` | Geração e validação de tokens JWT no `auth-service` |
| `pydantic` | `2.10.4` | Validação de payloads JSON no API Gateway |
| `httpx` | `0.28.1` | Cliente HTTP usado nos testes automatizados |
| `pytest` | `8.3.4` | Framework de testes automatizados ponta a ponta |
| `sqlite3` | *Stdlib Python* | Banco de dados relacional isolado por microsserviço |

---

## Instruções e Scripts de Compilação e Deploy

### 1. Preparação do Ambiente (Windows PowerShell)

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### 2. Compilação dos Contratos gRPC (`.proto`)

```powershell
.\scripts\build.ps1
```
*(No Linux/macOS: `bash scripts/build.sh`)*

### 3. Deploy Local (Todos os 7 Processos Distribuídos)

```powershell
.\scripts\start_all.ps1
```
*(No Linux/macOS: `bash scripts/start_all.sh`)*

Após iniciar:
- **Aplicação Web:** `http://127.0.0.1:8002`
- **Swagger / OpenAPI:** `http://127.0.0.1:8002/docs`
- **Credenciais de demonstração:** `demo@orderflow.dev` / `demo123`

### 4. Encerramento

```powershell
.\scripts\stop_all.ps1
```

Para detalhes de execução em **múltiplas máquinas na rede local** (alterando `AUTH_GRPC_HOST`, `ORDERS_GRPC_HOST`, `ZMQ_BROKER_HOST`) e execução de testes, consulte [deploy.md](deploy.md).

---

## Estrutura do Código-Fonte

> *Nota: Conforme as instruções do trabalho, o repositório não inclui ambientes virtuais (`.venv`), bibliotecas externas, bancos de dados gerados em tempo de execução (`data/`) nem arquivos de log (`logs/`), todos filtrados via `.gitignore`.*

```text
├── docs/                           # Documentação em Markdown do trabalho
│   ├── README.md                   # Documento principal
│   ├── arquitetura.md              # Diagramas e detalhamento técnico
│   └── deploy.md                   # Guia de build, deploy local e multi-host
├── proto/                          # Contratos Protocol Buffers (gRPC)
│   ├── auth.proto
│   └── orders.proto
├── shared/                         # Configurações e carregamento de stubs gRPC
│   ├── config.py
│   ├── proto_loader.py
│   └── generated/                  # Populado em tempo de build (scripts/build.*)
├── services/
│   ├── zmq_broker/main.py          # Broker ZeroMQ (Event Bus + Task Queue)
│   ├── auth_service/               # Servidor gRPC de Autenticação + SQLite
│   ├── orders_service/             # Servidor gRPC de Pedidos + ZMQ + SQLite
│   ├── payment_worker/worker.py    # Worker de Pagamentos (escalável)
│   ├── notification_worker/        # Worker de Auditoria/Notificações + SQLite
│   └── gateway/                    # FastAPI API Gateway + Frontend Web
├── scripts/                        # Scripts de compilação e deploy (Win/Linux)
├── tests/                          # Testes automatizados ponta a ponta
└── requirements.txt                # Dependências com versões fixadas
```
