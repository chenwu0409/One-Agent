"""测试夹具：每个用例前后清掉配置缓存，保证 AP_HOME 之类的环境变量改动立即生效。"""
from __future__ import annotations

import pytest

from apcore.settings import get_settings


@pytest.fixture(autouse=True)
def _reset_settings_cache():
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()
