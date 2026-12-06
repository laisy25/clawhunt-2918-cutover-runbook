# docker compose 演练运行记录（GitHub Actions）

- 运行链接：https://github.com/laisy25/clawhunt-2918-cutover-runbook/actions/runs/47594919586
- 触发方式：push 到 main（提交 `rehearsal: restore window state after the rollback drill`）
- 运行结论：**成功**（job `pytest (PostgreSQL 16, real server)`，用时 1 分 09 秒）
- 演练使用的容器镜像：`postgres:16`、`redis:7`、本仓库 `compose/Dockerfile` 构建的示例服务

## 这一跑里真实起过的服务（日志原文）

```text
postgres ready after 1 attempt(s)
redis ready after 1 attempt(s)
 PostgreSQL 16.16 (Debian 16.16-1.pgdg13+1) on x86_64-pc-linux-gnu, compiled by gcc (Debian 14.2.0-19) 14.2.0, 64-bit
Redis server v=7.4.12 sha=00000000:0 malloc=jemalloc-5.3.0 bits=64 build=13f1be1732592706
rehearsal finished in 30.7s; 20/20 records green
artifact tag: prod-20261206T014807Z
```

## 演练覆盖

- 建 `stage` / `prod` 两个库，装 `pg_trgm`、`pgcrypto`；两侧 `alembic upgrade 0001` 到窗口前版本
- 造虚构试运行数据（5 会员 / 2 活动 / 3 商机 / 5 知识库文档 / 2 报名）
- 按 `docs/timeline.json` 的顺序执行：维护页 → 预检 → 冻结 → 终次增量迁移 → 自检 → 数据核对（diff 必须 0）
  → 决策点 1 → 部署目标镜像 + `alembic upgrade head` → 健康检查 → 冒烟 6 条 → 决策点 2 → 路由切换
  → 观察期 → 决策点 3 → 关维护页 → 归档 → 关窗 → 回滚演练（R1–R6）
- 20 条记录全部通过，回滚演练结束后把窗口状态复位（schema 回 head、路由回目标标签）
- 同一 job 内跑 `python -m pytest`：30 passed（其中数据库相关用例打的是这次真实起起来的 PostgreSQL 16）

## 产物

job 上传的 artifact `rehearsal-record` 包含 `rehearsal-record.md`、`rehearsal-record.csv`、
`rehearsal-summary.md`、`observation.json`、`smoke.json`、`reconcile.json`、`tests.txt`。
本地等价的同结构记录在 `evidence/rehearsal-record.md`（本机真实 PostgreSQL 16.9 + RESP 兼容 Redis 替身）。
