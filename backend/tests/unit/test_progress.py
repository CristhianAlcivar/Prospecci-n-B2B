"""The live step log behind the chat's "paso a paso"."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

from app.application import progress


def test_steps_are_recorded_only_inside_a_tracked_request():
    progress.step("fuera de una petición")  # no-op, must not raise
    with progress.track("run-1"):
        progress.step("uno")
        progress.step("dos")
    assert [s["text"] for s in progress.steps("run-1")] == ["uno", "dos"]
    assert progress.steps("otra") == []


def test_a_step_names_its_agent_and_what_it_consulted():
    with progress.track("run-3"):
        progress.step("Busca", agent="sri", detail=["Búsqueda web: x", ""])
        progress.done("sri", "Confirmada")
        assert len(progress.current()) == 2
    first, last = progress.steps("run-3")
    assert (first["agent"], first["detail"], first["done"]) == ("sri", ["Búsqueda web: x"], False)
    assert (last["agent"], last["text"], last["done"]) == ("sri", "Confirmada", True)
    assert progress.current() == []


def test_worker_threads_report_under_the_callers_id():
    with progress.track("run-2"):
        with ThreadPoolExecutor(max_workers=1) as pool:
            pool.submit(progress.step, "sin vincular").result()
            pool.submit(progress.bound(progress.step), "vinculado").result()
    assert [s["text"] for s in progress.steps("run-2")] == ["vinculado"]
