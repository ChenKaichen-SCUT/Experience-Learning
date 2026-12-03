"""One authenticated, inference-free inventory request to the official DeepSeek API."""

import re
import socket

import requests
from common import ROOT
from fd2_control import remaining, reserve, settle


def check():
    key = (ROOT / "api.txt").read_text(encoding="utf-8-sig").strip()
    if not re.fullmatch(r"sk-[A-Za-z0-9_-]+", key):
        raise ValueError("Unexpected local credential format")
    host = "api.deepseek.com"
    socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    req_id = "deepseek-model-list"
    reserve(
        req_id,
        "http",
        {
            "purpose": "model_inventory",
            "method": "GET",
            "host": host,
            "path": "/models",
            "billable_generation": False,
        },
        setup=True,
    )
    try:
        timeout = min(8, remaining(True) / 2)
        if timeout <= 0:
            raise TimeoutError("Preparation deadline")
        with requests.Session() as session:
            response = session.get(
                "https://" + host + "/models",
                headers={"Authorization": "Bearer " + key},
                timeout=(timeout, timeout),
                allow_redirects=False,
            )
            response.raise_for_status()
            listed = any(
                m.get("id") == "deepseek-flash" for m in response.json()["data"]
            )
        settle(
            req_id,
            status="ok",
            http_status=response.status_code,
            requested_model_listed=listed,
            known_cost_usd=0,
            token_usage=None,
        )
        print(
            "Official model list HTTP",
            response.status_code,
            "deepseek-flash listed",
            listed,
        )
    except Exception as exc:
        settle(
            req_id,
            status="error",
            error_type=type(exc).__name__,
            http_status=getattr(getattr(exc, "response", None), "status_code", None),
            known_cost_usd=0,
        )
        raise RuntimeError("Model inventory unavailable; see redacted ledger") from None


if __name__ == "__main__":
    check()
