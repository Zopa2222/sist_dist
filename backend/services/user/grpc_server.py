import logging
import os
import sys
import time
from concurrent import futures

import grpc
from sqlalchemy.exc import SQLAlchemyError

from config import settings
from database import SessionLocal, init_db
from metrics import MetricsInterceptor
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

    def _abort_database_unavailable(self, context, exc):
        log.exception("user database operation failed: %s", exc)
        context.abort(grpc.StatusCode.UNAVAILABLE, "database unavailable")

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
        except SQLAlchemyError as exc:
            self._abort_database_unavailable(context, exc)
        finally:
            session.close()

    def DeactivateAllUsers(self, request, context):
        session, service = self._service()
        try:
            affected = service.deactivate_all_users()
            return user_pb2.DeactivateAllUsersResponse(success=True, affected=affected)
        except SQLAlchemyError as exc:
            self._abort_database_unavailable(context, exc)
        finally:
            session.close()

    def Login(self, request, context):
        session, service = self._service()
        try:
            result = service.login(request.username, request.password)
            return user_pb2.LoginResponse(
                status=result["status"], rut=result["rut"], brevet=result["brevet"]
            )
        except SQLAlchemyError as exc:
            self._abort_database_unavailable(context, exc)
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
        except SQLAlchemyError as exc:
            self._abort_database_unavailable(context, exc)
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
        except SQLAlchemyError as exc:
            self._abort_database_unavailable(context, exc)
        finally:
            session.close()

    def SetUserStatus(self, request, context):
        session, service = self._service()
        try:
            ok = service.set_user_status(request.rut, request.status)
            if not ok:
                context.abort(grpc.StatusCode.NOT_FOUND, "user not found")
            return user_pb2.SetUserStatusResponse(ok=True)
        except SQLAlchemyError as exc:
            self._abort_database_unavailable(context, exc)
        finally:
            session.close()


def serve():
    bootstrap_database()
    server = grpc.server(
        futures.ThreadPoolExecutor(max_workers=10),
        interceptors=[MetricsInterceptor()],
    )
    user_pb2_grpc.add_UserServiceServicer_to_server(UserServiceHandler(), server)
    port = settings.grpc_port
    server.add_insecure_port(f"[::]:{port}")
    server.start()
    log.info("user gRPC server listening on port %s", port)
    return server


def bootstrap_database():
    attempt = 1
    delay = max(settings.db_bootstrap_retry_backoff, 0.1)
    max_delay = max(settings.db_bootstrap_max_backoff, delay)

    while True:
        try:
            init_db()
            seed_admin_user()
            log.info("user database bootstrap completed")
            return
        except SQLAlchemyError as exc:
            log.warning(
                "user database bootstrap failed attempt=%s; retrying in %.1fs: %s",
                attempt,
                delay,
                exc,
            )
        except Exception:
            log.exception("user database bootstrap failed with non-retryable error")
            raise

        time.sleep(delay)
        attempt += 1
        delay = min(delay * 2, max_delay)


def seed_admin_user():
    session = SessionLocal()
    try:
        service = UserService(UserRepository(session))
        user = service.ensure_admin_user()
        if user is not None:
            log.info("admin user available with rut %s", user.rutJuez)
    finally:
        session.close()
