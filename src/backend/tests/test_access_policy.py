"""统一权限层单测：策略是纯逻辑，不依赖数据库 / Redis。"""
from __future__ import annotations

import uuid
from types import SimpleNamespace

import pytest

from app.core.exceptions import APIError
from app.enums.contest import ContestStatus
from app.enums import RoleCode, RoleLevel
from app.access import (
    GATE_ORG,
    GATE_VISIBILITY,
    AccessDecision,
    AccessField,
    AccessRequest,
    Action,
    Actor,
    Capability,
    PlazaPostPolicy,
    CommentPolicy,
    ContestPolicy,
    ContestScopePolicy,
    Environment,
    PolicySet,
    ProblemPolicy,
    ProblemSetPolicy,
    ProblemVisibilityFilter,
    Scope,
    SolutionPolicy,
    TeamPolicy,
    org_level,
    require,
    require_org_role,
    require_team_role,
    team_level,
)

pytestmark = pytest.mark.no_db


class _OrgRoles:
    def __init__(self, org_ids: list[uuid.UUID], *, admin: bool = False) -> None:
        self._org_ids = org_ids
        self._admin = admin

    async def org_role_codes(self, user_id, org_id):  # noqa: ANN001
        if org_id not in self._org_ids:
            return frozenset()
        return (
            frozenset({"org_admin", "org_member"})
            if self._admin
            else frozenset({"org_member"})
        )

    async def org_ids_with_roles(self, user_id, codes):  # noqa: ANN001
        return frozenset(self._org_ids)


class _TeamRoles:
    def __init__(self, *, member: bool = False, admin: bool = False) -> None:
        self._member = member
        self._admin = admin

    async def team_role_codes(self, user_id, team_id):  # noqa: ANN001
        codes: set[str] = set()
        if self._admin:
            codes.add(RoleCode.TEAM_ADMIN)
        if self._member:
            codes.add(RoleCode.TEAM_MEMBER)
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


def _actor(*, admin: bool = False, org_roles=None, team_roles=None):
    return Actor(
        user=SimpleNamespace(id=uuid.uuid4()),
        is_admin=admin,
        org_roles=org_roles,
        team_roles=team_roles,
    )


def _request(actor: Actor, resource: object, action: Action | str, **kwargs) -> AccessRequest:
    return AccessRequest(actor=actor, resource=resource, action=action, **kwargs)


async def _authorize_problem(*, actor=None, org_ids=(), environment=None, action=Action.VIEW, **problem_kwargs):
    if actor is None:
        actor = Actor(
            user=SimpleNamespace(id=uuid.uuid4()),
            is_admin=False,
            org_roles=_OrgRoles(list(org_ids)),
        )
    return await PolicySet(ProblemPolicy()).decide(
        _request(
            actor,
            _problem(**problem_kwargs),
            action,
            environment=environment or Environment.empty(),
        )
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


async def _authorize_set(*, actor=None, member=False, admin=False, action=Action.VIEW, **set_kwargs):
    if actor is None:
        actor = Actor(
            user=SimpleNamespace(id=uuid.uuid4()),
            is_admin=False,
            team_roles=_TeamRoles(member=member, admin=admin),
        )
    return await PolicySet(ProblemSetPolicy()).decide(
        _request(actor, _problem_set(**set_kwargs), action)
    )


async def test_running_contest_scope_hides_tags_and_editorial_entry() -> None:
    request = _request(
        Actor.anonymous(),
        object(),
        Action.VIEW,
        scope=Scope.contest(uuid.uuid4()),
        environment=Environment.for_contest(ContestStatus.RUNNING),
    )
    decision = await ContestScopePolicy().apply(AccessDecision(), request)
    assert decision.allowed is True
    assert decision.hides(AccessField.TAGS) is True
    assert decision.entry_visible(Action.VIEW_EDITORIAL) is False


async def test_finished_contest_scope_restores_tags_and_editorial() -> None:
    request = _request(
        Actor.anonymous(),
        object(),
        Action.VIEW,
        scope=Scope.contest(uuid.uuid4()),
        environment=Environment.for_contest(ContestStatus.FINISHED),
    )
    decision = await ContestScopePolicy().apply(AccessDecision(), request)
    assert decision.hides(AccessField.TAGS) is False
    assert decision.entry_visible(Action.VIEW_EDITORIAL) is True


async def test_other_scope_not_limited_by_contest_state() -> None:
    request = _request(
        Actor.anonymous(),
        object(),
        Action.VIEW,
        scope=Scope.site(),
        environment=Environment.empty(),
    )
    decision = await ContestScopePolicy().apply(AccessDecision(), request)
    assert decision.hidden_fields == frozenset()
    assert decision.allowed is True


async def test_policy_set_applies_scope_policy_automatically() -> None:
    class _AllowAll:
        actions = frozenset({Action.VIEW})

        async def authorize(self, request):
            return AccessDecision()

    request = _request(
        Actor.anonymous(),
        object(),
        Action.VIEW,
        scope=Scope.contest(uuid.uuid4()),
        environment=Environment.for_contest(ContestStatus.RUNNING),
    )
    decision = await PolicySet(
        _AllowAll(), ContestScopePolicy()
    ).decide(request)
    assert decision.allowed is True
    assert decision.hides(AccessField.TAGS) is True
    assert decision.entry_visible(Action.VIEW_EDITORIAL) is False


async def test_unknown_action_is_denied_for_problem_policy() -> None:
    assert (await _authorize_problem(action=Action.SUBMIT)).allowed is False
    assert (await _authorize_problem(action="submit")).allowed is False
    assert (await _authorize_problem(action=Action.LIST)).allowed is False


async def test_unknown_action_is_denied_for_problem_set_policy() -> None:
    assert (await _authorize_set(action=Action.SUBMIT)).allowed is False


async def test_contest_policy_declares_supported_actions() -> None:
    assert Action.SUBMIT in ContestPolicy.actions
    assert Action.VIEW_EDITORIAL not in ContestPolicy.actions


async def test_tighten_only_adds_restrictions() -> None:
    base = AccessDecision(hidden_fields=frozenset({AccessField.TAGS}))
    tightened = base.tighten(
        hidden_fields=frozenset({AccessField.TAGS}),
        hidden_actions=frozenset({Action.VIEW_EDITORIAL}),
    )
    assert tightened.hidden_fields == frozenset({AccessField.TAGS})
    assert tightened.entry_visible(Action.VIEW_EDITORIAL) is False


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
        visibility="private",
        environment=Environment(gates=frozenset({GATE_VISIBILITY})),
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


async def test_site_admin_counts_as_org_member() -> None:
    admin = _actor(admin=True, org_roles=_OrgRoles([]))
    assert await admin.has_org_roles(uuid.uuid4()) is True
    assert await admin.has_org_roles(
        uuid.uuid4(), include_site_admin=False
    ) is False


async def test_actor_missing_role_port_raises() -> None:
    actor = Actor(user=SimpleNamespace(id=uuid.uuid4()))
    with pytest.raises(RuntimeError):
        await actor.has_team_roles(uuid.uuid4())
    with pytest.raises(RuntimeError):
        await actor.has_org_roles(uuid.uuid4())


async def test_visibility_filter_is_produced_by_policy() -> None:
    org_id = uuid.uuid4()
    member = Actor(
        user=SimpleNamespace(id=uuid.uuid4()),
        is_admin=False,
        org_roles=_OrgRoles([org_id]),
    )
    policy = ProblemPolicy()
    manage = await policy.visibility_filter(member, include_org=True)
    assert manage.see_all is False
    assert manage.org_ids == frozenset({org_id})
    public = await policy.visibility_filter(member, include_org=False)
    assert public.org_ids == frozenset()
    admin = await policy.visibility_filter(_actor(admin=True), include_org=True)
    assert admin == ProblemVisibilityFilter(viewer_id=admin.viewer_id, see_all=True)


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
        actions = frozenset({Action.VIEW})

        async def authorize(self, request):  # noqa: ANN001
            return AccessDecision.deny(code=3002, message="比赛进行中", http_status=409)

    request = _request(Actor.anonymous(), object(), Action.VIEW)
    with pytest.raises(APIError) as exc:
        await require(PolicySet(_DenyPolicy()), request)
    assert exc.value.code == 3002
    assert exc.value.http_status == 409


async def test_require_role_guards_unify_scope_checks() -> None:
    team_id = uuid.uuid4()
    org_id = uuid.uuid4()
    actor = Actor(
        user=SimpleNamespace(id=uuid.uuid4()),
        team_roles=_TeamRoles(member=True),
        org_roles=_OrgRoles([org_id]),
    )
    await require_team_role(actor, team_id, level=RoleLevel.MEMBER)
    await require_org_role(actor, org_id, level=RoleLevel.MEMBER)
    with pytest.raises(APIError):
        await require_team_role(actor, team_id, level=RoleLevel.ADMIN)
    with pytest.raises(APIError):
        await require_org_role(actor, org_id, level=RoleLevel.ADMIN)


async def test_unknown_role_levels_are_denied() -> None:
    tid = uuid.uuid4()
    actor = _actor(team_roles=_TeamRoles(member=True), org_roles=_OrgRoles([tid]))
    assert not await actor.has_team_roles(tid, level="unknown")
    assert not await actor.has_org_roles(tid, level="unknown")


async def test_role_level_projection_is_shared() -> None:
    assert team_level({RoleCode.TEAM_CREATOR}) == RoleLevel.CREATOR
    assert team_level({RoleCode.TEAM_ADMIN}) == RoleLevel.ADMIN
    assert team_level({RoleCode.TEAM_MEMBER}) == RoleLevel.MEMBER
    assert team_level(set()) is None
    assert org_level({RoleCode.ORG_ADMIN}) == RoleLevel.ADMIN
    assert org_level({RoleCode.ORG_MEMBER}) == RoleLevel.MEMBER
    assert org_level(set()) is None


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


async def test_archived_scoped_problem_sets_require_current_context_manager() -> None:
    team_id, org_id = uuid.uuid4(), uuid.uuid4()
    assert not (await _authorize_set(team_id=team_id, member=True, status="archived")).allowed
    assert (await _authorize_set(team_id=team_id, admin=True, status="archived")).allowed
    site_admin_member = _actor(admin=True, team_roles=_TeamRoles(member=True))
    assert not (await _authorize_set(team_id=team_id, actor=site_admin_member, status="archived")).allowed
    assert not (await _authorize_set(org_id=org_id, actor=_actor(org_roles=_OrgRoles([org_id])), status="archived")).allowed
    assert (await _authorize_set(org_id=org_id, actor=_actor(org_roles=_OrgRoles([org_id], admin=True)), status="archived")).allowed


async def test_team_problem_set_owner_loses_access_without_membership() -> None:
    """团队题单是封闭空间：owner 身份不能绕过团队成员门（退队后即失去访问权）。"""
    owner_id = uuid.uuid4()
    owner = Actor(
        user=SimpleNamespace(id=owner_id),
        is_admin=False,
        team_roles=_TeamRoles(),
    )
    decision = await _authorize_set(team_id=uuid.uuid4(), owner_id=owner_id, actor=owner)
    assert decision.allowed is False


async def test_admin_has_manage_capability_on_problem_set() -> None:
    decision = await _authorize_set(actor=_actor(admin=True), status="archived")
    assert decision.allowed is True
    assert decision.can(Capability.MANAGE) is True


async def test_org_problem_set_requires_membership_and_owner_cannot_bypass() -> None:
    org_id = uuid.uuid4()
    outsider = _actor(org_roles=_OrgRoles([]))
    denied = await _authorize_set(org_id=org_id, actor=outsider)
    assert denied.allowed is False

    member = _actor(org_roles=_OrgRoles([org_id]))
    allowed = await _authorize_set(org_id=org_id, actor=member)
    assert allowed.allowed is True

    owner = _actor(org_roles=_OrgRoles([]))
    denied_owner = await _authorize_set(
        org_id=org_id, owner_id=owner.user.id, actor=owner
    )
    assert denied_owner.allowed is False


async def test_org_problem_set_admin_can_manage() -> None:
    org_id = uuid.uuid4()
    member = _actor(org_roles=_OrgRoles([org_id]))
    denied = await _authorize_set(
        org_id=org_id, actor=member, action=Action.MANAGE
    )
    assert denied.allowed is False

    org_admin = _actor(org_roles=_OrgRoles([org_id], admin=True))
    allowed = await _authorize_set(
        org_id=org_id, actor=org_admin, action=Action.MANAGE
    )
    assert allowed.allowed is True
    assert allowed.can(Capability.MANAGE) is True

# ---- 内容类资源（题解 / 评论 / 广场内容）----


async def _decide(
    policy, actor, resource, action, *, gates=frozenset()
) -> AccessDecision:
    return await PolicySet(policy).decide(
        AccessRequest(
            actor=actor,
            resource=resource,
            action=action,
            environment=Environment(gates=gates),
        )
    )


async def test_content_manage_is_owner_only() -> None:
    """编辑只归作者：站点 admin 治理走独立端点，不能经 MANAGE 改他人内容。"""
    owner_id = uuid.uuid4()
    resource = SimpleNamespace(user_id=owner_id)
    owner = Actor(user=SimpleNamespace(id=owner_id), is_admin=False)
    admin = Actor(user=SimpleNamespace(id=uuid.uuid4()), is_admin=True)
    assert (await _decide(SolutionPolicy(), owner, resource, Action.MANAGE)).allowed
    assert not (await _decide(SolutionPolicy(), admin, resource, Action.MANAGE)).allowed


async def test_content_moderate_allows_owner_and_admin() -> None:
    owner_id = uuid.uuid4()
    resource = SimpleNamespace(user_id=owner_id)
    owner = Actor(user=SimpleNamespace(id=owner_id), is_admin=False)
    admin = Actor(user=SimpleNamespace(id=uuid.uuid4()), is_admin=True)
    stranger = Actor(user=SimpleNamespace(id=uuid.uuid4()), is_admin=False)
    assert (await _decide(PlazaPostPolicy(), owner, resource, Action.MODERATE)).allowed
    assert (await _decide(PlazaPostPolicy(), admin, resource, Action.MODERATE)).allowed
    denied = await _decide(PlazaPostPolicy(), stranger, resource, Action.MODERATE)
    assert denied.allowed is False
    assert denied.http_status == 403


async def test_content_hidden_view_denies_as_not_found() -> None:
    """未公开内容对非作者 / 非 admin 按 404 拒绝，不泄漏存在性。"""
    resource = SimpleNamespace(user_id=uuid.uuid4())
    denied = await _decide(
        SolutionPolicy(), Actor(user=SimpleNamespace(id=uuid.uuid4())), resource, Action.VIEW
    )
    assert denied.allowed is False
    assert denied.code == 3001
    assert denied.http_status == 404
    assert denied.message == "题解不存在"


async def test_content_view_allows_admin() -> None:
    resource = SimpleNamespace(user_id=uuid.uuid4())
    admin = Actor(user=SimpleNamespace(id=uuid.uuid4()), is_admin=True)
    assert (await _decide(PlazaPostPolicy(), admin, resource, Action.VIEW)).allowed


async def test_comment_policy_declares_no_manage_action() -> None:
    """评论只有下架（MODERATE），未声明的 MANAGE fail-closed。"""
    owner_id = uuid.uuid4()
    resource = SimpleNamespace(user_id=owner_id)
    owner = Actor(user=SimpleNamespace(id=owner_id), is_admin=False)
    denied = await _decide(CommentPolicy(), owner, resource, Action.MANAGE)
    assert denied.allowed is False
    assert denied.message == "未定义的操作"

# ---- 团队控制 / 加入申请 / 题目引用来源池 ----


async def test_team_control_allows_creator_and_admin_only() -> None:
    creator_id = uuid.uuid4()
    team = SimpleNamespace(creator_id=creator_id, visibility="public")
    creator = Actor(user=SimpleNamespace(id=creator_id), is_admin=False)
    admin = Actor(user=SimpleNamespace(id=uuid.uuid4()), is_admin=True)
    manager = Actor(user=SimpleNamespace(id=uuid.uuid4()), is_admin=False)
    assert (await _decide(TeamPolicy(), creator, team, Action.CONTROL)).allowed
    assert (await _decide(TeamPolicy(), admin, team, Action.CONTROL)).allowed
    assert not (await _decide(TeamPolicy(), manager, team, Action.CONTROL)).allowed


async def test_team_apply_public_allows_private_requires_invite() -> None:
    anon = Actor(user=None)
    public = SimpleNamespace(creator_id=uuid.uuid4(), visibility="public")
    private = SimpleNamespace(creator_id=uuid.uuid4(), visibility="private")
    assert (await _decide(TeamPolicy(), anon, public, Action.APPLY)).allowed
    denied = await _decide(TeamPolicy(), anon, private, Action.APPLY)
    assert denied.allowed is False
    assert denied.http_status == 403


async def test_problem_reference_allows_public_and_org_member() -> None:
    anon = Actor(user=None)
    public_problem = SimpleNamespace(
        owner_id=uuid.uuid4(), org_id=None, visibility="public", status="published"
    )
    assert (
        await _decide(ProblemPolicy(), anon, public_problem, Action.REFERENCE)
    ).allowed

    org_problem = SimpleNamespace(
        owner_id=uuid.uuid4(),
        org_id=uuid.uuid4(),
        visibility="org_visible",
        status="published",
    )
    assert not (
        await _decide(ProblemPolicy(), anon, org_problem, Action.REFERENCE)
    ).allowed
    assert (
        await _decide(
            ProblemPolicy(), anon, org_problem, Action.REFERENCE, gates=frozenset({GATE_ORG})
        )
    ).allowed

    private_problem = SimpleNamespace(
        owner_id=uuid.uuid4(), org_id=None, visibility="private", status="published"
    )
    assert not (
        await _decide(ProblemPolicy(), anon, private_problem, Action.REFERENCE)
    ).allowed

def test_problem_grant_is_bound_to_actor_problem_action_and_submission_scope():
    from app.access import ProblemGrant

    actor = _actor()
    pid, team, task = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    grant = ProblemGrant(actor.user.id, pid, Action.SUBMIT, frozenset({GATE_VISIBILITY}), team, task)
    assert grant.environment(actor.user, pid, Action.SUBMIT, team_id=team, homework_id=task).gates
    for viewer, problem, action, tid, hid in (
        (_actor().user, pid, Action.SUBMIT, team, task),
        (actor.user, uuid.uuid4(), Action.SUBMIT, team, task),
        (actor.user, pid, Action.RUN, team, task),
        (actor.user, pid, Action.SUBMIT, uuid.uuid4(), task),
        (actor.user, pid, Action.SUBMIT, team, None),
    ):
        with pytest.raises(APIError):
            grant.environment(viewer, problem, action, team_id=tid, homework_id=hid)


def test_activity_submission_windows():
    from datetime import datetime, timedelta, timezone
    from app.access import HomeworkPolicy, SubmissionPolicy, VirtualContestPolicy

    now = datetime.now(timezone.utc)
    task = SimpleNamespace(starts_at=now, due_at=now + timedelta(hours=1), allow_late=False)
    assert HomeworkPolicy.can_submit(task, True, now)
    assert not HomeworkPolicy.can_submit(task, False, now)
    assert not HomeworkPolicy.can_submit(task, True, task.due_at)
    assert HomeworkPolicy.submission_scope(task, False, now) == "own"
    assert HomeworkPolicy.submission_scope(task, False, task.due_at) == "all"
    assert VirtualContestPolicy.submission_scope(ContestStatus.FINISHED, False) == "denied"
    assert VirtualContestPolicy.submission_scope(ContestStatus.RUNNING, True) == "own"
    assert VirtualContestPolicy.submission_scope(ContestStatus.FINISHED, True) == "all"
    assert SubmissionPolicy.contest_scope(AccessDecision.deny()) == "denied"
    assert SubmissionPolicy.contest_scope(AccessDecision()) == "own"
    assert SubmissionPolicy.contest_scope(
        AccessDecision(capabilities=frozenset({Capability.VIEW_ALL_SUBMISSIONS}))
    ) == "all"


def test_management_submission_filter_matches_detail_author():
    from app.access import SubmissionPolicy

    viewer, other = uuid.uuid4(), uuid.uuid4()
    own = SubmissionPolicy.management_filter(site_admin=False, viewer_id=viewer)
    assert own.code_author_id == viewer and own.can_view_code(viewer)
    assert not own.include_restricted and not own.can_view_code(other)
    admin = SubmissionPolicy.management_filter(site_admin=True, viewer_id=viewer)
    assert admin.include_restricted and admin.code_author_id is None and admin.can_view_code(other)
