# StepSeal SQLite

**让本地 Agent 中断后继续执行，而不是重复提交已经完成的数据库操作。**

[English](README.md) · [API 参考](docs/API.md) · [贡献指南](CONTRIBUTING.md) · [安全说明](SECURITY.md)

这是一个独立的轻量 Python 库，面向受信宿主中的顺序任务。利用 SQLite 保留任务游标、尝试次数以及提交回执。本地业务 SQL 与回执使用同一事务，不依赖云服务、常驻模型或任何第三方运行时包。

> 当前为 MIT 许可下的 beta 候选版 `0.1.0b1`（计划 GitHub 预发布标签 `v0.1.0-beta.1`），并非生产就绪版本。先前的独立审查发现了实质性问题，第二次独立审查未完成。本次候选保留上一开发预览版的实现与测试，仅更新版本与发布文档。Beta 测试提交 [e797704](https://github.com/sbtook/stepseal-sqlite/commit/e797704b19c76b9030de7bb9fee9366535820563) 的 GitHub Actions [第 52553848679 次运行](https://github.com/sbtook/stepseal-sqlite/actions/runs/52553848679) 已全部通过 12 个矩阵任务，原取消的 macOS/Python 3.11 任务已补跑成功。独立审查认可该固定提交的源码及 CI 证据。详见[实际测试](#实际测试)。目前尚未发布，仍须另行作出发布决定。

## 3 分钟快速体验

本地源代码目录中使用 Python 3.10+，建议先创建并激活虚拟环境，再执行：

```sh
python -m pip install .
python examples/local_workflow.py
python -m unittest discover -s tests -v
```

预发布安装包正式发布后，可从 [Releases 页面](https://github.com/sbtook/stepseal-sqlite/releases) 下载 `stepseal_sqlite-0.1.0b1-py3-none-any.whl`，本地执行 `python -m pip install ./stepseal_sqlite-0.1.0b1-py3-none-any.whl`。发布前请从源码安装。

示例用临时数据库执行三个虚构任务，中途重新打开检查点，最后打印三条已提交的记录，不需要账号、密钥或网络服务。

## 核心流程

```mermaid
flowchart LR
    H[受信宿主] --> C[Checkpoints]
    C --> Q[按序领取步骤与预算]
    C --> T[同一SQLite事务]
    T --> E[本地业务变更]
    T --> R[回执和任务进度]
    Q --> D[(SQLite)]
    E --> D
    R --> D
```

| 接口 | 用途 |
|---|---|
| `create` | 持久保存任务和步骤，同 ID 不同内容拒绝 |
| `next_step` | 只取第一个未完成的步骤 |
| `claim` | 宿主预先生成并保存令牌，原子领取尝试，记录 UTC 日预算 |
| `commit_local` | 通过预授权业务表的 LocalSQL 结构化接口，同事务提交变更和回执；每次领取最多执行一次回调 |
| `receipt` | 读取真实提交回执，running 视为未知 |
| `recover_local` | 宿主确认原 worker 退出且提供启动前已保存令牌后，可恢复已知本地任务；再领取必须新令牌 |

完整可复制的 API 示例见[英文首页](README.md#a-minimal-api-example)或 [API 文档](docs/API.md)。

## 实际测试

上一开发预览版在 Windows CPython 3.12.7、SQLite 3.45.3 环境下，源代码及独立安装环境各通过 37 项测试。当前 beta 候选版在 Windows CPython 3.13.9、SQLite 3.51.0 环境下，源代码及独立安装环境同样各通过 37 项测试。另在隔离 Linux CPython 3.12.16、SQLite 3.55.0 环境独立复验：源码 37/37，离线构建的 wheel 在全新虚拟环境安装后 37/37，示例在重开数据库后保留三条不同的记录。包括 8 线程竞争只领取一次、真实子进程在提交前退出的回滚、提交后退出的回执恢复、领取后回执丢失的恢复、约束回滚后捕获异常继续执行的拒绝、日预算、截止时间、旧令牌拒绝。上一开发预览版 GitHub Actions [第 52465708051 次运行](https://github.com/sbtook/stepseal-sqlite/actions/runs/52465708051) 验证了提交 `75812e3f8f92adb8604fc996ca844bef36b85225`：Ubuntu、Windows、macOS 与 Python 3.10、3.11、3.12、3.13 的 12 个矩阵任务全部成功，均通过安装、回归测试及示例运行。

Beta 测试提交 `e797704b19c76b9030de7bb9fee9366535820563` 的 [CI 52553848679](https://github.com/sbtook/stepseal-sqlite/actions/runs/52553848679) 在第 4 次尝试中达到最终 12/12 成功：只补跑了先前取消的 macOS/Python 3.11 任务，其他 11 项沿用已成功的结果。独立审查结论仅认可该固定提交的源码和 CI 证据，不涉及此后的文档修订或发布决定。以上结果仅对应各自固定提交、测试环境与合成数据，并不代表生产就绪。

## 安全与适用边界

仅支持受信宿主预建并明确授权的普通业务表。回调不再接触裸 SQLite 连接，只能调用结构化 LocalSQL 的 select/insert/update/delete；禁任意 SQL/DDL、回调内事务控制、触发器与外键业务表。SQL 操作失败会毒化整个回调，即使捕获异常也不能继续写入。禁止执行模型生成的任意 Python、不支持外部文件、网络或其他连接。此边界针对受信宿主防误用，并非恶意 Python 沙箱。旧 worker 必须由宿主实际确认退出；超时不能作为恢复依据。无外部 API 的 exactly-once 保证，无身份认证、权限、加密、资源管理、模型或语义判断系统。数据库属于一个信任边界，不能直接交给未授权参与者。next_step 返回 None 可能已完成、失败或等待恢复，应用应读取 workflow_status/receipt。时钟回退失败关闭；正常观察到的最大时间在可处理的事务回滚与重开后仍持久化。时钟源不可用会抛 ClockUnavailable；若时钟下限持久化失败，当前实例暂停写入，须宿主依据自己保留的可信时间下限执行明确核对。崩溃无法重建未观察时间或证明未成功持久化的时间。前序已完成回执缺失或不一致则阻止后续领取与回调，须从可信备份或应用记录核对，禁止伪造回执。回执锁争用返回未知，绝非未提交证明。使用新数据库（上一未发布候选 schema 不兼容）；未验证跨设备分布式及长期升级兼容性。

本项目采用 [MIT 许可证](LICENSE)，版权归属 sbtook（2026）。仓库名称与包名不代表已取得注册或商标权；暂不承诺生产支持或长期兼容性。详见[项目来源](PROVENANCE.md)与[安全说明](SECURITY.md)。
