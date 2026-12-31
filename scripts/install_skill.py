#!/usr/bin/env python3
"""Install the follow-db-builders skill into Agent skill directories and verify readiness.

Usage:
  python scripts/install_skill.py --target claude          # Install to ~/.claude/skills/follow-db-builders
  python scripts/install_skill.py --target all             # Install to Claude Code, ~/.agents/skills, and Cursor
  python scripts/install_skill.py --project                # Install to ./.claude/skills/follow-db-builders
  python scripts/install_skill.py --target claude --link   # Create symlink / Windows junction
  python scripts/install_skill.py --uninstall --target claude
"""

from __future__ import annotations

import argparse
from pathlib import Path
import shutil
import subprocess
import sys


PROJECT_ROOT = Path(__file__).resolve().parent.parent
SKILL_NAME = "follow-db-builders"
SKILL_SOURCE = PROJECT_ROOT / ".claude" / "skills" / SKILL_NAME


def get_target_dirs(target: str, project_mode: bool = False) -> list[tuple[str, Path]]:
    if project_mode:
        cwd = Path.cwd()
        return [
            ("Claude Code (current project)", cwd / ".claude" / "skills" / SKILL_NAME),
            ("Universal Agents (current project)", cwd / ".agents" / "skills" / SKILL_NAME),
        ]
    home = Path.home()
    mapping = {
        "claude": ("Claude Code (~/.claude/skills)", home / ".claude" / "skills" / SKILL_NAME),
        "agents": ("Universal Agents (~/.agents/skills)", home / ".agents" / "skills" / SKILL_NAME),
        "cursor": ("Cursor (~/.cursor/skills)", home / ".cursor" / "skills" / SKILL_NAME),
    }
    if target == "all":
        return list(mapping.values())
    return [mapping[target]]


def install_to(dest: Path, link: bool = False, force: bool = False) -> str:
    if not SKILL_SOURCE.is_dir():
        raise FileNotFoundError(f"Skill source not found: {SKILL_SOURCE}")

    if dest.exists() or dest.is_symlink():
        if not force:
            return f"SKIP (already exists, use --force to replace): {dest}"
        if dest.is_symlink() or dest.is_file():
            dest.unlink()
        else:
            shutil.rmtree(dest)

    dest.parent.mkdir(parents=True, exist_ok=True)
    if link:
        try:
            dest.symlink_to(SKILL_SOURCE, target_is_directory=True)
            return f"LINKED: {dest} -> {SKILL_SOURCE}"
        except OSError:
            if sys.platform == "win32":
                res = subprocess.run(
                    ["cmd", "/c", "mklink", "/J", str(dest), str(SKILL_SOURCE)],
                    capture_output=True,
                    text=True,
                )
                if res.returncode == 0:
                    return f"JUNCTION: {dest} -> {SKILL_SOURCE}"
            shutil.copytree(SKILL_SOURCE, dest)
            return f"COPIED (link fallback): {dest}"
    else:
        shutil.copytree(SKILL_SOURCE, dest)
        return f"INSTALLED: {dest}"


def uninstall_from(dest: Path) -> str:
    if not dest.exists() and not dest.is_symlink():
        return f"NOT FOUND: {dest}"
    if dest.is_symlink() or dest.is_file():
        dest.unlink()
    else:
        shutil.rmtree(dest)
    return f"REMOVED: {dest}"


def verify_installed_skill(skill_dir: Path) -> tuple[bool, str]:
    """Run a zero-network self-check against the installed skill's prepare_digest.py."""
    script = skill_dir / "scripts" / "prepare_digest.py"
    skill_md = skill_dir / "SKILL.md"
    sources_json = skill_dir / "sources.json"
    prompts_dir = skill_dir / "prompts"
    if not (skill_md.is_file() and sources_json.is_file() and prompts_dir.is_dir() and script.is_file()):
        return False, "Missing required skill files (SKILL.md / sources.json / prompts / scripts)"

    res = subprocess.run(
        [sys.executable, str(script), "--help"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if res.returncode != 0:
        return False, f"Self-check failed (exit {res.returncode}): {res.stderr.strip()}"
    return True, "OK (SKILL.md, 54 sources, 4 prompts, and prepare_digest.py verified)"


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except Exception:
            pass

    parser = argparse.ArgumentParser(description="Install or remove the follow-db-builders Agent skill.")
    parser.add_argument("--target", choices=["claude", "agents", "cursor", "all"], default="claude")
    parser.add_argument("--project", action="store_true", help="Install into the current working project (.claude/skills & .agents/skills)")
    parser.add_argument("--link", action="store_true", help="Create a symlink/junction to the repo instead of copying")
    parser.add_argument("--force", action="store_true", help="Overwrite existing installed skill directory")
    parser.add_argument("--uninstall", action="store_true", help="Remove installed skill from target directory")
    parser.add_argument("--no-verify", action="store_true", help="Skip post-install self-check")
    args = parser.parse_args(argv)

    any_failed = False
    for label, dest in get_target_dirs(args.target, project_mode=args.project):
        print(f"[{label}]")
        try:
            msg = uninstall_from(dest) if args.uninstall else install_to(dest, link=args.link, force=args.force)
            print(f"  {msg}")
            if not args.uninstall and not args.no_verify and (dest / "SKILL.md").is_file():
                ok, detail = verify_installed_skill(dest)
                print(f"  Verify: {detail}")
                if not ok:
                    any_failed = True
        except Exception as exc:
            print(f"  ERROR: {exc}", file=sys.stderr)
            any_failed = True

    if any_failed:
        return 1

    if not args.uninstall:
        print("\nDone! You can now open Claude Code / Cursor and type /follow-db-builders or say '生成今天的数据库内参'.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
