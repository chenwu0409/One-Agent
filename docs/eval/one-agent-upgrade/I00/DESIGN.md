# I00 开工与契约

授权：2026-11-30 用户明确要求按已认可方案开始实施。允许本地开发与隔离测试；不调用付费真实模型，不部署或执行真实业务外写。

读取基线：DEV-ROOT 1.1、TARGET-MAP 1.1、IMPLEMENTATION 0.3、DOMAIN-TERMS 1.1、CONTRACT-RULES 1.1、ACCEPTANCE 1.1、TECH-CONSTRAINTS 1.2；HEAD cd79955。入口和源文档均为本会话未提交文件。已有 graph/runstate/service/webui 与两份测试差异保留，属于历史 B1a-01 候选，不在 I00 扩写。

映射：G01–G08 → 全部 S → W00/W14 → I00/M0。正常例：清单引用正确版本，检查返回无错误。失败例：源文件修订变化未更新入口，检查必须报告该 ID，不能继续宣称文档一致。

实现范围：scripts/check_development_docs.py 为独立标准库检查器；不导入产品、不接触 AP_HOME。接口 check(root: Path) → list[str]，空数组表示本次静态检查未发现问题，非空每项为可定位错误；CLI 退出 0/1。检查清单必备 ID、重复、文件越界或缺失、头部 ID/修订、现行文档内本地 Markdown 链接、现行文件不可标 superseded。版本正确不表示规范已理解或已批准。

评测样本：docs/eval/one-agent-upgrade/I00/cases.json。顶层 schema_version=1，cases 数组；每项 id 唯一、kind 为 code/data/research、mode 为 normal/adversarial、goals 为 G 编号数组、request 为原话、fixture 为受控材料描述、expected 为逐项可判断预期。样本是待执行协议，不是成功记录。每类两正常两反例。质量门槛为各样本 required 预期全部满足；其他质量、成本和人工指标实际测量后报告，不补零。

消费者：开发者／后续 CI 调用检查器；I01–I10 评测适配器消费样本。无数据库、对外 API 或迁移影响。测试通过临时仓库副本篡改版本、链接和 ID 验证检测能力。独立复核与真实任务执行仍待完成。
