"""组织路由（docs/contracts.md §5 /orgs* 端点，统一前缀 /api/v1）。

组织角色经 user_roles（scope='org'）应用层判定；路由仅做 HTTP 装配，
权限 / 状态校验收敛在 OrgService。组织管理端点在 /admin 前缀（admin.py），
组织题库端点复用题库统一端点（见 problems.md），本路由不含题目管理动作。
"""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query

from app.api.deps import (
    OrgServiceDep,
    get_current_admin,
    get_current_user,
)
from app.models.user import User
from app.schemas.org import (
    OrgAdminFlag,
    OrgCreate,
    OrgDetail,
    OrgMemberAdd,
    OrgMemberCandidateOut,
    OrgMemberNote,
    OrgMemberOut,
    OrgSummary,
    OrgUpdate,
)
from app.schemas.problem import ProblemCreate, ProblemDetail, TeamProblemSummary
from app.schemas.problem_set import (
    OrgProblemSetCreate,
    ProblemSetDetail,
    ProblemSetItemAdd,
    ProblemSetItemMove,
    ProblemSetItemsArrange,
    ProblemSetItemsUpdate,
    ProblemSetSummary,
    ProblemSetUpdate,
)
from app.schemas.team import TeamCreate, TeamSummary
from app.utils.pagination import PaginatedResponse
from app.utils.response import ApiResponse, ok

router = APIRouter(prefix="/orgs", tags=["orgs"])


@router.post("", response_model=ApiResponse[OrgDetail])
async def create_org(
    body: OrgCreate,
    service: OrgServiceDep,
    user: User = Depends(get_current_admin),
) -> ApiResponse[OrgDetail]:
    """创建组织（站点 admin）：可同时任命初始组织管理员。"""
    detail = await service.create(user, body)
    return ok(detail)


@router.get("/mine", response_model=ApiResponse[PaginatedResponse[OrgSummary]])
async def list_my_orgs(
    service: OrgServiceDep,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    keyword: str | None = Query(default=None, max_length=64),
    user: User = Depends(get_current_user),
) -> ApiResponse[PaginatedResponse[OrgSummary]]:
    """我的组织列表（在册成员，创建时间倒序；keyword 模糊匹配组织名称）。"""
    items, total = await service.list_mine(user, page, page_size, keyword)
    return ok(PaginatedResponse(items=items, total=total, page=page, page_size=page_size))


@router.get("/{org_id}", response_model=ApiResponse[OrgDetail])
async def get_org(
    org_id: uuid.UUID,
    service: OrgServiceDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[OrgDetail]:
    """组织详情（组织成员可见，非成员 2003）。"""
    return ok(await service.get_detail(user, org_id))


@router.put("/{org_id}", response_model=ApiResponse[OrgDetail])
async def update_org(
    org_id: uuid.UUID,
    body: OrgUpdate,
    service: OrgServiceDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[OrgDetail]:
    """编辑组织信息（org_admin；缺省不动）。"""
    detail = await service.update(user, org_id, body)
    return ok(detail)


@router.delete("/{org_id}")
async def disband_org(
    org_id: uuid.UUID,
    service: OrgServiceDep,
    user: User = Depends(get_current_admin),
) -> ApiResponse[None]:
    """解散组织（软解散，仅站点 admin）：清理 org 授权与成员状态，题库题目归档。"""
    await service.disband(user, org_id)
    return ok(None)


@router.get("/{org_id}/members", response_model=ApiResponse[PaginatedResponse[OrgMemberOut]])
async def list_members(
    org_id: uuid.UUID,
    service: OrgServiceDep,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    keyword: str | None = Query(default=None, max_length=64),
    status: str | None = Query(default=None),
    user: User = Depends(get_current_user),
) -> ApiResponse[PaginatedResponse[OrgMemberOut]]:
    """组织成员列表（组织任意角色可查；keyword 模糊匹配昵称）。"""
    items, total = await service.list_members(user, org_id, status, page, page_size, keyword)
    return ok(PaginatedResponse(items=items, total=total, page=page, page_size=page_size))


@router.get(
    "/{org_id}/member-candidates",
    response_model=ApiResponse[list[OrgMemberCandidateOut]],
)
async def lookup_member_candidate(
    org_id: uuid.UUID,
    service: OrgServiceDep,
    email: str = Query(..., min_length=3, max_length=254),
    user: User = Depends(get_current_user),
) -> ApiResponse[list[OrgMemberCandidateOut]]:
    """按邮箱精确查找可添加的组织成员（org_admin / 站点 admin；仅 active）。"""
    return ok(await service.lookup_member_candidate(user, org_id, email))


@router.post("/{org_id}/members")
async def add_members(
    org_id: uuid.UUID,
    body: OrgMemberAdd,
    service: OrgServiceDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[None]:
    """直接添加成员（org_admin 拉人，可批量；已在册跳过）。"""
    await service.add_members(user, org_id, body)
    return ok(None)


@router.delete("/{org_id}/members/{user_id}")
async def remove_member(
    org_id: uuid.UUID,
    user_id: uuid.UUID,
    service: OrgServiceDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[None]:
    """移出成员（org_admin；最后一名 org_admin 3004）。"""
    await service.remove_member(user, org_id, user_id)
    return ok(None)


@router.put("/{org_id}/members/{user_id}/admin")
async def set_admin(
    org_id: uuid.UUID,
    user_id: uuid.UUID,
    body: OrgAdminFlag,
    service: OrgServiceDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[None]:
    """授予 / 撤销组织管理员（org_admin 或站点 admin；最后一名 3004）。"""
    await service.set_admin(user, org_id, user_id, body)
    return ok(None)


@router.put("/{org_id}/members/{user_id}/note")
async def set_member_note(
    org_id: uuid.UUID,
    user_id: uuid.UUID,
    body: OrgMemberNote,
    service: OrgServiceDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[None]:
    """设置成员备注（本人可备注自己；org_admin 可备注任意成员；空串 = 清除）。"""
    await service.set_member_note(user, org_id, user_id, body)
    return ok(None)


@router.post("/{org_id}/teams", response_model=ApiResponse[TeamSummary])
async def create_team(
    org_id: uuid.UUID,
    body: TeamCreate,
    service: OrgServiceDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[TeamSummary]:
    """在组织内创建团队（org_admin）：团队 org_id 落本组织，创建者自动 team_creator。"""
    summary = await service.create_team(user, org_id, body)
    return ok(summary)


@router.get("/{org_id}/teams", response_model=ApiResponse[PaginatedResponse[TeamSummary]])
async def list_teams(
    org_id: uuid.UUID,
    service: OrgServiceDep,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    keyword: str | None = Query(default=None, max_length=64),
    status: str | None = Query(default=None),
    user: User = Depends(get_current_user),
) -> ApiResponse[PaginatedResponse[TeamSummary]]:
    """组织名下团队列表（组织成员可见；带成员数与我的团队角色）。"""
    items, total = await service.list_teams(user, org_id, page, page_size, keyword, status)
    return ok(PaginatedResponse(items=items, total=total, page=page, page_size=page_size))


# ---- 组织题库（docs/contracts.md §5；管理动作复用 /problems/{id}/... 统一端点） ----


@router.get(
    "/{org_id}/problems", response_model=ApiResponse[PaginatedResponse[TeamProblemSummary]]
)
async def list_org_problems(
    org_id: uuid.UUID,
    service: OrgServiceDep,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    keyword: str | None = Query(default=None, max_length=128),
    status: str | None = Query(default=None),
    user: User = Depends(get_current_user),
) -> ApiResponse[PaginatedResponse[TeamProblemSummary]]:
    """组织题库列表：缺省仅 published；status='draft' 草稿视图（全组织草稿均可见，
    无个人私稿）；归档任何视图不返回；管理视图回填 needs_reverification。"""
    items, total = await service.list_problems(
        user, org_id, keyword=keyword, status=status, page=page, page_size=page_size
    )
    return ok(PaginatedResponse(items=items, total=total, page=page, page_size=page_size))


@router.post("/{org_id}/problems", response_model=ApiResponse[TeamProblemSummary])
async def create_org_problem(
    org_id: uuid.UUID,
    body: ProblemCreate,
    service: OrgServiceDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[TeamProblemSummary]:
    """组织题库直建题目（org_member）：visibility 恒 org_visible，owner_id 为创建人署名。"""
    return ok(await service.create_problem(user, org_id, body))


@router.get("/{org_id}/problems/{problem_id}", response_model=ApiResponse[ProblemDetail])
async def get_org_problem(
    org_id: uuid.UUID,
    problem_id: uuid.UUID,
    service: OrgServiceDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[ProblemDetail]:
    """组织题目详情（组织上下文统一入口）：归属校验后返回完整详情（含 can_manage）。"""
    return ok(await service.get_problem(user, org_id, problem_id))

# ---- 组织预设题单（docs/contracts.md §8；供团队一键导入） ----


@router.get(
    "/{org_id}/problem-sets",
    response_model=ApiResponse[PaginatedResponse[ProblemSetSummary]],
)
async def list_org_problem_sets(
    org_id: uuid.UUID,
    service: OrgServiceDep,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    keyword: str | None = Query(default=None, max_length=128),
    status: str | None = Query(default=None),
    user: User = Depends(get_current_user),
) -> ApiResponse[PaginatedResponse[ProblemSetSummary]]:
    """组织题单列表（组织成员可见；默认仅未下线，已下线仅组织管理员可见）。"""
    items, total = await service.list_problem_sets(
        user, org_id, keyword=keyword, status=status, page=page, page_size=page_size
    )
    return ok(PaginatedResponse(items=items, total=total, page=page, page_size=page_size))


@router.post("/{org_id}/problem-sets", response_model=ApiResponse[ProblemSetSummary])
async def create_org_problem_set(
    org_id: uuid.UUID,
    body: OrgProblemSetCreate,
    service: OrgServiceDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[ProblemSetSummary]:
    """创建组织预设题单（org_admin）：可见性恒 org_visible。"""
    return ok(await service.create_problem_set(user, org_id, body))


@router.get(
    "/{org_id}/problem-sets/arrangeable-problems",
    response_model=ApiResponse[PaginatedResponse[TeamProblemSummary]],
)
async def list_org_problem_set_arrangeable(
    org_id: uuid.UUID,
    service: OrgServiceDep,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    keyword: str | None = Query(default=None, max_length=128),
    user: User = Depends(get_current_user),
) -> ApiResponse[PaginatedResponse[TeamProblemSummary]]:
    """组织题单编排候选（org_admin）：已发布 +（本组织题 ∪ 全站公开题）。"""
    items, total = await service.list_arrangeable_problems(
        user, org_id, keyword=keyword, page=page, page_size=page_size
    )
    return ok(PaginatedResponse(items=items, total=total, page=page, page_size=page_size))


@router.get(
    "/{org_id}/problem-sets/{set_id}", response_model=ApiResponse[ProblemSetDetail]
)
async def get_org_problem_set(
    org_id: uuid.UUID,
    set_id: uuid.UUID,
    service: OrgServiceDep,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    user: User = Depends(get_current_user),
) -> ApiResponse[ProblemSetDetail]:
    """组织题单详情（组织成员门 + 归属校验；题目列表分页）。"""
    return ok(
        await service.get_problem_set_detail(
            user, org_id, set_id, page=page, page_size=page_size
        )
    )


@router.put(
    "/{org_id}/problem-sets/{set_id}", response_model=ApiResponse[ProblemSetSummary]
)
async def update_org_problem_set(
    org_id: uuid.UUID,
    set_id: uuid.UUID,
    body: ProblemSetUpdate,
    service: OrgServiceDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[ProblemSetSummary]:
    """编辑组织题单元信息（org_admin；缺省不动）。"""
    return ok(await service.update_problem_set(user, org_id, set_id, body))


@router.put("/{org_id}/problem-sets/{set_id}/items", response_model=ApiResponse[None])
async def replace_org_problem_set_items(
    org_id: uuid.UUID,
    set_id: uuid.UUID,
    body: ProblemSetItemsUpdate,
    service: OrgServiceDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[None]:
    """编排组织题单题目（org_admin；全量替换，候选=本组织题 ∪ 全站公开题）。"""
    await service.replace_problem_set_items(user, org_id, set_id, body)
    return ok(None)


@router.put(
    "/{org_id}/problem-sets/{set_id}/items/batch",
    response_model=ApiResponse[None],
)
async def arrange_org_problem_set_items(
    org_id: uuid.UUID,
    set_id: uuid.UUID,
    body: ProblemSetItemsArrange,
    service: OrgServiceDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[None]:
    """编排组织题单题目：按页整页批量提交（删除 / 本页重排 / 末尾追加，统一保存）。"""
    await service.arrange_problem_set_items(user, org_id, set_id, body)
    return ok(None)


@router.post(
    "/{org_id}/problem-sets/{set_id}/items", response_model=ApiResponse[None]
)
async def add_org_problem_set_item(
    org_id: uuid.UUID,
    set_id: uuid.UUID,
    body: ProblemSetItemAdd,
    service: OrgServiceDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[None]:
    """编排组织题单题目：向末尾添加单题（增量，org_admin）。"""
    await service.add_problem_set_item(user, org_id, set_id, body.problem_id)
    return ok(None)


@router.delete(
    "/{org_id}/problem-sets/{set_id}/items/{problem_id}",
    response_model=ApiResponse[None],
)
async def remove_org_problem_set_item(
    org_id: uuid.UUID,
    set_id: uuid.UUID,
    problem_id: uuid.UUID,
    service: OrgServiceDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[None]:
    """编排组织题单题目：移除单题（增量，org_admin）。"""
    await service.remove_problem_set_item(user, org_id, set_id, problem_id)
    return ok(None)


@router.put(
    "/{org_id}/problem-sets/{set_id}/items/{problem_id}/position",
    response_model=ApiResponse[None],
)
async def move_org_problem_set_item(
    org_id: uuid.UUID,
    set_id: uuid.UUID,
    problem_id: uuid.UUID,
    body: ProblemSetItemMove,
    service: OrgServiceDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[None]:
    """编排组织题单题目：移动单题到指定位置（增量，org_admin）。"""
    await service.move_problem_set_item(
        user, org_id, set_id, problem_id, body.position
    )
    return ok(None)


@router.post(
    "/{org_id}/problem-sets/{set_id}/archive",
    response_model=ApiResponse[ProblemSetSummary],
)
async def archive_org_problem_set(
    org_id: uuid.UUID,
    set_id: uuid.UUID,
    service: OrgServiceDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[ProblemSetSummary]:
    """下线组织题单（org_admin；不做物理删除）。"""
    return ok(await service.archive_problem_set(user, org_id, set_id))
