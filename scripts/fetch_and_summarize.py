#!/usr/bin/env python3
"""Optional unattended runner for Follow DB Builders (GitHub Actions / Windows Task Scheduler / CLI).

When used interactively with an AI Agent (Claude Code, Cursor, etc.), you do NOT need
this script or any LLM API key — use the `follow-db-builders` skill directly.

Use this script ONLY when you want headless scheduled execution (e.g. GitHub Actions
cron or local Task Scheduler) where no interactive AI Agent is running.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import re
import sys

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SKILL_SCRIPTS_DIR = PROJECT_ROOT / ".claude" / "skills" / "follow-db-builders" / "scripts"
sys.path.insert(0, str(SKILL_SCRIPTS_DIR))

from deliver import deliver_all  # noqa: E402
from prepare_digest import build_digest_payload, load_config  # noqa: E402


def load_dotenv_if_present(env_path: Path) -> None:
    """Lightweight .env loader (stdlib only, never overrides existing env vars)."""
    if not env_path.is_file():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = val


def strip_thinking_blocks(text: str) -> str:
    """Remove <think>...</think> blocks emitted by some reasoning models."""
    cleaned = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL | re.IGNORECASE)
    return cleaned.strip()


def call_llm(
    payload: dict,
    api_key: str,
    base_url: str,
    model: str,
    temperature: float = 0.3,
    timeout: float = 120.0,
) -> str:
    """Call an OpenAI-compatible chat completions endpoint using the skill's prompt bundle."""
    try:
        from openai import OpenAI
    except ImportError as exc:
        raise RuntimeError(
            "未安装 openai 库。请运行 `pip install -r requirements.txt`，或直接在 Claude Code 中使用 /follow-db-builders Skill。"
        ) from exc

    prompts = payload.get("prompts", {})
    system_sections = [
        prompts.get("editorial_principles", ""),
        prompts.get("digest_format", ""),
        prompts.get("deep_dive", ""),
        prompts.get("translate", ""),
    ]
    system_prompt = "\n\n---\n\n".join(s for s in system_sections if s)

    # Remove huge prompts from user JSON so we don't send prompt instructions twice
    compact_payload = {k: v for k, v in payload.items() if k != "prompts"}
    user_prompt = (
        f"请根据以下 JSON 数据生成《Follow DB Builders · 数据库技术内参》。\n"
        f"请严格遵守系统指令中的筛选原则、输出格式、深潜规范与语言要求（目标语言：{payload['filters'].get('language', 'zh')}，深度：{payload['filters'].get('digest_depth', 'standard')}）。\n\n"
        f"{json.dumps(compact_payload, ensure_ascii=False, indent=2)}"
    )

    client = OpenAI(api_key=api_key, base_url=base_url, timeout=timeout)
    response = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        temperature=temperature,
    )
    content = response.choices[0].message.content or ""
    return strip_thinking_blocks(content)


def generate_mock_digest(payload: dict) -> str:
    """Deterministic offline preview digest for testing the full pipeline without an API key."""
    today_cst = payload["generated_at_cst"][:10]
    st = payload["stats"]
    lines = [
        f"# 🗄️ Follow DB Builders · 数据库内参（{today_cst}）[MOCK 离线预览]",
        "",
        f"> 扫描时间窗口：过去 {int(payload['window_hours'])} 小时 ｜ 覆盖信源：{st['ok_sources']}/{st['total_sources']} ｜ 候选文章：{st['article_count']} 篇 ｜ 版本动态：{st['release_count']} 条",
        "",
        "## 🧭 今日技术风向标",
        f"- 本次离线预览共成功抓取 {st['ok_sources']}/{st['total_sources']} 个信源，在最近 {int(payload['window_hours'])} 小时内命中 {st['article_count']} 篇文章与 {st['release_count']} 条版本动态。",
        "",
        "## 🛠️ Builders 观点与工程动态",
    ]
    if payload["articles"]:
        for a in payload["articles"][:10]:
            lines.append(f"- **[{a['source']}] {a['title']}**（{a['published_at'] or 'undated'}）[原文]({a['link']})")
    else:
        lines.append("- 当前时间窗口内暂无新文章。")

    if payload["releases"]:
        lines.extend(["", "## 📦 内核与核心版本动态"])
        for r in payload["releases"][:10]:
            lines.append(f"- **[{r['source']}] {r['title']}** [Release]({r['link']})")

    lines.extend(["", "---", "*由 fetch_and_summarize.py --mock-llm 生成用于管线验证*"])
    return "\n".join(lines)


def save_archive(digest: str, archive_dir: Path, date_str: str, overwrite: bool = False) -> Path:
    archive_dir.mkdir(parents=True, exist_ok=True)
    archive_path = archive_dir / f"{date_str}.md"
    if archive_path.is_file() and not overwrite:
        now_hm = datetime.now(timezone(timedelta(hours=8))).strftime("%H:%M CST")
        with archive_path.open("a", encoding="utf-8") as f:
            f.write(f"\n\n---\n\n## 补充更新（{now_hm}）\n\n{digest}\n")
    else:
        archive_path.write_text(digest.rstrip() + "\n", encoding="utf-8")
    return archive_path


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Fetch DB Builders feeds, summarize via OpenAI-compatible LLM, archive, and optionally push.")
    parser.add_argument("--hours", type=float, default=None, help="Lookback window in hours (default from config: 26)")
    parser.add_argument("--days", type=float, default=None, help="Lookback window in days (overrides --hours)")
    parser.add_argument("--language", choices=["zh", "en", "bilingual"], default=None)
    parser.add_argument("--depth", choices=["brief", "standard", "deep"], default=None)
    parser.add_argument("--no-push", action="store_true", help="Skip webhook push even if env vars are configured")
    parser.add_argument("--no-archive", action="store_true", help="Do not write archive file to disk")
    parser.add_argument("--overwrite", action="store_true", help="Overwrite existing today archive instead of appending")
    parser.add_argument("--dry-run", action="store_true", help="Only fetch feeds and print stats without calling LLM or pushing")
    parser.add_argument("--mock-llm", action="store_true", help="Generate offline mock digest without calling external LLM API")
    parser.add_argument("--temperature", type=float, default=0.3)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except Exception:
            pass

    args = parse_args(argv)
    load_dotenv_if_present(PROJECT_ROOT / ".env")

    cfg = load_config()
    hours = args.days * 24.0 if args.days is not None else (args.hours if args.hours is not None else float(cfg.get("hours", 26)))

    print(f"1. 开始抓取数据库 Builders 最新动态（窗口：过去 {hours:g} 小时）...")
    payload = build_digest_payload(hours=hours)
    if args.language:
        payload["config"]["language"] = args.language
        payload["filters"]["language"] = args.language
    if args.depth:
        payload["config"]["digest_depth"] = args.depth
        payload["filters"]["digest_depth"] = args.depth

    st = payload["stats"]
    print(
        f"   信源成功: {st['ok_sources']}/{st['total_sources']} | "
        f"最新文章: {st['article_count']} 篇 | 版本动态: {st['release_count']} 条 | "
        f"7天内文章: {st['recent_7d_article_count']} 篇"
    )

    if args.dry_run:
        print("(--dry-run 模式：已完成抓取，跳过大模型调用、归档与推送)")
        return 0

    if st["article_count"] == 0 and st["release_count"] == 0:
        latest = st.get("latest_article_outside_window")
        if latest:
            digest = (
                f"# 🗄️ Follow DB Builders · 数据库内参（{payload['generated_at_cst'][:10]}）\n\n"
                f"过去 {hours:g} 小时内核心数据库信源暂无重磅更新。\n\n"
                f"> 最近一篇更新来自 **{latest['source']}**（发布于 {latest['age_hours']} 小时前）："
                f"[{latest['title']}]({latest['link']})\n"
            )
        else:
            digest = (
                f"# 🗄️ Follow DB Builders · 数据库内参（{payload['generated_at_cst'][:10]}）\n\n"
                f"今日核心数据库信源暂无重磅更新，建议回顾近期收藏的深度长文。\n"
            )
    elif args.mock_llm:
        print("2. 使用 --mock-llm 生成离线预览日报...")
        digest = generate_mock_digest(payload)
    else:
        api_key = os.environ.get("LLM_API_KEY", "").strip()
        # CRITICAL FIX: DeepSeek OpenAI-compatible endpoint is https://api.deepseek.com (NOT https://deepseek.com)
        base_url = os.environ.get("LLM_BASE_URL", "").strip() or "https://api.deepseek.com"
        model = os.environ.get("LLM_MODEL", "").strip() or "deepseek-chat"

        if not api_key:
            print(
                "错误：未设置环境变量 LLM_API_KEY。\n"
                "提示：如果你在 Claude Code / AI Agent 中使用，直接运行 /follow-db-builders 即可，无需配置 API Key；\n"
                "      若使用无人值守脚本，请复制 .env.example 为 .env 并填入 LLM_API_KEY，或加上 --mock-llm 测试抓取流程。",
                file=sys.stderr,
            )
            return 1

        print(f"2. 调用大模型进行架构师级提炼（model={model}, base_url={base_url}）...")
        try:
            digest = call_llm(payload, api_key=api_key, base_url=base_url, model=model, temperature=args.temperature)
        except Exception as exc:
            print(f"大模型调用失败: {exc}", file=sys.stderr)
            return 1

    print("\n--- 生成日报预览 ---\n")
    print(digest)

    archive_dir = Path(cfg["output_dir"]).expanduser() if cfg.get("output_dir") else (PROJECT_ROOT / "archive")
    today_file = payload["generated_at_cst"][:10]
    if not args.no_archive:
        saved_path = save_archive(digest, archive_dir, today_file, overwrite=args.overwrite)
        print(f"\n已归档至: {saved_path}")

    if not args.no_push:
        print("\n3. 执行消息推送（已配置的渠道）...")
        push_res = deliver_all(
            content=digest,
            title=f"🗄️ Follow DB Builders · 数据库内参 ({today_file})",
        )
        if push_res.get("delivered"):
            print(json.dumps(push_res, ensure_ascii=False, indent=2))
            if not push_res.get("ok"):
                return 1
        else:
            print("未配置任何外部推送渠道（FEISHU_WEBHOOK / WECOM_WEBHOOK / TELEGRAM_*），已跳过推送。")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
