import unittest

import grpc

from metrics import (
    MetricsInterceptor,
    grpc_request_duration_seconds,
    grpc_requests_total,
)


class FakeContext:
    def __init__(self, code):
        self._code = code

    def code(self):
        return self._code


class MetricsInterceptorTest(unittest.TestCase):
    def test_status_uses_non_ok_context_code_as_error(self):
        self.assertEqual(MetricsInterceptor._status_from_context(FakeContext(None)), "ok")
        self.assertEqual(
            MetricsInterceptor._status_from_context(FakeContext(grpc.StatusCode.OK)),
            "ok",
        )
        self.assertEqual(
            MetricsInterceptor._status_from_context(FakeContext(grpc.StatusCode.UNAVAILABLE)),
            "error",
        )

    def test_wrapper_records_context_error_without_swallowing_response(self):
        method = "TestContextError"
        counter = grpc_requests_total.labels(method=method, status="error")
        histogram = grpc_request_duration_seconds.labels(
            method=method, status="error"
        )
        count_before = counter._value.get()
        sum_before = histogram._sum.get()

        wrapped = MetricsInterceptor._wrap(lambda request, context: "response", method)
        response = wrapped(object(), FakeContext(grpc.StatusCode.INVALID_ARGUMENT))

        self.assertEqual(response, "response")
        self.assertEqual(counter._value.get(), count_before + 1)
        self.assertGreaterEqual(histogram._sum.get(), sum_before)

    def test_wrapper_records_and_reraises_exception(self):
        method = "TestException"
        counter = grpc_requests_total.labels(method=method, status="error")
        count_before = counter._value.get()

        def fail(request, context):
            raise RuntimeError("handler failed")

        with self.assertRaisesRegex(RuntimeError, "handler failed"):
            MetricsInterceptor._wrap(fail, method)(object(), FakeContext(None))
        self.assertEqual(counter._value.get(), count_before + 1)


if __name__ == "__main__":
    unittest.main()
