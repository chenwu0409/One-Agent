# CODE01 同计划零模型接续

2026-12-04，DEV-ROOT1.12/EXEC-ORDER1.1，G01/G03/G05/G06/G08、B04原CODE01。原真实报告B04-LIVE-CODE-CASES保持不变。该例未派发是评测白名单缺read_file_chunk，计划本身已合法且能力仅为有界分片读取/整文件读取/写入。用户已授权本地合成项目任务开发和验证，本接续补显式工具授权，不扩大可写对象或添加模型调用。
从原报告精确定位同Task/Revision/Plan，原Plan所有输入/content字节不改；源码SHA与原报告完全一致，否则拒绝。工作区原文件前摘要不变；派发前Plan最多8步、仅读允许fixture路径，写仅login.html/tests/login.json。新grant最多8个本地工具调用，scope read_file/read_file_chunk/write_file，配合原项目文件守卫。独立检查grant最多1次，原品牌SHA/回归文件路径不改，固定runner SHA55274fd59cb3fb9a083ff38042dcb29661a0acb53f927df30a30646e8abe2007。
执行结束创建真实CodeCheckJob，实际Chromium读取样式并执行交付tests/login.json两个观测、保留PNG。核对unrelated.html/brand.json不变、仅目标与测试有差异，Job/Delivery指向实际版本。无provider请求，累计192047/500000保持不变；原失败/未执行事实保留，旧协议不回写。不得代用户接受；不以此单例证明统计稳定性。一次接续报告存在则只对账不重跑。
