# 三个 Go / No-Go 决策点判据表

每个决策点都必须有决策角色、量化判据与数据来源；任一判据不满足即 No-Go，转入回滚预案。

## 决策点 1：迁移核对之后

- 时间点：**T+50（04:20）**，紧接 S09 之后
- 决策角色：数据库管理员（客户方）、交付方技术负责人（交付方）
- 决策规则：客户 DBA 与交付方技术负责人同时勾选 Go；任一 No-Go 即回滚
- No-Go 动作：无条件回滚：按 R1→R6 执行（预算 30 分钟），T+180 前宣布回滚完成；不尝试『部分表继续上线』。

| 判据 | 量化阈值 | 数据来源 | 演练实测 | 判定 |
| --- | --- | --- | --- | --- |
| 数据核对 diff_total | = 0（6 张表 row_diff 全 0 且 checksum_equal 全 true） | `evidence/reconcile.json` | 0 | ☐ Go / ☐ No-Go |
| 迁移写入行数 | 等于 checkpoint 之后的变更行数，且二次重跑增量为 0 | `evidence/migration-result.json` | 见演练记录 | ☐ Go / ☐ No-Go |
| 孤儿外键 / 唯一冲突 | 均为 0 | `evidence/post-migration-selfcheck.json` | 0 / 0 | ☐ Go / ☐ No-Go |
| 生产库 Alembic 版本 | = 0001（尚未部署，符合预期） | `alembic_version` | 0001 | ☐ Go / ☐ No-Go |
| 冻结生效状态 | Redis freeze=1 且 switch_window.frozen='1' | `evidence/freeze.json` | 生效 | ☐ Go / ☐ No-Go |

签字：客户方 ______________　交付方 ______________　时间 ________

## 决策点 2：冒烟测试之后

- 时间点：**T+110（05:20）**，紧接 S12 之后
- 决策角色：交付方技术负责人（交付方）、测试负责人（交付方）
- 决策规则：交付方技术负责人 + 测试负责人双签；QA 有一票否决权
- No-Go 动作：立即 R1（路由回切）→ R2（schema 降级）→ R4（解冻），维护页保持开启并公告『切换中止』。

| 判据 | 量化阈值 | 数据来源 | 演练实测 | 判定 |
| --- | --- | --- | --- | --- |
| 冒烟通过数 | = 6/6，且失败数为 0（连接超时类允许重试 1 次并记录） | `evidence/smoke.json` | 6/6 | ☐ Go / ☐ No-Go |
| 冒烟单条耗时 | P95 ≤ 800 ms | `evidence/smoke.json` | 见演练记录 | ☐ Go / ☐ No-Go |
| /healthz | 200，status=ok，image_tag=目标标签，alembic_revision=0002 | `evidence/health-after-deploy.json` | ok / 0002 | ☐ Go / ☐ No-Go |
| 部署记录 | status=deployed 且 alembic exit_code=0 | `evidence/deployed.json` | deployed / 0 | ☐ Go / ☐ No-Go |
| 5xx 计数 | = 0 | `evidence/smoke.json` | 0 | ☐ Go / ☐ No-Go |

签字：客户方 ______________　交付方 ______________　时间 ________

## 决策点 3：观察期之后（最终决策）

- 时间点：**T+150（06:00）**，紧接 S13 之后
- 决策角色：客户技术负责人（客户方）、交付方技术负责人（交付方）
- 决策规则：客户技术负责人签字接受上线；交付方技术负责人提交观察数据；任一方 No-Go 即回滚
- No-Go 动作：T+150 起执行回滚 R1→R6（预算 30 分钟），恰好用满 T+150–T+180 的回滚窗口；T+180 宣布回滚完成。

| 判据 | 量化阈值 | 数据来源 | 演练实测 | 判定 |
| --- | --- | --- | --- | --- |
| 5xx 比例 | < 0.5% 且 5xx 绝对数 = 0 | `evidence/observation.json` | 见演练记录 | ☐ Go / ☐ No-Go |
| P95 延迟 | ≤ 1000 ms 且 ≤ 基线 × 1.2（取严格者） | `evidence/observation.json` | 见演练记录 | ☐ Go / ☐ No-Go |
| Redis 连接失败 | = 0 | `evidence/observation.json` | 0 | ☐ Go / ☐ No-Go |
| 队列积压 | = 0（关键队列 pending 数与基线持平） | `evidence/observation.json` | 0 | ☐ Go / ☐ No-Go |
| 关键接口成功率 | ≥ 99.5%（30 分钟窗口） | `evidence/observation.json` | 见演练记录 | ☐ Go / ☐ No-Go |

签字：客户方 ______________　交付方 ______________　时间 ________

## 缓冲与决策点的关系

| 决策点 | 通过意味着什么 | 不通过意味着什么 | 之后可用回滚时间 |
| --- | --- | --- | --- |
| 决策点 1（04:20） | 数据已完整落在生产库，可开始部署 | 尚未切流量，回滚代价最低 | 160 分钟 |
| 决策点 2（05:20） | 新版本在真实数据上跑通，可放量 | 需整体退回上一版本 | 70 分钟 |
| 决策点 3（06:00） | 可以对外宣布上线，回滚缓冲进入后段 | 执行完整回滚预案 | 30 分钟（预案 30 分钟，刚好用满） |
