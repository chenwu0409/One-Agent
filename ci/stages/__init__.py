"""流水线各个阶段。

每个阶段一个文件，自己负责自己的判定口径与报告。
"""

from __future__ import annotations

__all__ = [
    "doc_registry",
    "dast",
    "privacy_scan",
    "sast",
    "secret_scan",
    "unit_tests",
]
