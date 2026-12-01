# OrderFlow Distributed

Sistema distribuído multi-tier de gestão e processamento de pedidos construído em Python, combinando **gRPC (Protocol Buffers sobre HTTP/2)** para comunicação síncrona entre microsserviços e **ZeroMQ (ZMQ)** para mensageria assíncrona distribuída (**Task Queue PUSH/PULL** + **Event Bus PUB/SUB**), rodando nativamente sem necessidade de Docker.

## Documentação Completa

Toda a documentação exigida para o trabalho encontra-se na pasta `docs/`:

- **[docs/README.md](docs/README.md)** — Documento principal (título, integrantes, resumo da solução e módulos, recursos e versões, instruções de compilação/deploy e link do vídeo).
- **[docs/arquitetura.md](docs/arquitetura.md)** — Diagramas de arquitetura e sequência, contratos gRPC e padrões ZeroMQ.
- **[docs/deploy.md](docs/deploy.md)** — Guia detalhado de compilação, deploy local (Windows/Linux) e deploy em múltiplos hosts na rede.

## Início Rápido (Windows / PowerShell)

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
.\scripts\build.ps1
.\scripts\start_all.ps1
```

Acesse `http://127.0.0.1:8000` (usuário demo: `demo@orderflow.dev` / `demo123`). Para encerrar todos os processos:

```powershell
.\scripts\stop_all.ps1
```
