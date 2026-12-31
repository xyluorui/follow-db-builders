"""Unit tests for Follow DB Builders deterministic pipeline and delivery helpers."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import tempfile
import unittest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SKILL_DIR = PROJECT_ROOT / ".claude" / "skills" / "follow-db-builders"
sys.path.insert(0, str(SKILL_DIR / "scripts"))
sys.path.insert(0, str(PROJECT_ROOT / "scripts"))

from deliver import (  # noqa: E402
    compute_feishu_sign,
    send_feishu,
    send_telegram,
    send_wecom,
    split_text_by_lines,
    split_utf8_bytes,
)
from prepare_digest import (  # noqa: E402
    build_digest_payload,
    canonicalize_url,
    is_similar_title_duplicate,
    load_config,
    load_prompts,
    load_sources,
    matches_keyword_query,
    normalize_title,
    parse_datetime,
    parse_feed_xml,
    strip_html,
)


SAMPLE_RSS = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:content="http://purl.org/rss/1.0/modules/content/" xmlns:dc="http://purl.org/dc/elements/1.1/">
  <channel>
    <title>Example DB Blog</title>
    <item>
      <title>Understanding &amp; Tuning LSM-Tree Compaction</title>
      <link>https://example.com/lsm-compaction/?utm_source=rss&amp;utm_medium=feed</link>
      <pubDate>Tue, 29 Dec 2026 01:30:00 +0800</pubDate>
      <dc:creator>Jane Builder</dc:creator>
      <description><![CDATA[<p>We improved <b>write amplification</b> by 35% using <code>FIFO</code> &amp; tiered compaction.</p><script>alert(1)</script>]]></description>
    </item>
  </channel>
</rss>
"""

SAMPLE_ATOM = """<?xml version="1.0" encoding="utf-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <title>Valkey Engineering</title>
  <entry>
    <title>Fork-less Save and Full Sync</title>
    <link rel="alternate" href="https://valkey.io/blog/forkless-save/" />
    <updated>2026-12-16T00:00:00Z</updated>
    <author><name>Valkey Core</name></author>
    <summary type="html">&lt;p&gt;Reduces copy-on-write memory spikes during BGSAVE.&lt;/p&gt;</summary>
  </entry>
</feed>
"""


class TestPrepareDigest(unittest.TestCase):
    def test_strip_html_removes_scripts_and_tags(self) -> None:
        cleaned = strip_html("<p>Hello <b>PostgreSQL</b> &amp; <code>MVCC</code></p><script>bad()</script>")
        self.assertEqual(cleaned, "Hello PostgreSQL & MVCC")

    def test_strip_html_unescapes_nested_html(self) -> None:
        cleaned = strip_html("&lt;p&gt;Async &lt;code&gt;io_uring&lt;/code&gt; reads&lt;/p&gt;")
        self.assertEqual(cleaned, "Async io_uring reads")

    def test_parse_datetime_rfc822_and_iso8601_timezone_safe(self) -> None:
        dt_cst = parse_datetime("Tue, 29 Dec 2026 01:30:00 +0800")
        self.assertIsNotNone(dt_cst)
        assert dt_cst is not None
        # 01:30+08:00 == 2026-12-28T17:30:00Z (never shifted by local system timezone)
        self.assertEqual(dt_cst.strftime("%Y-%m-%dT%H:%M:%SZ"), "2026-12-28T17:30:00Z")

        dt_iso = parse_datetime("2026-12-16T00:00:00Z")
        self.assertIsNotNone(dt_iso)
        assert dt_iso is not None
        self.assertEqual(dt_iso.strftime("%Y-%m-%dT%H:%M:%SZ"), "2026-12-16T00:00:00Z")

        self.assertIsNone(parse_datetime("not-a-date"))

    def test_parse_feed_rss_and_atom(self) -> None:
        rss_entries = parse_feed_xml(SAMPLE_RSS)
        self.assertEqual(len(rss_entries), 1)
        self.assertEqual(rss_entries[0]["title"], "Understanding & Tuning LSM-Tree Compaction")
        self.assertEqual(rss_entries[0]["author"], "Jane Builder")
        self.assertEqual(rss_entries[0]["published_at"], "2026-12-28T17:30:00Z")
        self.assertIn("write amplification", rss_entries[0]["summary"])
        self.assertNotIn("<script>", rss_entries[0]["summary"])
        self.assertNotIn("alert(1)", rss_entries[0]["summary"])

        atom_entries = parse_feed_xml(SAMPLE_ATOM)
        self.assertEqual(len(atom_entries), 1)
        self.assertEqual(atom_entries[0]["title"], "Fork-less Save and Full Sync")
        self.assertEqual(atom_entries[0]["link"], "https://valkey.io/blog/forkless-save/")
        self.assertEqual(atom_entries[0]["published_at"], "2026-12-16T00:00:00Z")
        self.assertEqual(atom_entries[0]["summary"], "Reduces copy-on-write memory spikes during BGSAVE.")

    def test_parse_malformed_xml_recovers_unescaped_ampersand(self) -> None:
        bad_rss = SAMPLE_RSS.replace("&amp; Tuning", "& Tuning")
        entries = parse_feed_xml(bad_rss)
        self.assertEqual(len(entries), 1)
        self.assertIn("LSM-Tree", entries[0]["title"])

    def test_canonicalize_url_and_normalize_title(self) -> None:
        u1 = canonicalize_url("https://Example.com/post/?utm_source=twitter&id=1&fbclid=abc")
        u2 = canonicalize_url("https://example.com/post?id=1")
        self.assertEqual(u1, u2)
        self.assertEqual(normalize_title("PostgreSQL 20 — New WAL!"), normalize_title("postgresql 20 new wal"))

        t_primary = normalize_title("Waiting for PostgreSQL 20 – Add log_statement_max_length GUC to limit logged statement text")
        t_planet = normalize_title("Hubert 'depesz' Lubaczewski: Waiting for PostgreSQL 20 – Add log_statement_max_length GUC to limit logged statement text")
        self.assertTrue(is_similar_title_duplicate(t_planet, {t_primary}))
        self.assertFalse(is_similar_title_duplicate(normalize_title("DuckDB v2.0 Vectorized Hash Aggregation Deep Dive"), {t_primary}))

    def test_keyword_query_matching(self) -> None:
        item = {"title": "Async io_uring in RocksDB", "summary": "Native coroutine reads", "source": "RocksDB", "tags": ["lsm-tree"]}
        self.assertTrue(matches_keyword_query(item, "redis OR io_uring"))
        self.assertTrue(matches_keyword_query(item, "rocksdb coroutine"))
        self.assertFalse(matches_keyword_query(item, "clickhouse OR duckdb"))

    def test_sources_and_prompts_integrity(self) -> None:
        sources = load_sources()
        self.assertGreaterEqual(len(sources), 40)
        ids = [s["id"] for s in sources]
        self.assertEqual(len(ids), len(set(ids)), "Source IDs must be unique")
        for s in sources:
            self.assertTrue(s["url"].startswith(("http://", "https://")), f"Invalid feed URL: {s}")
            # Ensure no bare homepages snuck in (except feeds with path or query)
            self.assertNotIn(s["url"].rstrip("/"), {"https://cmu.edu", "https://duckdb.org", "https://deepseek.com"})

        groups = {s["group"] for s in sources}
        self.assertEqual(groups, {"international", "domestic", "kernel"})

        prompts = load_prompts()
        self.assertEqual(
            set(prompts.keys()),
            {"editorial_principles", "digest_format", "deep_dive", "translate"},
        )
        for k, text in prompts.items():
            self.assertTrue(len(text) > 100, f"Prompt {k} looks unexpectedly short")

        # Verify SKILL.md YAML frontmatter is valid and matches directory name
        skill_md = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
        self.assertTrue(skill_md.startswith("---\n"))
        self.assertIn("name: follow-db-builders", skill_md.split("---", 2)[1])
        self.assertIn("description:", skill_md.split("---", 2)[1])

        # Verify GitHub Actions workflows and one-command installers exist
        for rel in [
            ".github/workflows/ci.yml",
            ".github/workflows/skill-pack.yml",
            ".github/workflows/daily_digest.yml",
            "install.sh",
            "install.ps1",
        ]:
            self.assertTrue((PROJECT_ROOT / rel).is_file(), f"Missing required project file: {rel}")

    def test_config_and_offline_payload_with_mock_sources(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            src_file = tmp_path / "mock_sources.json"
            src_file.write_text(json.dumps({
                "sources": [
                    {
                        "id": "mock-1",
                        "name": "Mock DB",
                        "group": "kernel",
                        "category": "测试",
                        "source_type": "blog",
                        "priority": "core",
                        "language": "en",
                        "tags": ["mock"],
                        "url": "http://127.0.0.1:1/unreachable.xml",
                        "enabled": True,
                    }
                ]
            }), encoding="utf-8")
            payload = build_digest_payload(
                hours=24,
                sources_path=src_file,
                now_utc=datetime(2026, 12, 31, 0, 0, tzinfo=timezone.utc),
            )
            self.assertEqual(payload["stats"]["total_sources"], 1)
            self.assertEqual(payload["stats"]["ok_sources"], 0)
            self.assertEqual(payload["stats"]["failed_sources"], 1)
            self.assertEqual(payload["articles"], [])
            self.assertIn("prompts", payload)
            self.assertEqual(load_config()["language"], "zh")

    def test_source_keyword_filter_core_dedup_and_clock_skew_clamping(self) -> None:
        from unittest.mock import patch
        from datetime import datetime as dt_cls, timezone as tz_cls

        now = dt_cls(2026, 12, 31, 4, 0, tzinfo=tz_cls.utc)
        future_dt = dt_cls(2026, 12, 31, 11, 0, tzinfo=tz_cls.utc)
        recent_dt = dt_cls(2026, 12, 29, 18, 0, tzinfo=tz_cls.utc)

        mock_sources = [
            {"id": "planet", "name": "PG Planet", "group": "international", "category": "聚合", "source_type": "blog", "priority": "normal", "tags": ["pg"], "url": "https://planet.test/rss", "enabled": True},
            {"id": "depesz", "name": "depesz", "group": "kernel", "category": "PG内核", "source_type": "blog", "priority": "core", "tags": ["pg"], "url": "https://depesz.test/feed", "enabled": True},
            {"id": "broad", "name": "InfoQ", "group": "domestic", "category": "风向", "source_type": "blog", "priority": "normal", "tags": ["domestic"], "require_any_keywords": ["数据库", "redis"], "url": "https://infoq.test/feed", "enabled": True},
        ]

        def fake_fetch(src, max_items, max_chars):
            sid = src["id"]
            if sid == "planet":
                return (src, [{
                    "title": "Hubert 'depesz' Lubaczewski: Waiting for PostgreSQL 20 – Add log_statement_max_length GUC",
                    "link": "https://planet.test/1",
                    "published_at": "2026-12-29T18:00:00Z",
                    "published_dt": recent_dt,
                    "date_missing": False,
                    "author": "depesz",
                    "summary": "Planet mirror",
                }], None, 10.0)
            if sid == "depesz":
                return (src, [{
                    "title": "Waiting for PostgreSQL 20 – Add log_statement_max_length GUC",
                    "link": "https://depesz.test/1",
                    "published_at": "2026-12-29T18:00:00Z",
                    "published_dt": recent_dt,
                    "date_missing": False,
                    "author": "Hubert Lubaczewski",
                    "summary": "Original post",
                }], None, 10.0)
            return (src, [
                {"title": "Storybook 11 正式发布", "link": "https://infoq.test/noise", "published_at": "2026-12-31T11:00:00Z", "published_dt": future_dt, "date_missing": False, "author": "InfoQ", "summary": "前端组件库"},
                {"title": "某厂 Redis 集群内存碎片治理实践", "link": "https://infoq.test/db", "published_at": "2026-12-31T11:00:00Z", "published_dt": future_dt, "date_missing": False, "author": "InfoQ", "summary": "数据库内核调优"},
            ], None, 10.0)

        with tempfile.TemporaryDirectory() as tmp:
            src_file = Path(tmp) / "sources.json"
            src_file.write_text(json.dumps({"sources": mock_sources}), encoding="utf-8")
            with patch("prepare_digest.fetch_single_source", side_effect=fake_fetch):
                payload = build_digest_payload(hours=48, sources_path=src_file, now_utc=now)

        titles = [(a["source"], a["title"], a["age_hours"], a["clock_skewed"]) for a in payload["articles"]]
        self.assertEqual(len(titles), 2)
        # Core builder depesz won over PostgreSQL Planet mirror
        self.assertTrue(any(src == "depesz" for src, *_ in titles))
        self.assertFalse(any(src == "PG Planet" for src, *_ in titles))
        # Broad feed kept DB article (clamped age_hours=0.0, clock_skewed=True) and dropped Storybook noise
        self.assertTrue(any("Redis 集群" in t and age == 0.0 and skew for _, t, age, skew in titles))
        self.assertFalse(any("Storybook" in t for _, t, _, _ in titles))
        self.assertEqual(payload["stats"]["filtered_by_source_keywords"], 1)


class TestDeliver(unittest.TestCase):
    def test_feishu_hmac_signature_matches_official_spec(self) -> None:
        # Deterministic verification of Feishu Custom Bot signature formula
        import base64, hashlib, hmac
        ts = 1700000000
        secret = "test-secret"
        expected = base64.b64encode(
            hmac.new(f"{ts}\n{secret}".encode("utf-8"), digestmod=hashlib.sha256).digest()
        ).decode("utf-8")
        self.assertEqual(compute_feishu_sign(ts, secret), expected)

    def test_chunking_helpers(self) -> None:
        text = "\n".join(f"line-{i}-数据库内核分析" for i in range(20))
        chunks = split_text_by_lines(text, max_chars=40)
        self.assertGreater(len(chunks), 1)
        self.assertEqual("\n".join(chunks), text)

        byte_chunks = split_utf8_bytes(text, max_bytes=60)
        self.assertGreater(len(byte_chunks), 1)
        for c in byte_chunks:
            self.assertLessEqual(len(c.encode("utf-8")), 60)

    def test_deliver_dry_run_all_channels(self) -> None:
        long_md = "# 日报\n\n" + "\n".join(f"- 第 {i} 条：LSM-Tree 与 MVCC 优化实践" for i in range(10))
        fs = send_feishu(long_md, "https://open.feishu.cn/mock", secret="sec", dry_run=True)
        self.assertTrue(fs["ok"])
        self.assertEqual(fs["chunks"], 1)
        self.assertIn("sign", fs["results"][0]["payload_preview"])

        wc = send_wecom(long_md, "https://qyapi.weixin.qq.com/mock", dry_run=True)
        self.assertTrue(wc["ok"])
        self.assertGreaterEqual(wc["chunks"], 1)

        tg = send_telegram(long_md, "123:TOKEN", "456", dry_run=True)
        self.assertTrue(tg["ok"])
        self.assertEqual(tg["chunks"], 1)


if __name__ == "__main__":
    unittest.main()
