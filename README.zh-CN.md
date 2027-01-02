# StepSeal SQLite

**Python 任务中断后继续执行，不重复提交已经完成的 SQLite 操作。**

[English](README.md) · [API 参考](docs/API.md) · [测试记录](docs/VALIDATION.md) · [MIT 许可证](LICENSE)

StepSeal 是一个轻量级本地任务检查点库，适用于顺序工作流、后台任务和 Agent 应用。它用 SQLite 记录步骤、领取状态及执行结果，让业务数据变更与执行回执在同一个事务中提交。程序重启后，可以知道哪些步骤已经完成，哪些还需要处理。

支持 Python 3.10 及以上。运行只需要标准库，无需模型调用、消息队列或额外服务。

## 什么时候用得上？

假设一个任务需要处理 A、B、C 三条记录。B 已写入数据库，程序却在返回成功之前中断。重启时，应该重新处理 B 吗？

StepSeal 会把本地操作和对应回执一同保存。重启后，宿主程序可以通过回执确认 B 已经提交，从 C 继续；如果结果仍不确定，就等待核对，而不是盲目重试。

- **按序续跑：** 数据库重新打开后，继续定位第一个未完成步骤。
- **本地事务提交：** 业务 SQL 和回执在同一个 SQLite 事务中完成。
- **中断后恢复：** 宿主确认原执行进程已退出后，使用原领取令牌核对任务状态。
- **限制尝试次数：** 持久记录单步上限、UTC 日领取预算及任务截止时间。

## 快速开始

克隆或下载仓库，建议新建虚拟环境，在源码目录运行：

```sh
python -m pip install .
python examples/local_workflow.py
```

如果系统使用 `python3`，将 `python` 替换即可。安装时使用 setuptools 和 wheel 构建，运行无第三方依赖。

[示例](examples/local_workflow.py) 在临时数据库中运行三步任务。处理前两条记录后，结束当前检查点对象，再重新打开继续执行，最后输出：

```text
Final application rows: [('record-a',), ('record-b',), ('record-c',)]
```

不需要账号或密钥，退出时会清理临时数据库。这个示例验证的是重开后继续执行，而非真实崩溃；实际进程中断由回归测试覆盖。

## 最小 API 用法

宿主先创建普通业务表并明确授权，然后通过 `Checkpoints` 处理任务：

| 接口 | 用途 |
| --- | --- |
| `create` | 保存任务 ID 及有序步骤 |
| `next_step` | 取出第一个未完成步骤 |
| `claim` | 使用宿主预先生成并保存的令牌原子领取步骤 |
| `commit_local` | 同一事务提交业务变更及对应回执 |
| `receipt` | 读取已提交结果，或返回待核对状态 |
| `recover_local` | 宿主确认旧进程已退出后，核对原领取结果 |

可直接运行的完整 Python 示例见[英文首页](README.md#a-minimal-api-example)。恢复前，宿主必须保存原令牌并独立确认原执行进程已退出，超时不能作为退出证明。恢复后再次领取需要新令牌并消耗新的尝试次数。`next_step()` 返回 `None` 可能表示完成、失败或等待恢复，需进一步读取 `workflow_status` 和 `receipt`。完整参数及返回状态见 [API 文档](docs/API.md)。

## 工作方式

```mermaid
flowchart LR
    H[宿主与执行进程] --> C[Checkpoints API]
    C --> W[有序步骤与领取令牌]
    C --> T[同一SQLite事务]
    T --> E[本地业务数据]
    T --> R[执行回执及任务进度]
    W --> D[(SQLite)]
    E --> D
    R --> D
    H -->|确认原进程退出及原令牌| C
```

受信任回调通过 `LocalSQL.select`、`insert`、`update` 和 `delete` 操作宿主明确授权的普通业务表，事务由 StepSeal 管理。SQL 操作失败会阻止本次回调继续写入。只有成功提交的本地事务才产生已提交回执；即使进程来不及返回结果就退出，也可以读取该回执而不重复写入。

## 实际测试

```sh
python -m unittest discover -s tests -v
```

回归覆盖真实子进程在提交前、提交后、领取后退出；8 线程竞争领取；旧令牌拒绝；约束回滚；时钟、截止时间、预算和回执一致性。全部使用合成数据。

| 验证 | 结果 |
| --- | --- |
| Beta 源码及独立 wheel 安装：Windows CPython 3.13.9 / SQLite 3.51.0 | 各 37/37 |
| Beta 源码及独立 wheel 安装：Linux CPython 3.12.16 / SQLite 3.55.0 | 各 37/37，示例通过 |
| Ubuntu、Windows、macOS × Python 3.10–3.13，[CI 52553848679](https://github.com/sbtook/stepseal-sqlite/actions/runs/52553848679) | 提交 [`e797704`](https://github.com/sbtook/stepseal-sqlite/commit/e797704b19c76b9030de7bb9fee9366535820563) 最终 12/12 |
| 同一跨平台矩阵，[CI 53252966536](https://github.com/sbtook/stepseal-sqlite/actions/runs/53252966536) | 提交 [`89b0497`](https://github.com/sbtook/stepseal-sqlite/commit/89b049731b1632538d465a558a12e2e4a202a403)（文档更新）12/12 |

当前包版本为 `0.1.0b1` Beta 候选版，从源码安装。尚未宣布 GitHub 预发布包或软件包索引发布。以上结果只对应明确测试的版本与环境，不代表生产环境验证。历次结果、独立审查范围及复现方法见[测试记录](docs/VALIDATION.md)。

## 适用边界

- 仅面向受信宿主内共享一个本地 SQLite 数据库的同步 Python 回调。回调中只能使用规定的结构化业务表操作，不能执行模型生成的任意代码、任意 SQL、DDL、外部 API、文件操作或其他数据库连接。不支持视图、虚表、触发器和外键业务表。
- 不是分布式任务框架或安全沙箱。SQLite 事务之外的外部动作不保证只执行一次。没有回执或结果未知，不能证明外部效果未发生。
- 进程退出核对、认证、权限、备份及时钟核对由宿主负责。时钟持久化失败或回执不一致时，应停下并使用可信记录核对，不能伪造回执或将超时认定为回滚。
- 数据库应保存在本地，避免未授权访问。JSON 结果最大 64 KiB。Beta schema 与旧的未发布候选不兼容，需要新数据库；尚未提供迁移及生产兼容承诺。

## 参与项目

如果你有一个难以从中断处恢复的本地任务，欢迎反馈实际场景，或者提交可独立复现的测试问题。主要代码在 [`src/stepseal_sqlite/`](src/stepseal_sqlite)，示例与测试分别在 [`examples/`](examples) 和 [`tests/`](tests)。后续优先完善恢复示例、包分发及兼容性测试，不以分布式能力为目标。

[贡献指南](CONTRIBUTING.md) · [版本记录](CHANGELOG.md) · [安全说明](SECURITY.md) · [源码说明](PROVENANCE.md) · [MIT 许可证](LICENSE)
