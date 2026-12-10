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


@pytest.mark.parametrize("winerror,failures,expected_calls", [(32, 1, 2), (32, 9, 5), (5, 1, 1)])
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

    if winerror == 32 and failures == 1:
        result = run_stage(tmp_path, "stage", "signature", produce)
        assert (result / "result.txt").read_text() == "complete"
        assert (result / "manifest.json").exists()
    else:
        with pytest.raises(PermissionError):
            run_stage(tmp_path, "stage", "signature", produce)
        assert not (tmp_path / "stage").exists()
    assert len(calls) == expected_calls
