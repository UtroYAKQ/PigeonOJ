"""统一权限层单测：策略是纯逻辑，不依赖数据库 / Redis。"""
from __future__ import annotations

import uuid

import pytest

from app.core.exceptions import APIError
from app.enums.contest import ContestStatus
from app.services.access import AccessDecision, Action, Scope, require
from app.services.access.policies.contest import ContestAccessPolicy

pytestmark = pytest.mark.no_db


class _Contest:
    def __init__(self, status: str) -> None:
        self.status = status


def _contest_scope() -> Scope:
    return Scope.contest(uuid.uuid4())


async def test_running_contest_hides_tags_and_editorial_entry() -> None:
    decision = await ContestAccessPolicy().authorize(
        None, _Contest(ContestStatus.RUNNING), _contest_scope(), Action.VIEW
    )
    assert decision.allowed is True
    assert decision.hides("tags") is True
    assert decision.allows(Action.VIEW_EDITORIAL) is False


async def test_finished_contest_restores_tags_and_editorial() -> None:
    decision = await ContestAccessPolicy().authorize(
        None, _Contest(ContestStatus.FINISHED), _contest_scope(), Action.VIEW
    )
    assert decision.hidden_fields == frozenset()
    assert decision.allows(Action.VIEW_EDITORIAL) is True


async def test_other_scope_not_limited_by_contest_state() -> None:
    decision = await ContestAccessPolicy().authorize(
        None, _Contest(ContestStatus.RUNNING), Scope.globals(), Action.VIEW
    )
    assert decision.hidden_fields == frozenset()
    assert decision.allowed is True


async def test_require_maps_deny_to_existing_error_code() -> None:
    class _DenyPolicy:
        async def authorize(self, actor, resource, scope, action):  # noqa: ANN001
            return AccessDecision.deny(code=3002, message="比赛进行中", status_code=409)

    with pytest.raises(APIError) as exc:
        await require(_DenyPolicy(), None, object(), Scope.globals(), Action.VIEW)
    assert exc.value.code == 3002
    assert exc.value.http_status == 409