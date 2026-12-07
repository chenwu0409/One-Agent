"""Actual OS file handle behavior, without a model or shell execution."""
from concurrent.futures import ThreadPoolExecutor
import hashlib,os
import pytest
from apcore.execution.conditional_writes import write_condition,write_if_guarded,WriteVersionConflict


def digest(raw):return hashlib.sha256(raw).hexdigest()


def test_unmanaged_write_keeps_legacy_no_condition_behavior(tmp_path):
    path=tmp_path/'target.txt';path.write_bytes(b'original')
    assert write_if_guarded(path,b'new') is False and path.read_bytes()==b'original'


@pytest.mark.skipif(os.name!='nt',reason='First protected native writer uses Windows share enforcement')
def test_matched_version_writes_and_changed_version_does_not_truncate(tmp_path):
    path=tmp_path/'target.txt';path.write_bytes(b'original')
    with write_condition((str(path),digest(b'original'))):assert write_if_guarded(path,b'new actual content')
    with write_condition((str(path),digest(b'original'))):
        with pytest.raises(WriteVersionConflict):write_if_guarded(path,b'must not replace')
    assert path.read_bytes()==b'new actual content'


@pytest.mark.skipif(os.name!='nt',reason='Actual Windows sharing semantics')
def test_two_actual_writers_on_one_preimage_cannot_both_succeed(tmp_path):
    path=tmp_path/'target.txt';path.write_bytes(b'original')
    def worker(content):
        try:
            with write_condition((str(path),digest(b'original'))):write_if_guarded(path,content)
            return True
        except WriteVersionConflict:return False
    with ThreadPoolExecutor(max_workers=2) as pool:result=list(pool.map(worker,[b'first result',b'second result']))
    assert result.count(True)==1 and path.read_bytes() in {b'first result',b'second result'}


@pytest.mark.skipif(os.name!='nt',reason='Actual Windows sharing semantics')
def test_external_writable_handle_and_hardlink_prevent_protected_write(tmp_path):
    path=tmp_path/'target.txt';path.write_bytes(b'original')
    with path.open('r+b'):
        with write_condition((str(path),digest(b'original'))):
            with pytest.raises(WriteVersionConflict):write_if_guarded(path,b'overwrite')
    other=tmp_path/'other.txt';os.link(path,other)
    with write_condition((str(path),digest(b'original'))):
        with pytest.raises(WriteVersionConflict):write_if_guarded(path,b'overwrite')
    assert path.read_bytes()==other.read_bytes()==b'original'


def test_unsupported_platform_refuses_protected_write_instead_of_falling_back(tmp_path,monkeypatch):
    from apcore.execution import conditional_writes
    path=tmp_path/'target.txt';path.write_bytes(b'original')
    monkeypatch.setattr(conditional_writes,'_WINDOWS_PROTECTION_AVAILABLE',False)
    with write_condition((str(path),digest(b'original'))):
        with pytest.raises(WriteVersionConflict,match='unavailable'):write_if_guarded(path,b'overwrite')
    assert path.read_bytes()==b'original'
