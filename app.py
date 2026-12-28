"""Trendly-style support agent, served over HTTP."""

import asyncio
import json
import re

from fastapi import FastAPI
from pydantic import BaseModel, Field

# FIX 1: The original async endpoint called the blocking LLM client.
# AsyncLLM yields while waiting, so different requests can overlap.
from stub_llm import AsyncLLM
from tools import TOOLS

app = FastAPI()
allm = AsyncLLM()

SYSTEM = (
    "You are Trendly's support agent. You may call lookup_order and "
    "issue_refund. Refunds above 5000 INR need human approval."
)
# FIX 4: The old while True loop could run forever for ORD-9999.
# Limit model calls and enforce a timeout for each call.
MAX_STEPS = 6
MODEL_TIMEOUT_S = 2.0
MAX_HISTORY_MESSAGES = 40

# FIX 2: Replace the global HISTORY list with separate histories by user_id.
# FIX 3: Use one asyncio lock per user to serialize their own requests.
# Different users can still make progress concurrently.
HISTORIES = {}
USER_LOCKS = {}


class ChatIn(BaseModel):
    # Bound input sizes to avoid excessively large requests.
    user_id: str = Field(min_length=1, max_length=128)
    message: str = Field(min_length=1, max_length=4000)


class ChatOut(BaseModel):
    reply: str
    steps: int


def parse_action(line):
    """FIX 5: Validate the model's tool name, JSON and argument types."""
    _, name, raw_args = line.split(" ", 2)
    args = json.loads(raw_args)
    if name not in TOOLS or not isinstance(args, dict):
        raise ValueError("Unknown tool or invalid arguments")

    expected = {"order_id", "amount_inr"} if name == "issue_refund" else {"order_id"}
    if args.keys() != expected or not isinstance(args["order_id"], str):
        raise ValueError("Invalid tool arguments")
    if name == "issue_refund" and type(args["amount_inr"]) is not int:
        raise ValueError("Invalid refund amount")

    return name, args


def refund_reply(result):
    """FIX 6: A payment result comes from the tool, never the model."""
    if result["refunded"]:
        return f"Refund processed for {result['order_id']}: INR {result['amount_inr']}."
    return f"Refund not processed: {result['reason']}."


# FIX 7: Give customers the real order status rather than 'details above'.
def order_reply(result):
    if "error" in result:
        return f"Order {result['order_id']} was not found."
    return f"Order {result['order_id']} is {result['status']}."


async def run_agent(messages, user_message):
    """Run the original ReAct protocol within a finite model-call budget."""
    # FIX 4: Track repeated actions so an agent can stop early.
    seen_actions = set()
    last_order = None
    explicit_orders = set(re.findall(r"\bORD-\d+\b", user_message.upper()))
    fallback = "I could not complete the request automatically. Please contact support."

    for steps in range(1, MAX_STEPS + 1):
        try:
            # FIX 1: Await model I/O instead of blocking the event loop.
            line = await asyncio.wait_for(
                allm.complete(messages), timeout=MODEL_TIMEOUT_S
            )
        except TimeoutError:
            return ChatOut(reply=fallback, steps=steps)
        messages.append({"role": "assistant", "content": line})

        if line.startswith("FINAL "):
            reply = order_reply(last_order) if last_order else line[len("FINAL "):]
            return ChatOut(reply=reply, steps=steps)

        if line.startswith("ACTION "):
            try:
                name, args = parse_action(line)
            except (ValueError, TypeError):
                return ChatOut(reply=fallback, steps=steps)

            # FIX 5: The stub guesses a default order when none is supplied.
            # Never look up or refund an order guessed by the model.
            if explicit_orders != {args["order_id"]}:
                return ChatOut(reply="Please provide one explicit order ID.", steps=steps)
            if name == "issue_refund" and "refund" not in user_message.lower():
                return ChatOut(reply=fallback, steps=steps)

            action_key = (name, json.dumps(args, sort_keys=True))
            if action_key in seen_actions:
                reply = f"{order_reply(last_order)} {fallback}" if last_order else fallback
                return ChatOut(reply=reply, steps=steps)
            seen_actions.add(action_key)

            result = TOOLS[name](**args)
            messages.append({"role": "tool", "content": f"OBSERVATION {result}"})
            if name == "issue_refund":
                # Stop at the authoritative payment outcome. The stub's
                # next FINAL claims success even for a failed refund.
                return ChatOut(reply=refund_reply(result), steps=steps)
            last_order = result
            continue

        if line.startswith("THOUGHT "):
            messages.append({"role": "tool", "content": "OBSERVATION noted"})
        else:
            return ChatOut(reply=fallback, steps=steps)

    return ChatOut(reply=fallback, steps=MAX_STEPS)


@app.post("/chat", response_model=ChatOut)
async def chat(body: ChatIn):
    # FIX 3: Requests for the same user must not interleave.
    lock = USER_LOCKS.setdefault(body.user_id, asyncio.Lock())
    async with lock:
        # FIX 2: setdefault retrieves or creates this user's history.
        history = HISTORIES.setdefault(body.user_id, [])
        user_turn = {"role": "user", "content": body.message}
        messages = [{"role": "system", "content": SYSTEM}, *history, user_turn]
        answer = await run_agent(messages, body.message)

        # Store complete turns, not internal reasoning or tool observations.
        # Keep only the latest 20 user/assistant pairs.
        history.extend([
            user_turn,
            {"role": "assistant", "content": answer.reply},
        ])
        del history[:-MAX_HISTORY_MESSAGES]
        return answer


@app.get("/health")
def health():
    return {"ok": True}
