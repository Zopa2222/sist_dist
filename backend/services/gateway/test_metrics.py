import unittest

from metrics import MetricsMiddleware


class MetricsMiddlewareTest(unittest.TestCase):
    def test_skips_metrics_endpoint_with_or_without_trailing_slash(self):
        self.assertTrue(MetricsMiddleware._should_skip_path("/metrics"))
        self.assertTrue(MetricsMiddleware._should_skip_path("/metrics/"))
        self.assertFalse(MetricsMiddleware._should_skip_path("/health"))


if __name__ == "__main__":
    unittest.main()
