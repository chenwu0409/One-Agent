"""One Agent 的持续集成流水线。

同一套检查在两个地方跑，靠一个开关切换：

- 本地（默认）：开发者在自己的机器上跑，跑的就是 PR 门禁要跑的那几项。
- GitHub Actions：远端跑，同样的检查、同样的判定口径。

开关是环境变量 ``CI_MODE``（别名 ``ONE_AGENT_CI_MODE``），取值 ``local`` 或
``github``；不设就是 ``local``。

流水线由若干个阶段组成，每个阶段独立判定通过与否，结论汇总在一处。
"""

from __future__ import annotations

__all__ = ["__version__"]

__version__ = "1.0"
