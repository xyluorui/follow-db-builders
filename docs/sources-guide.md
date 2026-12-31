# 信源配置与扩展指南

Follow DB Builders 的信源清单采用**单一权威数据源（Single Source of Truth）**：

- 内置已验证信源：`.claude/skills/follow-db-builders/sources.json`
- 个人自定义与开关覆盖：`~/.follow-db-builders/sources.custom.json`（运行 `scripts/install_skill.py` 安装到全局后，日常增删信源只改这里，不影响内置清单，也不会被更新覆盖）

---

## 一、三大信源分组

| 分组 (`group`) | 定位 | 代表信源 |
| :--- | :--- | :--- |
| `international` | 国际一手 DB Builders 与官方工程博客 | Andy Pavlo (CMU)、Martin Kleppmann、Percona (Peter Zaitsev)、Use The Index Luke、PostgreSQL Official News、PostgreSQL Planet、DuckDB、ClickHouse、Neon、Cockroach Labs、TigerData (Timescale)、Turso/libSQL、Elastic (Lucene/Search/Vector)、Redpanda、PlanetScale、Supabase、Qdrant、MongoDB、Postgres Weekly |
| `domestic` | 国内一线数据库与大厂工程团队博客 | 阿里数据库内核月报、美团技术团队、PingCAP / TiDB、StarRocks、Databend 中文博客、Apache Doris、TDengine 涛思时序、InfoQ 中文技术社区 |
| `kernel` | 数据库内核专家与核心开源版本动态 | Redis Blog、antirez、Valkey Blog、RocksDB Blog、depesz (PG内核追踪)、Craig Kerstiens、Cybertec PG、TigerBeetle、etcd、Vitess、MariaDB、Philip Eaton、Aphyr/Jepsen、matklad、Marc Brooker (AWS DistSys) + 12 个核心数据库 GitHub Releases (`source_type: "release"`) |

---

## 二、自定义信源（推荐方式）

### 方式 1：直接用自然语言告诉 AI Agent（推荐）

安装好 Skill 后，直接在 Claude Code / Cursor 中对话即可：

- 「帮我加一个数据库博客信源：`https://...`，分类放国内工程，标签 `oceanbase`」→ Agent 会先实测该 RSS 地址是否返回有效条目，确认可用后写入 `~/.follow-db-builders/sources.custom.json`。
- 「日报里先不要看 InfoQ 和 GitHub Releases」→ Agent 自动更新你的配置或 `sources.custom.json`。

### 方式 2：手动编辑 `~/.follow-db-builders/sources.custom.json`

```json
{
  "sources": [
    {
      "id": "my-custom-pg-blog",
      "name": "某 PostgreSQL 内核博客",
      "author": "作者名",
      "group": "kernel",
      "category": "PG内核",
      "source_type": "blog",
      "priority": "core",
      "language": "zh",
      "tags": ["postgresql", "kernel"],
      "url": "https://example.com/atom.xml",
      "enabled": true
    },
    {
      "id": "infoq-cn",
      "enabled": false
    }
  ]
}
```

说明：
- 如果 `id` 与内置 `sources.json` 相同，会自动合并覆盖对应字段（例如 `{"id": "infoq-cn", "enabled": false}` 即可单独关闭 InfoQ）。
- 新增信源前，建议运行一次健康检查脚本实测可用性：
  ```bash
  python scripts/verify_sources.py
  ```

---

## 三、通过 RSSHub 接入国内微信技术公众号与专栏

很多国内数据库团队（如 OceanBase 技术团队、腾讯云数据库、字节跳动技术团队、数据库内核实战等）主要首发在微信公众号，不提供原生公开 RSS。你可以通过自建或可信的 [RSSHub](https://docs.rsshub.app/) 实例接入。

在 `~/.follow-db-builders/sources.custom.json` 中按以下模板添加即可（将 `https://your-rsshub-host` 替换为你自己部署的 RSSHub 域名）：

```json
{
  "sources": [
    {
      "id": "rsshub-wechat-oceanbase",
      "name": "OceanBase 技术团队 (微信公众号)",
      "author": "OceanBase 团队",
      "group": "domestic",
      "category": "国产分布式数据库",
      "source_type": "blog",
      "priority": "core",
      "language": "zh",
      "tags": ["oceanbase", "distributed-sql", "domestic"],
      "url": "https://your-rsshub-host/wechat/ceanbusea/<公众号ID或bisheng/mp.weixin.qq.com链接>",
      "enabled": true
    },
    {
      "id": "rsshub-wechat-db-internals",
      "name": "数据库内核实战 (微信公众号)",
      "author": "数据库内核作者",
      "group": "domestic",
      "category": "国产内核",
      "source_type": "blog",
      "priority": "normal",
      "language": "zh",
      "tags": ["mysql", "postgresql", "kernel", "domestic"],
      "url": "https://your-rsshub-host/wechat/peg/%E6%95%B0%E6%8D%AE%E5%BA%93%E5%86%85%E6%A0%B8%E5%AE%9E%E6%88%98",
      "enabled": true
    },
    {
      "id": "rsshub-juejin-bytedance",
      "name": "字节跳动技术团队 (掘金专栏)",
      "author": "字节跳动技术团队",
      "group": "domestic",
      "category": "大厂工程实践",
      "source_type": "blog",
      "priority": "normal",
      "language": "zh",
      "tags": ["engineering", "storage", "domestic"],
      "url": "https://your-rsshub-host/juejin/user/1838039172387262",
      "enabled": true
    }
  ]
}
```

> 提示：由于公共 RSSHub 实例常有访问频率限制或风控，建议在本地或个人服务器上用 Docker 自建一套轻量 RSSHub，稳定性高得多。

---

## 四、定制摘要风格（可编辑自然语言 Prompt 集）

借鉴 `follow-builders` 的设计，所有编辑与提炼规则都是纯 Markdown 文件：

| 文件 | 职责 |
| :--- | :--- |
| `.claude/skills/follow-db-builders/prompts/editorial-principles.md` | 去噪标准、核心保留优先级、防编造与强制链接红线 |
| `.claude/skills/follow-db-builders/prompts/digest-format.md` | 日报结构、风向标写法、篇幅控制（brief / standard / deep） |
| `.claude/skills/follow-db-builders/prompts/deep-dive.md` | 硬核工程深潜拆解模板（痛点 / 方案 / 实测收益与适用边界） |
| `.claude/skills/follow-db-builders/prompts/translate.md` | 地道技术中文规范与术语保留表 |

你既可以直接告诉 Agent「以后深潜多补一段 DBA 线上巡检建议」，它会自动复制并修改 `~/.follow-db-builders/prompts/` 下的对应文件；也可以自己手动编辑，下一次运行立即生效。
