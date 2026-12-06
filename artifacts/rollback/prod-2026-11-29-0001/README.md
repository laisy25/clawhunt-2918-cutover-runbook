# 回滚包 prod-2026-11-29-0001

上一版本镜像 + 数据库备份 + 回滚顺序。窗口内任何决策点 No-Go 时按 `docs/runbook.md` 第 5 节的
R1 → R6 顺序执行；本目录只读，不得在窗口内修改。

- `manifest.json`：镜像摘要、Alembic 版本、备份文件名
- `images.txt`：上一版本与目标版本镜像摘要对照
- `backup.txt`：备份时间戳、大小、恢复演练记录
