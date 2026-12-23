"""Handling of expired access tokens."""

import json
from typing import Any
from unittest.mock import Mock

import pytest
import requests
from quipu_api import QuipuAPI


def _response(status: int, body: dict[str, Any]) -> requests.Response:
    response = requests.Response()
    response.status_code = status
    response._content = json.dumps(body).encode()  # noqa: SLF001
    return response


@pytest.fixture
def token_request(monkeypatch: pytest.MonkeyPatch) -> Mock:
    monkeypatch.setattr("quipu_api.sleep", Mock())
    tokens = [_response(200, {"access_token": t}) for t in ("old", "new")]
    post = Mock(side_effect=tokens)
    monkeypatch.setattr(requests, "post", post)
    return post


def test_expired_token_is_refreshed(
    monkeypatch: pytest.MonkeyPatch, token_request: Mock
) -> None:
    sent: list[str] = []
    replies = [_response(401, {}), _response(200, {"data": ["invoice"]})]

    def request(*_args: Any, headers: dict[str, str], **_kwargs: Any) -> Any:
        sent.append(headers["Authorization"])
        return replies.pop(0)

    monkeypatch.setattr(requests, "request", request)

    assert QuipuAPI("id", "secret").list_invoices().data == ["invoice"]
    assert sent == ["Bearer old", "Bearer new"]
    assert token_request.call_count == 2


def test_other_errors_are_not_retried(
    monkeypatch: pytest.MonkeyPatch, token_request: Mock
) -> None:
    request = Mock(return_value=_response(422, {}))
    monkeypatch.setattr(requests, "request", request)

    with pytest.raises(requests.HTTPError):
        QuipuAPI("id", "secret").list_invoices()
    assert request.call_count == 1
    assert token_request.call_count == 1
