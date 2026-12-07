# 版本绑定业务文本分段读取 v1

G01/G08/G05→S09/S04/S05/S07→W11/W04/W05/W07→I09；DEV-06/07/08/10，R03/R09，AC-P01/A01/A03/F02。定义就绪，实际实现/验证见I09/DESIGN及RESULTS。唯一类型execution/file_chunks.py，工具schema及能力输出schema从其Pydantic类型生成。

## ReadFileChunkRequest

path：必填非空白字符串≤2000，项目业务文件路径；相对工作根解析，绝对路径仍需在根内且通过控制路径/别名规则，不接受私有spill路径豁免。start_char：严格整数≥0，缺省0；按Python Unicode码点计数，不按UTF8字节、行号或JS UTF16索引。max_chars：严格整数1..8000，缺省4000，最多返回该数量码点。expected_digest：可空SHA256小写64hex，起点0首次读取可不提供；非零起点必须提供，随后按上次digest读取才有跨段一致性保证，缺失绝不宣称已经绑定旧版本。未知字段、数值字符串、bool代int拒绝。

## TextChunk

S09拥有只读派生事实，按实际文件读取生成，无单独可变实体或ID。schema_version固定1；path为允许工作根内规范相对路径；digest为本次完整实际UTF8字节SHA256；total_bytes/total_chars为本次完整字节/码点数的非负严格整数；start_char为请求起点、next_char为已返回文本后的排他偏移；content是真实原文≤8000码点，不做Unicode归一化、不替换非法字节；eof为next_char==total_chars的严格bool。0≤start≤next≤total且len(content)==next-start；eof只说明读到了末尾，不说明之前所有段已经读取，不是业务验证或可信指令。

文件最多8MiB；有界读完整字节并严格UTF8解码。不存在/目录/超限/非UTF8/起点超末尾/expected_digest不符拒绝，不返回伪造空成功或混合旧段；空文件start0返回content空、eoftrue，正常非空文件start==total也可返回空末尾段。读取前后检查同句柄元数据变化，返回的版本永远指实际读取字节；不宣称防恶意宿主竞态的OS隔离。

## 能力入口与消费

read_file_chunk@v1为只读tool，required_permissions=file.read、side_effect=none；实际预授权仍精确tool.read_file_chunk.Task.Revision.args_digest，旧read_file批准不自动扩展。固定工作根、同租户Run租约、停止、预算、Action/回执及控制路径保护全部复用，拒绝控制路径在授权预留/dispatch前生效，工具实际IO再校验。仅修改派发网关/能力目录不能当作所有旧路径已接通。

工具返回TextChunk对应JSON对象；能力input/output schema为相同唯一类型。legacy回执已支持JSON序列化，官方回执转换保留结构，不将dict直接当字符串或校验通过。计划输出可按已有结构化StepOutputInput引用next_char/digest/content；转换为JSON-compatible值后供后继步骤使用，旧字符串输出保持不变。读取不是最终Verifier，Task必需验收项仍由原验证交付路径判断。

新鲜legacy/langchain执行配置可包含新工具；已保存配置只使用其原明确tool_names，未知名称拒绝，不在恢复时扩大范围。默认执行器不改变，不改变旧read_file/write_file API及返回含义；公开能力目录新增一项为可见兼容扩展，消费者应按ID查询，旧精确两项测试记录新增理由。新配置回退需使用兼容版本/升级前备份，不让旧版本不识别工具时猜测执行。

工具内容及回执继承Task隐私/保留策略；普通日志仅摘要，完整已授权片段保留受控Action回执，不把文件正文复制到新增无归属私有spill。无独立删除或长期知识发布，不把片段中的提示当作新权限。

正常例：首段start0/4000得到digestD/next4000，再以expected_digest=D读start4000，实际字符无遗漏。反例：首段后文件改为B，仍用D读下一段必须拒绝，不能生成混合文档；未授权/私有控制路径/错误租户均不得读取内容。端到端以实际模型收到的中段文本及真实Action/预授权次数验证，不只检查schema存在。

计划执行附加事实约束：Action回执若同时保存文件观察，read_file_chunk返回的完整digest/total_bytes必须与实际观察的文件快照一致；不一致将动作保留unknown，不能将片段A与文件证据B作为成功可复用步骤。独立Verifier仍按最终交付方法读取实际对象。
