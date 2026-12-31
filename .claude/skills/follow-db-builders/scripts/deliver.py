#!/usr/bin/env python3
"""Multi-channel delivery script for Follow DB Builders digests.

Zero external dependencies — pure Python 3.10+ standard library.
Supported channels:
  - Feishu Custom Bot Webhook (with optional HMAC-SHA256 signature & safe chunking)
  - WeCom (Enterprise WeChat) Bot Webhook (with 4096-byte safe chunking)
  - Telegram Bot API (with safe chunking)
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import hmac
import json
import os
from pathlib import Path
import sys
import time
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


def compute_feishu_sign(timestamp: int, secret: str) -> str:
    """Compute Feishu Custom Bot HMAC-SHA256 signature per official Feishu Open Platform docs."""
    string_to_sign = f"{timestamp}\n{secret}"
    hmac_code = hmac.new(string_to_sign.encode("utf-8"), digestmod=hashlib.sha256).digest()
    return base64.b64encode(hmac_code).decode("utf-8")


def split_text_by_lines(text: str, max_chars: int) -> list[str]:
    """Split long markdown on paragraph/line boundaries without breaking mid-character."""
    text = text.strip()
    if len(text) <= max_chars:
        return [text] if text else [""]

    chunks: list[str] = []
    current: list[str] = []
    current_len = 0
    for line in text.splitlines():
        add_len = len(line) + (1 if current else 0)
        if current and current_len + add_len > max_chars:
            chunks.append("\n".join(current))
            current = [line]
            current_len = len(line)
        else:
            current.append(line)
            current_len += add_len
    if current:
        chunks.append("\n".join(current))
    return chunks


def split_utf8_bytes(text: str, max_bytes: int) -> list[str]:
    """Split text so each chunk's UTF-8 byte length stays strictly <= max_bytes (for WeCom)."""
    chunks: list[str] = []
    current: list[str] = []
    current_bytes = 0
    for line in text.splitlines():
        line_bytes = len((("\n" if current else "") + line).encode("utf-8"))
        if current and current_bytes + line_bytes > max_bytes:
            chunks.append("\n".join(current))
            current = [line]
            current_bytes = len(line.encode("utf-8"))
        else:
            current.append(line)
            current_bytes += line_bytes
    if current:
        chunks.append("\n".join(current))
    return chunks or [""]


def http_post_json(url: str, payload: dict[str, Any], timeout: float = 15.0) -> dict[str, Any]:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = Request(
        url,
        data=body,
        headers={"Content-Type": "application/json; charset=utf-8"},
        method="POST",
    )
    try:
        with urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            try:
                parsed = json.loads(raw)
            except json.JSONDecodeError:
                parsed = {"raw": raw}
            return {"ok": 200 <= resp.status < 300, "status": resp.status, "response": parsed}
    except HTTPError as exc:
        err_body = exc.read().decode("utf-8", errors="replace") if exc.fp else ""
        return {"ok": False, "status": exc.code, "error": err_body or str(exc)}
    except (URLError, TimeoutError, OSError) as exc:
        return {"ok": False, "status": 0, "error": f"{type(exc).__name__}: {exc}"}


def send_feishu(
    content: str,
    webhook_url: str,
    title: str = "🗄️ Follow DB Builders · 数据库技术内参",
    secret: str | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Send markdown content to a Feishu custom bot webhook with automatic chunking."""
    if not webhook_url:
        return {"channel": "feishu", "skipped": True, "reason": "FEISHU_WEBHOOK not configured"}

    # Feishu interactive card markdown element safe limit (~28KB); use 22,000 chars per card
    chunks = split_text_by_lines(content, max_chars=22000)
    results: list[dict[str, Any]] = []

    for idx, chunk in enumerate(chunks, start=1):
        card_title = title if len(chunks) == 1 else f"{title} ({idx}/{len(chunks)})"
        payload: dict[str, Any] = {
            "msg_type": "interactive",
            "card": {
                "header": {
                    "title": {"tag": "plain_text", "content": card_title},
                    "template": "blue",
                },
                "elements": [
                    {"tag": "markdown", "content": chunk},
                ],
            },
        }
        if secret:
            ts = int(time.time())
            payload["timestamp"] = str(ts)
            payload["sign"] = compute_feishu_sign(ts, secret)

        if dry_run:
            results.append({"chunk": idx, "dry_run": True, "payload_preview": payload})
            continue

        res = http_post_json(webhook_url, payload)
        # Feishu returns {"code": 0, ...} or {"StatusCode": 0, ...} on success
        resp_body = res.get("response") or {}
        code = resp_body.get("code", resp_body.get("StatusCode", 0))
        res["ok"] = bool(res.get("ok") and code == 0)
        results.append({"chunk": idx, **res})
        if idx < len(chunks):
            time.sleep(0.5)

    return {
        "channel": "feishu",
        "ok": all(r.get("ok", True) for r in results) if not dry_run else True,
        "chunks": len(chunks),
        "results": results,
    }


def send_wecom(
    content: str,
    webhook_url: str,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Send markdown content to a WeCom (Enterprise WeChat) group bot webhook."""
    if not webhook_url:
        return {"channel": "wecom", "skipped": True, "reason": "WECOM_WEBHOOK not configured"}

    # WeCom markdown limit is 4096 UTF-8 bytes; keep safe headroom at 3500 bytes
    chunks = split_utf8_bytes(content, max_bytes=3500)
    results: list[dict[str, Any]] = []

    for idx, chunk in enumerate(chunks, start=1):
        payload = {
            "msgtype": "markdown",
            "markdown": {"content": chunk},
        }
        if dry_run:
            results.append({"chunk": idx, "dry_run": True, "payload_preview": payload})
            continue

        res = http_post_json(webhook_url, payload)
        resp_body = res.get("response") or {}
        errcode = resp_body.get("errcode", 0)
        res["ok"] = bool(res.get("ok") and errcode == 0)
        results.append({"chunk": idx, **res})
        if idx < len(chunks):
            time.sleep(0.5)

    return {
        "channel": "wecom",
        "ok": all(r.get("ok", True) for r in results) if not dry_run else True,
        "chunks": len(chunks),
        "results": results,
    }


def send_telegram(
    content: str,
    bot_token: str,
    chat_id: str,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Send plain/markdown digest text via Telegram Bot API without breaking Markdown entities."""
    if not bot_token or not chat_id:
        return {"channel": "telegram", "skipped": True, "reason": "TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_ID not configured"}

    # Keep under Telegram's 4096-char message limit; omit parse_mode to avoid brittle MarkdownV2 escaping
    chunks = split_text_by_lines(content, max_chars=3800)
    url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
    results: list[dict[str, Any]] = []

    for idx, chunk in enumerate(chunks, start=1):
        payload = {
            "chat_id": chat_id,
            "text": chunk,
            "disable_web_page_preview": True,
        }
        if dry_run:
            results.append({"chunk": idx, "dry_run": True, "payload_preview": payload})
            continue

        res = http_post_json(url, payload)
        resp_body = res.get("response") or {}
        res["ok"] = bool(res.get("ok") and resp_body.get("ok", False))
        results.append({"chunk": idx, **res})
        if idx < len(chunks):
            time.sleep(0.5)

    return {
        "channel": "telegram",
        "ok": all(r.get("ok", True) for r in results) if not dry_run else True,
        "chunks": len(chunks),
        "results": results,
    }


def deliver_all(
    content: str,
    title: str = "🗄️ Follow DB Builders · 数据库技术内参",
    feishu_webhook: str | None = None,
    feishu_secret: str | None = None,
    wecom_webhook: str | None = None,
    telegram_token: str | None = None,
    telegram_chat_id: str | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Deliver digest text to all configured channels."""
    fs_url = feishu_webhook if feishu_webhook is not None else os.environ.get("FEISHU_WEBHOOK", "")
    fs_sec = feishu_secret if feishu_secret is not None else os.environ.get("FEISHU_WEBHOOK_SECRET", "")
    wc_url = wecom_webhook if wecom_webhook is not None else os.environ.get("WECOM_WEBHOOK", "")
    tg_tok = telegram_token if telegram_token is not None else os.environ.get("TELEGRAM_BOT_TOKEN", "")
    tg_cid = telegram_chat_id if telegram_chat_id is not None else os.environ.get("TELEGRAM_CHAT_ID", "")

    outputs: list[dict[str, Any]] = []
    if fs_url:
        outputs.append(send_feishu(content, fs_url, title=title, secret=fs_sec or None, dry_run=dry_run))
    if wc_url:
        outputs.append(send_wecom(content, wc_url, dry_run=dry_run))
    if tg_tok and tg_cid:
        outputs.append(send_telegram(content, tg_tok, tg_cid, dry_run=dry_run))

    if not outputs:
        return {"delivered": False, "reason": "No delivery channels configured", "channels": []}

    return {
        "delivered": True,
        "ok": all(c.get("ok", False) for c in outputs),
        "channels": outputs,
    }


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except Exception:
            pass

    parser = argparse.ArgumentParser(description="Deliver a Follow DB Builders digest to configured webhooks/bots.")
    parser.add_argument("--file", type=Path, help="Path to markdown digest file (or omit to read from stdin)")
    parser.add_argument("--title", type=str, default="🗄️ Follow DB Builders · 数据库技术内参", help="Card title")
    parser.add_argument("--feishu-webhook", type=str, default=None)
    parser.add_argument("--feishu-secret", type=str, default=None)
    parser.add_argument("--wecom-webhook", type=str, default=None)
    parser.add_argument("--telegram-token", type=str, default=None)
    parser.add_argument("--telegram-chat-id", type=str, default=None)
    parser.add_argument("--dry-run", action="store_true", help="Build payloads without sending network requests")
    args = parser.parse_args(argv)

    if args.file:
        content = args.file.read_text(encoding="utf-8")
    else:
        content = sys.stdin.read()

    result = deliver_all(
        content=content,
        title=args.title,
        feishu_webhook=args.feishu_webhook,
        feishu_secret=args.feishu_secret,
        wecom_webhook=args.wecom_webhook,
        telegram_token=args.telegram_token,
        telegram_chat_id=args.telegram_chat_id,
        dry_run=args.dry_run,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result.get("ok", True) else 1


if __name__ == "__main__":
    raise SystemExit(main())
