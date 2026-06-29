import unittest

from metrics import (
    MetricsMiddleware,
    TrackedStub,
    grpc_outbound_call_duration_seconds,
    grpc_outbound_calls_total,
)


class FakeStub:
    def Ok(self):
        return "ok"

    def Fail(self):
        raise RuntimeError("rpc failed")


class MetricsMiddlewareTest(unittest.TestCase):
    def test_skips_metrics_endpoint_with_or_without_trailing_slash(self):
        self.assertTrue(MetricsMiddleware._should_skip_path("/metrics"))
        self.assertTrue(MetricsMiddleware._should_skip_path("/metrics/"))
        self.assertFalse(MetricsMiddleware._should_skip_path("/health"))

    def test_http_status_is_reduced_to_low_cardinality_label(self):
        self.assertEqual(MetricsMiddleware._status_label("200"), "ok")
        self.assertEqual(MetricsMiddleware._status_label("404"), "ok")
        self.assertEqual(MetricsMiddleware._status_label("500"), "error")


class TrackedStubTest(unittest.TestCase):
    def test_records_success_and_failure_in_finally(self):
        stub = TrackedStub(FakeStub(), "test-service")

        ok_counter = grpc_outbound_calls_total.labels(
            service="test-service", method="Ok", status="ok"
        )
        ok_duration = grpc_outbound_call_duration_seconds.labels(
            service="test-service", method="Ok", status="ok"
        )
        ok_before = ok_counter._value.get()
        sum_before = ok_duration._sum.get()
        self.assertEqual(stub.Ok(), "ok")
        self.assertEqual(ok_counter._value.get(), ok_before + 1)
        self.assertGreaterEqual(ok_duration._sum.get(), sum_before)

        error_counter = grpc_outbound_calls_total.labels(
            service="test-service", method="Fail", status="error"
        )
        error_before = error_counter._value.get()
        with self.assertRaisesRegex(RuntimeError, "rpc failed"):
            stub.Fail()
        self.assertEqual(error_counter._value.get(), error_before + 1)


if __name__ == "__main__":
    unittest.main()
