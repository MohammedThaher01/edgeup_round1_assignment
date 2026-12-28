"""Fire N concurrent /chat requests and report throughput and latency.

Usage:  python loadtest.py [concurrency] [base_url]
Start the server first:  uvicorn app:app --port 8000
"""

import asyncio
import statistics
import sys
import time

import httpx


async def one(client, i):
    t0 = time.perf_counter()
    r = await client.post("/chat", json={"user_id": f"u{i}",
                                         "message": f"where is ORD-1001"})
    return time.perf_counter() - t0, r.status_code


async def main(n, base):
    async with httpx.AsyncClient(base_url=base, timeout=120) as client:
        t0 = time.perf_counter()
        results = await asyncio.gather(*[one(client, i) for i in range(n)])
        wall = time.perf_counter() - t0
    lat = sorted(r[0] for r in results)
    ok = sum(1 for r in results if r[1] == 200)
    print(f"concurrency      {n}")
    print(f"wall clock       {wall:.2f}s")
    print(f"throughput       {n / wall:.1f} req/s")
    print(f"latency p50      {statistics.median(lat):.2f}s")
    print(f"latency p95      {lat[int(len(lat) * 0.95) - 1]:.2f}s")
    print(f"HTTP 200         {ok}/{n}")


if __name__ == "__main__":
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 20
    base = sys.argv[2] if len(sys.argv) > 2 else "http://127.0.0.1:8000"
    asyncio.run(main(n, base))
