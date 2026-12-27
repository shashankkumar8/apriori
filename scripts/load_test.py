"""Measure real deployed plan latency (p50/p95) and warm the cache before demos.

Usage:
    python -m scripts.load_test http://localhost:8080 30 5
"""

import json
import sys
import time
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor

BRIEFS = [
    "We are launching a sunscreen for college students and we have ₹10 lakh.",
    "New earbuds for coding students, ₹6 lakh. No skit creators.",
    "Protein bar launch for gym beginners, 3 lakh, avoid shorts.",
]


def one(base: str, i: int) -> tuple[bool, float, str]:
    body = json.dumps({"constraints": {"brief_text": BRIEFS[i % len(BRIEFS)]}}).encode()
    req = urllib.request.Request(
        base + "/api/plan",
        data=body,
        headers={"Content-Type": "application/json", "Idempotency-Key": uuid.uuid4().hex},
    )
    start = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=120) as res:
            return res.status == 200, time.perf_counter() - start, res.headers.get("X-Apriori-Cache", "?")
    except Exception:
        return False, time.perf_counter() - start, "ERR"


def main() -> None:
    base = sys.argv[1].rstrip("/")
    n = int(sys.argv[2]) if len(sys.argv) > 2 else 30
    threads = int(sys.argv[3]) if len(sys.argv) > 3 else 5
    with ThreadPoolExecutor(threads) as pool:
        results = list(pool.map(lambda i: one(base, i), range(n)))
    times = sorted(t for ok, t, _ in results if ok)
    hits = sum(1 for ok, _, c in results if ok and c == "HIT")
    print(f"ok={len(times)}/{n} cache_hits={hits}")
    if times:
        p50 = times[len(times) // 2]
        p95 = times[max(0, int(len(times) * 0.95) - 1)]
        print(f"p50={p50:.3f}s p95={p95:.3f}s max={times[-1]:.3f}s")


if __name__ == "__main__":
    main()
