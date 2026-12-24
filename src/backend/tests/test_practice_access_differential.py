"""SQL authorization, single-resource policy, and presentation agree after each change."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from sqlalchemy import select

from app.access import (
    AccessRequest, Action, Actor, Capability, ContestPolicy, Environment, PolicySet,
    PracticeEligibilityFilter, ProblemPolicy, contest_phase,
)
from app.core.database import SessionLocal
from app.core.redis import get_redis
from app.enums import ProblemStatus, RoleCode
from app.models.contest import Contest, ContestInviteGrant, ContestProblem, ContestRegistration
from app.models.org import Organization
from app.models.problem import Problem, ProblemTag, ProblemTagRelation
from app.models.judge import Submission
from app.models.team import Team, TeamMember, TeamProblemRef
from app.models.user import Role, User, UserRole
from app.repositories.problem_access import ProblemAccessRepository
from app.services.roles import RoleService
from app.services.user.stats import stats_cache_key


async def _expected_access(actor, problem, teams, refs, contests, regs, invite_grants, now):
    """Reference policy execution, not another transcription of SQL conditions."""
    if problem.status != ProblemStatus.PUBLISHED:
        return None
    policy = ProblemPolicy()
    if (await policy.authorize(AccessRequest(actor, problem, Action.VIEW))).allowed:
        return frozenset()

    for team in teams:
        if (team.id, problem.id) not in refs:
            continue
        if not await actor.has_team_roles(team.id):
            continue
        if problem.org_id is not None and problem.org_id != team.org_id:
            continue
        return policy.distribution(problem.org_id is not None)

    for contest, problem_ids in contests:
        if problem.id not in problem_ids or contest_phase(contest, now) != "finished":
            continue
        state = Environment.for_contest(
            "finished", now=now, registered=regs.get((contest.id, actor.user.id)) == "registered",
            invite_granted=(contest.id, actor.user.id) in invite_grants,
        )
        decision = await PolicySet(ContestPolicy()).decide(
            AccessRequest(actor, contest, Action.VIEW_PROBLEMS, environment=state)
        )
        team = next((team for team in teams if team.id == contest.team_id), None)
        referenced = bool(
            team and (team.id, problem.id) in refs
            and (problem.org_id is None or team.org_id == problem.org_id)
        )
        candidate = SimpleNamespace(
            status=problem.status, org_id=problem.org_id, visibility=problem.visibility,
            referenced=referenced,
        )
        if decision.allowed:
            gates = policy.distributed_gates(candidate, full_access=decision.can(Capability.VIEW_ALL_PROBLEMS))
            if gates is not None:
                return gates
    return None


async def test_practice_sql_matches_policy_and_union_survives_independent_revocation():
    now = datetime.now(timezone.utc).replace(microsecond=0)
    async with SessionLocal() as db:
        people = {user.email: user for user in (await db.scalars(select(User))).all()}
        viewer, owner = people["user@pigeonoj.dev"], people["admin@pigeonoj.dev"]
        roles = {role.code: role.id for role in (await db.scalars(select(Role))).all()}

        orgs = [Organization(name=name, created_by=owner.id) for name in ("direct", "borrowed", "other")]
        db.add_all(orgs)
        await db.flush()
        direct_org, borrowed_org, other_org = orgs
        teams = [
            Team(name="one", creator_id=owner.id, org_id=borrowed_org.id),
            Team(name="two", creator_id=owner.id, org_id=borrowed_org.id),
            Team(name="disbanded", creator_id=owner.id, org_id=borrowed_org.id, status="disbanded"),
        ]
        db.add_all(teams)
        await db.flush()
        first, second, inactive = teams
        member_rows = [
            TeamMember(team_id=team.id, user_id=viewer.id)
            for team in teams
        ]
        team_roles = [
            UserRole(user_id=viewer.id, role_id=roles[code], scope="team", object_id=team.id)
            for team, code in zip(teams, [RoleCode.TEAM_MEMBER, RoleCode.TEAM_ADMIN, RoleCode.TEAM_MEMBER])
        ]
        direct_org_role = UserRole(
            user_id=viewer.id, role_id=roles[RoleCode.ORG_MEMBER], scope="org", object_id=direct_org.id,
        )
        db.add_all([*member_rows, *team_roles, direct_org_role])

        def problem(name, *, status="published", visibility="private", own=False, org_id=None):
            return Problem(
                title=name, description=name, owner_id=viewer.id if own else owner.id, status=status,
                verified_at=now if status == "published" else None, org_id=org_id,
                visibility="org_visible" if org_id else visibility,
            )

        problems = [
            problem("public", visibility="public"), problem("owner", own=True),
            problem("inaccessible"), problem("archive", status="archived", own=True),
            problem("draft", status="draft", own=True), problem("direct-org", org_id=direct_org.id),
            problem("borrowed-org", org_id=borrowed_org.id), problem("wrong-org", org_id=other_org.id),
            problem("multi"), problem("manager-contest"), problem("team-contest-registration"),
            problem("team-disbanded"), problem("hidden-invite-only"), problem("public-contest-owner", own=False),
            problem("boundary"),
        ]
        db.add_all(problems)
        await db.flush()
        by_title = {p.title: p for p in problems}
        team_refs = [
            TeamProblemRef(team_id=team.id, problem_id=by_title[title].id, referenced_by=owner.id)
            for team, title in (
                (first, "multi"), (second, "multi"), (first, "borrowed-org"),
                (first, "wrong-org"), (inactive, "team-disbanded"), (first, "archive"),
            )
        ]
        db.add_all(team_refs)

        def contest(name, *, team=None, end=now - timedelta(hours=1), host=owner, hidden=False):
            return Contest(
                title=name, owner_id=host.id, team_id=team.id if team else None,
                contest_type="team" if team else "public", rule_type="ACM",
                visibility="unlisted" if hidden else "listed", invite_token_hash="a" * 64 if hidden else None,
                start_time=end - timedelta(hours=1), end_time=end,
                register_start_time=end - timedelta(hours=3), register_end_time=end - timedelta(hours=2),
                status="running",  # intentionally stale, phase comes from the filter time
            )

        public = contest("registered private")
        manager = contest("manager private", team=second)
        member = contest("registered team private", team=first)
        disbanded = contest("disbanded team", team=inactive)
        hidden = contest("invite only", hidden=True)
        own_contest = contest("owner private", host=viewer)
        boundary = contest("exact end", end=now)
        contest_titles = [
            (public, "multi"),
            (manager, "manager-contest"),
            (member, "team-contest-registration"),
            (disbanded, "team-disbanded"),
            (hidden, "hidden-invite-only"),
            (own_contest, "public-contest-owner"),
            (boundary, "boundary"),
        ]
        db.add_all([c for c, _ in contest_titles])
        await db.flush()
        contests = [(c, {by_title[title].id}) for c, title in contest_titles]
        db.add_all([ContestProblem(contest_id=c.id, problem_id=next(iter(ids))) for c, ids in contests])
        registered = [
            ContestRegistration(contest_id=c.id, user_id=viewer.id)
            for c in (public, member, disbanded, boundary)
        ]
        db.add_all(registered)
        db.add(ContestInviteGrant(contest_id=hidden.id, user_id=viewer.id, token_hash="a" * 64))
        await db.flush()
        ref_pairs = {(ref.team_id, ref.problem_id) for ref in team_refs}
        invites = {(hidden.id, viewer.id)}

        async def compare(at=now, user=viewer):
            service = RoleService(db)
            actor = await Actor.load(user, global_roles=service, team_roles=service, org_roles=service)
            policy = ProblemPolicy()
            visible = await policy.visibility_filter(actor, include_org=True)
            criteria = PracticeEligibilityFilter(visible, at)
            repo = ProblemAccessRepository(db)
            candidates = await repo.practice_candidates(criteria, {p.id for p in problems})
            actual = policy.practice_routes(candidates)
            reg_states = {(reg.contest_id, reg.user_id): reg.status for reg in registered}
            expected = {}
            for p in problems:
                gates = await _expected_access(actor, p, teams, ref_pairs, contests, reg_states, invites, at)
                if gates is not None:
                    expected[p.id] = gates
            assert actual == expected
            return {p.title for p in problems if p.id in actual}

        before = await compare(now - timedelta(microseconds=1))
        current = await compare()
        assert current - before == {"boundary"}
        assert current == {
            "public", "owner", "direct-org", "borrowed-org", "multi", "manager-contest",
            "team-contest-registration", "public-contest-owner", "boundary",
        }
        assert await compare(user=owner) == {p.title for p in problems if p.status == "published"}

        # Revoke row membership but leave stale role records; second team and formal contest remain.
        member_rows[0].status = "exited"
        await db.flush()
        after_exit = await compare()
        assert current - after_exit == {"borrowed-org", "team-contest-registration"}
        assert "multi" in after_exit

        # Revoke role while membership remains; only formal contest still authorizes the shared problem.
        await db.delete(team_roles[1])
        await db.flush()
        after_role = await compare()
        assert after_exit - after_role == {"manager-contest"}
        assert "multi" in after_role

        # Finally remove registration; invitation only and previously earned history confer no grant.
        registered[0].status = "cancelled"
        await db.delete(direct_org_role)
        await db.flush()
        after_registration = await compare()
        assert after_role - after_registration == {"multi", "direct-org"}

        # A new valid source unlocks without rewriting the record or binding to one source.
        by_title["multi"].visibility = "public"
        await db.flush()
        assert "multi" in await compare()


async def test_visible_tag_stats_preaggregate_repeated_submissions_without_exposing_locked_tags(client, user_headers):
    now = datetime.now(timezone.utc)
    async with SessionLocal() as db:
        users = {u.email: u for u in (await db.scalars(select(User))).all()}
        viewer, owner = users["user@pigeonoj.dev"], users["admin@pigeonoj.dev"]
        public = Problem(title="public", description="A", owner_id=owner.id, status="published",
                         visibility="public", verified_at=now)
        private = Problem(title="private", description="B", owner_id=owner.id, status="published",
                          visibility="private", verified_at=now)
        failed = Problem(title="failed", description="C", owner_id=owner.id, status="published",
                         visibility="public", verified_at=now)
        db.add_all([public, private, failed])
        await db.flush()
        shared = ProblemTag(name="shared", color="#111111")
        locked = ProblemTag(name="locked-only", color="#222222")
        db.add_all([shared, locked])
        await db.flush()
        db.add_all([
            ProblemTagRelation(problem_id=public.id, tag_id=shared.id),
            ProblemTagRelation(problem_id=private.id, tag_id=locked.id),
            ProblemTagRelation(problem_id=failed.id, tag_id=shared.id),
        ])
        db.add_all(
            Submission(user_id=viewer.id, problem_id=p.id, language="cpp17", code="int main(){}",
                       status=status, submit_type="practice")
            for p, status in [(public, "wrong_answer"), (public, "accepted"), (public, "accepted"),
                              (private, "accepted"), (failed, "wrong_answer"), (failed, "wrong_answer")]
        )
        await db.commit()
        pid, locked_id, uid = public.id, private.id, viewer.id

    async def fetch_stats():
        response = await client.get("/api/v1/users/me/stats", headers=user_headers)
        assert response.json()["code"] == 0, response.text
        return response.json()["data"]

    def tag_counts(stats):
        return {tag["tag"]: (tag["attempted"], tag["solved"]) for tag in stats["tag_stats"]}

    initial = await fetch_stats()
    assert tag_counts(initial) == {"shared": (2, 1)}
    redis = await get_redis()
    cached = await redis.get(stats_cache_key(uid))
    assert cached is not None

    # A prior warm aggregate cache cannot keep a revoked tag or omit a new legal tag.
    async with SessionLocal() as db:
        (await db.get(Problem, pid)).visibility = "private"
        (await db.get(Problem, locked_id)).visibility = "public"
        await db.commit()
    after = await fetch_stats()
    assert tag_counts(after) == {"shared": (1, 0), "locked-only": (1, 1)}
    assert initial["summary"] == after["summary"]
    assert await redis.get(stats_cache_key(uid)) == cached
