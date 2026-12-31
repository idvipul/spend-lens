"""A fake Claude API: the real SDK builds the request, and no request leaves the machine."""

import json

import pytest


class FakeClaude:
    """Answers each request with the next queued reply and remembers what was sent."""

    def __init__(self):
        self.requests, self.replies = [], []

    def reply(self, answer, stop_reason="end_turn", status=200):
        self.replies.append((answer, stop_reason, status))

    def handle(self, request):
        import httpx2

        self.requests.append(json.loads(request.content))
        answer, stop_reason, status = self.replies.pop(0)
        if status != 200:
            error = {"type": "invalid_request_error", "message": answer}
            return httpx2.Response(status, json={"type": "error", "error": error})
        text = answer if isinstance(answer, str) else json.dumps(answer)
        message = {
            "id": "msg_1",
            "type": "message",
            "role": "assistant",
            "model": "claude-sonnet-5-6",
            "content": [{"type": "text", "text": text}],
            "stop_reason": stop_reason,
            "stop_sequence": None,
            "usage": {"input_tokens": 1000, "output_tokens": 200},
        }
        return httpx2.Response(200, json=message)


@pytest.fixture
def claude():
    return FakeClaude()


@pytest.fixture
def client(claude):
    anthropic = pytest.importorskip("anthropic", reason="install the ai extra")
    import httpx2

    http_client = anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(claude.handle))
    return anthropic.Anthropic(api_key="not-a-key", http_client=http_client, max_retries=0)


@pytest.fixture
def reading() -> dict:
    """What a correct reading of the sample receipt looks like."""
    items = [
        ("Toned milk 500 ml", "2", "28.00", "56.00"),
        ("Onion 1 kg", "1.5", "40.00", "60.00"),
        ("Brown bread 400 g", "1", "50.00", "50.00"),
        ("Paneer 200 g", "2", "89.50", "179.00"),
    ]
    keys = ("name", "quantity", "unit_price", "line_total")
    return {
        "merchant": "Green Basket Stores",
        "channel": "store",
        "purchase_date": "2026-12-05",
        "currency": "INR",
        "lines": [dict(zip(keys, item, strict=True)) for item in items],
        "fees": [],
        "discount": "15.50",
        "taxes": "0",
        "round_off": "0.50",
        "total": "330.00",
    }
