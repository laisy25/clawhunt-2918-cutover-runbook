# 会员空间平台 · 生产切换 Runbook（S4-GO-012 / ClawHunt #2918）

一套可执行的切换 Runbook 加一个能真的跑起来的演练环境：时间线、甘特图、三个 Go/No-Go 判据表、
打勾记录表模板全部由 `docs/timeline.json` 生成，演练脚本按同一份时间线逐步执行并留下带实际时间的记录。

所有数据均为虚构示例，不含客户名称与真实人员信息。

## 交付物索引

| 交付物 | 位置 |
| --- | --- |
| 切换 Runbook（Markdown） | [docs/runbook.md](docs/runbook.md) |
| 切换 Runbook（可打印 PDF） | [docs/runbook.pdf](docs/runbook.pdf)（由 `python tools/render_pdf.py` 从 `docs/runbook.html` 生成） |
| 时间线甘特图 | [docs/gantt.md](docs/gantt.md) + [docs/gantt.svg](docs/gantt.svg) |
| 3 个决策点判据表 | [docs/decision-points.md](docs/decision-points.md) |
| 打勾记录表模板 | [templates/checklist-template.md](templates/checklist-template.md) |
| 本地演练记录（实际时间） | [evidence/rehearsal-record.md](evidence/rehearsal-record.md) / [evidence/rehearsal-record.csv](evidence/rehearsal-record.csv) |
| 演练结论与已处置问题 | [evidence/rehearsal-summary.md](evidence/rehearsal-summary.md) |
| 测试结果 | [evidence/tests.txt](evidence/tests.txt) |
| docker compose 演练运行记录 | [evidence/ci-compose-run.md](evidence/ci-compose-run.md) |

## 时间窗口

- 窗口：**02:30–06:30**（Asia/Shanghai，非营业时段），共 **240 分钟**，T-0 = 03:30
- 最后一个主动步骤在 **05:30** 结束，**05:30–06:30 为 60 分钟受保护回滚缓冲**
- 回滚预案 R1–R6 预算 41 分钟（缓冲 60 分钟，余量 19 分钟）
- 三个决策点：04:04（迁移核对后）、04:37（冒烟后）、05:18（观察期后）

客户基准时间线（T-60 → T+180）正好占满 4 小时，与「预留 1 小时回滚缓冲」互斥；
本 Runbook 把技术动作前移、把 T+180 保留为关窗与宣告时刻，逐项映射与理由见
[docs/runbook.md](docs/runbook.md) 第 1.2 节及 `docs/timeline.json` 的 `baseline_mapping`。

## 目录结构

```
app/                   示例服务（FastAPI）：6 条冒烟的 6 个接口
alembic/               版本链 0001 -> 0002（pg_trgm 索引、商机阶段时间）
scripts/               切换动作：冻结、迁移、核对、部署、冒烟、观察、回滚、演练编排
compose/               docker-compose.yml（示例服务 + PostgreSQL 16 + Redis 7）与 Dockerfile
docs/                  timeline.json（单一事实来源）+ 生成的 runbook / gantt / decision-points
templates/             打勾记录表模板
artifacts/rollback/    回滚包（镜像摘要、备份清单、回滚顺序）
evidence/              演练记录、测试输出、判据读数
tools/                 build_docs.py（生成文档与甘特图）、render_pdf.py（打印 PDF）
```

## 运行与测试

```bash
# 1. 依赖
pip install -r requirements.txt -r requirements-test.txt

# 2. 用 docker compose 起演练栈（示例服务 + PostgreSQL 16 + Redis 7）
docker compose -f compose/docker-compose.yml up -d --build
#    或者：一条命令跑完整 compose 演练（建库、预升级 schema、造数据、按时间线演练）
bash compose/rehearse-in-compose.sh

# 3. 测试（需要 PostgreSQL；DATABASE_URL / STAGE_DATABASE_URL 指向可写的库）
python -m pytest

# 4. 文档与甘特图重算
python tools/build_docs.py
python tools/render_pdf.py        # 用本机已安装的 Edge 无头模式打印 docs/runbook.pdf

# 5. 本地等价演练（无 docker 时：真实 PostgreSQL 16 + RESP 兼容 Redis 替身 + 受管 uvicorn）
python -m scripts.fake_redis 6390 &
python -m scripts.rehearse --mode local
```

环境变量（脚本只从环境读取，不写死连接串）：`DATABASE_URL`、`STAGE_DATABASE_URL`、`REDIS_URL`、
`BASE_URL`、`IMAGE_TAG`、`PREVIOUS_TAG`、`MIGRATION_CHECKPOINT`。

## 演练口径

- **docker compose 演练**在 GitHub Actions 上运行 `.github/workflows/rehearse.yml`，用真实
  `postgres:16` 与 `redis:7` 镜像，运行链接写在 [evidence/ci-compose-run.md](evidence/ci-compose-run.md)。
- **本地等价演练**在本机跑，用真实 PostgreSQL 16.9；本机没有 `redis-server` 可执行文件且不安装软件，
  因此用 `scripts/fake_redis.py`（RESP 协议兼容替身，支持 SET/GET/DEL/EXISTS/INCR/TTL/EXPIRE/FLUSHDB）
  代替 Redis 7，真实 Redis 7 由 CI 的 compose 运行覆盖。
- 观察期 30 分钟在演练中按比例压缩，记录里同时写明生产窗口时长与实际墙钟耗时，判据阈值不变。
