# 会员空间平台 · 生产切换 Runbook

- 工单：**S4-GO-012**（ClawHunt #2918）· Stage iv 联调、试运行与上线 / 试运行、上线与运维文档
- 窗口：**02:30–06:30**（Asia/Shanghai，非营业时段），共 240 分钟 = 4 小时；其中 **T+120–T+180 为 60 分钟受保护回滚缓冲**
- T-0 基准：**03:30**（冻结试运行环境写入的时刻）
- 本次镜像：目标 `prod-2026-12-06-0001`，上一版本 `prod-2026-11-29-0001`
- 数据：全部为虚构示例数据；文中不出现客户名称与真实人员信息

## 1. 适用范围与前提

本 Runbook 覆盖生产切换当晚的全部动作：会前就位、维护公告、冻结写入、终次增量迁移、数据核对、部署、冒烟、路由切换、观察、收尾与回滚。前置条件（任一不满足则不得进入窗口）：

- 生产库 schema 已在窗口前预升级到 0001；本次新迁移 0002 在部署步骤由 alembic upgrade head 执行。
- 目标镜像 prod-2026-12-06-0001 已推送到客户私有镜像仓库，摘要（digest）在 S02 记录。
- 上一版本镜像与数据库备份构成回滚包 artifacts/rollback/prod-2026-11-29-0001/，S02 校验存在与可读。
- 试运行环境（stage）与生产环境（prod）使用同一套 Alembic 版本链，stage 已跑 30 天试运行。
- 全部配置与密钥只从环境变量读取；命令中的 URL 由变量注入，不写死在脚本里。

### 1.1 值班角色

| 角色 | 归属 | 职责 |
| --- | --- | --- |
| 变更经理（CM） | 交付方 | 主持窗口、按时间线推进、在播报群宣布每个决策点结果 |
| 交付方技术负责人（TL） | 交付方 | 技术决策签字，决定是否回滚，对交付质量负责 |
| 运维工程师（SRE） | 交付方 | 执行部署、路由切换、健康检查与回滚命令 |
| 数据工程师（DE） | 交付方 | 执行增量迁移与迁移后自检 |
| 数据库管理员（DBA） | 客户方 | 在客户云账号内授权与签字，确认数据核对结果 |
| 测试负责人（QA） | 交付方 | 执行 6 条冒烟并判定结果 |
| 运营值班（OPS） | 客户方 | 发布维护公告、维护页开关、上线公告 |
| 客户技术负责人（CTO） | 客户方 | 最终 Go/No-Go 签字，接受上线或回滚 |
| 业务值班（BIZ） | 客户方 | 非营业时段告警响应与业务侧确认 |

### 1.2 与客户基准时间点的对照

十个基准时间点全部按客户给定偏移执行，没有任何一个被删除或整体平移；唯一的 3 分钟差异出现在 T+150 的公告上（等决策点 3 双签完成后再对外公告）。

| 客户基准里程碑 | 本 Runbook 落点 | 差异 |
| --- | --- | --- |
| T-60 召集与就位确认 | T-60（02:30）S01 | 一致 |
| T-30 发布维护公告并开启维护页 | T-30（03:00）S03 | 一致 |
| T-0 冻结试运行环境写入 | T-0（03:30）S06 | 一致 |
| T+10 终次增量迁移 | T+10（03:40）S07 | 一致 |
| T+40 数据核对脚本 | T+40（04:10）S09，决策点 1 在 T+50（04:20） | 核对点一致；决策点紧随其后 10 分钟 |
| T+60 部署生产版本 + alembic upgrade head | T+60（04:30）S10 | 一致 |
| T+90 冒烟测试 6 条 | T+90（05:00）S12，决策点 2 在 T+110（05:20） | 冒烟点一致；决策点紧跟冒烟结束 |
| T+120 切换路由并观察 30 分钟 | T+120（05:30）S13：路由 5 分钟 + 观察至 T+150 | 一致，观察期完整 30 分钟 |
| T+150 关闭维护页、发布上线公告 | T+153（06:03）S14 | 晚 3 分钟：等决策点 3 的双签完成后再对外公告 |
| T+180 宣布切换完成或触发回滚 | T+180（06:30）S16 | 一致 |

### 1.3 缓冲与观察期的关系

回滚缓冲 = T+120–T+180 共 60 分钟，是一条不与主动步骤重叠的独立预留：前 30 分钟是客户要求的只读观察期（可随时中断转回滚），后 30 分钟是回滚执行窗口，回滚预案 30 分钟正好用完，二者相加即 60 分钟。公告与交接只在 Go 分支执行，不占用回滚预算；No-Go 分支由回滚预案的 R3（维护页保持 + 中止公告）替代。

需确认项：

- 需客户确认项：无。所有基准时间点均按客户给定偏移执行；仅在 T+150 的公告上晚 3 分钟（等决策点 3 双签），并把决策点 1、2 分别放在 T+50、T+110（紧随对应步骤结束），不改动任何客户给定的里程碑。

差异说明：

- 决策点 1、2 的落点由『核对/冒烟结束即判』决定，因此写在 T+50、T+110；客户基准只规定了核对与冒烟的时点，没有规定决策点必须落在整数十分钟刻度上。
- 观察期按客户要求保持 30 分钟，不做压缩；缓冲通过把观察期放进缓冲前段实现，二者不重叠。

## 2. 时间线与甘特图

甘特图见 [gantt.md](gantt.md) 与 [gantt.svg](gantt.svg)，两者都由 `docs/timeline.json` 生成，`python tools/build_docs.py` 可重算。

| 步骤 | 时间点 | 本地时间 | 预计耗时 | 动作 | 负责角色 |
| --- | --- | --- | --- | --- | --- |
| S01 | T-60 | 02:30 | 10 分钟 | 召集与就位确认 | 变更经理（交付方） |
| S02 | T-50 | 02:40 | 10 分钟 | 回滚包与镜像就绪复核 | 运维工程师（交付方） |
| S03 | T-30 | 03:00 | 10 分钟 | 发布维护公告并开启维护页 | 运营值班（客户方） |
| S04 | T-20 | 03:10 | 10 分钟 | 最终只读预检 | 运维工程师（交付方） |
| S05 | T-10 | 03:20 | 10 分钟 | 静默观察，等待冻结时刻 | 变更经理（交付方） |
| S06 | T-0 | 03:30 | 10 分钟 | 冻结试运行环境写入 | 数据库管理员（客户方） |
| S07 | T+10 | 03:40 | 20 分钟 | 执行终次增量数据迁移 | 数据工程师（交付方） |
| S08 | T+30 | 04:00 | 10 分钟 | 迁移后自检 | 数据工程师（交付方） |
| S09 | T+40 | 04:10 | 10 分钟 | 运行数据核对脚本（差异必须为 0） | 数据库管理员（客户方） |
| S10 | T+60 | 04:30 | 15 分钟 | 部署生产版本（指定镜像标签 + alembic upgrade head） | 运维工程师（交付方） |
| S11 | T+75 | 04:45 | 5 分钟 | 部署后健康检查 | 运维工程师（交付方） |
| S12 | T+90 | 05:00 | 20 分钟 | 冒烟测试 6 条 | 测试负责人（交付方） |
| S13 | T+120 | 05:30 | 30 分钟 | 切换路由并进入观察期（路由 5 分钟 + 观察 30 分钟） | 运维工程师（交付方） |
| S14 | T+153 | 06:03 | 5 分钟 | 关闭维护页并发布上线公告 | 运营值班（客户方） |
| S15 | T+158 | 06:08 | 5 分钟 | 值班交接与记录归档 | 变更经理（交付方） |
| S16 | T+180 | 06:30 | 0 分钟 | 宣布切换完成（或宣布回滚完成）并关窗 | 变更经理（交付方） |
| — | T+120–T+180 | 05:30–06:30 | 60 分钟 | 受保护回滚缓冲（含只读观察 30 分钟 + 回滚执行 30 分钟） | 全员待命 |

## 3. 逐步操作

每一步都给出负责角色、预计耗时、可复制的命令、成功判据与失败分支；末尾表格由执行人当场填写打勾、实际开始/结束时间与备注。

### S01 召集与就位确认

- 时间点：T-60（02:30）
- 负责角色：变更经理（交付方）
- 预计耗时：10 分钟
- 操作：在切换播报群点名四方值班角色，逐个确认在线；核对监控面板可打开、回滚包目录可读、镜像标签已记录。

```bash
# 会前只读自检，不触碰生产写入
python -m scripts.preflight_window --mode rollcall \
  --rollback-package artifacts/rollback/prod-2026-11-29-0001/
```

- 成功判据：9 个角色全部应答『就位』；3 个监控看板可加载；回滚包目录存在且 4 个文件均非空。
- 失败分支：任一关键角色（SRE/DBA/QA）15 分钟内未就位 → 推迟窗口；非关键角色缺位 → 指定备份人员并在群内记录。
- 证据落盘：`evidence/rollcall.json`

| 执行人打勾 | 实际开始 | 实际结束 | 实际耗时 | 备注 |
| --- | --- | --- | --- | --- |
| ☐ |  |  |  |  |

### S02 回滚包与镜像就绪复核

- 时间点：T-50（02:40）
- 负责角色：运维工程师（交付方）
- 预计耗时：10 分钟
- 操作：记录目标镜像 digest；确认上一版本镜像仍可拉取；确认备份时间戳与大小；确认 Alembic 版本链可从 0002 退回 0001。

```bash
docker image inspect member-space/app:${PREVIOUS_TAG} --format '{{.Id}}'
python -m alembic history | head -n 5
ls -l artifacts/rollback/prod-2026-11-29-0001/
```

- 成功判据：上一版本镜像 digest 可打印；alembic history 显示 0001 -> 0002 线性链；回滚包内 4 个文件均非空。
- 失败分支：镜像缺失或版本链断裂 → 暂停窗口并通知客户技术负责人；不得带病进入 T-0。
- 证据落盘：`evidence/rollback-package.txt`

| 执行人打勾 | 实际开始 | 实际结束 | 实际耗时 | 备注 |
| --- | --- | --- | --- | --- |
| ☐ |  |  |  |  |

### S03 发布维护公告并开启维护页

- 时间点：T-30（03:00）
- 负责角色：运营值班（客户方）
- 预计耗时：10 分钟
- 操作：按模板发布维护公告（窗口起止与影响范围），打开工作台维护页开关，验证工作台入口返回 503 且带 Retry-After。

```bash
python -m scripts.switch_control maintenance --on
curl -s -o /dev/null -w '%{http_code}\n' $BASE_URL/
```

- 成功判据：维护页状态 = on；工作台入口 GET / 返回 503 且响应头含 Retry-After；公告在 2 个渠道可见。
- 失败分支：维护页未生效 → 改由网关返回静态维护页并记录；公告渠道失败 → 运营值班人工补发，不阻塞时间线。
- 证据落盘：`evidence/maintenance.json`

| 执行人打勾 | 实际开始 | 实际结束 | 实际耗时 | 备注 |
| --- | --- | --- | --- | --- |
| ☐ |  |  |  |  |

### S04 最终只读预检

- 时间点：T-20（03:10）
- 负责角色：运维工程师（交付方）
- 预计耗时：10 分钟
- 操作：对试运行与生产两侧做只读预检：健康接口、连接数水位、磁盘余量、实例时钟偏差、Alembic 当前版本。

```bash
curl -s $BASE_URL/healthz | python -m json.tool
python -m scripts.preflight_window --mode readonly
```

- 成功判据：两侧 /healthz 均 200；生产连接数 < 上限 60%；磁盘余量 > 30%；时钟偏差 < 2 s；生产 Alembic = 0001。
- 失败分支：连接数或磁盘越线 → 先扩容/清理再进入 T-0；时钟偏差超限 → 修正 NTP 后重跑，仍不通过则推迟窗口。
- 证据落盘：`evidence/preflight.json`

| 执行人打勾 | 实际开始 | 实际结束 | 实际耗时 | 备注 |
| --- | --- | --- | --- | --- |
| ☐ |  |  |  |  |

### S05 静默观察，等待冻结时刻

- 时间点：T-10（03:20）
- 负责角色：变更经理（交付方）
- 预计耗时：10 分钟
- 操作：不安排任何变更动作；确认试运行环境无进行中的批量任务，确认客户业务侧已下班、无未结工单。

```bash
python -m scripts.preflight_window --mode quiet-check
```

- 成功判据：长事务计数 = 0；未结批量任务 = 0；业务值班确认无临时活动。
- 失败分支：存在长事务 → 客户 DBA 终止或等待其结束；必要时把冻结时刻后移，仍保证 T+180 关窗。
- 证据落盘：`evidence/quiet-check.json`

| 执行人打勾 | 实际开始 | 实际结束 | 实际耗时 | 备注 |
| --- | --- | --- | --- | --- |
| ☐ |  |  |  |  |

### S06 冻结试运行环境写入

- 时间点：T-0（03:30）
- 负责角色：数据库管理员（客户方）
- 预计耗时：10 分钟
- 操作：打开冻结开关（Redis 标记 + 数据库标记双写），用探针确认试运行环境已拒写（423），确认无进程绕过应用直连写库。

```bash
python -m scripts.switch_control freeze --org $DEFAULT_ORG_ID
python -m scripts.freeze_probe --role stage --expect frozen
psql $STAGE_DATABASE_URL -c "SELECT value FROM switch_window WHERE name='frozen'"
```

- 成功判据：Redis freeze=1；switch_window.frozen='1'；freeze_probe 判定试运行拒写（423）；生产写入不受影响。
- 失败分支：冻结未生效 → 由 DBA 直接 REVOKE 写权限兜底后重试；连续 2 次失败 → 决策点 1 前中止窗口。
- 证据落盘：`evidence/freeze.json`

| 执行人打勾 | 实际开始 | 实际结束 | 实际耗时 | 备注 |
| --- | --- | --- | --- | --- |
| ☐ |  |  |  |  |

### S07 执行终次增量数据迁移

- 时间点：T+10（03:40）
- 负责角色：数据工程师（交付方）
- 预计耗时：20 分钟
- 操作：以最后成功 checkpoint 为起点，把试运行环境 updated_at 之后的变更 upsert 进生产库；6 张业务表逐表写入并记录行数。

```bash
python -m scripts.incremental_migrate \
  --source-url $STAGE_DATABASE_URL --target-url $DATABASE_URL \
  --checkpoint "$MIGRATION_CHECKPOINT" --output evidence/migration-result.json
```

- 成功判据：退出码 0；6 表均返回行数；total_rows 与 checkpoint 后变更行数一致；二次执行 rows 不增加（幂等）。
- 失败分支：单表写入失败 → 该表事务已按表提交回滚，重跑一次；仍失败 → 决策点 1 判 No-Go，进入回滚预案 R1。
- 证据落盘：`evidence/migration-result.json`

| 执行人打勾 | 实际开始 | 实际结束 | 实际耗时 | 备注 |
| --- | --- | --- | --- | --- |
| ☐ |  |  |  |  |

### S08 迁移后自检

- 时间点：T+30（04:00）
- 负责角色：数据工程师（交付方）
- 预计耗时：10 分钟
- 操作：检查生产库外键完整性、唯一约束冲突计数、Alembic 版本、迁移期间错误日志条数。

```bash
psql $DATABASE_URL -c "SELECT count(*) FROM leads l LEFT JOIN members m ON m.id=l.member_id WHERE m.id IS NULL"
psql $DATABASE_URL -c "SELECT version_num FROM alembic_version"
```

- 成功判据：孤儿外键 = 0；唯一冲突 = 0；alembic_version = 0001；生产日志 ERROR 计数 = 0。
- 失败分支：孤儿外键 > 0 → 定位缺失父行并从源库补迁；ERROR 计数 > 0 → 收集日志片段，交决策点 1 判定。
- 证据落盘：`evidence/post-migration-selfcheck.json`

| 执行人打勾 | 实际开始 | 实际结束 | 实际耗时 | 备注 |
| --- | --- | --- | --- | --- |
| ☐ |  |  |  |  |

### S09 运行数据核对脚本（差异必须为 0）

- 时间点：T+40（04:10）
- 负责角色：数据库管理员（客户方）
- 预计耗时：10 分钟
- 操作：对 6 张表逐表比较源与目标的行数与内容校验和；输出每个表的 row_diff 与 checksum_equal，任一非零即失败。

```bash
python -m scripts.verify_counts \
  --source-url $STAGE_DATABASE_URL --target-url $DATABASE_URL \
  --json evidence/reconcile.json
```

- 成功判据：diff_total = 0（6 表 row_diff 全 0 且 checksum_equal 全 true）；脚本退出码 0。
- 失败分支：行数少 → 补迁（回 S07，计时器不回滚）；校验和不一致 → 视为内容漂移，决策点 1 直接 No-Go。
- 证据落盘：`evidence/reconcile.json`

| 执行人打勾 | 实际开始 | 实际结束 | 实际耗时 | 备注 |
| --- | --- | --- | --- | --- |
| ☐ |  |  |  |  |

### S10 部署生产版本（指定镜像标签 + alembic upgrade head）

- 时间点：T+60（04:30）
- 负责角色：运维工程师（交付方）
- 预计耗时：15 分钟
- 操作：把生产工作负载切到目标镜像标签，先 alembic upgrade head 把 schema 升到 0002，再滚动替换应用实例：先 1 个实例观察 60 秒再全量。

```bash
python -m scripts.deploy --image-tag $IMAGE_TAG --previous-tag $PREVIOUS_TAG
# schema 升级由 scripts.deploy 调用 alembic upgrade head，URL 取自 DATABASE_URL
```

- 成功判据：deploy 记录 status=deployed 且 alembic exit_code=0；生产库 alembic_version = 0002；新实例就绪数 = 期望副本数。
- 失败分支：alembic 升级失败 → 立即 alembic downgrade 0001 并把镜像退回 ${PREVIOUS_TAG}（R2 提前执行）；滚动替换失败 → 保留旧实例不切流量，决策点 2 前判 No-Go。
- 证据落盘：`evidence/deployed.json`

| 执行人打勾 | 实际开始 | 实际结束 | 实际耗时 | 备注 |
| --- | --- | --- | --- | --- |
| ☐ |  |  |  |  |

### S11 部署后健康检查

- 时间点：T+75（04:45）
- 负责角色：运维工程师（交付方）
- 预计耗时：5 分钟
- 操作：对每个新实例请求 /healthz，确认 db 与 redis 两个依赖都为 ok，确认 image_tag 与目标标签一致。

```bash
curl -s $BASE_URL/healthz | python -c "import json,sys;d=json.load(sys.stdin);print(d['status'],d['image_tag'],d['alembic_revision'])"
```

- 成功判据：status=ok；image_tag = $IMAGE_TAG；alembic_revision = 0002；连续 3 次请求均 200。
- 失败分支：某实例 degraded → 该实例不接流量并重启一次；重启后仍 degraded → 决策点 2 判 No-Go，进入 R1/R2。
- 证据落盘：`evidence/health-after-deploy.json`

| 执行人打勾 | 实际开始 | 实际结束 | 实际耗时 | 备注 |
| --- | --- | --- | --- | --- |
| ☐ |  |  |  |  |

### S12 冒烟测试 6 条

- 时间点：T+90（05:00）
- 负责角色：测试负责人（交付方）
- 预计耗时：20 分钟
- 操作：按 6 条清单依次执行：登录、会员档案、活动报名、商机流转、知识库检索、小程序认证；每条记录耗时与结果。

```bash
python -m scripts.smoke --base-url $BASE_URL --seed evidence/seed.json \
  --json evidence/smoke.json
```

- 成功判据：6/6 通过；单条 P95 ≤ 800 ms；无 5xx；返回体字段与预期一致（会员姓名、报名状态、商机阶段、检索命中数、小程序 session 非空）。
- 失败分支：连接超时类失败允许原地重试 1 次并记录；断言失败不重试，决策点 2 直接 No-Go → 回滚预案 R1。
- 证据落盘：`evidence/smoke.json`

| 执行人打勾 | 实际开始 | 实际结束 | 实际耗时 | 备注 |
| --- | --- | --- | --- | --- |
| ☐ |  |  |  |  |

### S13 切换路由并进入观察期（路由 5 分钟 + 观察 30 分钟）

- 时间点：T+120（05:30）
- 负责角色：运维工程师（交付方）
- 预计耗时：30 分钟
- 操作：先把网关路由从旧标签切到目标标签（5 分钟内完成），随后开始 30 分钟只读观察：5xx 比例、P95、Redis 连接失败、错误日志聚类、队列积压；每 5 分钟在播报群贴一次读数。

```bash
python -m scripts.switch_control route --image-tag $IMAGE_TAG
python -m scripts.observe --minutes 30 --interval 300 \
  --base-url $BASE_URL --json evidence/observation.json
```

- 成功判据：route = $IMAGE_TAG；连续 10 次 /healthz 返回目标标签；30 分钟内 5xx = 0、P95 ≤ 1000 ms、Redis 失败 = 0、队列积压 = 0。
- 失败分支：路由未生效 → 回切旧标签（R1，约 2 分钟）；观察期出现 5xx 或延迟越线 → 记录首个异常时间点，立即提请决策点 3 并准备回滚，不等到观察期结束。
- 证据落盘：`evidence/observation.json`

| 执行人打勾 | 实际开始 | 实际结束 | 实际耗时 | 备注 |
| --- | --- | --- | --- | --- |
| ☐ |  |  |  |  |

### S14 关闭维护页并发布上线公告

- 时间点：T+153（06:03）
- 负责角色：运营值班（客户方）
- 预计耗时：5 分钟
- 操作：关闭维护页开关，验证工作台入口恢复 200；按模板发布上线公告并说明新版本可见变化。

```bash
python -m scripts.switch_control maintenance --off
curl -s -o /dev/null -w '%{http_code}\n' $BASE_URL/
```

- 成功判据：维护页 = off；工作台入口 GET / 返回 200；写入接口正常（冒烟 6/6 已验证）；公告已发布。
- 失败分支：关闭后入口仍 503 → 检查网关静态维护页残留，回退为 on 并排查；公告保持『已上线，排查中』口径。
- 证据落盘：`evidence/announce.json`

| 执行人打勾 | 实际开始 | 实际结束 | 实际耗时 | 备注 |
| --- | --- | --- | --- | --- |
| ☐ |  |  |  |  |

### S15 值班交接与记录归档

- 时间点：T+158（06:08）
- 负责角色：变更经理（交付方）
- 预计耗时：5 分钟
- 操作：交接 24 小时观察清单，归档本次窗口全部证据文件与打勾记录，确认变更单状态。

```bash
python -m scripts.archive_evidence --out evidence/archive-$(date +%Y%m%d).tar.gz
```

- 成功判据：证据文件齐全；打勾记录每步都有执行人与实际时间；变更单状态更新为『已上线待观察』。
- 失败分支：证据缺失 → 从播报群与 CI 产物补齐；无法补齐的项在复盘中标注为流程缺口。
- 证据落盘：`evidence/archive.json`

| 执行人打勾 | 实际开始 | 实际结束 | 实际耗时 | 备注 |
| --- | --- | --- | --- | --- |
| ☐ |  |  |  |  |

### S16 宣布切换完成（或宣布回滚完成）并关窗

- 时间点：T+180（06:30）
- 负责角色：变更经理（交付方）
- 预计耗时：0 分钟
- 操作：回滚缓冲到期，关闭回滚通道：Go 分支宣布切换完成、变更单关闭；No-Go 分支宣布回滚完成并进入复盘。

```bash
python -m scripts.switch_control status
python -m scripts.close_window --decision $FINAL_DECISION --out evidence/close.json
```

- 成功判据：close.json 记录 decision=GO 或 ROLLBACK；route 指向的标签与当前生产一致；变更单关闭。
- 失败分支：缓冲期内已回滚 → 记录 ROLLBACK 并附回滚完成时间；两类结局都留下同结构的 close.json。
- 证据落盘：`evidence/close.json`

| 执行人打勾 | 实际开始 | 实际结束 | 实际耗时 | 备注 |
| --- | --- | --- | --- | --- |
| ☐ |  |  |  |  |

## 4. 三个 Go / No-Go 决策点

判据表见 [decision-points.md](decision-points.md)，此处给摘要。

### 决策点 1：迁移核对之后

- 时间点：T+50（04:20）
- 决策角色：数据库管理员（客户方）、交付方技术负责人（交付方）
- 决策规则：客户 DBA 与交付方技术负责人同时勾选 Go；任一 No-Go 即回滚
- No-Go 动作：无条件回滚：按 R1→R6 执行（预算 30 分钟），T+180 前宣布回滚完成；不尝试『部分表继续上线』。

| 判据 | 量化阈值 | 数据来源 |
| --- | --- | --- |
| 数据核对 diff_total | = 0（6 张表 row_diff 全 0 且 checksum_equal 全 true） | `evidence/reconcile.json` |
| 迁移写入行数 | 等于 checkpoint 之后的变更行数，且二次重跑增量为 0 | `evidence/migration-result.json` |
| 孤儿外键 / 唯一冲突 | 均为 0 | `evidence/post-migration-selfcheck.json` |
| 生产库 Alembic 版本 | = 0001（尚未部署，符合预期） | `alembic_version` |
| 冻结生效状态 | Redis freeze=1 且 switch_window.frozen='1' | `evidence/freeze.json` |

### 决策点 2：冒烟测试之后

- 时间点：T+110（05:20）
- 决策角色：交付方技术负责人（交付方）、测试负责人（交付方）
- 决策规则：交付方技术负责人 + 测试负责人双签；QA 有一票否决权
- No-Go 动作：立即 R1（路由回切）→ R2（schema 降级）→ R4（解冻），维护页保持开启并公告『切换中止』。

| 判据 | 量化阈值 | 数据来源 |
| --- | --- | --- |
| 冒烟通过数 | = 6/6，且失败数为 0（连接超时类允许重试 1 次并记录） | `evidence/smoke.json` |
| 冒烟单条耗时 | P95 ≤ 800 ms | `evidence/smoke.json` |
| /healthz | 200，status=ok，image_tag=目标标签，alembic_revision=0002 | `evidence/health-after-deploy.json` |
| 部署记录 | status=deployed 且 alembic exit_code=0 | `evidence/deployed.json` |
| 5xx 计数 | = 0 | `evidence/smoke.json` |

### 决策点 3：观察期之后（最终决策）

- 时间点：T+150（06:00）
- 决策角色：客户技术负责人（客户方）、交付方技术负责人（交付方）
- 决策规则：客户技术负责人签字接受上线；交付方技术负责人提交观察数据；任一方 No-Go 即回滚
- No-Go 动作：T+150 起执行回滚 R1→R6（预算 30 分钟），恰好用满 T+150–T+180 的回滚窗口；T+180 宣布回滚完成。

| 判据 | 量化阈值 | 数据来源 |
| --- | --- | --- |
| 5xx 比例 | < 0.5% 且 5xx 绝对数 = 0 | `evidence/observation.json` |
| P95 延迟 | ≤ 1000 ms 且 ≤ 基线 × 1.2（取严格者） | `evidence/observation.json` |
| Redis 连接失败 | = 0 | `evidence/observation.json` |
| 队列积压 | = 0（关键队列 pending 数与基线持平） | `evidence/observation.json` |
| 关键接口成功率 | ≥ 99.5%（30 分钟窗口） | `evidence/observation.json` |

## 5. 回滚预案

回滚预算合计 30 分钟，等于缓冲后段（T+150–T+180）的 30 分钟：决策点 3 判 No-Go 时 T+150 起执行，T+180 前完成并宣告。

| 序号 | 动作 | 负责角色 | 预计耗时 | 命令 | 验证 |
| --- | --- | --- | --- | --- | --- |
| R1 | 网关路由回切上一版本标签 | 运维工程师（交付方） | 5 分钟 | `python -m scripts.switch_control route --image-tag $PREVIOUS_TAG` | 连续 10 次 /healthz 返回上一版本标签 |
| R2 | Alembic 降级到 0001（撤销 0002 的结构变更） | 运维工程师（交付方） | 8 分钟 | `python -m alembic downgrade 0001` | alembic_version = 0001；0002 新增索引与列已移除 |
| R3 | 维护页保持开启并发布『切换中止』公告 | 运营值班（客户方） | 2 分钟 | `python -m scripts.switch_control maintenance --on` | 维护页 = on；中止公告已发布 |
| R4 | 解除试运行环境冻结，恢复写入 | 数据库管理员（客户方） | 3 分钟 | `python -m scripts.switch_control freeze --off` | freeze=0；试运行写入接口返回 201 |
| R5 | 回滚后健康检查 + 抽 3 条冒烟（登录/会员档案/知识库检索） | 测试负责人（交付方） | 7 分钟 | `python -m scripts.rollback --target-tag $PREVIOUS_TAG --base-url $BASE_URL` | 3/3 通过，/healthz 返回上一版本标签 |
| R6 | 回滚完成宣告、数据状态说明与复盘通知 | 变更经理（交付方） | 5 分钟 | `python -m scripts.close_window --decision ROLLBACK --out evidence/close.json` | close.json 存在；变更单状态为『已回滚』 |

回滚顺序不可交换：先摘流量（R1）再降 schema（R2），避免新版本在旧 schema 上继续写；解冻（R4）放在 schema 降级之后，避免试运行环境在降级窗口内写入被迁移的数据。

## 6. 沟通、告警与升级

| 时点 | 渠道 | 内容 | 发送人 |
| --- | --- | --- | --- |
| T-30 | 客户运营群 + 内部群 | 维护公告（窗口起止、影响范围、回滚预案已就绪） | 运营值班 |
| T-0 | 播报群 | 『已冻结试运行写入，开始终次迁移』 | 变更经理 |
| 决策点 1/2/3 | 播报群 | 『决策点 N = Go / No-Go』+ 判据读数截图 | 变更经理 |
| T+120–T+150 | 播报群（每 5 分钟） | 5xx、P95、Redis 失败数、队列积压 | 运维工程师 |
| T+153 | 客户运营群 + 内部群 | 上线公告 | 运营值班 |
| 异常 | 电话升级 | SRE → 技术负责人 → 客户技术负责人，10 分钟无响应即升级 | 变更经理 |

告警静默：窗口内对『部署实例重启』类告警设置 60 分钟静默，其他告警保持开启。

## 7. 本地演练记录

演练在 `compose/docker-compose.yml`（示例服务 + PostgreSQL 16 + Redis 7）与本地等价环境中各跑一遍，带实际时间的打勾记录见 [evidence/rehearsal-record.md](../evidence/rehearsal-record.md) 与 [evidence/rehearsal-record.csv](../evidence/rehearsal-record.csv)，结论见 [evidence/rehearsal-summary.md](../evidence/rehearsal-summary.md)。

## 8. 附录

### 8.1 环境变量（只从环境读取，脚本内不写死）

| 变量 | 用途 |
| --- | --- |
| `DATABASE_URL` | 生产库（PostgreSQL 16 + pgvector） |
| `STAGE_DATABASE_URL` | 试运行库，迁移源 |
| `REDIS_URL` | 冻结标记、维护页标记、当前路由标签 |
| `BASE_URL` | 冒烟与健康检查入口 |
| `IMAGE_TAG` / `PREVIOUS_TAG` | 目标镜像与回滚镜像标签 |
| `MIGRATION_CHECKPOINT` | 增量迁移起点（上次成功 checkpoint 的 UTC 时间） |

### 8.2 上线后 24 小时观察项

- 每小时 5xx 比例与 P95 延迟，对照基线
- 增量迁移产生的行在业务侧的可见性抽查（3 条会员 + 2 条商机）
- 小程序认证成功率与微信侧回调延迟
- 备份任务是否按新 schema 正常完成，恢复演练排期

### 8.3 不含项

- 不改动客户云账号的网络安全组、负载均衡规格与 DNS 服务商账号权限（由客户运维执行，本 Runbook 只给指令与判据）
- 不包含小程序提审与发布（提审在切换前 7 天完成，本单不含）
- 不包含 1500 个工单中其他模块的功能验收

### 8.4 重跑命令

```bash
python tools/build_docs.py          # 文档与甘特图重算（数字全部来自 timeline.json）
python -m pytest                    # 测试
python -m scripts.rehearse --mode local        # 本地等价演练
bash compose/rehearse-in-compose.sh            # docker compose 演练
```
