import threading
from pathlib import Path

import pytest

from tracker import Settings, current_run, log_metric, start_run

FAST = Settings(flush_interval=0.05)


def new_run(sink, params=None, **kwargs):
    return start_run(
        "proj", {"lr": 0.1} if params is None else params, sink=sink, settings=FAST, **kwargs
    )


def fail_inside_with(sink, exc: BaseException) -> None:
    with new_run(sink, context={}) as run:
        run.log_metric("loss", 1.0)
        raise exc


def test_context_manager_delivers_metrics_and_finishes(fake_sink):
    with new_run(fake_sink, context={}) as run:
        for step in range(3):
            run.log_metric("loss", 1.0 / (step + 1), step)

    assert [m.step for m in fake_sink.metrics] == [0, 1, 2]
    assert fake_sink.finished == [(run.id, "FINISHED")]
    assert fake_sink.closed
    started = fake_sink.started[0]
    assert (started.id, started.project, started.params) == (run.id, "proj", {"lr": 0.1})


def test_steps_are_assigned_per_metric_and_continue_after_explicit_step(fake_sink):
    with new_run(fake_sink, context={}) as run:
        run.log_metric("a", 1.0)
        run.log_metric("a", 1.0)
        run.log_metric("b", 1.0)
        run.log_metric("a", 1.0, step=10)
        run.log_metric("a", 1.0)

    steps = {key: [m.step for m in fake_sink.metrics if m.key == key] for key in ("a", "b")}
    assert steps == {"a": [0, 1, 10, 11], "b": [0]}


@pytest.mark.parametrize(
    ("exc", "status"),
    [(ValueError("boom"), "FAILED"), (KeyboardInterrupt(), "KILLED")],
)
def test_exception_in_with_sets_status_flushes_and_propagates(fake_sink, exc, status):
    with pytest.raises(type(exc)):
        fail_inside_with(fake_sink, exc)

    assert [s for _, s in fake_sink.finished] == [status]
    assert [m.value for m in fake_sink.metrics] == [1.0]  # буфер сброшен перед выходом
    assert fake_sink.closed


def test_sink_failure_on_finish_does_not_mask_original_exception(fake_sink):
    fake_sink.fail_finish = True

    with pytest.raises(ValueError, match="boom"):
        fail_inside_with(fake_sink, ValueError("boom"))

    assert fake_sink.closed


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), float("-inf")])
def test_non_finite_values_are_skipped(fake_sink, bad):
    with new_run(fake_sink, context={}) as run:
        run.log_metric("x", bad)
        run.log_metric("x", 1.0)

    assert [(m.value, m.step) for m in fake_sink.metrics] == [(1.0, 0)]
    assert run.skipped_metrics == 1


def test_finish_is_idempotent_and_forbids_further_logging(fake_sink):
    run = new_run(fake_sink, context={})

    run.finish()
    run.finish()

    assert len(fake_sink.finished) == 1
    with pytest.raises(RuntimeError, match="finished"):
        run.log_metric("x", 1.0)


def test_current_run_and_module_level_log_metric(fake_sink):
    assert current_run() is None

    with new_run(fake_sink, context={}) as run:
        assert current_run() is run
        log_metric("m", 2.0)

    assert current_run() is None
    assert [m.key for m in fake_sink.metrics] == ["m"]


def test_module_level_log_metric_requires_active_run():
    with pytest.raises(RuntimeError, match="no active run"):
        log_metric("m", 1.0)


def test_log_artifact_uploads_file_content(fake_sink, tmp_path: Path):
    artifact = tmp_path / "model.txt"
    artifact.write_bytes(b"weights")

    with new_run(fake_sink, context={}) as run:
        run.log_artifact(artifact)
        run.log_artifact(artifact, name="renamed.txt")

    assert fake_sink.artifacts == [
        (run.id, "model.txt", b"weights"),
        (run.id, "renamed.txt", b"weights"),
    ]


def test_log_artifact_rejects_missing_file(fake_sink, tmp_path: Path):
    with new_run(fake_sink, context={}) as run, pytest.raises(FileNotFoundError):
        run.log_artifact(tmp_path / "nope.bin")


def test_params_are_converted_to_strict_json(fake_sink):
    params = {"path": Path("data"), "nan": float("nan"), "nested": {"a": (1, 2)}}

    with new_run(fake_sink, params, context={}):
        pass

    assert fake_sink.started[0].params == {
        "path": "data",
        "nan": "nan",
        "nested": {"a": [1, 2]},
    }


def test_context_is_collected_by_default(fake_sink):
    with new_run(fake_sink):
        pass

    context = fake_sink.started[0].context
    assert {"python_version", "argv", "git_commit"} <= context.keys()


def test_logging_from_many_threads(fake_sink):
    threads_count, per_thread = 4, 200

    with new_run(fake_sink, context={}) as run:

        def work(i: int) -> None:
            for _ in range(per_thread):
                run.log_metric(f"m{i}", 1.0)

        threads = [threading.Thread(target=work, args=(i,)) for i in range(threads_count)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

    assert len(fake_sink.metrics) == threads_count * per_thread
    for i in range(threads_count):
        steps = [m.step for m in fake_sink.metrics if m.key == f"m{i}"]
        assert steps == list(range(per_thread))
