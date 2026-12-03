from __future__ import annotations

import argparse
import json
import os
import random
import signal
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone

import requests
from kafka import KafkaProducer
from prometheus_client import Counter, Histogram, start_http_server

REQUESTS = Counter("loadgen_requests_total", "Requests sent", ["mode", "status"])
LATENCY = Histogram(
    "loadgen_request_latency_seconds",
    "End-to-end latency",
    ["mode"],
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2, 5),
)
INFLIGHT = Counter("loadgen_kafka_messages_total", "Kafka messages published")


@dataclass
class Stats:
    sent: int = 0
    ok: int = 0
    failed: int = 0
    latencies: list[float] = field(default_factory=list)
    lock: threading.Lock = field(default_factory=threading.Lock)

    def record(self, latency: float, ok: bool) -> None:
        with self.lock:
            self.sent += 1
            self.ok += int(ok)
            self.failed += int(not ok)
            self.latencies.append(latency)
            if len(self.latencies) > 200_000:
                self.latencies = self.latencies[-100_000:]

    def snapshot(self) -> dict:
        with self.lock:
            values = sorted(self.latencies)
            def pct(p: float) -> float:
                if not values:
                    return 0.0
                index = min(len(values) - 1, int(len(values) * p))
                return round(values[index] * 1000, 2)
            return {
                "sent": self.sent,
                "ok": self.ok,
                "failed": self.failed,
                "error_rate_pct": round(self.failed / max(self.sent, 1) * 100, 3),
                "rps": round(self.sent / max(time.time() - START, 1), 1),
                "p50_ms": pct(0.50),
                "p95_ms": pct(0.95),
                "p99_ms": pct(0.99),
            }


START = time.time()
STOP = threading.Event()


def trip_event() -> dict:
    now = datetime.now(timezone.utc)
    return {
        "trip_id": f"{random.getrandbits(64):016x}",
        "vendor_id": random.choice([1, 2]),
        "pickup_zone": random.randint(1, 265),
        "dropoff_zone": random.randint(1, 265),
        "fare_amount": round(random.uniform(4, 120), 2),
        "trip_distance": round(random.uniform(0.3, 20), 2),
        "passenger_count": random.randint(0, 6),
        "event_time": now.isoformat(),
        "ingested_at": int(now.timestamp()),
        "hour": now.hour,
        "day_of_week": now.weekday(),
        "is_weekend": int(now.weekday() >= 5),
        "avg_fare": round(random.uniform(8, 40), 2),
        "avg_distance": round(random.uniform(1, 12), 2),
        "lag_7d": round(random.uniform(20, 700), 2),
        "temperature_c": round(random.uniform(-5, 35), 1),
        "precipitation_mm": round(random.expovariate(1 / 1.2), 2),
    }


def make_producer(broker: str, topic: str):
    try:
        return KafkaProducer(
            bootstrap_servers=broker,
            value_serializer=lambda v: json.dumps(v).encode(),
            acks="all",
            linger_ms=5,
            compression_type="gzip",
            request_timeout_ms=5000,
            max_block_ms=5000,
        )
    except Exception as exc: 
        print(f"kafka unavailable ({exc}); continuing with HTTP only", flush=True)
        return None


class RateGate:
    """Token bucket shared by workers so the aggregate rate matches the target."""

    def __init__(self, rate: float) -> None:
        self.interval = 1.0 / max(rate, 1)
        self.next_tick = time.perf_counter()
        self.lock = threading.Lock()

    def acquire(self, stop: threading.Event) -> None:
        with self.lock:
            now = time.perf_counter()
            if self.next_tick < now:
                self.next_tick = now
            wait = self.next_tick - now
            self.next_tick += self.interval
        if wait > 0 and not stop.is_set():
            time.sleep(wait)


def worker(target: str, mode: str, producer, topic: str, stats: Stats,
           stop: threading.Event, gate: RateGate):
    session = requests.Session()
    session.headers.update({"Content-Type": "application/json"})
    payload_keys = (
        "pickup_zone", "hour", "day_of_week", "is_weekend", "avg_fare",
        "avg_distance", "lag_7d", "temperature_c", "precipitation_mm",
    )
    while not stop.is_set():
        gate.acquire(stop)
        event = trip_event()
        started = time.perf_counter()
        ok = False
        try:
            response = session.post(
                f"{target.rstrip('/')}/predict",
                json={key: event[key] for key in payload_keys},
                timeout=2,
            )
            ok = response.status_code == 200
        except requests.RequestException:
            ok = False
        elapsed = time.perf_counter() - started
        stats.record(elapsed, ok)
        LATENCY.labels(mode).observe(elapsed)
        REQUESTS.labels(mode, "200" if ok else "error").inc()
        if producer is not None:
            try:
                producer.send(topic, event)
                INFLIGHT.inc()
            except Exception:
                pass


def rate_limiter(rate: float, stop: threading.Event) -> None:
    """Deprecated helper kept for backwards compatibility."""
    interval = 1.0 / max(rate, 1)
    next_tick = time.perf_counter()
    while not stop.is_set():
        next_tick += interval
        delay = next_tick - time.perf_counter()
        if delay > 0:
            time.sleep(delay)
        else:
            next_tick = time.perf_counter()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", default=os.getenv("MODE", "normal"),
                        choices=["normal", "peak", "failure"])
    parser.add_argument("--rate", type=float, default=float(os.getenv("RATE", "100")))
    parser.add_argument("--duration", type=int, default=int(os.getenv("DURATION", "0")))
    parser.add_argument("--target", default=os.getenv("TARGET_URL", "http://ml-server:8000"))
    parser.add_argument("--kafka", default=os.getenv("KAFKA_BROKER", "kafka:9092"))
    parser.add_argument("--topic", default=os.getenv("KAFKA_TOPIC", "taxi-trips"))
    parser.add_argument("--workers", type=int, default=int(os.getenv("WORKERS", "16")))
    parser.add_argument("--metrics-port", type=int, default=int(os.getenv("METRICS_PORT", "9101")))
    args = parser.parse_args()

    rate = args.rate * (2 if args.mode == "peak" else 1)
    start_http_server(args.metrics_port)
    stats = Stats()
    producer = make_producer(args.kafka, args.topic)
    gate = RateGate(rate)
    print(
        json.dumps({
            "event": "load_test_started",
            "mode": args.mode,
            "target_rps": rate,
            "duration_s": args.duration or "infinite",
            "target": args.target,
        }),
        flush=True,
    )

    threads = [
        threading.Thread(
            target=worker,
            args=(args.target, args.mode, producer, args.topic, stats, STOP, gate),
            daemon=True,
        )
        for _ in range(args.workers)
    ]
    for thread in threads:
        thread.start()

    def shutdown(*_):
        STOP.set()

    signal.signal(signal.SIGTERM, shutdown)
    signal.signal(signal.SIGINT, shutdown)

    deadline = time.time() + args.duration if args.duration else None
    try:
        while not STOP.is_set():
            if deadline is not None:
                remaining = deadline - time.time()
                if remaining <= 0:
                    break
                time.sleep(min(10, remaining))
            else:
                time.sleep(10)
            snapshot = stats.snapshot()
            print(json.dumps({"event": "progress", **snapshot}), flush=True)
    finally:
        STOP.set()
        for thread in threads:
            thread.join(timeout=3)
        if producer is not None:
            producer.flush(timeout=5)
        print(json.dumps({"event": "load_test_finished", "mode": args.mode, **stats.snapshot()}), flush=True)


if __name__ == "__main__":
    main()
