import gzip
import json
import unittest
from datetime import date

from starlette.requests import Request

from app import cache, warmup


def request(path="/api/test", query="", encoding="br, gzip", etag=None, host="footiq.fr"):
    headers = [(b"accept-encoding", encoding.encode()), (b"host", host.encode())]
    if etag:
        headers.append((b"if-none-match", etag.encode()))
    return Request({"type": "http", "method": "GET", "path": path,
                    "query_string": query.encode(), "headers": headers})


class CachedResponseTests(unittest.TestCase):
    def setUp(self):
        cache._responses.clear()
        self.addCleanup(cache._responses.clear)
        self.calls = 0

    def build(self):
        self.calls += 1
        return {"joueur": "Kamara", "né": date(1999, 1, 1)}

    def test_brotli_when_accepted_gzip_otherwise_plain_last(self):
        if cache.brotli is None:
            self.skipTest("brotli absent")
        br = cache.cached_response(request(), ("k",), self.build)
        self.assertEqual(br.headers["content-encoding"], "br")
        self.assertEqual(json.loads(cache.brotli.decompress(br.body)),
                         {"joueur": "Kamara", "né": "1999-01-01"})
        gz = cache.cached_response(request(encoding="gzip"), ("k",), self.build)
        self.assertEqual(gz.headers["content-encoding"], "gzip")
        self.assertEqual(json.loads(gzip.decompress(gz.body))["joueur"], "Kamara")
        plain = cache.cached_response(request(encoding="identity"), ("k",), self.build)
        self.assertNotIn("content-encoding", plain.headers)
        self.assertEqual(json.loads(plain.body)["joueur"], "Kamara")
        self.assertEqual(self.calls, 1)

    def test_same_content_keeps_its_etag_and_gets_a_304(self):
        first = cache.cached_response(request(), ("a",), self.build)
        # nouvelle clé (nouveau jeu de données) mais même contenu : même ETag
        again = cache.cached_response(request(etag=first.headers["etag"]), ("b",), self.build)
        self.assertEqual(again.status_code, 304)
        self.assertEqual(self.calls, 2)


class WarmupTests(unittest.TestCase):
    def setUp(self):
        warmup._seen.clear()
        self.addCleanup(warmup._seen.clear)

    def test_only_big_lists_are_remembered_and_the_memory_is_bounded(self):
        warmup.remember(request("/api/analysis/players/p_1"))
        for i in range(warmup.MAX_REMEMBERED + 5):
            warmup.remember(request("/api/players/top-5-leagues/ranking", f"tier=top5&stats=s{i}"))
        self.assertEqual(len(warmup._seen), warmup.MAX_REMEMBERED)
        self.assertTrue(all(url.startswith("/api/players/top-5-leagues/ranking?")
                            for url in warmup._seen))

    def test_warm_up_requests_are_not_remembered(self):
        warmup.remember(request("/api/players/top-5-leagues/ranking", "tier=d2&stats=a"))
        warmup.remember(request("/api/analysis/home", "tier=top5", host=warmup.WARM_HOST))
        self.assertEqual(list(warmup._seen), ["/api/players/top-5-leagues/ranking?tier=d2&stats=a"])

    def test_default_pages_cover_every_tier(self):
        urls = warmup.default_urls()
        for tier in ("top5", "tremplin", "d2"):
            self.assertIn(f"/api/analysis/home?tier={tier}", urls)


if __name__ == "__main__":
    unittest.main()
