import asyncio
import unittest
from unittest import mock

import httpx
from fastapi import HTTPException

from app import main

SRC = "https://cdn.pitchapi.dev/images/players/p1.webp"


def failing_client(exc):
    client = mock.AsyncMock()
    client.__aenter__.return_value = client
    client.get.side_effect = exc
    return mock.Mock(return_value=client)


class ImageProxyTests(unittest.TestCase):
    def setUp(self):
        main._images.clear()

    def status_for(self, src, exc):
        with mock.patch.object(main.httpx, "AsyncClient", failing_client(exc)):
            with self.assertRaises(HTTPException) as raised:
                asyncio.run(main.image_proxy(src))
        return raised.exception.status_code

    def test_other_hosts_are_refused(self):
        self.assertEqual(self.status_for("https://example.com/images/x.png", AssertionError), 400)

    def test_unreachable_cdn_is_a_bad_gateway_not_a_crash(self):
        self.assertEqual(self.status_for(SRC, httpx.ConnectError("down")), 502)

    def test_malformed_address_is_refused(self):
        self.assertEqual(self.status_for(SRC + "\r", httpx.InvalidURL("\\r")), 400)


if __name__ == "__main__":
    unittest.main()
