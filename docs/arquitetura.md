# Arquitetura Distribuída — OrderFlow Distributed

## Visão Geral dos Componentes

O sistema segue uma arquitetura **multi-tier baseada em microsserviços e orientada a eventos**, separando claramente a camada de apresentação/gateway, os serviços síncronos de domínio (gRPC) e os workers assíncronos desacoplados (ZeroMQ).

```mermaid
flowchart LR
    UI["Navegador Web (HTML/JS)"] -->|HTTP / REST :8000| GW["API Gateway (FastAPI)"]

    GW -->|gRPC :50051| AUTH["Auth Service (gRPC)"]
    AUTH --> AUTHDB[("auth.db")]

    GW -->|gRPC :50052| ORD["Orders Service (gRPC)"]
    ORD --> ORDDB[("orders.db")]

    ORD -->|ZMQ PUSH :5557| BROKER["ZMQ Broker"]
    ORD -->|ZMQ PUB :5555| BROKER
    BROKER -->|ZMQ SUB :5556| ORD

    BROKER -->|ZMQ PULL :5558 (Round-Robin)| PW1["Payment Worker 1"]
    BROKER -->|ZMQ PULL :5558 (Round-Robin)| PW2["Payment Worker 2"]

    PW1 -->|ZMQ PUB :5555| BROKER
    PW2 -->|ZMQ PUB :5555| BROKER

    BROKER -->|ZMQ SUB :5556| NW["Notification & Audit Worker"]
    NW --> AUDITDB[("audit.db")]
    GW -.->|Leitura Auditoria| AUDITDB
```

---

## Fluxo Ponta a Ponta de um Pedido (gRPC + ZeroMQ + Saga)

O diagrama abaixo ilustra o ciclo de vida completo de criação e processamento de um pedido:

```mermaid
sequenceDiagram
    participant U as Usuário (Web)
    participant GW as API Gateway
    participant A as Auth Service (gRPC)
    participant O as Orders Service (gRPC)
    participant B as ZMQ Broker
    participant W as Payment Worker (1..N)
    participant N as Notification Worker

    U->>GW: POST /api/orders (Bearer JWT)
    GW->>A: gRPC ValidateToken(token)
    A-->>GW: valid=true, UserInfo
    GW->>O: gRPC CreateOrder(user, items, payment_method)
    O->>O: Valida e reserva estoque (status=PENDING)
    O->>B: ZMQ PUB "order.created"
    O->>B: ZMQ PUSH tarefa de pagamento
    O-->>GW: OrderResponse (status=PENDING)
    GW-->>U: 201 Created (Pedido PENDING)

    B-->>N: ZMQ SUB "order.created" (registra auditoria)
    B->>W: ZMQ PULL (entrega tarefa a 1 worker livre)
    W->>W: Valida antifraude e pagamento

    alt Pagamento Aprovado
        W->>B: ZMQ PUB "payment.approved"
        B-->>O: ZMQ SUB "payment.approved"
        O->>O: Atualiza pedido para PAID
        B-->>N: ZMQ SUB "payment.approved" (auditoria + notificação)
    else Pagamento Recusado (Saga de Compensação)
        W->>B: ZMQ PUB "payment.rejected"
        B-->>O: ZMQ SUB "payment.rejected"
        O->>O: Atualiza pedido para CANCELLED e estorna estoque
        B-->>N: ZMQ SUB "payment.rejected" (auditoria + notificação)
    end
```

---

## Comunicação Distribuída

### 1. gRPC (Protocol Buffers sobre HTTP/2)

Definido em dois arquivos de contrato na pasta `proto/`:

- **`proto/auth.proto` (`AuthService`)**:
  - `Register(RegisterRequest) → AuthResponse`
  - `Login(LoginRequest) → AuthResponse`
  - `ValidateToken(ValidateTokenRequest) → ValidateTokenResponse`
  - `HealthCheck(Empty) → HealthResponse`
- **`proto/orders.proto` (`OrdersService`)**:
  - `ListProducts(Empty) → ProductListResponse`
  - `CreateOrder(CreateOrderRequest) → OrderResponse`
  - `ListOrders(ListOrdersRequest) → OrderListResponse`
  - `GetOrder(GetOrderRequest) → OrderResponse`
  - `HealthCheck(Empty) → HealthResponse`

### 2. ZeroMQ (ZMQ)

O `services/zmq_broker/main.py` executa dois proxies nativos `zmq.proxy` em threads independentes:

| Canal | Entrada | Saída | Padrão ZMQ | Finalidade |
|-------|---------|-------|------------|------------|
| **Event Bus** | `XSUB :5555` | `XPUB :5556` | Publish/Subscribe | Difusão de eventos (`order.created`, `payment.approved`, `payment.rejected`) para múltiplos consumidores sem acoplamento. |
| **Task Queue** | `PULL :5557` | `PUSH :5558` | Pipeline / Work Queue | Distribuição justa (*round-robin*) de tarefas de pagamento entre múltiplas instâncias de `payment-worker`. |

### 3. Isolamento de Dados (*Database per Service*)

Cada microsserviço controla seu próprio arquivo SQLite em `data/`:

- `data/auth.db` — tabela `users` (exclusivo do `auth-service`).
- `data/orders.db` — tabelas `products`, `orders`, `order_items` (exclusivo do `orders-service`).
- `data/audit.db` — tabela `audit_events` (gravado pelo `notification-worker` e consultado pelo painel de observabilidade).
