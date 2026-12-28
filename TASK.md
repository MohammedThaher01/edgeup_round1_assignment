# Round 1 — Take-Home Task: A Support Agent That Survives Traffic

**Time: 2–3 hours.** Not more. If you run out of time, send what you have and write down what you would have done next. We care more about what you noticed than about how much you finished.

**Stack:** Python 3.11+, FastAPI. No API key and no internet needed — the language model is stubbed.

---

## The situation

You are handed a small support agent service. It works. A developer ran it on their laptop, asked it where their order was, got a sensible answer, and called it done.

It is now about to be put in front of real customers — a few dozen at the same time, some of them asking for money back.

Your job is to find out what happens when that occurs, fix what needs fixing, and tell us honestly what you found.

## What you are given

| File | What it is |
|---|---|
| `app.py` | The FastAPI service. `POST /chat` takes `{user_id, message}`. **This is the file you are here to fix.** |
| `tools.py` | The order book and the two tools the agent can call. Do not edit `ORDERS`. |
| `stub_llm.py` | A deterministic stand-in for a hosted model, with realistic latency. **Do not edit.** It offers a synchronous client and an asynchronous one. |
| `test_agent.py` | The one test that exists today. |
| `loadtest.py` | Fires N concurrent requests and prints throughput and latency. |
| `requirements.txt` | Dependencies. |

The model speaks a simple ReAct protocol — every reply is `THOUGHT …`, `ACTION <tool> <json>` or `FINAL …`.

Run it:

```bash
pip install -r requirements.txt
uvicorn app:app --port 8000      # terminal 1
python loadtest.py 20            # terminal 2
pytest -q
```

## What to hand in

A folder, zip or GitHub repo with:

1. **The fixed service** — runs from a clean checkout, first try.
2. **Tests** — yours, replacing or extending the one that ships. Each one should be able to fail.
3. **`FINDINGS.md`**, at most two pages, in four sections:
   - **What I found** — each problem, what it does to a real customer, and the file and line.
   - **Before and after** — the numbers from `loadtest.py` at concurrency 20, before your changes and after. Both runs, both printed.
   - **What I changed and why** — briefly.
   - **What I would do with another week** — be specific.

## How we judge it

- Did you find the problems, or only the first one?
- Are your numbers real and reproducible?
- Can your tests fail?
- Is the code readable by someone who is not you?
- Does `FINDINGS.md` show you understand your own fix?

## Rules

- Use anything you like to look things up, **including AI tools.** We only ask that you can explain every line you hand in, because we will ask you about some of them in Round 3, and we will ask about the lines you did not write as well as the ones you did.
- Do not rewrite the service from scratch or swap in a framework. Fix what is there.
- Do not tune the latency constant in `stub_llm.py` to make the numbers look better. We will notice.

---

## Three things worth saying plainly

**First.** There is more than one thing wrong here. One of them is easy to see from the load test. The others are quiet: they do not raise an error, they do not fail the existing test, and they are the kind of thing that becomes a news story rather than a bug report. Finding one is a pass. Finding the quiet ones is the job.

**Second.** Every problem here is reachable from the HTTP endpoint with no special access and no clever exploit. You do not need to break in — you need to read the code and ask what a determined or unlucky customer could cause. Try things the developer clearly did not try.

**Third.** The test that ships with this repo passes. Read it and ask yourself whether it could ever have failed. Then ask the same question about the tests you are about to write. A test that cannot fail is worse than no test, because it buys false confidence.

---

## Submitting

Reply with the folder, zip or repo link. If anything is unclear, ask — a good question counts in your favour, not against it.
