# docker compose 演练运行记录（GitHub Actions）

- 运行链接：https://github.com/laisy25/clawhunt-2918-cutover-runbook/actions/runs/47596554547
- 触发方式：push 到 main（提交 `timeline: keep every client T-offset; buffer is an independent 60-minute block`）
- 运行结论：**成功**（job `pytest (PostgreSQL 16, real server)`，用时 1 分 12 秒）
- 演练用镜像：`postgres:16`（实际 16.16）、`redis:7`（实际 7.4.12）、本仓库 `compose/Dockerfile` 构建的示例服务

## 日志原文（容器版本与演练结论）

```text
postgres ready after 1 attempt(s)
redis ready after 1 attempt(s)
 PostgreSQL 16.16 (Debian 16.16-1.pgdg13+1) on x86_64-pc-linux-gnu, compiled by gcc (Debian 14.2.0-19) 14.2.0, 64-bit
Redis server v=7.4.12 sha=00000000:0 malloc=jemalloc-5.3.0 bits=64 build=13f1be1732592706
rehearsal finished in 30.7s; 20/20 records green
artifact tag: prod-20261206T014807Z
```

## 演练覆盖

建 `stage` / `prod` 两库并装 `pg_trgm`、`pgcrypto`；两侧 `alembic upgrade 0001` 到窗口前版本；造虚构试运行数据
（5 会员 / 2 活动 / 3 商机 / 5 知识库文档 / 2 报名）；然后按 `docs/timeline.json` 顺序执行：维护页 → 预检 →
冻结（stage 探针 423）→ 终次增量迁移 → 自检 → 数据核对（diff 必须 0）→ 决策点 1 → 部署目标镜像 +
`alembic upgrade head` → 健康检查 → 冒烟 6 条 → 决策点 2 → 切路由并观察 → 决策点 3 → 关维护页 → 归档 →
关窗 → 回滚演练（R1–R6，结束后把 schema 与路由复位）。20 条记录全部通过；同一 job 内 `python -m pytest` 30 passed。

## 产物

artifact `rehearsal-record` 含 `rehearsal-record.md`、`rehearsal-record.csv`、`rehearsal-summary.md`、
`observation.json`、`smoke.json`、`reconcile.json`、`tests.txt`。
本机等价的同结构记录在 `evidence/rehearsal-record.md`（本机真实 PostgreSQL 16.9 + RESP 兼容 Redis 替身，
因为本机没有 docker 可执行文件）。
