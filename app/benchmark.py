"""Run a bounded redirect benchmark against the local API without following links."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from math import ceil
import re
from statistics import median
from time import perf_counter

import requests


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("code", help="Existing code on the disposable local server")
    parser.add_argument("destination", help="Exact expected Location header")
    parser.add_argument("--workers", type=int, default=16)
    parser.add_argument("--requests", type=int, default=256)
    args = parser.parse_args()
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,20}", args.code):
        parser.error("Invalid short code")
    if not 1 <= args.workers <= 64 or not args.workers <= args.requests <= 10000:
        parser.error("Use 1–64 workers and between one request per worker and 10000 requests")

    def run(worker):
        times = []
        with requests.Session() as client:
            client.trust_env = False
            for _ in range(worker, args.requests, args.workers):
                start = perf_counter()
                response = client.get(
                    f"http://127.0.0.1:8000/{args.code}", allow_redirects=False, timeout=15
                )
                times.append((perf_counter() - start) * 1000)
                if response.status_code != 302 or response.headers.get("Location") != args.destination:
                    raise RuntimeError("Expected a 302 redirect to the specified destination")
        return times

    start = perf_counter()
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        samples = [t for batch in pool.map(run, range(args.workers)) for t in batch]
    elapsed = perf_counter() - start
    samples.sort()
    print(f"{len(samples)} redirects, {len(samples)/elapsed:.1f} requests/s, "
          f"median {median(samples):.1f} ms, p95 {samples[ceil(len(samples)*0.95)-1]:.1f} ms")


if __name__ == "__main__":
    main()
