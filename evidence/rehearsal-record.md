# 本地演练记录（带实际时间的打勾记录）

- 演练模式：`local`（本地进程 + 真实 PostgreSQL）
- 镜像标签：目标 `prod-2026-12-06-0001-rehearsal`，上一版本 `prod-2026-11-29-0001-rehearsal`
- 演练开始：2026-12-06 09:46:42（本地时间）
- 演练结束：2026-12-06 09:47:31（本地时间）
- 墙钟总耗时：0.81 分钟（观察期按比例压缩，见下表备注）

## 逐步打勾记录

| 步骤 | 动作 | 负责角色 | 计划耗时 | 打勾 | 实际开始 | 实际结束 | 实际耗时 | 结论/读数 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| S01 | 召集与就位确认 | 变更经理 | 10 分钟 | ☑ | 09:46:42 | 09:46:42 | 0.0 分钟 | {"rollback_package": "artifacts/rollback/prod-2026-11-29-0001/", "acknowledged": 9} |
| S02 | 回滚包与镜像就绪复核 | 运维工程师 | 10 分钟 | ☑ | 09:46:42 | 09:46:42 | 0.0 分钟 | {"previous_tag": "prod-2026-11-29-0001-rehearsal", "alembic_chain": "0001 -> 0002", "package_files": 4} |
| S03 | 发布维护公告并开启维护页 | 运营值班 | 10 分钟 | ☑ | 09:46:42 | 09:46:44 | 0.03 分钟 | {"maintenance": true, "entry_status": 503, "retry_after": "300", "ok": true} |
| S04 | 最终只读预检 | 运维工程师 | 10 分钟 | ☑ | 09:46:44 | 09:46:45 | 0.03 分钟 | {"healthz": {"http": 200, "body": {"status": "ok", "image_tag": "prod-2026-12-06-0001-rehearsal", "alembic_... |
| S05 | 静默观察，等待冻结时刻 | 变更经理 | 12 分钟 | ☑ | 09:46:45 | 09:46:45 | 0.0 分钟 | {"long_transactions": 0, "open_batches": 0} |
| S06 | 冻结试运行环境写入 | 数据库管理员 | 3 分钟 | ☑ | 09:46:45 | 09:46:50 | 0.07 分钟 | {"freeze": true, "stage_probe_exit": 0, "prod_probe_exit": 0, "exit": 0, "ok": true} |
| S07 | 执行终次增量数据迁移 | 数据工程师 | 15 分钟 | ☑ | 09:46:50 | 09:46:51 | 0.02 分钟 | {"checkpoint": "1970-01-01T00:00:00+00:00", "tables": {"members": {"rows": 5, "max_updated_at": "2026-12-06... |
| S08 | 迁移后自检 | 数据工程师 | 8 分钟 | ☑ | 09:46:51 | 09:46:52 | 0.01 分钟 | {"orphan_fk": 0, "alembic_version": "0001", "error_log_lines": 0, "ok": true} |
| S09 | 运行数据核对脚本（差异必须为 0） | 数据库管理员 | 8 分钟 | ☑ | 09:46:52 | 09:46:53 | 0.02 分钟 | {"tables": {"members": {"source_rows": 5, "target_rows": 5, "row_diff": 0, "checksum_equal": true}, "activi... |
| D1 | 决策点 1：迁移核对之后 | 数据库管理员 | 3 分钟 | ☑ | 09:46:53 | 09:46:53 | 0.0 分钟 | {"reconcile_diff_zero": {"ok": true, "value": 0}, "migration_rows": {"ok": true, "value": 17}, "alembic_at_... |
| S10 | 部署生产版本（指定镜像标签 + alembic upgrade head） | 运维工程师 | 12 分钟 | ☑ | 09:46:53 | 09:46:54 | 0.03 分钟 | {"image_tag": "prod-2026-12-06-0001-rehearsal", "previous_tag": "prod-2026-11-29-0001-rehearsal", "started_... |
| S11 | 部署后健康检查 | 运维工程师 | 3 分钟 | ☑ | 09:46:54 | 09:46:55 | 0.01 分钟 | {"status": "ok", "image_tag": "prod-2026-12-06-0001-rehearsal", "alembic_revision": "0002", "ok": true} |
| S12 | 冒烟测试 6 条 | 测试负责人 | 15 分钟 | ☑ | 09:46:55 | 09:46:56 | 0.02 分钟 | {"passed": 6, "total": 6, "worst_ms": 40.5} |
| D2 | 决策点 2：冒烟测试之后 | 交付方技术负责人 | 3 分钟 | ☑ | 09:46:57 | 09:46:57 | 0.0 分钟 | {"smoke_six_of_six": {"ok": true, "value": 6}, "smoke_worst_ms": {"ok": true, "value": 40.5}, "deploy_recor... |
| S13 | 切换 DNS 或网关路由 | 运维工程师 | 8 分钟 | ☑ | 09:46:57 | 09:47:00 | 0.05 分钟 | {"route": "prod-2026-12-06-0001-rehearsal", "observed": ["prod-2026-12-06-0001-rehearsal", "prod-2026-12-06... |
| S14 | 观察期（30 分钟） | 运维工程师 | 30 分钟 | ☑ | 09:47:00 | 09:47:11 | 0.18 分钟 | {"production_window_minutes": 30.0, "wall_clock_seconds": 10.0, "samples": 5, "requests": 15, "p50_ms": 2.7... |
| D3 | 决策点 3：观察期之后（最终决策） | 客户技术负责人 | 3 分钟 | ☑ | 09:47:11 | 09:47:11 | 0.0 分钟 | {"five_xx_zero": {"ok": true, "value": 0}, "p95_under_budget": {"ok": true, "value": 4.3}, "redis_failures_... |
| S15 | 关闭维护页并发布上线公告 | 运营值班 | 5 分钟 | ☑ | 09:47:11 | 09:47:13 | 0.03 分钟 | {"maintenance": false, "entry_status": 200, "retry_after": null, "ok": true} |
| S16 | 值班交接与记录归档 | 变更经理 | 4 分钟 | ☑ | 09:47:13 | 09:47:13 | 0.0 分钟 | {"archive": "evidence\\archive-rehearsal.tar.gz", "bytes": 2048, "files": ["deployed.json", "freeze.json", ... |
| S17 | 回滚窗口关闭 / 宣布切换完成（或宣布回滚完成） | 变更经理 | 0 分钟 | ☑ | 09:47:13 | 09:47:14 | 0.01 分钟 | {"decision": "GO", "route_image_tag": "prod-2026-12-06-0001-rehearsal", "closed_at": "2026-12-06T01:47:14.1... |

## 决策点实测读数

| 决策点 | 决策角色 | 结论 | 判据实测 |
| --- | --- | --- | --- |
| D1 决策点 1：迁移核对之后 | 数据库管理员、交付方技术负责人 | Go | {"reconcile_diff_zero": {"ok": true, "value": 0}, "migration_rows": {"ok": true, "value": 17}, "alembic_at_0001": {"ok": true, "value": "0001"}} |
| D2 决策点 2：冒烟测试之后 | 交付方技术负责人、测试负责人 | Go | {"smoke_six_of_six": {"ok": true, "value": 6}, "smoke_worst_ms": {"ok": true, "value": 40.5}, "deploy_record": {"ok": true, "value": "deployed"}, "alembic_at_0002": {"ok": true, "value": "0002"}, "health_ok": {"ok": true, "value": "prod-2026-12-06-0001-rehearsal"}} |
| D3 决策点 3：观察期之后（最终决策） | 客户技术负责人、交付方技术负责人 | Go | {"five_xx_zero": {"ok": true, "value": 0}, "p95_under_budget": {"ok": true, "value": 4.3}, "redis_failures_zero": {"ok": true, "value": 0}} |

## 回滚演练

- 回滚顺序：R1-route-back → R2-alembic-down → R3-maintenance-on → R4-unfreeze → R5-health → R6-restore-window-state
- 回滚实测耗时：16.86 秒（回滚预案预算 41 分钟，缓冲 60 分钟）
- 回滚演练结论：**PASS**

## 与 Runbook 计划的偏差

| 项 | 计划 | 演练实际 | 说明 |
| --- | --- | --- | --- |
| 主动步骤合计 | 172 分钟 | 0.51 分钟 | 演练把等待类步骤按比例压缩（观察期 30 分钟 → 10.0 秒），因此实际值只用于验证命令与判据可执行 |
| 观察期 | 30 分钟 | 10.0 秒 | 压缩；判据阈值不变，读数仍按 5xx/P95/Redis 失败数计算 |
| 数据量 | 生产量级 | 5 会员 / 2 活动 / 5 知识库文档 / 3 商机 | 虚构小样本，用于验证迁移与核对逻辑，不代表性能结论 |
