"""AZZAM7_VIP_711 authenticated command bridge.

This API relays validated market-order requests to the MT5 receiver.
It does not claim execution until the EA reports an MT5 result.
Queue/results are in-memory in this starter and reset on restart.
"""
from __future__ import annotations

import os
import secrets
import time
import uuid
import json
import urllib.request
from collections import deque
from threading import Lock
from typing import Any, Literal

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel, Field, model_validator

load_dotenv()
APP_NAME = "AZZAM7_VIP_711"
API_TOKEN = os.getenv("BRIDGE_API_TOKEN", "")
LIVE_TRADING_ENABLED = os.getenv("ENABLE_LIVE_TRADING", "false").lower() == "true"

app = FastAPI(title=f"{APP_NAME} Bridge", version="0.2.0")
_queue: deque[dict[str, Any]] = deque()
_results: dict[str, dict[str, Any]] = {}
_command_chats: dict[str, str] = {}
_lock = Lock()


class CommandIn(BaseModel):
    action: Literal["market_buy", "market_sell"]
    symbol: Literal["XAUUSD"] = "XAUUSD"
    sl: float = Field(gt=0)
    tp: float = Field(gt=0)
    volume: float = Field(default=0.01, gt=0, le=0.01)
    telegram_chat_id: str = Field(min_length=1, max_length=32)

    @model_validator(mode="after")
    def check_levels(self):
        if self.sl == self.tp:
            raise ValueError("SL and TP must be different")
        return self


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
        "mode": "guarded-market-order-relay",
        "live_trading_enabled": LIVE_TRADING_ENABLED,
    }


@app.post("/bridge/command", dependencies=[Depends(require_token)])
def enqueue_command(command: CommandIn) -> dict[str, Any]:
    if not LIVE_TRADING_ENABLED:
        raise HTTPException(status_code=423, detail="Bridge live trading gate is disabled")
    item = {
        "id": str(uuid.uuid4()),
        "created_at": int(time.time()),
        "action": command.action,
        "symbol": command.symbol,
        "sl": command.sl,
        "tp": command.tp,
        "volume": command.volume,
        "telegram_chat_id": command.telegram_chat_id,
        "status": "queued",
    }
    with _lock:
        _queue.append(item)
        _command_chats[item["id"]] = command.telegram_chat_id
    return {"accepted": True, "command_id": item["id"], "status": "queued"}


@app.get("/bridge/next", dependencies=[Depends(require_token)])
def next_command() -> dict[str, Any]:
    with _lock:
        if not _queue:
            return {"command": None}
        return {"command": _queue.popleft()}


@app.post("/bridge/result", dependencies=[Depends(require_token)])
def report_result(result: ResultIn) -> dict[str, Any]:
    record = result.model_dump()
    record["received_at"] = int(time.time())
    with _lock:
        _results[result.command_id] = record
        chat_id = _command_chats.pop(result.command_id, "")
    # Notify Telegram only after the EA has reported its MT5-side result.
    bot_token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    if bot_token and chat_id:
        text = (
            "✅ تم تنفيذ الأمر وقبوله من MT5"
            if result.status == "executed"
            else f"❌ نتيجة MT5: {result.status}\\n{result.message}"
        )
        try:
            body = json.dumps({"chat_id": chat_id, "text": text}).encode("utf-8")
            request = urllib.request.Request(
                f"https://api.telegram.org/bot{bot_token}/sendMessage",
                data=body,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(request, timeout=8):
                pass
        except Exception:
            # Do not lose the stored MT5 result if Telegram notification fails.
            pass
    return {"stored": True, "command_id": result.command_id}


@app.get("/bridge/result/{command_id}", dependencies=[Depends(require_token)])
def get_result(command_id: str) -> dict[str, Any]:
    with _lock:
        record = _results.get(command_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Result not found")
    return record
