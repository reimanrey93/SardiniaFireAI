import sys
from pathlib import Path

import pytest

from sardinia_fire.catalog import run_stage


def test_resume_verifies_inputs_and_output_content(tmp_path):
    calls = []

    def produce(path):
        calls.append(path)
        (path / "result.txt").write_text("complete")

    result = run_stage(tmp_path, "test", "abc", produce)
    assert run_stage(tmp_path, "test", "abc", produce, resume=True) == result
    assert len(calls) == 1
    with pytest.raises(FileExistsError):
        run_stage(tmp_path, "test", "abc", produce)
    with pytest.raises(ValueError, match="changed"):
        run_stage(tmp_path, "test", "new", produce, resume=True)
    (result / "result.txt").write_text("corrupt")
    with pytest.raises(ValueError, match="Corrupted"):
        run_stage(tmp_path, "test", "abc", produce, resume=True)


def test_failed_stage_not_published(tmp_path):
    def fail(path):
        (path / "partial").write_text("partial")
        raise RuntimeError("interruption")

    with pytest.raises(RuntimeError):
        run_stage(tmp_path, "test", "abc", fail)
    assert not (tmp_path / "test").exists()


@pytest.mark.parametrize("winerror,failures,expected_calls", [
    (32, 1, 2), (32, 9, 5), (5, 1, 2), (5, 9, 5), (None, 1, 1),
])
def test_atomic_publish_retries_only_bounded_windows_sharing_locks(
    tmp_path, monkeypatch, winerror, failures, expected_calls
):
    original = Path.rename
    calls = []
    monkeypatch.setattr("sardinia_fire.catalog.time.sleep", lambda _: None)

    def locked(source, target):
        calls.append(source)
        if len(calls) <= failures:
            error = PermissionError("test lock")
            error.winerror = winerror
            raise error
        return original(source, target)

    monkeypatch.setattr(Path, "rename", locked)
    def produce(path):
        (path / "result.txt").write_text("complete")

    if winerror in {5, 32} and failures == 1:
        result = run_stage(tmp_path, "stage", "signature", produce)
        assert (result / "result.txt").read_text() == "complete"
        assert (result / "manifest.json").exists()
    else:
        with pytest.raises(PermissionError):
            run_stage(tmp_path, "stage", "signature", produce)
        assert not (tmp_path / "stage").exists()
    assert len(calls) == expected_calls


def test_cleanup_failure_preserves_original_exception_and_staging(tmp_path, monkeypatch):
    def fail(path):
        (path / "partial").write_text("evidence")
        raise ValueError("original producer failure")

    def locked(path):
        error = PermissionError("locked cleanup")
        error.winerror = 32
        raise error

    monkeypatch.setattr("sardinia_fire.catalog.shutil.rmtree", locked)
    with pytest.raises(ValueError, match="original producer failure") as caught:
        run_stage(tmp_path, "stage", "signature", fail)
    assert "winerror=32" in caught.value.__notes__[0]
    assert not (tmp_path / "stage").exists()
    assert len(list(tmp_path.glob(".stage-*/partial"))) == 1


@pytest.mark.skipif(sys.platform != "win32", reason="Native Windows sharing semantics")
@pytest.mark.parametrize("release", [True, False])
@pytest.mark.parametrize("lock_child", [True, False])
def test_windows_directory_handle_blocks_publication(tmp_path, monkeypatch, release, lock_child):
    import ctypes
    from ctypes import wintypes

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateFileW.argtypes = [
        wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
        wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE,
    ]
    kernel.CreateFileW.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.CloseHandle.restype = wintypes.BOOL
    handles, waits = [], []

    def produce(path):
        (path / "result.txt").write_text("complete")
        locked_path = path / "child" if lock_child else path
        locked_path.mkdir(exist_ok=True)
        # FILE_SHARE_READ | FILE_SHARE_WRITE, deliberately no FILE_SHARE_DELETE.
        handle = kernel.CreateFileW(str(locked_path), 0x80000000, 3, None, 3, 0x02000000, None)
        if handle == ctypes.c_void_p(-1).value:
            raise ctypes.WinError(ctypes.get_last_error())
        handles.append(handle)

    def wait(seconds):
        waits.append(seconds)
        if release and handles:
            assert kernel.CloseHandle(handles.pop())

    monkeypatch.setattr("sardinia_fire.catalog.time.sleep", wait)
    try:
        if release:
            result = run_stage(tmp_path, "stage", "signature", produce)
            assert (result / "result.txt").read_text() == "complete"
            assert len(waits) == 1
        else:
            with pytest.raises(PermissionError) as caught:
                run_stage(tmp_path, "stage", "signature", produce)
            assert caught.value.winerror == (5 if lock_child else 32)
            assert len(waits) == 4
            assert "cleanup failed" in caught.value.__notes__[0]
            assert not (tmp_path / "stage").exists()
    finally:
        for handle in handles:
            assert kernel.CloseHandle(handle)


@pytest.mark.parametrize("winerror", [5, 32])
@pytest.mark.parametrize("persistent", [False, True])
def test_overwrite_windows_lock_preserves_published_result(
    tmp_path, monkeypatch, winerror, persistent
):
    import json

    def produce(path, content):
        (path / "result.txt").write_text(content)

    destination = run_stage(tmp_path, "stage", "old", lambda p: produce(p, "original"))
    original_rename = Path.rename
    attempts = []

    def locked(source, target):
        # Lock only publication of the replacement, allowing backup restoration.
        if source.name.startswith(".stage-") and source.name != ".stage-backup":
            attempts.append(source)
            if persistent or len(attempts) == 1:
                error = PermissionError("replacement publication locked")
                error.winerror = winerror
                raise error
        return original_rename(source, target)

    monkeypatch.setattr(Path, "rename", locked)
    monkeypatch.setattr("sardinia_fire.catalog.time.sleep", lambda _: None)
    if persistent:
        with pytest.raises(PermissionError, match="replacement publication locked"):
            run_stage(tmp_path, "stage", "new", lambda p: produce(p, "replacement"), overwrite=True)
        assert len(attempts) == 5
        assert (destination / "result.txt").read_text() == "original"
        assert json.loads((destination / "manifest.json").read_text())["signature"] == "old"
        resumed = run_stage(tmp_path, "stage", "old", lambda _: pytest.fail(), resume=True)
        assert resumed == destination
    else:
        run_stage(tmp_path, "stage", "new", lambda p: produce(p, "replacement"), overwrite=True)
        assert len(attempts) == 2
        assert (destination / "result.txt").read_text() == "replacement"
        assert json.loads((destination / "manifest.json").read_text())["signature"] == "new"
    assert not list(tmp_path.glob(".stage-*"))
