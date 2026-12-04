"""统一权限层单测：策略是纯逻辑，不依赖数据库 / Redis。"""
from __future__ import annotations

import uuid
from types import SimpleNamespace

import pytest

from app.core.exceptions import APIError
from app.enums.contest import ContestStatus
from app.access import (
    GATE_ORG,
    GATE_VISIBILITY,
    AccessDecision,
    Action,
    Actor,
    Capability,
    Environment,
    Scope,
    require,
)
from app.access import (
    ContestScopePolicy,
    ProblemPolicy,
    ProblemSetPolicy,
)

pytestmark = pytest.mark.no_db


class _OrgRoles:
    def __init__(self, org_ids: list[uuid.UUID]) -> None:
        self._org_ids = org_ids

    async def org_role_codes(self, user_id, org_id):  # noqa: ANN001
        return frozenset({"org_member"}) if org_id in self._org_ids else frozenset()

    async def org_ids_with_roles(self, user_id, codes):  # noqa: ANN001
        return self._org_ids


class _TeamRoles:
    def __init__(self, *, member: bool = False, admin: bool = False) -> None:
        self._member = member
        self._admin = admin

    async def team_role_codes(self, user_id, team_id):  # noqa: ANN001
        codes: set[str] = set()
        if self._admin:
            codes.add("team_admin")
        if self._member:
            codes.add("team_member")
        return frozenset(codes)


def _problem(**overrides):
    values = {
        "org_id": None,
        "status": "published",
        "visibility": "public",
        "owner_id": uuid.uuid4(),
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def _actor(*, admin: bool = False):
    return Actor(user=SimpleNamespace(id=uuid.uuid4()), is_admin=admin)


async def _authorize_problem(*, actor=None, org_ids=(), environment=None, **problem_kwargs):
    if actor is None:
        actor = Actor(
            user=SimpleNamespace(id=uuid.uuid4()),
            is_admin=False,
            org_roles=_OrgRoles(list(org_ids)),
        )
    return await ProblemPolicy().authorize(
        actor,
        _problem(**problem_kwargs),
        environment or Environment.empty(),
        Action.VIEW,
    )


def _problem_set(**overrides):
    values = {
        "team_id": None,
        "owner_id": uuid.uuid4(),
        "status": "active",
        "visibility": "public",
    }
    values.update(overrides)
    return SimpleNamespace(**values)


async def _authorize_set(*, actor=None, member=False, admin=False, **set_kwargs):
    if actor is None:
        actor = Actor(
            user=SimpleNamespace(id=uuid.uuid4()),
            is_admin=False,
            team_roles=_TeamRoles(member=member, admin=admin),
        )
    return await ProblemSetPolicy().authorize(
        actor,
        _problem_set(**set_kwargs),
        Environment.empty(),
        Action.VIEW,
    )


async def test_running_contest_scope_hides_tags_and_editorial_entry() -> None:
    decision = await ContestScopePolicy().apply(
        AccessDecision(),
        None,
        object(),
        Scope.contest(uuid.uuid4()),
        Environment.for_contest(ContestStatus.RUNNING),
        Action.VIEW,
    )
    assert decision.allowed is True
    assert decision.hides("tags") is True
    assert decision.allows(Action.VIEW_EDITORIAL) is False


async def test_finished_contest_scope_restores_tags_and_editorial() -> None:
    decision = await ContestScopePolicy().apply(
        AccessDecision(),
        None,
        object(),
        Scope.contest(uuid.uuid4()),
        Environment.for_contest(ContestStatus.FINISHED),
        Action.VIEW,
    )
    assert decision.hides("tags") is False
    assert decision.allows(Action.VIEW_EDITORIAL) is True


async def test_other_scope_not_limited_by_contest_state() -> None:
    decision = await ContestScopePolicy().apply(
        AccessDecision(),
        None,
        object(),
        Scope.site(),
        Environment.empty(),
        Action.VIEW,
    )
    assert decision.hidden_fields == frozenset()
    assert decision.allowed is True


async def test_tighten_only_adds_restrictions() -> None:
    base = AccessDecision(hidden_fields=frozenset({"tags"}))
    tightened = base.tighten(
        hidden_fields=frozenset({"solution"}),
        hidden_actions=frozenset({Action.VIEW_EDITORIAL}),
    )
    assert tightened.hidden_fields == frozenset({"tags", "solution"})
    assert tightened.allows(Action.VIEW_EDITORIAL) is False


async def test_public_published_problem_is_readable() -> None:
    decision = await _authorize_problem()
    assert decision.allowed is True
    assert decision.can(Capability.MANAGE) is False


async def test_draft_problem_hidden_from_non_manager() -> None:
    decision = await _authorize_problem(status="draft")
    assert decision.allowed is False


async def test_private_problem_requires_visibility_gate() -> None:
    denied = await _authorize_problem(visibility="private")
    assert denied.allowed is False
    allowed = await _authorize_problem(
        visibility="private", environment=Environment(gates=frozenset({GATE_VISIBILITY}))
    )
    assert allowed.allowed is True


async def test_org_problem_requires_membership_or_gate() -> None:
    org_id = uuid.uuid4()
    denied = await _authorize_problem(org_id=org_id)
    assert denied.allowed is False
    member = await _authorize_problem(org_id=org_id, org_ids=[org_id])
    assert member.allowed is True
    bypass = await _authorize_problem(
        org_id=org_id, environment=Environment(gates=frozenset({GATE_ORG}))
    )
    assert bypass.allowed is True


async def test_admin_has_manage_capability() -> None:
    decision = await _authorize_problem(actor=_actor(admin=True), status="draft")
    assert decision.allowed is True
    assert decision.can(Capability.MANAGE) is True


async def test_environment_snapshot_is_hashable() -> None:
    environment = Environment.for_contest(ContestStatus.RUNNING)
    assert isinstance(hash(environment), int)


async def test_tighten_can_remove_capabilities() -> None:
    base = AccessDecision(
        capabilities=frozenset({Capability.MANAGE, Capability.SUBMIT})
    )
    tightened = base.tighten(capabilities=frozenset({Capability.SUBMIT}))
    assert tightened.can(Capability.MANAGE) is False
    assert tightened.can(Capability.SUBMIT) is True


async def test_require_maps_deny_to_existing_error_code() -> None:
    class _DenyPolicy:
        async def authorize(self, actor, resource, environment, action):  # noqa: ANN001
            return AccessDecision.deny(code=3002, message="比赛进行中", http_status=409)

    with pytest.raises(APIError) as exc:
        await require(_DenyPolicy(), None, object(), Environment.empty(), Action.VIEW)
    assert exc.value.code == 3002
    assert exc.value.http_status == 409


async def test_public_active_problem_set_is_readable() -> None:
    assert (await _authorize_set()).allowed is True


async def test_private_problem_set_only_owner_can_read() -> None:
    owner_id = uuid.uuid4()
    assert (await _authorize_set(visibility="private", owner_id=owner_id)).allowed is False
    owner = Actor(user=SimpleNamespace(id=owner_id), is_admin=False)
    assert (
        await _authorize_set(visibility="private", owner_id=owner_id, actor=owner)
    ).allowed is True


async def test_archived_problem_set_hidden_from_non_owner() -> None:
    assert (await _authorize_set(status="archived")).allowed is False


async def test_team_problem_set_requires_membership() -> None:
    team_id = uuid.uuid4()
    assert (await _authorize_set(team_id=team_id)).allowed is False
    assert (await _authorize_set(team_id=team_id, member=True)).allowed is True


async def test_team_problem_set_owner_loses_access_without_membership() -> None:
    """团队题单是封闭空间：owner 身份不能绕过团队成员门（退队后即失去访问权）。"""
    owner_id = uuid.uuid4()
    owner = Actor(user=SimpleNamespace(id=owner_id), is_admin=False)
    decision = await _authorize_set(team_id=uuid.uuid4(), owner_id=owner_id, actor=owner)
    assert decision.allowed is False


async def test_admin_has_manage_capability_on_problem_set() -> None:
    decision = await _authorize_set(actor=_actor(admin=True), status="archived")
    assert decision.allowed is True
    assert decision.can(Capability.MANAGE) is True