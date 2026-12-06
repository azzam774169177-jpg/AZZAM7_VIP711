"""AZZAM7_VIP_711 bridge API starter.

This service only queues and relays commands. It does NOT connect to MT5
or execute trades. Live trading remains disabled until a separately reviewed
MT5 receiver is implemented and tested.
"""
from __future__ import annotations

import os
import secrets
import time
import uuid
from collections import deque
from threading import Lock
from typing import Any

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel, Field

load_dotenv()

APP_NAME = "AZZAM7_VIP_711"
API_TOKEN = os.getenv("BRIDGE_API_TOKEN", "")
LIVE_TRADING_ENABLED = os.getenv("ENABLE_LIVE_TRADING", "false").lower() == "true"

app = FastAPI(title=f"{APP_NAME} Bridge", version="0.1.0")
_queue: deque[dict[str, Any]] = deque()
_results: dict[str, dict[str, Any]] = {}
_lock = Lock()


class CommandIn(BaseModel):
    action: str = Field(min_length=1, max_length=40)
    symbol: str = Field(default="XAUUSD", min_length=1, max_length=20)
    payload: dict[str, Any] = Field(default_factory=dict)


class ResultIn(BaseModel):
    command_id: str
    status: str
    message: str = ""
    details: dict[str, Any] = Field(default_factory=dict)


def require_token(authorization: str | None = Header(default=None)) -> None:
    if not API_TOKEN or API_TOKEN.startswith("CHANGE_ME"):
        raise HTTPException(status_code=503, detail="Bridge token is not configured")
    expected = f"Bearer {API_TOKEN}"
    if not authorization or not secrets.compare_digest(authorization, expected):
        raise HTTPException(status_code=401, detail="Unauthorized")


@app.get("/health")
def health() -> dict[str, Any]:
    return {
        "ok": True,
        "service": APP_NAME,
        "mode": "relay-only",
        "live_trading_enabled": LIVE_TRADING_ENABLED,
    }


@app.post("/bridge/command", dependencies=[Depends(require_token)])
def enqueue_command(command: CommandIn) -> dict[str, Any]:
    # The API deliberately refuses trade commands while live trading is disabled.
    item = {
        "id": str(uuid.uuid4()),
        "created_at": int(time.time()),
        "action": command.action,
        "symbol": command.symbol,
        "payload": command.payload,
        "status": "queued",
    }
    with _lock:
        _queue.append(item)
    return {"accepted": True, "command_id": item["id"], "status": "queued"}


@app.get("/bridge/next", dependencies=[Depends(require_token)])
def next_command() -> dict[str, Any]:
    with _lock:
        if not _queue:
            return {"command": None}
        item = _queue.popleft()
    return {"command": item}


@app.post("/bridge/result", dependencies=[Depends(require_token)])
def report_result(result: ResultIn) -> dict[str, Any]:
    record = result.model_dump()
    record["received_at"] = int(time.time())
    with _lock:
        _results[result.command_id] = record
    return {"stored": True, "command_id": result.command_id}


@app.get("/bridge/result/{command_id}", dependencies=[Depends(require_token)])
def get_result(command_id: str) -> dict[str, Any]:
    with _lock:
        record = _results.get(command_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Result not found")
    return record
