"""Regression tests for the HTTP contract, concurrency and refund safety."""

import asyncio
import time

import httpx
import pytest
from fastapi.testclient import TestClient

import app as app_module
from tools import REFUND_LOG


def reset_state():
    # Also works against the original starter so regression tests can
    # demonstrate behavioral failures rather than missing new attributes.
    if hasattr(app_module, "HISTORY"):
        app_module.HISTORY[:] = [{"role": "system", "content": app_module.SYSTEM}]
    else:
        app_module.HISTORIES.clear()
        app_module.USER_LOCKS.clear()
    REFUND_LOG.clear()


@pytest.fixture(autouse=True)
def clean_state():
    reset_state()
    yield
    reset_state()


@pytest.fixture
def client():
    with TestClient(app_module.app) as client:
        yield client


def chat(client, user_id, message):
    response = client.post("/chat", json={"user_id": user_id, "message": message})
    assert response.status_code == 200
    return response.json()


def test_tracking_returns_actual_order_status(client):
    reply = chat(client, "u1", "where is ORD-1001")
    assert reply == {"reply": "Order ORD-1001 is in transit.", "steps": 2}


def test_unknown_order_tracking(client):
    reply = chat(client, "u1", "track ORD-4040")
    assert reply["reply"] == "Order ORD-4040 was not found."


def test_conversation_isolation_and_same_user_memory(client):
    chat(client, "alice", "Alice private note 123")
    chat(client, "bob", "Bob private note 456")
    alice = chat(client, "alice", "recap")
    bob = chat(client, "bob", "recap")
    newcomer = chat(client, "new", "recap")
    assert "Alice private note 123" in alice["reply"]
    assert "Bob private note 456" not in alice["reply"]
    assert "Bob private note 456" in bob["reply"]
    assert "Alice private note 123" not in bob["reply"]
    assert newcomer["reply"] == "This is the first thing you have said to me."


@pytest.mark.parametrize("order_id,reason", [
    ("ORD-7777", "needs human approval"),
    ("ORD-8888", "final-sale items are not refundable"),
    ("ORD-4040", "order not found"),
])
def test_denied_refunds_never_record_payment(client, order_id, reason):
    result = chat(client, "u1", f"refund {order_id}")
    assert result["reply"] == f"Refund not processed: {reason}."
    assert REFUND_LOG == []


def test_valid_refund_uses_order_price_not_model_amount(client):
    result = chat(client, "u1", "refund ORD-1001")
    assert result["reply"] == "Refund processed for ORD-1001: INR 1299."
    assert REFUND_LOG == [{"order_id": "ORD-1001", "amount_inr": 1299}]


def test_refund_requires_explicit_order_id(client):
    result = chat(client, "u1", "refund please")
    assert result["reply"] == "Please provide one explicit order ID."
    assert REFUND_LOG == []


def test_refund_requires_one_unambiguous_order(client):
    result = chat(client, "u1", "refund ORD-1001 and ORD-2002")
    assert result["reply"] == "Please provide one explicit order ID."
    assert REFUND_LOG == []


def test_lost_order_stops_repeating_tool(client):
    result = chat(client, "u1", "where is ORD-9999")
    assert "lost in transit" in result["reply"]
    assert "contact support" in result["reply"]
    assert result["steps"] <= app_module.MAX_STEPS


def test_agent_step_budget(client, monkeypatch):
    async def never_finishes(messages):
        return "THOUGHT still thinking"

    monkeypatch.setattr(app_module.allm, "complete", never_finishes)
    result = chat(client, "u1", "hello")
    assert result["steps"] == app_module.MAX_STEPS
    assert "contact support" in result["reply"]


@pytest.mark.parametrize("line", [
    'ACTION unknown_tool {}',
    'ACTION issue_refund not-json',
    'ACTION issue_refund {"order_id":"ORD-1001","amount_inr":"4999"}',
    'ACTION issue_refund {"order_id":"ORD-1001","amount_inr":true}',
    'ACTION issue_refund {"order_id":"ORD-2002","amount_inr":4999}',
    'ACTION issue_refund {"order_id":"ORD-1001","amount_inr":-50}',
    'ACTION issue_refund {"order_id":"ORD-1001","amount_inr":6000}',
])
def test_invalid_tool_calls_do_not_pay(client, monkeypatch, line):
    async def bad_action(messages):
        return line

    monkeypatch.setattr(app_module.allm, "complete", bad_action)
    result = chat(client, "u1", "refund ORD-1001")
    assert "Refund processed" not in result["reply"]
    assert REFUND_LOG == []


def test_model_timeout(client, monkeypatch):
    async def slow_model(messages):
        await asyncio.sleep(10)
        return "FINAL late"

    monkeypatch.setattr(app_module.allm, "complete", slow_model)
    monkeypatch.setattr(app_module, "MODEL_TIMEOUT_S", 0.02)
    result = chat(client, "u1", "hello")
    assert result["steps"] == 1
    assert "contact support" in result["reply"]


def test_concurrent_requests_overlap():
    async def run():
        transport = httpx.ASGITransport(app=app_module.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
            start = time.perf_counter()
            responses = await asyncio.gather(*[
                c.post("/chat", json={"user_id": f"u{i}", "message": "track ORD-1001"})
                for i in range(8)
            ])
            elapsed = time.perf_counter() - start
        assert all(r.status_code == 200 for r in responses)
        # Serial execution takes ~4 seconds (8 requests x 2 model calls x .25s).
        # Fixed execution takes ~.5 seconds. Leave generous scheduling headroom.
        assert elapsed < 2.5
        assert all(r.json()["reply"] == "Order ORD-1001 is in transit." for r in responses)

    asyncio.run(run())


def test_same_user_requests_are_serialized(monkeypatch):
    async def run():
        first_started = asyncio.Event()
        release_first = asyncio.Event()
        original = app_module.allm.complete

        async def controlled_model(messages):
            if messages[-1]["content"] == "my first note":
                first_started.set()
                await release_first.wait()
            return await original(messages)

        monkeypatch.setattr(app_module.allm, "complete", controlled_model)
        transport = httpx.ASGITransport(app=app_module.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
            first = asyncio.create_task(c.post("/chat", json={
                "user_id": "same", "message": "my first note"
            }))
            await asyncio.wait_for(first_started.wait(), 1)
            second = asyncio.create_task(c.post("/chat", json={
                "user_id": "same", "message": "recap"
            }))
            # A same-user recap must wait for the earlier turn to finish.
            await asyncio.sleep(0.35)
            waiting = not second.done()
            release_first.set()
            a, b = await asyncio.gather(first, second)
        assert waiting
        assert a.status_code == b.status_code == 200
        assert "my first note" in b.json()["reply"]

    asyncio.run(run())


def test_concurrent_refunds_only_pay_once():
    async def run():
        transport = httpx.ASGITransport(app=app_module.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
            responses = await asyncio.gather(*[
                c.post("/chat", json={"user_id": f"u{i}", "message": "refund ORD-2002"})
                for i in range(5)
            ])
        assert all(r.status_code == 200 for r in responses)
        replies = [r.json()["reply"] for r in responses]
        assert sum(reply.startswith("Refund processed") for reply in replies) == 1
        assert sum("already refunded" in reply for reply in replies) == 4
        assert REFUND_LOG == [{"order_id": "ORD-2002", "amount_inr": 640}]

    asyncio.run(run())
