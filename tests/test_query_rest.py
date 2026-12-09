import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import aiohttp

from github_stats import Queries


class QueryRestTests(unittest.IsolatedAsyncioTestCase):
    def make_queries(self, response):
        session = SimpleNamespace(get=AsyncMock(return_value=response))
        return Queries("example", "unused", session), session

    async def test_no_content_does_not_decode_json_or_retry(self):
        response = SimpleNamespace(
            status=204, json=AsyncMock(side_effect=ValueError("No JSON body"))
        )
        queries, session = self.make_queries(response)
        with patch(
            "github_stats.requests.get",
            side_effect=AssertionError("Unexpected fallback"),
        ) as fallback:
            result = await queries.query_rest("/repos/example/empty/stats/contributors")
        self.assertEqual(result, {})
        response.json.assert_not_awaited()
        session.get.assert_awaited_once()
        fallback.assert_not_called()

    async def test_fallback_no_content_returns_without_decoding_or_retrying(self):
        queries, session = self.make_queries(None)
        session.get.side_effect = aiohttp.ClientConnectionError("Unavailable")
        response = SimpleNamespace(
            status_code=204, json=Mock(side_effect=ValueError("No JSON body"))
        )
        with patch("github_stats.requests.get", return_value=response) as fallback:
            result = await queries.query_rest("/repos/example/empty/stats/contributors")
        self.assertEqual(result, {})
        response.json.assert_not_called()
        session.get.assert_awaited_once()
        fallback.assert_called_once()

    async def test_successful_json_objects_and_arrays_are_preserved(self):
        for payload in [
            {"count": 5, "uniques": 2},
            [{"author": {"login": "example"}, "weeks": [{"a": 7, "d": 2}]}],
        ]:
            with self.subTest(payload=payload):
                response = SimpleNamespace(status=200, json=AsyncMock(return_value=payload))
                queries, _ = self.make_queries(response)
                with patch("github_stats.requests.get") as fallback:
                    self.assertIs(await queries.query_rest("/example"), payload)
                fallback.assert_not_called()

    async def test_accepted_response_is_polled_before_no_content(self):
        accepted = SimpleNamespace(status=202, json=AsyncMock())
        empty = SimpleNamespace(
            status=204, json=AsyncMock(side_effect=ValueError("No JSON body"))
        )
        queries, session = self.make_queries(None)
        session.get.side_effect = [accepted, empty]
        with patch("github_stats.asyncio.sleep", new_callable=AsyncMock) as sleep:
            with patch(
                "github_stats.requests.get",
                side_effect=AssertionError("Unexpected fallback"),
            ):
                result = await queries.query_rest("/repos/example/empty/stats/contributors")
        self.assertEqual(result, {})
        self.assertEqual(session.get.await_count, 2)
        accepted.json.assert_not_awaited()
        empty.json.assert_not_awaited()
        sleep.assert_awaited_once_with(2)

    async def test_invalid_json_can_still_use_a_valid_fallback(self):
        response = SimpleNamespace(
            status=200, json=AsyncMock(side_effect=ValueError("Malformed JSON"))
        )
        queries, _ = self.make_queries(response)
        fallback = SimpleNamespace(status_code=200, json=Mock(return_value={"count": 5}))
        with patch("github_stats.requests.get", return_value=fallback):
            self.assertEqual(await queries.query_rest("/example"), {"count": 5})


if __name__ == "__main__":
    unittest.main()
