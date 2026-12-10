import unittest
from unittest.mock import patch

import httpx



class DiscoveryTests(unittest.IsolatedAsyncioTestCase):
    def test_isbn_formats_and_checksums(self):
        from isbn import isbn_forms
        expected = ("9780134610993", "0134610997")
        self.assertEqual(isbn_forms("ISBN-13: 978-0-13-461099-3"), expected)
        self.assertEqual(isbn_forms("0-13-461099-7"), expected)
        self.assertEqual(isbn_forms("9780134610994"), ())
    async def asyncSetUp(self):
        import digital_sources as discovery
        self.discovery = discovery
        self.discovery.cache.clear()

    async def test_metadata_and_cached_lookup(self):
        calls = []
        def provider(request):
            calls.append(request)
            return httpx.Response(200, json={"docs": [
                {"title":"Calculus","key":"/works/OL1W","author_name":["An Author"]},
                {"title":"Invalid","key":"//elsewhere.invalid"}]})
        async with httpx.AsyncClient(transport=httpx.MockTransport(provider)) as client:
            result = await self.discovery.lookup(client, "Open Library", "calculus")
            self.assertEqual(result["records"][0]["access"], "Catalogue record")
            self.assertEqual(len(result["records"]), 1)
            self.assertTrue((await self.discovery.lookup(client, "Open Library", "Calculus"))["cached"])
            self.assertEqual(len(calls), 1)

    async def test_provider_failure_states(self):
        for status, body, expected in [(429, {}, "rate limited"), (200, {}, "unavailable"),
                                        (200, {"docs":[]}, "ok")]:
            async with httpx.AsyncClient(transport=httpx.MockTransport(
                    lambda req: httpx.Response(status, json=body))) as client:
                self.assertEqual((await self.discovery.lookup(client, "Open Library", "query"))["status"], expected)

    async def test_groq_extracts_terms_and_inventory_supplies_answer(self):
        from groq_catalogue import catalogue_answer
        provider = httpx.AsyncClient(transport=httpx.MockTransport(lambda req:
            httpx.Response(200, json={"choices":[{"message":{"content":'{"query":"calculus"}'}}]})))
        book = dict(title="Calculus", author="A", available_copies=2, total_copies=3,
                    branch="Library", shelf_location="Shelf 4")
        with patch.dict("os.environ", GROQ_API_KEY="test"), patch("groq_catalogue.httpx.AsyncClient",
                return_value=provider), patch("groq_catalogue.search_books_in_db", return_value=[book]) as search:
            answer, _ = await catalogue_answer("Do you have calculus?", None)
            search.assert_called_once_with(None, "calculus")
            self.assertIn("2 of 3", answer)
