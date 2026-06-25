import unittest

import grpc

from metrics import MetricsInterceptor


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


if __name__ == "__main__":
    unittest.main()
