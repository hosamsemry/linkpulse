"""Async traffic generator to exercise LinkPulse logs, Prometheus metrics, and Grafana charts.

Usage:
    uv run python scripts/load_test.py --base-url http://localhost:8000 --duration 20
"""

import argparse
import asyncio
import random
import time
from collections import Counter

import httpx

REFERRERS = [
    "https://github.com/hosamsemry/linkpulse",
    "https://news.ycombinator.com/",
    "https://www.linkedin.com/",
    None,
]

SAMPLE_TARGETS = [
    "https://fastapi.tiangolo.com/",
    "https://prometheus.io/docs/introduction/overview/",
    "https://grafana.com/oss/grafana/",
    "https://docs.sentry.io/",
]


async def seed_links(client: httpx.AsyncClient, count: int) -> list[str]:
    codes: list[str] = []
    for idx in range(count):
        target = SAMPLE_TARGETS[idx % len(SAMPLE_TARGETS)]
        res = await client.post("/api/links", json={"url": f"{target}?seed={idx}"})
        if res.status_code == 201:
            codes.append(res.json()["code"])
    return codes


async def worker(
    client: httpx.AsyncClient,
    codes: list[str],
    stop_at: float,
    stats: Counter[str],
) -> None:
    while time.monotonic() < stop_at:
        roll = random.random()
        if roll < 0.72:
            # Hot redirect path (drives cache hits + click analytics)
            code = random.choice(codes)
            headers = {}
            ref = random.choice(REFERRERS)
            if ref:
                headers["referer"] = ref
            res = await client.get(f"/{code}", headers=headers, follow_redirects=False)
            stats[f"redirect:{res.status_code}:{res.headers.get('x-cache', 'NONE')}"] += 1
        elif roll < 0.88:
            # Analytics read path
            code = random.choice(codes)
            res = await client.get(f"/api/links/{code}/stats")
            stats[f"stats:{res.status_code}"] += 1
        elif roll < 0.94:
            # Occasional 404 miss to populate non-2xx/3xx metrics
            res = await client.get("/does-not-exist-404", follow_redirects=False)
            stats[f"not_found:{res.status_code}"] += 1
        else:
            # Create a fresh link (triggers a new cache miss on next redirect)
            res = await client.post(
                "/api/links",
                json={"url": f"https://example.com/item/{random.randint(1, 99999)}"},
            )
            stats[f"create:{res.status_code}"] += 1
            if res.status_code == 201:
                codes.append(res.json()["code"])

        await asyncio.sleep(random.uniform(0.03, 0.12))


async def run_load_test(base_url: str, duration: int, concurrency: int) -> None:
    async with httpx.AsyncClient(base_url=base_url, timeout=10.0) as client:
        codes = await seed_links(client, count=4)
        if not codes:
            raise RuntimeError(f"Could not seed initial links at {base_url}")

        print(f"Seeded {len(codes)} links: {codes}")
        print(f"Running traffic against {base_url} for {duration}s (concurrency={concurrency})...")

        stats: Counter[str] = Counter()
        stop_at = time.monotonic() + duration
        tasks = [
            asyncio.create_task(worker(client, codes, stop_at, stats)) for _ in range(concurrency)
        ]
        await asyncio.gather(*tasks)

        total = sum(stats.values())
        print(f"\nCompleted {total} requests ({total / max(duration, 1):.1f} req/s):")
        for key, count in sorted(stats.items()):
            print(f"  {key:<28} {count}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate live traffic against LinkPulse.")
    parser.add_argument("--base-url", default="http://localhost:8000", help="Target LinkPulse URL")
    parser.add_argument("--duration", type=int, default=20, help="Duration in seconds")
    parser.add_argument("--concurrency", type=int, default=4, help="Concurrent workers")
    args = parser.parse_args()
    asyncio.run(run_load_test(args.base_url, args.duration, args.concurrency))


if __name__ == "__main__":
    main()
