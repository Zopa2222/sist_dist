import logging
import os
import sys
from concurrent import futures

import grpc

from database import SessionLocal, init_db
from repository import UserRepository
from user_service import UserService

_PB_DIR = os.path.join(os.path.dirname(__file__), "pb")
if _PB_DIR not in sys.path:
    sys.path.insert(0, _PB_DIR)

import user_pb2
import user_pb2_grpc

log = logging.getLogger("user.grpc_server")


class UserServiceHandler(user_pb2_grpc.UserServiceServicer):
    def _service(self):
        session = SessionLocal()
        return session, UserService(UserRepository(session))

    def RegisterUser(self, request, context):
        session, service = self._service()
        try:
            user, plain_password = service.register_user(
                request.rut, request.nombre, request.brevet
            )
            return user_pb2.RegisterUserResponse(
                rut=user.rutJuez,
                nombre=user.nombreJuez,
                brevet=user.brevet,
                username=user.username,
                password=plain_password,
            )
        except ValueError as exc:
            context.abort(grpc.StatusCode.INVALID_ARGUMENT, str(exc))
        finally:
            session.close()

    def DeactivateAllUsers(self, request, context):
        session, service = self._service()
        try:
            affected = service.deactivate_all_users()
            return user_pb2.DeactivateAllUsersResponse(success=True, affected=affected)
        finally:
            session.close()

    def Login(self, request, context):
        session, service = self._service()
        try:
            result = service.login(request.username, request.password)
            return user_pb2.LoginResponse(
                status=result["status"], rut=result["rut"], brevet=result["brevet"]
            )
        finally:
            session.close()

    def GetUser(self, request, context):
        session, service = self._service()
        try:
            user = service.get_user(request.rut)
            if user is None:
                context.abort(grpc.StatusCode.NOT_FOUND, "user not found")
            return user_pb2.GetUserResponse(
                rut=user.rutJuez,
                nombre=user.nombreJuez,
                brevet=user.brevet,
                status=user.status,
                username=user.username,
            )
        finally:
            session.close()

    def ListUsers(self, request, context):
        session, service = self._service()
        try:
            return user_pb2.ListUsersResponse(
                users=[
                    user_pb2.User(
                        rut=user.rutJuez,
                        nombre=user.nombreJuez,
                        brevet=user.brevet,
                        status=user.status,
                        username=user.username,
                    )
                    for user in service.list_users()
                ]
            )
        finally:
            session.close()

    def SetUserStatus(self, request, context):
        session, service = self._service()
        try:
            ok = service.set_user_status(request.rut, request.status)
            if not ok:
                context.abort(grpc.StatusCode.NOT_FOUND, "user not found")
            return user_pb2.SetUserStatusResponse(ok=True)
        finally:
            session.close()


def serve():
    init_db()
    seed_admin_user()
    server = grpc.server(futures.ThreadPoolExecutor(max_workers=10))
    user_pb2_grpc.add_UserServiceServicer_to_server(UserServiceHandler(), server)
    port = int(os.getenv("GRPC_PORT", "50055"))
    server.add_insecure_port(f"[::]:{port}")
    server.start()
    log.info("user gRPC server listening on port %s", port)
    return server


def seed_admin_user():
    session = SessionLocal()
    try:
        service = UserService(UserRepository(session))
        user = service.ensure_admin_user()
        if user is not None:
            log.info("admin user available with rut %s", user.rutJuez)
    finally:
        session.close()
