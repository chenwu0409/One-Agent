# ci/ — 持续集成流水线

这一包是门禁流水线：跑哪几项、每项怎么判定、跑在哪（本地还是托管运行器），
以及推送前那道本机门禁。

**完整口径看 [持续集成流水线契约](../docs/contracts/ci-pipeline.md)。**
这一页只放"怎么用"。

```bash
# 本机跑全流程（默认）
python scripts/ci.py

# 切到托管运行器口径
CI_MODE=github python scripts/ci.py

# 只跑某几个阶段
python scripts/ci.py --stage sast --stage dast

# 列阶段
python scripts/ci.py --list-stages
```

## 推送前的本机门禁

真正拦得住的是这一层：每次 `git push` 之前先扫一遍这次要带上去的东西，
有密钥或个人隐私就推不出去。

```bash
# 装上 pre-push 钩子（装一次，以后每次推送自动拦）
python scripts/gate.py install-hook

# 手动跑一次
python scripts/gate.py push

# 克隆远端仓库独立审计（回答"GitHub 上那个仓库里到底有没有密钥"）
python scripts/gate.py audit-remote --url https://github.com/<账号>/<仓库>
```

要绕过去只有 `git push --no-verify`——那一次要有人在旁边看着，事后补一次
远端审计。

托管侧的流水线**由所有者下指令触发**，不自动跑：

```bash
# 跑一个
gh workflow run ci.yml -f refs="pr/12"

# 一次跑一批
gh workflow run ci.yml -f refs="pr/12,pr/13,pr/14"
```

## 开关

| 环境变量 | 取值 | 含义 |
|---|---|---|
| `CI_MODE`（别名 `ONE_AGENT_CI_MODE`） | `local`（默认） | 在本机跑；跑不动的阶段记为跳过 |
| | `github` | 按托管运行器口径跑；跑不动的阶段记为失败 |

命令行 `--mode` 优先于环境变量。

托管侧还有一个仓库变量 `CI_RUNNER`（不设＝GitHub 官方机器，`self-hosted`＝
仓库自己登记的机器），它决定的是"在哪台机器上跑"，跟上面的开关是两回事——
详见[契约第 2.1 节](../docs/contracts/ci-pipeline.md)。

## 目录

| 文件 | 是什么 |
|---|---|
| `config.py` | 开关的定义与解析 |
| `runner.py` | 阶段执行、结论汇总、退出码、作业摘要 |
| `gate.py` | 本地门禁的核心（推送区间扫描、工作区扫描、远端审计） |
| `stages/doc_registry.py` | 开发文档清单检查 |
| `stages/secret_scan.py` | 密钥扫描（工作区 + 全部历史） |
| `stages/privacy_scan.py` | 个人隐私扫描（工作区 + 全部历史） |
| `stages/sast.py` | 静态安全扫描（Bandit，基线 + 新增） |
| `stages/unit_tests.py` | 回归测试（门禁组） |
| `stages/dast.py` | 动态安全扫描（真服务 + 认证/越权探针） |

## 加一条新检查

1. 在 `ci/stages/` 新建一个文件，继承 `ci.runner.Stage`，实现 `run(config)`，
   返回 `StageResult`（`pass` / `fail` / `skip`）。
2. 在 `ci/runner.py` 的 `build_stages()` 里按顺序挂上。
3. 在 `docs/contracts/ci-pipeline.md` 的第 3 节补一行，说明它挡什么、怎么判定。
4. 跑一次 `python scripts/ci.py --stage <新阶段名>`。

阶段自己抛异常也算这一阶段失败，不需要额外处理；"跑不动"要显式返回 `skip`。
