"""附件缩略图：大图也要有（所有者 2026-12-15 实测反馈的补修）。

所有者原话：「发图片仍然不显示缩略图」。查实的结果：

- 主人发的是手机照片（4 MB 上下）；
- 取缩略图的入口原先对**超过 2 MB 的图直接回"图片太大，摆不了缩略图"**；
- 界面上取不到就一声不吭，于是只留下一个文件牌——**看不出是图**。

这一组守住两件事：

1. **大图缩了再回**（不再因体积被拒）；
2. **缩不了要说清为什么**（界面把原因显示出来，不静默）。
"""
from __future__ import annotations

import base64

import pytest

from apcore import contract, projects
from apcore.service import ServiceError
from apcore.tenancy import Identity
from apcore.workbench import file_api


@pytest.fixture()
def image_project(tmp_path, monkeypatch):
    from apcore.settings import get_settings

    monkeypatch.setenv("AP_HOME", str(tmp_path / "agent-home"))
    get_settings.cache_clear()
    folder = tmp_path / "my-project"
    (folder / "附件").mkdir(parents=True)
    project = projects.create_project(name="我的项目", root=str(folder), owner="alice")
    alice = Identity(tenant_id="default", principal="alice",
                     scopes=frozenset((contract.SCOPE_READ, contract.SCOPE_RUN)), local=True)
    yield project, folder, alice
    get_settings.cache_clear()


def _write_photo(path, size=(3000, 2200)):
    """写一张"手机照片"大小的图（噪声图，编码后好几 MB）。"""
    from PIL import Image

    image = Image.new("RGB", size)
    pixels = image.load()
    for y in range(0, size[1], 7):
        for x in range(0, size[0], 7):
            pixels[x, y] = ((x * 7 + y * 13) % 256, (x * 3) % 256, (y * 5) % 256)
    image.save(path, format="JPEG", quality=95)
    return path


def test_a_big_photo_still_gets_a_thumbnail(image_project):
    """4 MB 的手机照片：**缩了再回**，不再被"太大"挡在门外。"""
    project, folder, alice = image_project
    target = folder / "附件" / "微信图片.jpg"
    _write_photo(target)
    assert target.stat().st_size > file_api.MAX_IMAGE_BYTES, "这张图得够大才测得到缩图这条"

    preview = file_api.preview_image(project.id, "附件/微信图片.jpg", alice)

    assert preview.data_url.startswith("data:image/")
    assert len(preview.data_url) < target.stat().st_size, "缩略图应当比原图小"
    # 缩出来的图最长边不超过上限（主人看到的是"小图"，点开看大图也是这一张）。
    payload = base64.b64decode(preview.data_url.split(",", 1)[1])
    from io import BytesIO

    from PIL import Image

    with Image.open(BytesIO(payload)) as image:
        assert max(image.size) <= file_api.MAX_THUMB_SIDE


def test_a_small_image_still_gets_its_thumbnail(image_project):
    """小图照旧能取到（别把这条路改坏了）。"""
    project, folder, alice = image_project
    target = folder / "附件" / "小图.png"
    from PIL import Image

    Image.new("RGB", (120, 90), (10, 120, 200)).save(target, format="PNG")

    preview = file_api.preview_image(project.id, "附件/小图.png", alice)

    assert preview.data_url.startswith("data:image/")
    assert preview.size_bytes == target.stat().st_size


def test_a_broken_image_says_why_instead_of_saying_nothing(image_project):
    """不是图片／坏文件：说清原因（界面照着显示），别静默。"""
    project, folder, alice = image_project
    broken = folder / "附件" / "坏图.jpg"
    broken.write_bytes(b"not an image at all")

    with pytest.raises(ServiceError) as exc:
        file_api.preview_image(project.id, "附件/坏图.jpg", alice)

    assert exc.value.code == contract.ERROR_INVALID
    assert "缩略图" in str(exc.value) or "读不出来" in str(exc.value)
