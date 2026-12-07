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
