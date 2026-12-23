"""Task status parsing for both task API formats of Paperless-ngx."""

from typing import Any

import pytest
from paperless_cli.api import PaperlessClient

CURRENT_TASK = {
    "task_id": "abc",
    "task_type": "consume_file",
    "status": "success",
    "date_created": "2026-12-23T07:30:45.816132+01:00",
    "date_done": "2026-12-23T07:30:48.099662+01:00",
    "input_data": {"filename": "invoice.pdf"},
    "result_data": {"document_id": 712},
    "related_document_ids": [712],
    "acknowledged": False,
}

LEGACY_TASK = {
    "task_id": "abc",
    "task_file_name": "invoice.pdf",
    "type": "auto_task",
    "status": "SUCCESS",
    "date_created": "2025-12-23T07:30:45.816132+01:00",
    "date_done": "2025-12-23T07:30:48.099662+01:00",
    "result": "Success. New document id 712 created",
    "related_document": 712,
    "acknowledged": False,
}


def client_returning(monkeypatch: pytest.MonkeyPatch, response: Any) -> PaperlessClient:
    client = PaperlessClient("https://paperless.example.com", "token")
    monkeypatch.setattr(client, "_request", lambda *_args, **_kwargs: response)
    return client


@pytest.mark.parametrize(
    "response",
    [{"count": 1, "results": [CURRENT_TASK]}, [LEGACY_TASK]],
    ids=["paginated", "legacy-list"],
)
def test_finished_task(monkeypatch: pytest.MonkeyPatch, response: Any) -> None:
    task = client_returning(monkeypatch, response).get_task_status("abc")

    assert task is not None
    assert task.status == "SUCCESS"
    assert task.task_file_name == "invoice.pdf"
    assert task.related_document == 712
    assert task.result


def test_running_task(monkeypatch: pytest.MonkeyPatch) -> None:
    running = CURRENT_TASK | {
        "status": "started",
        "date_done": None,
        "result_data": None,
        "related_document_ids": [],
    }
    task = client_returning(monkeypatch, {"results": [running]}).get_task_status("abc")

    assert task is not None
    assert task.status == "STARTED"
    assert task.related_document is None


@pytest.mark.parametrize("response", [{"count": 0, "results": []}, []])
def test_unknown_task(monkeypatch: pytest.MonkeyPatch, response: Any) -> None:
    assert client_returning(monkeypatch, response).get_task_status("abc") is None
