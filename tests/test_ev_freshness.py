from unittest import TestCase
from scripts.ev_freshness import classify, AT


class Freshness(TestCase):
    def test_edges(self):
        for value, expected in [
            ('2026-12-13T09:40:56Z','fresh'),
            ('2026-12-13T10:40:56+01:00','fresh'),
            ('2026-12-13T09:40:55.999999Z','stale'),
            ('2026-12-20T09:40:56Z','fresh'),
            ('2026-12-20T09:40:56.000001Z','future'),
            ('2026-12-20T09:40:55','undated'),(None,'undated'),('invalid','undated')]:
            with self.subTest(value=value):
                self.assertEqual(classify(value,AT),expected)
