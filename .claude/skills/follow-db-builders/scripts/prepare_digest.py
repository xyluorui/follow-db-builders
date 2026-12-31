#!/usr/bin/env python3
"""Deterministic RSS/Atom fetcher, cleaner, deduplicator, and digest payload builder.

Designed as the deterministic data-preparation layer for the `follow-db-builders`
AI Agent Skill (inspired by Zara Zhang's `follow-builders` architecture), and also
reusable by the standalone unattended runner (`scripts/fetch_and_summarize.py`).

Zero external dependencies — runs on Python 3.10+ standard library only.
"""

from __future__ import annotations

import argparse
import calendar
import concurrent.futures
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime, parsedate_tz
from html.parser import HTMLParser
import html
import json
import os
from pathlib import Path
import re
import ssl
import sys
import time
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse
from urllib.request import Request, urlopen
import xml.etree.ElementTree as ET


SKILL_DIR = Path(__file__).resolve().parent.parent
DEFAULT_USER_AGENT = "Mozilla/5.0 (compatible; FollowDBBuilders/1.0)"
FALLBACK_USER_AGENT = "Mozilla/5.0"
TRACKING_PARAMS = {
    "utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content",
    "fbclid", "gclid", "mc_cid", "mc_eid", "ref", "ref_src", "spm", "from",
}


class HTMLTextExtractor(HTMLParser):
    """Convert HTML fragments into clean plain text without external libraries."""

    SKIP_TAGS = {"script", "style", "noscript", "svg", "iframe", "nav", "footer", "header"}
    BLOCK_TAGS = {
        "p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6",
        "blockquote", "pre", "section", "article", "hr",
    }

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._skip_depth = 0
        self._chunks: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        if t in self.SKIP_TAGS:
            self._skip_depth += 1
        elif self._skip_depth == 0 and t in self.BLOCK_TAGS:
            self._chunks.append("\n")

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in self.SKIP_TAGS and self._skip_depth > 0:
            self._skip_depth -= 1
        elif self._skip_depth == 0 and t in self.BLOCK_TAGS:
            self._chunks.append("\n")

    def handle_data(self, data: str) -> None:
        if self._skip_depth == 0 and data:
            self._chunks.append(data)

    def get_text(self) -> str:
        raw = "".join(self._chunks)
        lines = [re.sub(r"[ \t]+", " ", line).strip() for line in raw.splitlines()]
        cleaned = "\n".join(line for line in lines if line)
        return cleaned.strip()


def strip_html(raw_html: str | None, max_chars: int = 1800) -> str:
    """Strip HTML tags, decode entities, normalize whitespace, and cap length."""
    if not raw_html:
        return ""
    text = raw_html
    # Unwrap nested escaped HTML (common in some Atom/CDATA feeds)
    if "&lt;p" in text or "&lt;div" in text or "&lt;a " in text:
        text = html.unescape(text)
    parser = HTMLTextExtractor()
    try:
        parser.feed(text)
        parser.close()
        cleaned = parser.get_text()
    except Exception:
        cleaned = re.sub(r"<[^>]+>", " ", text)
        cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if max_chars > 0 and len(cleaned) > max_chars:
        cleaned = cleaned[:max_chars].rsplit(" ", 1)[0].rstrip(".,;:") + "…"
    return cleaned


def parse_datetime(raw: str | None) -> datetime | None:
    """Parse RFC 822/2822 or ISO 8601 timestamps into a UTC-aware datetime."""
    if not raw:
        return None
    s = raw.strip()
    if not s:
        return None

    # 1. ISO 8601
    try:
        iso_str = s[:-1] + "+00:00" if s.endswith(("Z", "z")) else s
        dt = datetime.fromisoformat(iso_str)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except ValueError:
        pass

    # 2. RFC 822 / 2822
    try:
        dt = parsedate_to_datetime(s)
        if dt is not None:
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt.astimezone(timezone.utc)
    except (TypeError, ValueError, IndexError):
        pass

    # 3. calendar.timegm fallback (always UTC-safe, never local-time mktime)
    try:
        tz_tuple = parsedate_tz(s)
        if tz_tuple is not None and tz_tuple[:9] is not None:
            ts = calendar.timegm(tz_tuple[:9])
            if tz_tuple[9] is not None:
                ts -= tz_tuple[9]
            return datetime.fromtimestamp(ts, tz=timezone.utc)
    except Exception:
        pass

    return None


def canonicalize_url(url: str) -> str:
    """Normalize URLs for deduplication by removing known tracking parameters."""
    if not url:
        return ""
    try:
        parsed = urlparse(url.strip())
        kept = [
            (k, v) for k, v in parse_qsl(parsed.query, keep_blank_values=False)
            if k.lower() not in TRACKING_PARAMS
        ]
        path = parsed.path.rstrip("/") or "/"
        return urlunparse((
            parsed.scheme.lower(),
            parsed.netloc.lower(),
            path,
            "",
            urlencode(kept),
            "",
        ))
    except Exception:
        return url.strip()


def normalize_title(title: str) -> str:
    """Normalize title text for cross-source deduplication, stripping optional 'Author: ' prefix."""
    s = re.sub(r"\s+", " ", (title or "").strip()).lower()
    # Strip leading "Author Name: " prefix commonly added by planet/aggregator feeds
    s = re.sub(r"^[^:：]{2,40}[:：]\s+", "", s)
    s = re.sub(r"[^\w一-鿿]+", "", s)
    return s


def is_similar_title_duplicate(norm_title: str, seen_titles: set[str]) -> bool:
    """Detect exact or author-prefixed near-duplicate titles across sources."""
    if not norm_title:
        return False
    if norm_title in seen_titles:
        return True
    if len(norm_title) >= 24:
        for existing in seen_titles:
            if len(existing) >= 24:
                shorter, longer = (norm_title, existing) if len(norm_title) <= len(existing) else (existing, norm_title)
                if shorter in longer and (len(longer) - len(shorter)) <= 30:
                    return True
    return False


def _local_tag(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].lower() if "}" in tag else tag.lower()


def _sanitize_xml(raw_xml: str) -> str:
    cleaned = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", raw_xml)
    cleaned = re.sub(
        r"&(?!amp;|lt;|gt;|quot;|apos;|#\d+;|#x[0-9a-fA-F]+;)",
        "&amp;",
        cleaned,
    )
    return cleaned


def parse_feed_xml(raw_xml: str, max_summary_chars: int = 1800) -> list[dict[str, Any]]:
    """Parse RSS 2.0, Atom 1.0, or RDF XML into normalized entry dicts."""
    text = raw_xml.lstrip("﻿ \t\r\n")
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        root = ET.fromstring(_sanitize_xml(text))

    root_tag = _local_tag(root.tag)
    if root_tag not in ("rss", "feed", "rdf"):
        raise ValueError(f"Unsupported feed root element: <{root_tag}>")

    nodes = [el for el in root.iter() if _local_tag(el.tag) in ("item", "entry")]
    entries: list[dict[str, Any]] = []

    for node in nodes:
        title = ""
        link = ""
        alternate_link = ""
        guid_link = ""
        published_raw = ""
        summary_raw = ""
        content_raw = ""
        author = ""

        for child in node:
            ctag = _local_tag(child.tag)
            ns_tag = child.tag.lower()
            if ctag == "title" and not title:
                title = "".join(child.itertext()).strip()
            elif ctag == "link":
                href = (child.attrib.get("href") or "").strip()
                rel = (child.attrib.get("rel") or "alternate").strip().lower()
                if href:
                    if rel == "alternate" and not alternate_link:
                        alternate_link = href
                    elif rel != "self" and not link:
                        link = href
                else:
                    ltext = (child.text or "").strip()
                    if ltext and not link:
                        link = ltext
            elif ctag == "guid" and not guid_link:
                gtext = (child.text or "").strip()
                if gtext.startswith(("http://", "https://")):
                    guid_link = gtext
            elif ctag in ("pubdate", "published", "updated", "date", "created") and not published_raw:
                val = (child.text or "").strip()
                if val:
                    published_raw = val
            elif ctag == "encoded" or ns_tag.endswith("}encoded"):
                val = "".join(child.itertext()).strip()
                if val:
                    content_raw = val
            elif ctag == "content" and not content_raw:
                val = "".join(child.itertext()).strip()
                if val:
                    content_raw = val
            elif ctag in ("summary", "description") and not summary_raw:
                val = "".join(child.itertext()).strip()
                if val:
                    summary_raw = val
            elif ctag in ("author", "creator") and not author:
                # Atom <author><name>...</name></author> vs RSS <dc:creator>Name</dc:creator>
                name_el = next((c for c in child if _local_tag(c.tag) == "name"), None)
                if name_el is not None and name_el.text:
                    author = name_el.text.strip()
                else:
                    author = "".join(child.itertext()).strip()

        final_link = alternate_link or link or guid_link
        if not final_link and not title:
            continue

        published_dt = parse_datetime(published_raw)
        body_source = content_raw if len(content_raw) >= len(summary_raw) else summary_raw
        summary_clean = strip_html(body_source, max_chars=max_summary_chars)

        entries.append({
            "title": strip_html(title, max_chars=300) or "(Untitled)",
            "link": final_link,
            "published_at": published_dt.strftime("%Y-%m-%dT%H:%M:%SZ") if published_dt else None,
            "published_dt": published_dt,
            "date_missing": published_dt is None,
            "author": strip_html(author, max_chars=120) if author else None,
            "summary": summary_clean,
        })

    return entries


def get_user_home_dir() -> Path:
    env_dir = os.environ.get("FOLLOW_DB_BUILDERS_HOME")
    if env_dir:
        return Path(env_dir).expanduser()
    return Path.home() / ".follow-db-builders"


def detect_default_archive_dir() -> Path:
    env_archive = os.environ.get("FOLLOW_DB_BUILDERS_ARCHIVE_DIR")
    if env_archive:
        return Path(env_archive).expanduser()
    # Check if skill is inside a follow-db-builders repository checkout
    for ancestor in [SKILL_DIR, *SKILL_DIR.parents]:
        if (ancestor / "scripts" / "fetch_and_summarize.py").is_file() or (
            ancestor / ".github" / "workflows" / "daily_digest.yml"
        ).is_file():
            return ancestor / "archive"
    return get_user_home_dir() / "archive"


def load_json_file(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def save_json_file(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(path.suffix + ".tmp")
    with tmp_path.open("w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    tmp_path.replace(path)


def load_config(config_path: Path | None = None) -> dict[str, Any]:
    defaults = load_json_file(SKILL_DIR / "config.default.json")
    user_cfg_path = config_path or (get_user_home_dir() / "config.json")
    if user_cfg_path.is_file():
        try:
            user_cfg = load_json_file(user_cfg_path)
            merged = {**defaults, **user_cfg}
            if isinstance(defaults.get("delivery"), dict) and isinstance(user_cfg.get("delivery"), dict):
                merged["delivery"] = {**defaults["delivery"], **user_cfg["delivery"]}
            return merged
        except Exception:
            return defaults
    return defaults


def load_sources(sources_path: Path | None = None) -> list[dict[str, Any]]:
    base_path = sources_path or (SKILL_DIR / "sources.json")
    data = load_json_file(base_path)
    sources = list(data.get("sources", data if isinstance(data, list) else []))

    # Merge user custom sources / enable-disable overrides when using default path
    custom_path = get_user_home_dir() / "sources.custom.json"
    if sources_path is None and custom_path.is_file():
        try:
            custom_data = load_json_file(custom_path)
            custom_sources = custom_data.get("sources", [])
            by_id = {s.get("id"): i for i, s in enumerate(sources) if s.get("id")}
            for item in custom_sources:
                sid = item.get("id")
                if sid and sid in by_id:
                    sources[by_id[sid]] = {**sources[by_id[sid]], **item}
                elif item.get("url"):
                    if not sid:
                        item["id"] = re.sub(r"[^a-z0-9_-]+", "-", item.get("name", "custom").lower()).strip("-")
                    sources.append(item)
        except Exception:
            pass

    return sources


def load_prompts() -> dict[str, str]:
    prompt_names = {
        "editorial_principles": "editorial-principles.md",
        "digest_format": "digest-format.md",
        "deep_dive": "deep-dive.md",
        "translate": "translate.md",
    }
    user_prompt_dir = get_user_home_dir() / "prompts"
    prompts: dict[str, str] = {}
    for key, filename in prompt_names.items():
        user_file = user_prompt_dir / filename
        skill_file = SKILL_DIR / "prompts" / filename
        chosen = user_file if user_file.is_file() else skill_file
        if chosen.is_file():
            prompts[key] = chosen.read_text(encoding="utf-8")
    return prompts


def _create_ssl_context() -> ssl.SSLContext:
    """Create a robust SSL context compatible with macOS, Windows, and Linux Python installs."""
    try:
        import certifi  # type: ignore
        return ssl.create_default_context(cafile=certifi.where())
    except Exception:
        pass
    try:
        return ssl.create_default_context()
    except Exception:
        return ssl._create_unverified_context()


def fetch_url_text(
    url: str,
    timeout: float = 12.0,
    max_bytes: int = 2_500_000,
    user_agent: str = DEFAULT_USER_AGENT,
) -> tuple[str, str]:
    """Fetch a URL with a standard RSS/browser User-Agent and return (final_url, text)."""
    req = Request(
        url,
        headers={
            "User-Agent": user_agent,
            "Accept": "*/*",
        },
    )
    ctx = _create_ssl_context()
    with urlopen(req, timeout=timeout, context=ctx) as resp:
        raw = resp.read(max_bytes)
        charset = resp.headers.get_content_charset() or "utf-8"
        return resp.geturl(), raw.decode(charset, errors="replace")


def fetch_single_source(
    source: dict[str, Any],
    max_items: int = 5,
    max_summary_chars: int = 1800,
    timeout: float = 10.0,
    retries: int = 1,
) -> tuple[dict[str, Any], list[dict[str, Any]], str | None, float]:
    """Fetch and parse one RSS/Atom source safely."""
    name = source.get("name") or source.get("id") or source.get("url", "unknown")
    url = source.get("url", "")
    t0 = time.monotonic()
    last_err: str | None = None
    user_agent = DEFAULT_USER_AGENT

    for attempt in range(retries + 1):
        try:
            _, raw_text = fetch_url_text(url, timeout=timeout, user_agent=user_agent)
            entries = parse_feed_xml(raw_text, max_summary_chars=max_summary_chars)
            elapsed_ms = round((time.monotonic() - t0) * 1000, 1)
            return source, entries[:max_items], None, elapsed_ms
        except HTTPError as exc:
            last_err = f"{type(exc).__name__}: {exc}"
            if exc.code == 403 and user_agent != FALLBACK_USER_AGENT:
                user_agent = FALLBACK_USER_AGENT
                continue
            if attempt < retries:
                time.sleep(0.5)
        except (URLError, TimeoutError, ET.ParseError, ValueError, OSError) as exc:
            last_err = f"{type(exc).__name__}: {exc}"
            if attempt < retries:
                time.sleep(0.5)

    elapsed_ms = round((time.monotonic() - t0) * 1000, 1)
    return source, [], last_err, elapsed_ms


def load_seen_urls() -> set[str]:
    seen_path = get_user_home_dir() / "state" / "seen.json"
    if not seen_path.is_file():
        return set()
    try:
        data = load_json_file(seen_path)
        return set(data.get("urls", []))
    except Exception:
        return set()


def save_seen_urls(urls: list[str], max_keep: int = 2000) -> int:
    seen_path = get_user_home_dir() / "state" / "seen.json"
    existing: list[str] = []
    if seen_path.is_file():
        try:
            existing = list(load_json_file(seen_path).get("urls", []))
        except Exception:
            existing = []
    merged = list(dict.fromkeys(existing + [canonicalize_url(u) for u in urls if u]))
    if len(merged) > max_keep:
        merged = merged[-max_keep:]
    save_json_file(seen_path, {
        "updated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "urls": merged,
    })
    return len(merged)


def matches_keyword_query(article: dict[str, Any], query: str) -> bool:
    """Simple case-insensitive keyword query supporting OR (`a OR b` or `a|b`)."""
    if not query.strip():
        return True
    haystack = f"{article.get('title', '')} {article.get('summary', '')} {article.get('source', '')} {' '.join(article.get('tags', []))}".lower()
    # Support OR groups separated by | or " OR "
    or_groups = re.split(r"\s+OR\s+|\|", query.strip(), flags=re.IGNORECASE)
    for group in or_groups:
        terms = [t.strip().lower() for t in re.split(r"\s+", group) if t.strip()]
        if terms and all(term in haystack for term in terms):
            return True
    return False


def fetch_article_full_text(url: str, max_chars: int = 12000, timeout: float = 15.0) -> dict[str, Any]:
    """Fetch an individual article URL and extract clean readable body text for deep-dive."""
    final_url, raw_text = fetch_url_text(url, timeout=timeout, max_bytes=3_000_000)
    title_match = re.search(r"<title[^>]*>(.*?)</title>", raw_text, flags=re.IGNORECASE | re.DOTALL)
    title = strip_html(title_match.group(1), max_chars=300) if title_match else ""

    # Prefer <article> or <main> body when present
    body_html = raw_text
    for tag in ("article", "main"):
        m = re.search(rf"<{tag}[^>]*>(.*?)</{tag}>", raw_text, flags=re.IGNORECASE | re.DOTALL)
        if m and len(m.group(1)) > 300:
            body_html = m.group(1)
            break

    text = strip_html(body_html, max_chars=max_chars)
    return {
        "url": final_url,
        "title": title,
        "text": text,
        "char_count": len(text),
    }


def build_digest_payload(
    hours: float = 26.0,
    sources_path: Path | None = None,
    config_path: Path | None = None,
    groups: list[str] | None = None,
    tags: list[str] | None = None,
    query: str | None = None,
    include_releases: bool | None = None,
    only_unseen: bool = False,
    include_undated: bool = False,
    max_items_per_source: int | None = None,
    max_summary_chars: int | None = None,
    max_workers: int = 12,
    now_utc: datetime | None = None,
) -> dict[str, Any]:
    """Fetch all matching sources concurrently and assemble the full JSON payload for an AI Agent."""
    cfg = load_config(config_path)
    all_sources = load_sources(sources_path)

    active_groups = set(g.lower() for g in (groups if groups is not None else cfg.get("enabled_groups", ["international", "domestic", "kernel"])))
    include_rel = cfg.get("include_releases", True) if include_releases is None else include_releases
    max_items = max_items_per_source or int(cfg.get("max_items_per_source", 5))
    max_chars = max_summary_chars or int(cfg.get("max_summary_chars", 1800))
    effective_only_unseen = only_unseen or bool(cfg.get("only_unseen", False))

    selected_sources: list[dict[str, Any]] = []
    for src in all_sources:
        if not src.get("enabled", True):
            continue
        src_group = (src.get("group") or "international").lower()
        if active_groups and src_group not in active_groups:
            continue
        if not include_rel and (src.get("source_type") or "blog").lower() == "release":
            continue
        if tags:
            src_tags = {t.lower() for t in src.get("tags", [])}
            if not (src_tags & {t.lower() for t in tags}):
                continue
        selected_sources.append(src)

    now = now_utc or datetime.now(timezone.utc)
    cutoff = now - timedelta(hours=hours)
    seven_days_ago = now - timedelta(days=7)
    seen_urls = load_seen_urls() if effective_only_unseen else set()

    articles: list[dict[str, Any]] = []
    release_items: list[dict[str, Any]] = []
    recent_outside_window: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []
    ok_sources = 0
    total_fetched_raw = 0
    filtered_by_source_keywords = 0

    with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as executor:
        futures = [
            executor.submit(fetch_single_source, src, max_items, max_chars)
            for src in selected_sources
        ]
        results = [f.result() for f in futures]

    # Process higher-priority primary sources ("core") first so they win over community aggregators
    results.sort(key=lambda item: 0 if (item[0].get("priority") == "core") else 1)

    seen_canonical: set[str] = set()
    seen_titles: set[str] = set()
    skipped_seen_count = 0

    for src, entries, err, elapsed_ms in results:
        if err is not None:
            errors.append({
                "id": src.get("id"),
                "source": src.get("name"),
                "url": src.get("url"),
                "error": err,
            })
            continue

        ok_sources += 1
        total_fetched_raw += len(entries)
        is_release = (src.get("source_type") or "blog").lower() == "release"
        src_keywords = [k.lower() for k in src.get("require_any_keywords", []) if k]

        for idx, entry in enumerate(entries):
            dt: datetime | None = entry["published_dt"]
            link = entry["link"]
            canon = canonicalize_url(link)
            norm_t = normalize_title(entry["title"])

            # Apply optional per-source keyword filter for broad general-engineering feeds (e.g. InfoQ)
            if src_keywords:
                haystack_local = f"{entry['title']} {entry['summary']}".lower()
                if not any(kw in haystack_local for kw in src_keywords):
                    filtered_by_source_keywords += 1
                    continue

            in_window = False
            clock_skewed = False
            if dt is not None:
                raw_age_hours = (now - dt).total_seconds() / 3600.0
                clock_skewed = raw_age_hours < -0.1
                age_hours = max(0.0, round(raw_age_hours, 2))
                in_window = dt >= cutoff
            else:
                in_window = include_undated and idx < 2
                age_hours = None

            item = {
                "source_id": src.get("id"),
                "source": src.get("name"),
                "author": entry["author"] or src.get("author"),
                "group": src.get("group", "international"),
                "category": src.get("category", "未分类"),
                "source_type": src.get("source_type", "blog"),
                "priority": src.get("priority", "normal"),
                "language": src.get("language", "en"),
                "tags": src.get("tags", []),
                "title": entry["title"],
                "link": link,
                "canonical_url": canon,
                "published_at": entry["published_at"],
                "age_hours": age_hours,
                "date_missing": entry["date_missing"],
                "clock_skewed": clock_skewed,
                "summary": entry["summary"],
            }

            if in_window:
                if effective_only_unseen and canon and canon in seen_urls:
                    skipped_seen_count += 1
                    continue
                if (canon and canon in seen_canonical) or (not is_release and is_similar_title_duplicate(norm_t, seen_titles)):
                    continue
                if query and not matches_keyword_query(item, query):
                    continue
                if canon:
                    seen_canonical.add(canon)
                if norm_t and not is_release:
                    seen_titles.add(norm_t)

                if is_release:
                    release_items.append(item)
                else:
                    articles.append(item)
            elif dt is not None and dt >= seven_days_ago and not is_release:
                # Keep lightweight reference to recent activity outside strict window
                if not query or matches_keyword_query(item, query):
                    recent_outside_window.append({
                        "source": item["source"],
                        "title": item["title"],
                        "link": item["link"],
                        "published_at": item["published_at"],
                        "age_hours": age_hours,
                    })

    # Sort newest first (undated at the end, core priority as tiebreaker)
    def _sort_key(a: dict[str, Any]) -> tuple[int, float, int]:
        has_date = 1 if a["published_at"] else 0
        ts_val = 0.0
        if a["published_at"]:
            parsed = parse_datetime(a["published_at"])
            ts_val = parsed.timestamp() if parsed else 0.0
        prio = 1 if a["priority"] == "core" else 0
        return (has_date, ts_val, prio)

    articles.sort(key=_sort_key, reverse=True)
    release_items.sort(key=_sort_key, reverse=True)
    recent_outside_window.sort(key=lambda x: x["age_hours"] if x["age_hours"] is not None else 9999.0)

    # Compute group breakdown
    group_counts: dict[str, int] = {}
    for a in articles:
        g = a["group"]
        group_counts[g] = group_counts.get(g, 0) + 1

    recent_7d_total = len(articles) + len(recent_outside_window)

    return {
        "generated_at_utc": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "generated_at_cst": now.astimezone(timezone(timedelta(hours=8))).strftime("%Y-%m-%d %H:%M CST"),
        "window_hours": hours,
        "filters": {
            "groups": sorted(active_groups),
            "tags": tags or [],
            "query": query or "",
            "include_releases": include_rel,
            "only_unseen": effective_only_unseen,
            "language": cfg.get("language", "zh"),
            "digest_depth": cfg.get("digest_depth", "standard"),
            "archive_dir": cfg.get("output_dir") or str(detect_default_archive_dir()),
        },
        "config": cfg,
        "stats": {
            "total_sources": len(selected_sources),
            "ok_sources": ok_sources,
            "failed_sources": len(errors),
            "total_raw_entries": total_fetched_raw,
            "article_count": len(articles),
            "release_count": len(release_items),
            "group_counts": group_counts,
            "skipped_seen": skipped_seen_count,
            "filtered_by_source_keywords": filtered_by_source_keywords,
            "recent_7d_article_count": recent_7d_total,
            "latest_article_outside_window": recent_outside_window[0] if (not articles and recent_outside_window) else None,
        },
        "articles": articles,
        "releases": release_items,
        "recent_7d_preview_if_empty": recent_outside_window[:8] if not articles else [],
        "errors": errors,
        "prompts": load_prompts(),
    }


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Fetch recent DB Builders RSS/Atom feeds and output structured JSON for an AI Agent.",
    )
    parser.add_argument("--hours", type=float, default=None, help="Lookback window in hours (default from config: 26)")
    parser.add_argument("--days", type=float, default=None, help="Lookback window in days (overrides --hours, e.g. 7 for weekly digest)")
    parser.add_argument("--config", type=Path, default=None, help="Path to user config JSON (default: ~/.follow-db-builders/config.json)")
    parser.add_argument("--sources", type=Path, default=None, help="Path to sources JSON file")
    parser.add_argument("--groups", type=str, default=None, help="Comma-separated groups: international,domestic,kernel")
    parser.add_argument("--tags", type=str, default=None, help="Comma-separated tag filter (e.g. postgresql,redis,lsm-tree)")
    parser.add_argument("--query", type=str, default=None, help="Keyword filter on title/summary (supports 'A OR B' or 'A|B')")
    parser.add_argument("--language", choices=["zh", "en", "bilingual"], default=None, help="Override output language preference")
    parser.add_argument("--depth", choices=["brief", "standard", "deep"], default=None, help="Override digest depth")
    parser.add_argument("--releases", dest="include_releases", action="store_true", default=None, help="Include GitHub Releases feeds")
    parser.add_argument("--no-releases", dest="include_releases", action="store_false", help="Exclude GitHub Releases feeds")
    parser.add_argument("--only-unseen", action="store_true", help="Skip articles already recorded in seen.json")
    parser.add_argument("--include-undated", action="store_true", help="Include undated top entries if a feed lacks timestamps")
    parser.add_argument("--max-items-per-source", type=int, default=None, help="Max entries fetched per feed (default: 5)")
    parser.add_argument("--max-summary-chars", type=int, default=None, help="Max cleaned summary characters per entry (default: 1800)")
    parser.add_argument("--include-prompts", action="store_true", default=True, help="Include prompt texts in JSON output (default: true)")
    parser.add_argument("--no-prompts", action="store_false", dest="include_prompts", help="Omit prompt texts from JSON output")
    parser.add_argument("--output", type=Path, default=None, help="Write JSON to a file instead of stdout")
    parser.add_argument("--fetch-url", type=str, default=None, help="Fetch and extract clean full text from a single article URL for deep-dive")
    parser.add_argument("--mark-seen", type=str, default=None, help="Comma-separated URLs to record into seen.json, then exit")
    parser.add_argument("--summary", action="store_true", help="Print a concise human-readable summary instead of full JSON")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    # Ensure UTF-8 stdout on Windows consoles
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except Exception:
            pass

    args = parse_args(argv)

    if args.mark_seen is not None:
        urls = [u.strip() for u in args.mark_seen.split(",") if u.strip()]
        total = save_seen_urls(urls)
        print(json.dumps({"marked": len(urls), "total_seen": total}, ensure_ascii=False))
        return 0

    if args.fetch_url:
        try:
            result = fetch_article_full_text(args.fetch_url)
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0
        except Exception as exc:
            print(json.dumps({"error": f"{type(exc).__name__}: {exc}", "url": args.fetch_url}, ensure_ascii=False), file=sys.stderr)
            return 1

    cfg = load_config(args.config)
    hours = args.days * 24.0 if args.days is not None else (args.hours if args.hours is not None else float(cfg.get("hours", 26)))
    groups = [g.strip() for g in args.groups.split(",") if g.strip()] if args.groups else None
    tags = [t.strip() for t in args.tags.split(",") if t.strip()] if args.tags else None

    payload = build_digest_payload(
        hours=hours,
        sources_path=args.sources,
        config_path=args.config,
        groups=groups,
        tags=tags,
        query=args.query,
        include_releases=args.include_releases,
        only_unseen=args.only_unseen,
        include_undated=args.include_undated,
        max_items_per_source=args.max_items_per_source,
        max_summary_chars=args.max_summary_chars,
    )

    if args.language:
        payload["config"]["language"] = args.language
        payload["filters"]["language"] = args.language
    if args.depth:
        payload["config"]["digest_depth"] = args.depth
        payload["filters"]["digest_depth"] = args.depth
    if not args.include_prompts:
        payload.pop("prompts", None)

    if args.summary:
        st = payload["stats"]
        print(f"窗口: 过去 {payload['window_hours']} 小时 | 信源成功: {st['ok_sources']}/{st['total_sources']} | 文章: {st['article_count']} 篇 | 版本动态: {st['release_count']} 条 | 7天内文章: {st['recent_7d_article_count']} 篇")
        if st["group_counts"]:
            print("分组统计:", ", ".join(f"{k}={v}" for k, v in st["group_counts"].items()))
        for a in payload["articles"][:25]:
            print(f"  [{a['group']}/{a['category']}] ({a['published_at'] or 'undated'}, {a['age_hours']}h) {a['source']}: {a['title']}")
        for r in payload["releases"][:10]:
            print(f"  [release/{r['source']}] ({r['published_at']}) {r['title']}")
        if payload["errors"]:
            print(f"失败信源 ({len(payload['errors'])}):")
            for e in payload["errors"]:
                print(f"  - {e['source']}: {e['error']}")
        return 0

    serialized = json.dumps(payload, ensure_ascii=False, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(serialized, encoding="utf-8")
    else:
        print(serialized)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
