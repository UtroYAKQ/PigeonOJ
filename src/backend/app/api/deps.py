"""路由层依赖装配点（组合根，docs/architecture.md 依赖注入约定）。

路由层一律通过本模块获取依赖（FastAPI Annotated 注入）：
- 认证身份与 `XxxServiceDep` 服务 Provider 均从 deps 导入；路由不直接 import
  `app.services`、`app.core.dependency`、`get_db` / `SessionLocal`；
- Provider 负责构造 service/repo 与跨上下文端口装配（组合根）；接口使用 Protocol，
  以便测试经 `dependency_overrides` 替换；
- 同一请求内多个 Provider 共享请求级 db 会话（FastAPI 依赖缓存，get_db 单例）；
- 事务提交归属 Service（get_db 出口统一 commit），路由不再显式 commit。
"""
from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
# 认证身份依赖：定义在 core.dependency（services 也复用），路由层统一经本模块导入
from app.core.dependency import (  # noqa: F401 —— re-export 供路由层导入
    get_bearer_token,
    get_current_user,
    get_optional_user,
)



from app.access import Actor, require_site_admin

from app.models.user import User
from app.utils.security import hash_token
from app.schemas.admin import SitePublicConfig
from app.repositories.homework import HomeworkRepository
from app.repositories.problem import ProblemRepository
from app.repositories.problem_set import ProblemSetRepository

from app.services.admin import (
    AdminConfigService,
    LogService,
    ReportService,
    SandboxService,
    SystemStatusService,
    TeamAdminService,
)
from app.services.admin.deletion import DeletionService, DeletionKind as DeletionKind
from app.services.admin.resources import ResourceService
from app.services.storage_guard import StorageInventoryService
from app.services.community import CommunityService
from app.services.inbox import InboxService
from app.services.contest import ContestService
from app.services.file import FileService
from app.services.judge import (
    GatewaySubmissionDispatcher,
    SelfTestService,
    SubmissionService,
)
from app.services.org import OrgService
from app.services.problem import ProblemService
from app.services.problem.importer import ProblemImportService
from app.services.problem_set import ProblemSetService
from app.services.roles import RoleService
from app.services.system_config import ConfigService, get_site_public_configs
from app.services.tag import TagService
from app.services.team import TeamService
from app.services.contest.team import TeamContestCases
from app.services.problem.team import TeamProblemCases
from app.services.team.homework import HomeworkCases
from app.services.problem_set.team import TeamProblemSetCases
from app.services.user.code_drafts import CodeDraftService
from app.services.user import AuthService, UserEntryService, UserService

SessionDep = Annotated[AsyncSession, Depends(get_db)]
"""请求级数据库会话（仅供 Provider 构造 / 系统基础端点使用，路由不提交事务）。"""


def get_current_token_hash(request: Request) -> str:
    """当前请求 Bearer token 哈希（会话管理路由用，路由不再手工解析凭证）。"""
    return hash_token(get_bearer_token(request) or "")


# ---- 基础设施 Provider ----


def get_config_service(db: SessionDep) -> ConfigService:
    return ConfigService(db)


ConfigServiceDep = Annotated[ConfigService, Depends(get_config_service)]


def get_dispatcher(db: SessionDep) -> GatewaySubmissionDispatcher:
    """交题收尾适配器：commit → dispatch（判题 rpc 在业务侧的唯一触点）。"""
    return GatewaySubmissionDispatcher(db)


SubmissionDispatcherDep = Annotated[GatewaySubmissionDispatcher, Depends(get_dispatcher)]


# ---- 各上下文服务 Provider ----


def get_user_service(db: SessionDep) -> UserService:
    return UserService(db)


UserServiceDep = Annotated[UserService, Depends(get_user_service)]


def get_auth_service(
    db: SessionDep,
    users: UserServiceDep,
    config: ConfigServiceDep,
) -> AuthService:
    """认证服务：用户公开视图（UserViewPort）与配置服务构造注入。"""
    return AuthService(db, config=config, user_view=users)


AuthServiceDep = Annotated[AuthService, Depends(get_auth_service)]


def get_tag_service(db: SessionDep) -> TagService:
    return TagService(db)


TagServiceDep = Annotated[TagService, Depends(get_tag_service)]


def get_role_service(db: SessionDep) -> RoleService:
    """统一角色查询服务：TeamRolePort / OrgRolePort 的公共实现。"""
    return RoleService(db)


RoleServiceDep = Annotated[RoleService, Depends(get_role_service)]


async def get_current_admin(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> User:
    """管理员依赖：非 admin 访问管理端点抛 2003（docs/contracts.md §12）。"""
    actor = await Actor.load(current_user, global_roles=RoleService(db))
    await require_site_admin(actor)
    return current_user


def get_problem_service(db: SessionDep, roles: RoleServiceDep) -> ProblemService:
    return ProblemService(db, org_roles=roles)


ProblemServiceDep = Annotated[ProblemService, Depends(get_problem_service)]


def get_user_entry_service(
    db: SessionDep, problems: ProblemServiceDep
) -> UserEntryService:
    """用户域「题目权限校验入口」装配：注入题目详情端口（错题本 / 最近提交共用）。"""
    return UserEntryService(db, problem_detail=problems)


UserEntryServiceDep = Annotated[UserEntryService, Depends(get_user_entry_service)]


def get_problem_import_service(db: SessionDep) -> ProblemImportService:
    return ProblemImportService(db)


ProblemImportServiceDep = Annotated[ProblemImportService, Depends(get_problem_import_service)]


def get_submission_service(
    db: SessionDep,
    problems: ProblemServiceDep,
    dispatcher: SubmissionDispatcherDep,
    config: ConfigServiceDep,
) -> SubmissionService:
    """判题服务：验题 / 派发 / 容量端口与配置服务构造注入。"""
    return SubmissionService(
        db,
        verification=problems,
        dispatcher=dispatcher,
        config=config,
        capacity=dispatcher,
    )


SubmissionServiceDep = Annotated[SubmissionService, Depends(get_submission_service)]


def get_self_test_service(db: SessionDep, config: ConfigServiceDep) -> SelfTestService:
    return SelfTestService(db, config=config)


SelfTestServiceDep = Annotated[SelfTestService, Depends(get_self_test_service)]


def get_file_service() -> FileService:
    """FileService 无状态（不持有 db 会话）。"""
    return FileService()


FileServiceDep = Annotated[FileService, Depends(get_file_service)]


def get_team_service(db: SessionDep, config: ConfigServiceDep) -> TeamService:
    return TeamService(db, config=config)


TeamServiceDep = Annotated[TeamService, Depends(get_team_service)]


def get_problem_set_service(
    db: SessionDep,
    problems: ProblemServiceDep,
    roles: RoleServiceDep,
    submissions: SubmissionServiceDep,
    dispatcher: SubmissionDispatcherDep,
) -> ProblemSetService:
    """题单服务：题库详情 / 角色端口 / 提交创建与派发端口构造注入。"""
    return ProblemSetService(
        db,
        problem_detail=problems,
        team_roles=roles,
        org_roles=roles,
        submission_creator=submissions,
        dispatcher=dispatcher,
    )


ProblemSetServiceDep = Annotated[ProblemSetService, Depends(get_problem_set_service)]


def get_contest_service(
    db: SessionDep,
    config: ConfigServiceDep,
    submissions: SubmissionServiceDep,
    problems: ProblemServiceDep,
    roles: RoleServiceDep,
    dispatcher: SubmissionDispatcherDep,
    self_test: SelfTestServiceDep,
) -> ContestService:
    """比赛服务：判题上下文端口（ContestSubmissionPort）、题库详情 / 角色端口 / 派发端口装配。"""
    return ContestService(
        db,
        submitter=submissions,
        dispatcher=dispatcher,
        problem_detail=problems,
        submission_detail=submissions,
        team_roles=roles,
        config=config,
        self_test=self_test,
    )


ContestServiceDep = Annotated[ContestService, Depends(get_contest_service)]


def get_org_service(
    db: SessionDep,
    problems: ProblemServiceDep,
    problem_sets: ProblemSetServiceDep,
) -> OrgService:
    """组织服务：组织题库 / 组织题单视图经端口装配（避免路由层跨 Service 串联）。"""
    return OrgService(db, problems=problems, problem_sets=problem_sets)


OrgServiceDep = Annotated[OrgService, Depends(get_org_service)]


def get_problem_team_cases(
    db: SessionDep,
    problems: ProblemServiceDep,
    teams: TeamServiceDep,
    submissions: SubmissionServiceDep,
    roles: RoleServiceDep,
    self_test: SelfTestServiceDep,
    dispatcher: SubmissionDispatcherDep,
) -> TeamProblemCases:
    return TeamProblemCases(
        db,
        problems=problems,
        teams=teams,
        submissions=submissions,
        problem_repo=ProblemRepository(db),
        team_roles=roles,
        self_test=self_test,
        dispatcher=dispatcher,
    )


ProblemTeamCasesDep = Annotated[TeamProblemCases, Depends(get_problem_team_cases)]


def get_set_team_cases(
    db: SessionDep,
    teams: TeamServiceDep,
    problems: ProblemServiceDep,
    problem_sets: ProblemSetServiceDep,
    submissions: SubmissionServiceDep,
    roles: RoleServiceDep,
    self_test: SelfTestServiceDep,
    dispatcher: SubmissionDispatcherDep,
) -> TeamProblemSetCases:
    return TeamProblemSetCases(
        db,
        teams=teams,
        problems=problems,
        problem_sets=problem_sets,
        submissions=submissions,
        problem_repo=ProblemRepository(db),
        set_repo=ProblemSetRepository(db),

        team_roles=roles,
        org_roles=roles,
        self_test=self_test,
        dispatcher=dispatcher,
    )


SetTeamCasesDep = Annotated[TeamProblemSetCases, Depends(get_set_team_cases)]


def get_homework_cases(
    db: SessionDep,
    teams: TeamServiceDep,
    problems: ProblemServiceDep,
    submissions: SubmissionServiceDep,
    roles: RoleServiceDep,
    self_test: SelfTestServiceDep,
    dispatcher: SubmissionDispatcherDep,
) -> HomeworkCases:
    return HomeworkCases(
        db, teams=teams, problems=problems, submissions=submissions, team_roles=roles,
        problem_repo=ProblemRepository(db), homework_repo=HomeworkRepository(db), org_roles=roles,
        set_repo=ProblemSetRepository(db), self_test=self_test, dispatcher=dispatcher,
    )


HomeworkCasesDep = Annotated[HomeworkCases, Depends(get_homework_cases)]


def get_contest_team_cases(
    db: SessionDep,
    contests: ContestServiceDep,
    roles: RoleServiceDep,
) -> TeamContestCases:
    return TeamContestCases(db, contests=contests, team_roles=roles)


ContestTeamCasesDep = Annotated[TeamContestCases, Depends(get_contest_team_cases)]


def get_code_draft_service(
    db: SessionDep,
    problems: ProblemServiceDep,
    personal: UserEntryServiceDep,
    organizations: OrgServiceDep,
    teams: ProblemTeamCasesDep,
    problem_sets: ProblemSetServiceDep,
    team_sets: SetTeamCasesDep,
    contests: ContestServiceDep,
    team_contests: ContestTeamCasesDep,
    homework: HomeworkCasesDep,
) -> CodeDraftService:
    return CodeDraftService(db, problems=problems, personal=personal, organizations=organizations,
        teams=teams, problem_sets=problem_sets, team_sets=team_sets, contests=contests,
        team_contests=team_contests, homework=homework)


CodeDraftServiceDep = Annotated[CodeDraftService, Depends(get_code_draft_service)]


def get_community_service(
    db: SessionDep,
    problems: ProblemServiceDep,
    config: ConfigServiceDep,
    roles: RoleServiceDep,
    contests: ContestServiceDep,
) -> CommunityService:
    """社区服务：题目可见性复用 ProblemService；题解入口门控经 ContestAccessPort。"""
    return CommunityService(
        db, problems, config, team_roles=roles, contest_access=contests
    )


CommunityServiceDep = Annotated[CommunityService, Depends(get_community_service)]


def get_inbox_service(db: SessionDep, community: CommunityServiceDep, files: FileServiceDep) -> InboxService:
    return InboxService(db, community, files)


InboxServiceDep = Annotated[InboxService, Depends(get_inbox_service)]


# ---- admin 组合层服务（用例门面，非独立上下文）----


def get_admin_config_service(db: SessionDep) -> AdminConfigService:
    return AdminConfigService(db)


AdminConfigServiceDep = Annotated[AdminConfigService, Depends(get_admin_config_service)]


def get_resource_service(db: SessionDep, problems: ProblemServiceDep) -> ResourceService:
    return ResourceService(db, problems)


ResourceServiceDep = Annotated[ResourceService, Depends(get_resource_service)]


def get_storage_inventory(db: SessionDep) -> StorageInventoryService:
    return StorageInventoryService(db)


StorageInventoryDep = Annotated[StorageInventoryService, Depends(get_storage_inventory)]


def get_log_service(db: SessionDep) -> LogService:
    return LogService(db)


LogServiceDep = Annotated[LogService, Depends(get_log_service)]


def get_report_service(db: SessionDep) -> ReportService:
    return ReportService(db)


ReportServiceDep = Annotated[ReportService, Depends(get_report_service)]


def get_sandbox_service() -> SandboxService:
    """SandboxService 走 Redis 注册表 / 网关节点视图，不持有 db 会话。"""
    return SandboxService()


SandboxServiceDep = Annotated[SandboxService, Depends(get_sandbox_service)]


def get_system_status_service() -> SystemStatusService:
    """服务器状态服务只读采样快照，不持有 db 会话。"""
    return SystemStatusService(SandboxService())


SystemStatusServiceDep = Annotated[SystemStatusService, Depends(get_system_status_service)]


def get_team_admin_service(
    teams: TeamServiceDep,
    problem_team: ProblemTeamCasesDep,
    set_team: SetTeamCasesDep,
    contest_team: ContestTeamCasesDep,
    homework_team: HomeworkCasesDep,
) -> TeamAdminService:
    """管理后台团队视图：团队基础信息 + 各域团队用例汇总。"""
    return TeamAdminService(teams, problem_team, set_team, contest_team, homework_team)


TeamAdminServiceDep = Annotated[TeamAdminService, Depends(get_team_admin_service)]


# ---- 系统基础 ----


async def get_site_configs(db: SessionDep) -> SitePublicConfig:
    return await get_site_public_configs(db)


SiteConfigsDep = Annotated[SitePublicConfig, Depends(get_site_configs)]


def get_deletion_service(db: SessionDep) -> DeletionService:
    return DeletionService(db)


DeletionServiceDep = Annotated[DeletionService, Depends(get_deletion_service)]
