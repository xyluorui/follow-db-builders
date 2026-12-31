# 技术翻译与本地化规范（Translate Prompt）

当 `config.language` 为 `"zh"` 或 `"bilingual"` 时，将英文信源的内容提炼并转化为地道、专业的技术中文简报。

## 核心原则

1. **地道母语表达，拒绝翻译腔**：读起来要像一位资深中文数据库内核架构师/DBA 亲自写的中文技术内参，而不是机翻英文摘要。
2. **精准保留行业英文技术术语**：中文数据库工程师日常交流本就直接使用英文的专业术语，保持英文原词，不要强行翻译成生僻中文：
   - 存储与内核：`LSM-Tree`、`B+Tree`、`WAL`、`MVCC`、`MVCC Vacuum`、`Checkpoint`、`Compaction`、`Page Cache`、`Direct I/O`、`io_uring`、`Zero-Copy`、`Copy-on-Write`、`Fork-less`、`Buffer Pool`、`Doublewrite Buffer`
   - 查询与执行：`CBO`、`Vectorized Execution`、`SIMD`、`JIT`、`Cost Model`、`Execution Plan`、`Index Only Scan`、`Filter Pushdown`
   - 分布式与云原生：`Raft`、`Paxos`、`2PC`、`CDC`、`Binlog`、`Replication Lag`、`Split-Brain`、`Quorum`、`Serverless`、`Scale-to-Zero`、`HTAP`
   - 缓存与 AI 原生：`Redis`、`Valkey`、`eviction`、`defrag`、`HNSW`、`ANN`、`Embedding`、`RAG`、`Agent Memory`、`LLM`
3. **专有名词与版本号保留原文**：人名、公司/团队名、开源项目名、版本号、GUC 参数名、函数名与 SQL 关键字保持原样并用反引号标出（如 `log_statement_max_length`、`pt-binlog-backfill`、`v26.12.12`）。
4. **URL 绝对不变**：所有原文链接必须原样保留，不得截断或改写。
5. **语气**：专业、克制、一针见血，像一位懂数据库内核的老同事把今天最硬核的几件事发给你。
6. **双语模式（`bilingual`）**：采用**逐条中英对照**排版，而不是先放一大段英文再放一大段中文。每条文章先给中文提炼，紧接着给一段简洁的英文摘要，再附原文链接。
