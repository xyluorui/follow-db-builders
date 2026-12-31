# Follow DB Builders 🗄️

> **Follow Builders, Not Influencers** — 面向数据库工程师、DBA 与存储/分布式系统架构师的高信噪比一手技术内参系统。
>
> 借鉴 [Zara Zhang 的 `follow-builders`](https://github.com/zarazhangrui/follow-builders) 设计理念，将「确定性 RSS/Atom 抓取」与「AI Agent 架构师级提炼」解耦：既是一个**开箱即用的 AI Agent Skill**（Claude Code / Cursor / Codex / OpenCode 直接调用 `/follow-db-builders`，零第三方依赖、无需额外 LLM API Key），也内置**无人值守自动化脚本与开箱即用的 GitHub Actions 工作流**。

[![CI & Skill Build](https://github.com/xyluorui/follow-db-builders/actions/workflows/ci.yml/badge.svg)](https://github.com/xyluorui/follow-db-builders/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

---

## ✨ 核心特性

- **开箱即用，下载安装后直接运行**：
  - 支持 macOS / Linux 一行安装脚本（`install.sh`）、Windows PowerShell 一行安装脚本（`install.ps1`）、通用 Python 安装脚本（`scripts/install_skill.py`），以及 GitHub Actions 自动打包生成的可下载 Skill ZIP 包（兼容 Claude Code、Cursor、Codex、OpenCode、Claude.ai 网页上传）。
  - 核心抓取、HTML 清洗、UTC 时区解析、跨源/跨次去重与推送脚本 **100% 仅使用 Python 3.10+ 标准库**，无需 `pip install` 即可运行。
- **AI Agent 优先架构（零 LLM API Key）**：
  - 确定性脏活由 `scripts/prepare_digest.py` 完成，架构师级去噪、筛选、地道技术中文化与硬核工程深潜拆解由当前 AI Agent 直接完成。
  - 纯自然语言可编辑 Prompt 集（`prompts/editorial-principles.md`、`digest-format.md`、`deep-dive.md`、`translate.md`），支持对话式随时定制摘要风格与关注重点。
- **54 个精选且全部实测通过的高信噪比数据库信源**（`.claude/skills/follow-db-builders/sources.json`）：
  - **国际一手 (`international`, 19 个)**：Andy Pavlo (CMU)、Martin Kleppmann (DDIA)、Percona (Peter Zaitsev)、Use The Index Luke、PostgreSQL News & Planet、DuckDB、ClickHouse、Neon、Cockroach Labs、TigerData (Timescale)、Turso/libSQL、Elastic (Lucene/Search/Vector)、Redpanda、PlanetScale、Supabase、Qdrant、MongoDB、Postgres Weekly。
  - **国内工程 (`domestic`, 8 个)**：阿里数据库内核月报、美团技术团队、PingCAP / TiDB、StarRocks、Databend 中文博客、Apache Doris、TDengine 涛思时序、InfoQ 中文技术社区（内置数据库关键词去噪，附 RSSHub 微信公众号扩展模板）。
  - **内核专项 (`kernel`, 27 个)**：Redis Blog、antirez、Valkey Blog、RocksDB (Meta)、depesz (PG 内核追踪)、Craig Kerstiens、Cybertec PG、TigerBeetle、etcd、Vitess、MariaDB、Philip Eaton、Aphyr/Jepsen、matklad、Marc Brooker (AWS DistSys/存储)，以及 **PostgreSQL / Redis / Valkey / SQLite / DuckDB / ClickHouse / MySQL / TiDB / Doris / StarRocks / OceanBase / RocksDB 12 大核心引擎的 GitHub Releases 实时追踪**。
- **严谨工程细节**：
  - 修复时区偏移（`calendar.timegm` / UTC 解析）、403 WAF 容错与 `certifi` SSL 兼容、HTML 剥离、核心原作者优先去重（自动去除 Planet 聚合镜像）与泛科技流去噪。
  - 严格区分技术长文与版本动态，强制原文链接、严禁编造，无更新时诚实说明并提示最近真实动态。
  - 飞书 Webhook 支持可选 HMAC-SHA256 签名校验与超长自动分段，同时支持企业微信与 Telegram Bot。

---

## 🚀 快速安装与直接使用

> 前置要求：系统已安装 **Python 3.10+**（Windows / macOS / Linux 通用）。

### 方式一：一键安装为全局 Agent Skill（推荐，安装后任意目录可用）

**macOS / Linux（一行命令）：**

```bash
curl -fsSL https://raw.githubusercontent.com/xyluorui/follow-db-builders/main/install.sh | bash
```

**Windows PowerShell（一行命令）：**

```powershell
irm https://raw.githubusercontent.com/xyluorui/follow-db-builders/main/install.ps1 | iex
```

> 默认同时安装到 `~/.claude/skills/follow-db-builders`、`~/.agents/skills/follow-db-builders` 与 `~/.cursor/skills/follow-db-builders`，并在安装末尾自动执行自检验证。
> - 仅装 Claude Code：加 `--target claude`（PowerShell 加 `-Target claude`）
> - 仅装到当前项目目录：加 `--project`（PowerShell 加 `-Project`）
> - 更新覆盖已有安装：加 `--force`（PowerShell 加 `-Force`）
> - 卸载：加 `--uninstall`（PowerShell 加 `-Uninstall`）

安装完成后，在任意目录打开 **Claude Code / Cursor / Codex / OpenCode**，直接输入：

```text
/follow-db-builders
```

或直接对话：
- `生成今天的数据库技术内参`
- `查一下最近 7 天 Redis 和 Valkey 有什么内核进展`
- `帮我深潜拆解一下今天 ClickHouse 那篇文章`
- `以后只关注 PostgreSQL、MySQL 和国产数据库，摘要更短一点`

---

### 方式二：克隆仓库后直接在本目录使用

```bash
git clone https://github.com/xyluorui/follow-db-builders.git
cd follow-db-builders

# 直接在本仓库目录内打开 Claude Code，即可直接使用 /follow-db-builders
# 如需顺便装到全局技能目录：
python scripts/install_skill.py --target all --force
# 或运行本地安装脚本：
./install.sh --target all --force        # macOS / Linux
.\install.ps1 -Target all -Force         # Windows PowerShell
```

---

### 方式三：直接下载 Skill ZIP 包（无需 git / 适用于网页上传）

- **Releases 下载**：前往 [Releases](https://github.com/xyluorui/follow-db-builders/releases) 下载：
  - `follow-db-builders-claude-dir.zip`：解压后将 `follow-db-builders/` 文件夹直接放入 `~/.claude/skills/` 即可使用。
  - `follow-db-builders-skill.zip`：`SKILL.md` 在压缩包根目录，可直接上传至支持自定义 Skill ZIP 的网页端 Agent（如 Claude.ai），或解压为 `~/.claude/skills/follow-db-builders/`。
- **Actions 构建产物**：仓库每次通过 CI 也会自动在 Actions Artifacts 中生成最新构建好的 `follow-db-builders-skill.zip`。

---

## 📰 日报效果预览

查看完整首期实测内参：[archive/2026-12-31.md](archive/2026-12-31.md)

```markdown
# 🗄️ Follow DB Builders · 数据库内参（2026-12-31）

> 扫描时间窗口：过去 26 小时 ｜ 覆盖信源：54/54 ｜ 候选文章：4 篇 → 精选 4 篇 ｜ 版本动态：8 条

## 🧭 今日技术风向标
1. AI 业务长文本正在倒逼传统 MySQL 架构向原生分布式/分区存储换代：转转披露因 Agent 长文本会话导致单表数天暴增 500~600 GB，放弃分库分表迁至 OceanBase 分区表，存储由 1.2 TB 降至 197 GB，核心接口均耗压至 5 ms 内。
2. 前沿实验正成为数据库内核优化的“零包袱试验田”：ClickHouse 团队披露用低成本多 Agent 编排将引擎移植至新语言 Blood，其中 4 项窗口函数与 uniqExact 优化已被正式反哺并合入 ClickHouse 27.1 C++ 主线。
3. TB 级 PostgreSQL 云原生备份进入“本地热卷 + 对象存储双层”路线验证期：CloudNativePG 维护者公开了 Klio 在 Kubernetes 上对 3 TB PG 的实测数据与 4 MB 分块去重边界。
```

---

## ⚙️ 开箱即用的 GitHub Actions 工作流

本仓库已内置 3 条完整的 GitHub Actions 工作流：

| Workflow | 文件 | 作用 |
| :--- | :--- | :--- |
| **CI & Skill Build** | `.github/workflows/ci.yml` | 每次 Push / PR 在 **Ubuntu + Windows** 多 Python 版本下自动跑单元测试、校验安装脚本语法、在隔离临时目录验证安装与运行、实时检查 54 个 RSS 信源健康度，并自动打包产出可下载的 `follow-db-builders-skill.zip` |
| **Pack & Release Skill ZIP** | `.github/workflows/skill-pack.yml` | 支持手动触发随时打包下载，或推送 `v*` 版本 Tag 时自动构建并挂载 `follow-db-builders-skill.zip` 与 `follow-db-builders-claude-dir.zip` 到 GitHub Release |
| **Daily DB Builders Digest** | `.github/workflows/daily_digest.yml` | 可选：每天北京时间 `08:30` 自动运行。克隆/下载后**无需配置任何 Secret** 即可在 Actions 页点击 `Run workflow` 立即体验抓取与离线摘要；配置 Secret 后自动切换为大模型深度提炼 + 飞书/企微/Telegram 推送并自动归档 |

### 如何启用每日自动推送（可选，约 2 分钟）

1. Fork 或新建你的私有仓库并推送本仓库代码。
2. 进入仓库 `Settings → Secrets and variables → Actions → New repository secret`，按需添加：
   - `LLM_API_KEY`：DeepSeek / 通义千问 / Kimi / OpenAI API Key
   - `LLM_BASE_URL`：如 DeepSeek 填 `https://api.deepseek.com`（留空默认即为该地址）
   - `LLM_MODEL`：如 `deepseek-chat`
   - `FEISHU_WEBHOOK`（可选）+ `FEISHU_WEBHOOK_SECRET`（可选）：飞书群自定义机器人
   - `WECOM_WEBHOOK`（可选）：企业微信群机器人
   - `TELEGRAM_BOT_TOKEN` + `TELEGRAM_CHAT_ID`（可选）：Telegram Bot
3. 打开 `Actions → Daily DB Builders Digest → Run workflow` 立即验证！

本地命令行同样支持无人值守测试（无需安装额外库即可先验证抓取）：

```bash
# 1. 实测全部 54 个数据库信源可用性
python scripts/verify_sources.py

# 2. 仅抓取统计
python scripts/fetch_and_summarize.py --dry-run

# 3. 无 API Key 离线预览
python scripts/fetch_and_summarize.py --days 7 --mock-llm --no-archive

# 4. 配置 .env 后调用真实大模型（DeepSeek / Qwen / Kimi）
cp .env.example .env
pip install -r requirements.txt
python scripts/fetch_and_summarize.py --hours 26
```

---

## 📁 项目结构

```text
follow-db-builders/
├── .claude/skills/follow-db-builders/    # 唯一权威 Agent Skill（Single Source of Truth）
│   ├── SKILL.md                          # Agent 技能指令
│   ├── sources.json                      # 54 个实测通过的高信噪比数据库信源
│   ├── config.default.json               # 默认配置
│   ├── prompts/                          # 4 份纯自然语言可编辑 Prompt 集
│   └── scripts/
│       ├── prepare_digest.py             # 零依赖确定性抓取、清洗、去重、JSON 组装
│       └── deliver.py                    # 零依赖飞书(含签名)/企微/Telegram 推送
├── scripts/
│   ├── fetch_and_summarize.py            # 可选无人值守脚本（GitHub Actions / 本地计划任务）
│   ├── install_skill.py                  # 通用 Python 安装与自检脚本
│   └── verify_sources.py                 # 实时健康检查全部 54 个信源
├── .github/workflows/
│   ├── ci.yml                            # 跨平台 CI 测试、隔离安装验证与 Skill ZIP 构建
│   ├── skill-pack.yml                    # Skill ZIP 打包与 Release 附件发布
│   └── daily_digest.yml                  # 每日定时数据库内参（零配置可试跑）
├── install.sh                            # macOS / Linux 一键安装脚本
├── install.ps1                           # Windows PowerShell 一键安装脚本
├── docs/sources-guide.md                 # 信源扩展、RSSHub 微信公众号接入与 Prompt 调优指南
├── tests/test_pipeline.py                # 核心管线与工作流完整性单元测试
├── archive/                              # 每日 Markdown 日报归档目录
├── .env.example / requirements.txt / LICENSE
```

## License

MIT
