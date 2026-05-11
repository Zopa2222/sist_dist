import argparse
import logging
import os
import sys
import time

import grpc

PB_DIR = os.path.join(os.path.dirname(__file__), "pb")
if PB_DIR not in sys.path:
    sys.path.insert(0, PB_DIR)

import user_pb2
import user_pb2_grpc


TEST_RUT = "99.999.999-9"
TEST_NOMBRE = "Test User"
TEST_BREVET = "TEST-BREVET"
TEST_USERNAME = "testuser"
TEST_PASSWORD = "TU999999999"

log = logging.getLogger("user-module-test")


def configure_logging(verbose):
    level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(asctime)s [%(levelname)s] %(message)s",
    )


def assert_equal(actual, expected, label):
    if actual != expected:
        log.error("ASSERT FAIL %s expected=%r actual=%r", label, expected, actual)
        raise AssertionError(f"{label}: expected {expected!r}, got {actual!r}")
    log.debug("ASSERT OK %s value=%r", label, actual)


def assert_true(value, label):
    if not value:
        log.error("ASSERT FAIL %s", label)
        raise AssertionError(label)
    log.debug("ASSERT OK %s", label)


def call_with_retry(fn, attempts=10, delay=1.0):
    last_error = None
    for attempt in range(1, attempts + 1):
        try:
            log.info("Checking gRPC availability attempt=%s/%s", attempt, attempts)
            return fn()
        except grpc.RpcError as exc:
            last_error = exc
            log.warning(
                "gRPC availability check failed attempt=%s/%s code=%s details=%s",
                attempt,
                attempts,
                exc.code(),
                exc.details(),
            )
            time.sleep(delay)
    raise last_error


def register_test_user(stub):
    log.info("TEST RegisterUser start")
    log.info(
        "RegisterUser request rut=%s nombre=%s brevet=%s",
        TEST_RUT,
        TEST_NOMBRE,
        TEST_BREVET,
    )
    response = stub.RegisterUser(
        user_pb2.RegisterUserRequest(
            rut=TEST_RUT,
            nombre=TEST_NOMBRE,
            brevet=TEST_BREVET,
        ),
        timeout=5,
    )
    log.info(
        "RegisterUser response rut=%s nombre=%s brevet=%s username=%s password=%s",
        response.rut,
        response.nombre,
        response.brevet,
        response.username,
        response.password,
    )
    assert_equal(response.rut, TEST_RUT, "RegisterUser.rut")
    assert_equal(response.nombre, TEST_NOMBRE, "RegisterUser.nombre")
    assert_equal(response.brevet, TEST_BREVET, "RegisterUser.brevet")
    assert_equal(response.username, TEST_USERNAME, "RegisterUser.username")
    assert_equal(response.password, TEST_PASSWORD, "RegisterUser.password")
    log.info("TEST RegisterUser passed")


def login_test_user(stub, expected_status="ok"):
    log.info("TEST Login start expected_status=%s", expected_status)
    log.info("Login request username=%s password=%s", TEST_USERNAME, TEST_PASSWORD)
    response = stub.Login(
        user_pb2.LoginRequest(username=TEST_USERNAME, password=TEST_PASSWORD),
        timeout=5,
    )
    log.info(
        "Login response status=%s rut=%s brevet=%s",
        response.status,
        response.rut,
        response.brevet,
    )
    assert_equal(response.status, expected_status, "Login.status")
    if expected_status == "ok":
        assert_equal(response.rut, TEST_RUT, "Login.rut")
        assert_equal(response.brevet, TEST_BREVET, "Login.brevet")
    log.info("TEST Login passed expected_status=%s", expected_status)


def get_test_user(stub):
    log.info("TEST GetUser start")
    log.info("GetUser request rut=%s", TEST_RUT)
    response = stub.GetUser(user_pb2.GetUserRequest(rut=TEST_RUT), timeout=5)
    log.info(
        "GetUser response rut=%s nombre=%s brevet=%s status=%s username=%s",
        response.rut,
        response.nombre,
        response.brevet,
        response.status,
        response.username,
    )
    assert_equal(response.rut, TEST_RUT, "GetUser.rut")
    assert_equal(response.nombre, TEST_NOMBRE, "GetUser.nombre")
    assert_equal(response.brevet, TEST_BREVET, "GetUser.brevet")
    assert_equal(response.username, TEST_USERNAME, "GetUser.username")
    assert_true(response.status, "GetUser.status should be true")
    log.info("TEST GetUser passed")


def list_contains_test_user(stub):
    log.info("TEST ListUsers start")
    response = stub.ListUsers(user_pb2.ListUsersRequest(), timeout=5)
    log.info("ListUsers response total_users=%s", len(response.users))
    for user in response.users:
        log.debug(
            "ListUsers item rut=%s nombre=%s brevet=%s status=%s username=%s",
            user.rut,
            user.nombre,
            user.brevet,
            user.status,
            user.username,
        )
    users = {user.rut: user for user in response.users}
    assert_true(TEST_RUT in users, "ListUsers should include test user")
    assert_equal(users[TEST_RUT].username, TEST_USERNAME, "ListUsers.username")
    log.info("TEST ListUsers passed")


def set_test_user_status(stub, status):
    log.info("TEST SetUserStatus start status=%s", status)
    log.info("SetUserStatus request rut=%s status=%s", TEST_RUT, status)
    response = stub.SetUserStatus(
        user_pb2.SetUserStatusRequest(rut=TEST_RUT, status=status),
        timeout=5,
    )
    log.info("SetUserStatus response ok=%s", response.ok)
    assert_true(response.ok, "SetUserStatus.ok should be true")
    log.info("TEST SetUserStatus passed status=%s", status)


def deactivate_all_users(stub):
    log.info("TEST DeactivateAllUsers start")
    response = stub.DeactivateAllUsers(user_pb2.DeactivateAllUsersRequest(), timeout=5)
    log.info(
        "DeactivateAllUsers response success=%s affected=%s",
        response.success,
        response.affected,
    )
    assert_true(response.success, "DeactivateAllUsers.success should be true")
    assert_true(response.affected >= 1, "DeactivateAllUsers.affected should be >= 1")
    log.info("TEST DeactivateAllUsers passed affected=%s", response.affected)


def main():
    parser = argparse.ArgumentParser(description="Integration test for user-service gRPC")
    parser.add_argument("--host", default=os.getenv("USER_TEST_GRPC_HOST", "localhost"))
    parser.add_argument("--port", default=os.getenv("USER_TEST_GRPC_PORT", "50055"))
    parser.add_argument(
        "--include-deactivate-all",
        action="store_true",
        help="Also test DeactivateAllUsers. This affects every persisted user.",
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Enable debug logs with detailed assertions and ListUsers rows.",
    )
    args = parser.parse_args()
    configure_logging(args.verbose)

    target = f"{args.host}:{args.port}"
    log.info("Testing user-service gRPC target=%s", target)
    log.info("Test user rut=%s username=%s brevet=%s", TEST_RUT, TEST_USERNAME, TEST_BREVET)
    log.info("include_deactivate_all=%s verbose=%s", args.include_deactivate_all, args.verbose)

    channel = grpc.insecure_channel(target)
    stub = user_pb2_grpc.UserServiceStub(channel)

    call_with_retry(lambda: stub.ListUsers(user_pb2.ListUsersRequest(), timeout=3))

    register_test_user(stub)
    login_test_user(stub, expected_status="ok")
    get_test_user(stub)
    list_contains_test_user(stub)

    set_test_user_status(stub, False)
    login_test_user(stub, expected_status="invalid")
    set_test_user_status(stub, True)
    login_test_user(stub, expected_status="ok")

    if args.include_deactivate_all:
        log.warning("Running destructive DeactivateAllUsers test")
        deactivate_all_users(stub)
        login_test_user(stub, expected_status="invalid")
        set_test_user_status(stub, True)
        login_test_user(stub, expected_status="ok")

    channel.close()
    log.info("All user-service checks passed")


if __name__ == "__main__":
    main()
