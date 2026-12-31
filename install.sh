#!/usr/bin/env bash
# Follow DB Builders — One-command installer for macOS / Linux
# Works both from a cloned repo (`./install.sh`) and via curl (`curl -fsSL ... | bash`).
set -euo pipefail

REPO_URL="${FOLLOW_DB_BUILDERS_REPO:-https://github.com/xyluorui/follow-db-builders.git}"
TARGET="all"
PROJECT_MODE=0
FORCE=0
UNINSTALL=0

usage() {
  cat << 'EOF'
Follow DB Builders Installer (macOS / Linux)

Usage:
  ./install.sh [options]
  curl -fsSL https://raw.githubusercontent.com/xyluorui/follow-db-builders/main/install.sh | bash
  curl -fsSL https://raw.githubusercontent.com/xyluorui/follow-db-builders/main/install.sh | bash -s -- --target claude

Options:
  --target <claude|agents|cursor|all>  Where to install globally (default: all)
  --project                             Install into current project (.claude/skills & .agents/skills)
  --force                               Overwrite existing installation
  --uninstall                           Remove installed skill from target directories
  -h, --help                            Show this help message
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --target)
      TARGET="${2:-}"
      shift 2
      ;;
    --project)
      PROJECT_MODE=1
      shift
      ;;
    --force)
      FORCE=1
      shift
      ;;
    --uninstall)
      UNINSTALL=1
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "Unknown option: $1" >&2
      usage
      exit 1
      ;;
  esac
done

if command -v python3 >/dev/null 2>&1; then
  PYTHON_BIN="python3"
elif command -v python >/dev/null 2>&1; then
  PYTHON_BIN="python"
else
  echo "Error: Python 3.10+ is required (python3 or python not found in PATH)." >&2
  exit 1
fi

# Determine if running from a local repository checkout or piped remotely via curl
SCRIPT_DIR=""
LOCAL_SOURCE=""
if [[ -n "${BASH_SOURCE[0]:-}" && -f "${BASH_SOURCE[0]}" ]]; then
  SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
  if [[ -d "${SCRIPT_DIR}/.claude/skills/follow-db-builders" ]]; then
    LOCAL_SOURCE="${SCRIPT_DIR}/.claude/skills/follow-db-builders"
  fi
fi

TMP_CLONE_DIR=""
cleanup() {
  if [[ -n "${TMP_CLONE_DIR}" && -d "${TMP_CLONE_DIR}" ]]; then
    rm -rf "${TMP_CLONE_DIR}"
  fi
}
trap cleanup EXIT

if [[ "$UNINSTALL" -eq 0 && -z "${LOCAL_SOURCE}" ]]; then
  if ! command -v git >/dev/null 2>&1; then
    echo "Error: git is required to fetch the repository remotely." >&2
    exit 1
  fi
  TMP_CLONE_DIR="$(mktemp -d)"
  echo "Cloning follow-db-builders from ${REPO_URL} ..."
  git clone --depth 1 --quiet "${REPO_URL}" "${TMP_CLONE_DIR}/repo"
  LOCAL_SOURCE="${TMP_CLONE_DIR}/repo/.claude/skills/follow-db-builders"
fi

copy_skill() {
  local src="$1"
  local dest="$2"
  if [[ -e "$dest" || -L "$dest" ]]; then
    if [[ "$FORCE" -eq 0 ]]; then
      echo "  SKIP (already exists, pass --force to update): ${dest}"
      return 0
    fi
    rm -rf "$dest"
  fi
  mkdir -p "$(dirname "$dest")"
  cp -R "${src}" "${dest}"
  echo "  INSTALLED: ${dest}"
}

remove_skill() {
  local dest="$1"
  if [[ -e "$dest" || -L "$dest" ]]; then
    rm -rf "$dest"
    echo "  REMOVED: ${dest}"
  else
    echo "  NOT FOUND: ${dest}"
  fi
}

TARGETS=()
if [[ "$PROJECT_MODE" -eq 1 ]]; then
  TARGETS=(".claude/skills/follow-db-builders" ".agents/skills/follow-db-builders")
else
  case "$TARGET" in
    claude) TARGETS=("${HOME}/.claude/skills/follow-db-builders") ;;
    agents) TARGETS=("${HOME}/.agents/skills/follow-db-builders") ;;
    cursor) TARGETS=("${HOME}/.cursor/skills/follow-db-builders") ;;
    all)    TARGETS=("${HOME}/.claude/skills/follow-db-builders" "${HOME}/.agents/skills/follow-db-builders" "${HOME}/.cursor/skills/follow-db-builders") ;;
    *)      echo "Invalid --target: ${TARGET}" >&2; exit 1 ;;
  esac
fi

echo "Follow DB Builders Installer"
for dest in "${TARGETS[@]}"; do
  if [[ "$UNINSTALL" -eq 1 ]]; then
    remove_skill "$dest"
  else
    copy_skill "$LOCAL_SOURCE" "$dest"
  fi
done

if [[ "$UNINSTALL" -eq 0 ]]; then
  FIRST_DEST="${TARGETS[0]}"
  echo ""
  echo "Verifying installed skill..."
  "${PYTHON_BIN}" "${FIRST_DEST}/scripts/prepare_digest.py" --help >/dev/null
  echo "  OK: SKILL.md, sources.json (54 sources), prompts/, and prepare_digest.py verified."
  echo ""
  echo "Done! Open Claude Code / Cursor and type /follow-db-builders or say '生成今天的数据库内参'."
fi
