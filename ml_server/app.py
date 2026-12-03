from __future__ import annotations

import os
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import redis
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from prometheus_client import (
    CONTENT_TYPE_LATEST,
    Counter,
    Gauge,
    Histogram,
    generate_latest,
)
from pydantic import BaseModel, ConfigDict, Field

MODEL_PATH = Path(os.getenv("MODEL_PATH", "/app/model/model.joblib"))
MODEL_VERSION = os.getenv("MODEL_VERSION", "1.4.0")
REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")
DRIFT_SCORE = float(os.getenv("DATA_DRIFT_SCORE", "0.073"))
DRIFT_THRESHOLD = 0.20

REQUESTS = Counter(
    "ml_server_requests_total", "Inference requests", ["endpoint", "status"]
)
LATENCY = Histogram(
    "ml_server_request_latency_seconds",
    "Request latency",
    ["endpoint"],
    buckets=(0.005, 0.01, 0.025, 0.05, 0.075, 0.1, 0.25, 0.5, 1.0),
)
PREDICTIONS = Counter("ml_server_predictions_total", "Predictions served")
MODEL_MAPE = Gauge("ml_server_model_mape_pct", "Offline model MAPE")
DRIFT = Gauge("data_drift_score", "Evidently data drift score")
REDIS_UP = Gauge("ml_server_feature_store_up", "Feature store reachability")

STATE: dict[str, Any] = {}


def load_artefact() -> dict:
    if not MODEL_PATH.exists():
        raise RuntimeError(f"model artefact missing: {MODEL_PATH}")
    return joblib.load(MODEL_PATH)


@asynccontextmanager
async def lifespan(app: FastAPI):
    STATE["artefact"] = load_artefact()
    STATE["redis"] = None
    try:
        client = redis.Redis.from_url(
            REDIS_URL, socket_connect_timeout=1, socket_timeout=1, decode_responses=True
        )
        client.ping()
        STATE["redis"] = client
    except Exception:
        STATE["redis"] = None
    MODEL_MAPE.set(STATE["artefact"].get("mape_pct", 0.0))
    DRIFT.set(DRIFT_SCORE)
    REDIS_UP.set(1 if STATE["redis"] else 0)
    yield
    STATE.clear()


app = FastAPI(
    title="NYC Taxi Demand Forecast API",
    version=MODEL_VERSION,
    lifespan=lifespan,
)


class TripFeatures(BaseModel):
    pickup_zone: int = Field(ge=1, le=265)
    hour: int = Field(ge=0, le=23)
    day_of_week: int = Field(ge=0, le=6)
    is_weekend: int = Field(default=0, ge=0, le=1)
    is_holiday: int = Field(default=0, ge=0, le=1)
    avg_fare: float = Field(default=16.0, ge=0, le=500)
    avg_distance: float = Field(default=3.5, ge=0, le=100)
    lag_7d: float = Field(default=180.0, ge=0, le=5000)
    temperature_c: float = Field(default=14.0, ge=-40, le=60)
    precipitation_mm: float = Field(default=0.0, ge=0, le=200)


class Prediction(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    demand: float
    model_version: str
    latency_ms: float


def vectorise(payload: TripFeatures, artefact: dict) -> np.ndarray:
    values = [
        payload.pickup_zone,
        payload.hour,
        payload.day_of_week,
        payload.is_weekend,
        payload.is_holiday,
        payload.avg_fare,
        payload.avg_distance,
        payload.lag_7d,
        payload.temperature_c,
        payload.precipitation_mm,
    ]
    return np.asarray([values], dtype=np.float32)


def online_lag(zone: int, fallback: float) -> float:
    client = STATE.get("redis")
    if client is None:
        return fallback
    try:
        value = client.get(f"taxi:zone:{zone}:lag_7d")
        return float(value) if value is not None else fallback
    except Exception:
        return fallback


@app.middleware("http")
async def observe(request: Request, call_next):
    started = time.perf_counter()
    try:
        response = await call_next(request)
    except Exception:
        REQUESTS.labels(request.url.path, "500").inc()
        raise
    elapsed = time.perf_counter() - started
    LATENCY.labels(request.url.path).observe(elapsed)
    REQUESTS.labels(request.url.path, str(response.status_code)).inc()
    response.headers["X-Response-Time-Ms"] = f"{elapsed * 1000:.2f}"
    return response


@app.get("/healthz")
def healthz() -> dict:
    return {"status": "ok", "model_version": MODEL_VERSION}


@app.get("/readyz")
def readyz() -> dict:
    if "artefact" not in STATE:
        raise HTTPException(status_code=503, detail="model not loaded")
    return {"status": "ready", "feature_store": STATE.get("redis") is not None}


@app.post("/predict", response_model=Prediction)
def predict(payload: TripFeatures) -> Prediction:
    artefact = STATE.get("artefact")
    if artefact is None:
        raise HTTPException(status_code=503, detail="model not loaded")
    started = time.perf_counter()
    payload.lag_7d = online_lag(payload.pickup_zone, payload.lag_7d)
    demand = float(artefact["model"].predict(vectorise(payload, artefact))[0])
    latency_ms = (time.perf_counter() - started) * 1000
    PREDICTIONS.inc()
    return Prediction(
        demand=round(max(demand, 0.0), 2),
        model_version=MODEL_VERSION,
        latency_ms=round(latency_ms, 2),
    )


@app.get("/forecast")
def forecast(zone: int = 132, day_of_week: int = 3, is_holiday: int = 0) -> dict:
    artefact = STATE.get("artefact")
    if artefact is None:
        raise HTTPException(status_code=503, detail="model not loaded")
    if not 1 <= zone <= 265:
        raise HTTPException(status_code=422, detail="zone must be in 1..265")
    rows = []
    for hour in range(24):
        payload = TripFeatures(
            pickup_zone=zone,
            hour=hour,
            day_of_week=day_of_week,
            is_weekend=int(day_of_week >= 5),
            is_holiday=is_holiday,
            lag_7d=online_lag(zone, 180.0),
        )
        rows.append(
            {
                "hour": hour,
                "demand": round(
                    float(artefact["model"].predict(vectorise(payload, artefact))[0]), 2
                ),
            }
        )
    return {
        "zone": zone,
        "model_version": MODEL_VERSION,
        "mape_pct": artefact.get("mape_pct"),
        "forecast": rows,
    }


@app.get("/drift")
def drift() -> dict:
    return {
        "data_drift_score": DRIFT_SCORE,
        "threshold": DRIFT_THRESHOLD,
        "status": "alert" if DRIFT_SCORE >= DRIFT_THRESHOLD else "ok",
    }


@app.get("/model/info")
def model_info() -> dict:
    artefact = STATE.get("artefact", {})
    return {
        "model_version": artefact.get("model_version", MODEL_VERSION),
        "mape_pct": artefact.get("mape_pct"),
        "trained_at": artefact.get("trained_at"),
        "features": artefact.get("features", []),
    }


@app.get("/metrics")
def metrics() -> Response:
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


@app.exception_handler(ValueError)
async def value_error_handler(request: Request, exc: ValueError):
    return JSONResponse(status_code=422, content={"detail": str(exc)})
