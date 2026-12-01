"""Servidor gRPC de Autenticação (AuthService)."""

import logging
import os
import socket
from concurrent import futures

import grpc

import shared.proto_loader  # noqa: F401
import auth_pb2
import auth_pb2_grpc
from services.auth_service import db
from shared.config import AUTH_GRPC_PORT

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [AUTH-GRPC] %(levelname)s %(message)s",
)
logger = logging.getLogger("auth_service")

NODE_ID = os.getenv("NODE_ID", f"auth-{socket.gethostname()}-{os.getpid()}")


class AuthServicer(auth_pb2_grpc.AuthServiceServicer):
    def Register(self, request, context):
        if not request.name.strip() or not request.email.strip() or len(request.password) < 4:
            return auth_pb2.AuthResponse(
                success=False,
                message="Informe nome, e-mail válido e senha com ao menos 4 caracteres.",
            )

        user = db.create_user(request.name, request.email, request.password)
        if not user:
            return auth_pb2.AuthResponse(
                success=False,
                message="Já existe um usuário cadastrado com este e-mail.",
            )

        token = db.generate_token(user)
        logger.info("Novo usuário registrado via gRPC: %s (id=%d)", user["email"], user["id"])
        return auth_pb2.AuthResponse(
            success=True,
            message="Usuário cadastrado com sucesso.",
            token=token,
            user=auth_pb2.UserInfo(**user),
        )

    def Login(self, request, context):
        user = db.authenticate_user(request.email, request.password)
        if not user:
            return auth_pb2.AuthResponse(
                success=False,
                message="E-mail ou senha inválidos.",
            )

        token = db.generate_token(user)
        logger.info("Login autenticado via gRPC: %s", user["email"])
        return auth_pb2.AuthResponse(
            success=True,
            message="Autenticação realizada com sucesso.",
            token=token,
            user=auth_pb2.UserInfo(**user),
        )

    def ValidateToken(self, request, context):
        user = db.decode_token(request.token)
        if not user:
            return auth_pb2.ValidateTokenResponse(
                valid=False,
                message="Token inválido ou expirado.",
            )
        return auth_pb2.ValidateTokenResponse(
            valid=True,
            message="Token válido.",
            user=auth_pb2.UserInfo(**user),
        )

    def HealthCheck(self, request, context):
        return auth_pb2.HealthResponse(
            service="auth-service",
            status="UP",
            node_id=NODE_ID,
        )


def serve() -> None:
    db.init_db()
    bind_addr = f"[::]:{AUTH_GRPC_PORT}"
    server = grpc.server(futures.ThreadPoolExecutor(max_workers=10))
    auth_pb2_grpc.add_AuthServiceServicer_to_server(AuthServicer(), server)
    server.add_insecure_port(bind_addr)
    server.start()
    logger.info("AuthService gRPC escutando em %s (node=%s)", bind_addr, NODE_ID)
    try:
        server.wait_for_termination()
    except KeyboardInterrupt:
        logger.info("Encerrando AuthService gRPC...")
        server.stop(grace=2)


if __name__ == "__main__":
    serve()
