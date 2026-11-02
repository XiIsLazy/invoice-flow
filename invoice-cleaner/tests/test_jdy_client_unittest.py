from __future__ import annotations

import unittest

from invoice_cleaner.jdy_client import JiandaoyunClient, JiandaoyunError


class FakeResponse:
    def __init__(self, status_code: int, payload: object, text: str = "") -> None:
        self.status_code = status_code
        self.payload = payload
        self.text = text

    def json(self) -> object:
        return self.payload


class FakeSession:
    def __init__(self, responses: list[FakeResponse]) -> None:
        self.responses = responses
        self.calls: list[dict[str, object]] = []

    def post(self, url: str, **kwargs: object) -> FakeResponse:
        self.calls.append({"url": url, **kwargs})
        return self.responses.pop(0)


class JiandaoyunClientTests(unittest.TestCase):
    def test_get_uses_the_dedicated_get_endpoint(self) -> None:
        session = FakeSession([FakeResponse(200, {"data": {"_id": "row-1"}})])
        client = JiandaoyunClient("secret", "app", session=session)  # type: ignore[arg-type]
        self.assertEqual(client.get_data("entry", "row-1"), {"_id": "row-1"})
        self.assertTrue(str(session.calls[0]["url"]).endswith("/get"))
        self.assertEqual(session.calls[0]["json"], {"app_id": "app", "entry_id": "entry", "data_id": "row-1"})

    def test_batch_create_accepts_official_v5_result(self) -> None:
        response = {"status": "success", "success_count": 1, "success_ids": ["created-1"]}
        session = FakeSession([FakeResponse(200, response)])
        client = JiandaoyunClient("secret", "app", session=session)  # type: ignore[arg-type]
        ids = client.batch_create("entry", [{"field": {"value": "x"}}], transaction_id_prefix="tx")
        self.assertEqual(ids, ["created-1"])
        self.assertFalse(session.calls[0]["json"]["is_start_workflow"])

    def test_workflow_flag_is_true_for_every_batch_chunk(self) -> None:
        session = FakeSession([
            FakeResponse(200, {"success_count":100,"success_ids":[str(i) for i in range(100)]}),
            FakeResponse(200, {"success_count":1,"success_ids":["100"]}),
        ])
        client = JiandaoyunClient("secret", "app", session=session)
        ids = client.batch_create("formal", [{"field":{"value":i}} for i in range(101)],
                                  transaction_id_prefix="stable-tx", is_start_workflow=True)
        self.assertEqual(len(ids),101)
        self.assertTrue(all(call["json"]["is_start_workflow"] is True for call in session.calls))
        self.assertEqual([call["json"]["transaction_id"] for call in session.calls],
                         ["stable-tx-0000","stable-tx-0001"])

    def test_permanent_client_error_is_not_retried(self) -> None:
        session = FakeSession([FakeResponse(400, {}, "bad request")])
        client = JiandaoyunClient("secret", "app", session=session)  # type: ignore[arg-type]
        with self.assertRaises(JiandaoyunError):
            client.get_data("entry", "row-1")
        self.assertEqual(len(session.calls), 1)


if __name__ == "__main__":
    unittest.main()
