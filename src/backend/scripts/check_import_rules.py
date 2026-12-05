"""分层导入规则机械检查（docs/architecture.md 技术分层架构）。

目标结构（对齐 vue-fastapi-admin 风格的按技术层分包）：
    app/api/v1/**       路由层（最上层）
    app/services/**     业务逻辑层（组合仓储完成业务规则）
    app/repositories/** 数据访问仓储层（纯 CRUD + 审计写入助手）
    app/rpc/**          判题网关基础设施（gRPC 服务与作业投递；gen/ 为生成代码）
    app/models/**       ORM 模型
    app/schemas/**      Pydantic 契约模型
    app/enums/**        全局枚举常量（纯净）
    app/core/**         核心设施（database / redis / storage / exceptions / dependency / middlewares / log / init_app）
    app/utils/**        纯工具（安全 / 响应信封 / 分页 / 校验）
    app/settings/**     配置

规则：
1. app.api 仅可被 api 层内部引用；其余任何层 import app.api 即违规（路由层不可被下穿依赖）
2. models / schemas 不得 import services / repositories / rpc（契约层不依赖业务逻辑）
3. enums 保持纯净：不得 import 其他应用分层；utils 不 import api / services / repositories / rpc / models / schemas
4. 豁免（组合根与工具链）：app/core/init_app.py（路由装配）、alembic/**、scripts/**、tests/**
5. 路由层（app/api/v1/**）不得直接 import app.services；服务一律经 app/api/deps.py Provider 注入
   （deps.py 是路由层唯一的 services 引用点，依赖注入约定见 docs/architecture.md）
6. 判题上下文（services/judge、repositories/judge、models/judge）禁止依赖比赛上下文
   （赛制经命令快照进提交行，满分基准 / 榜单回写经 ContestService 端口）；
   判题派发层（rpc/judge_jobs）禁止直查比赛模型
7. 路由层事务与判题基础设施收口（app/api/v1/**）：
   禁止 commit/rollback/flush、commit_and_dispatch、import app.rpc、直接使用 REGISTRY
   （提交由 Service 经 SubmissionDispatcher 端口完成，沙箱状态经 SandboxService Provider）
8. 服务方法体禁止自构协作者（app/services/**，__init__ 与自有聚合仓储除外）：
   禁止 XxxService(...) / XxxRepository(...)（跨上下文依赖一律构造注入 / Protocol 端口）
9-13. 角色查询 / Actor 装配 / 授权内核边界 / core 依赖方向（见下方实现）
14. 权限拒绝必须经统一出口：
    `_is_site_admin` 只作布尔查询，禁止 `if not _is_site_admin(...): raise ...`；
    `APIError(AUTH_FORBIDDEN)` 仅限业务不变量白名单，否则须同函数调用 require(...) / require_*

用法：
    python scripts/check_import_rules.py

退出码：0 = 通过；1 = 存在违规（逐条打印）。
"""
from __future__ import annotations

import ast
import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parent.parent
SCAN_ROOTS = (BACKEND_ROOT / "app",)  # 规则只约束应用源码；tests / scripts / alembic 豁免
LAYERS = ("api", "services", "repositories", "rpc", "models", "schemas", "enums", "core", "utils", "settings")
EXEMPT_FILES = {"app.core.init_app"}  # 组合根装配件：允许引用 api 层注册路由
# 规则 9：这些模块是角色定义 / 统一查询的提供方，允许直连 RoleRepository
ROLE_PROVIDER_MODULES = {
    "app.services.roles",
    "app.services.team",
    "app.services.org",
    "app.services.user",
}
# 规则 11：只有 ActorScope 可以装配 Actor（服务内其余位置必须复用 _actor_for）
ACTOR_WIRING_MODULES = {
    "app.services.actor_scope",
}
# 规则 14 白名单：这些方法内的 AUTH_FORBIDDEN 属业务不变量 / 资源状态，不是资源授权判定。
# 授权拒绝必须经 require(...) / require_* 出口；新增例外需在此显式登记。
ACCESS_RAISE_ALLOWLIST = {
    "app.services.judge:SubmissionService.create_contest_submission",
    "app.services.org.cases:OrgMemberCases.remove_member",
    "app.services.team.cases:TeamMemberCases.kick",
    "app.services.team.cases:TeamMemberCases.exit",
    "app.services.team.queries:TeamQueryCases.get_detail",
}


def _matches_any(module: str, prefixes: set[str]) -> bool:
    """模块本身或其后代命中（包化后 app.services.team.service 也属于 team 域）。"""
    return any(module == p or module.startswith(p + ".") for p in prefixes)


def layer_of(dotted_mod: str) -> str | None:
    """app.<layer>.<...> → <layer>；非应用分层模块返回 None。"""
    parts = dotted_mod.split(".")
    if len(parts) >= 2 and parts[0] == "app" and parts[1] in LAYERS:
        return parts[1]
    return None


def imported_targets(node: ast.AST, pkg: str) -> list[str]:
    """把 import 语句解析成被引用对象的绝对模块路径列表（含相对导入）。"""
    targets: list[str] = []
    if isinstance(node, ast.Import):
        targets.extend(alias.name for alias in node.names)
    elif isinstance(node, ast.ImportFrom) and node.module is not None:
        base = node.module if node.level == 0 else f"{pkg}.{node.module}"
        targets.append(base)
        for alias in node.names:
            targets.append(f"{base}.{alias.name}")
    return targets


def dotted(path: Path) -> str:
    """文件路径转模块名：a/b/c.py -> a.b.c；a/b/__init__.py -> a.b"""
    rel = path.resolve().relative_to(BACKEND_ROOT).as_posix()
    if rel.endswith("__init__.py"):
        rel = rel[: -len("__init__.py")]
    elif rel.endswith(".py"):
        rel = rel[: -len(".py")]
    return rel.replace("/", ".").rstrip(".")


def package_of(path: Path) -> str:
    mod = dotted(path)
    if path.name == "__init__.py":
        return mod
    return mod.rsplit(".", 1)[0]


def check_file(path: Path) -> list[str]:
    pkg = package_of(path)
    if dotted(path) in EXEMPT_FILES:
        return []
    own_layer = layer_of(pkg)
    problems: list[str] = []
    try:
        tree = ast.parse(path.read_text(encoding="utf-8-sig"))
    except SyntaxError as exc:
        return [f"{dotted(path)}: 语法错误：{exc}"]

    for node in ast.walk(tree):
        line = getattr(node, "lineno", "?")
        for target in imported_targets(node, pkg):
            # 规则 10：授权内核不得依赖业务/接口/数据层（角色与数据经消费方端口）
            if dotted(path).startswith("app.access") and target.startswith(
                ("app.services", "app.repositories", "app.api", "app.rpc")
            ):
                problems.append(
                    f"{dotted(path)}:{line}: 授权内核禁止依赖业务/接口/数据层（仅 models/enums/core.exceptions）-> {target}"
                )
                continue
            # 规则 12：core 只做基础设施，不得依赖业务服务/授权内核
            if dotted(path).startswith("app.core") and target.startswith(
                ("app.services", "app.access")
            ):
                problems.append(
                    f"{dotted(path)}:{line}: core 禁止依赖业务服务/授权内核 -> {target}"
                )
                continue
            # 规则 13：业务服务只经 app.access 公共 API，不 import 授权内核内部模块
            if dotted(path).startswith("app.services") and any(
                target == prefix or target.startswith(prefix + ".")
                for prefix in (
                    "app.access.context",
                    "app.access.decision",
                    "app.access.policy",
                    "app.access.policies",
                )
            ):
                problems.append(
                    f"{dotted(path)}:{line}: 业务服务只经 app.access 公共 API（不 import 内部模块）-> {target}"
                )
                continue
            target_layer = layer_of(target)
            if target_layer is None or target_layer == own_layer:
                continue
            # 规则 1：路由层只能被自己人 import
            if target_layer == "api":
                problems.append(f"{dotted(path)}:{line}: {own_layer} 层违规依赖路由层 -> {target}")
                continue
            # 规则 2：契约层不依赖业务逻辑
            if own_layer in ("models", "schemas") and target_layer in ("services", "repositories", "rpc"):
                problems.append(f"{dotted(path)}:{line}: {own_layer} 违规依赖业务层 {target_layer} -> {target}")
                continue
            # 规则 3：enums / utils 保持纯净
            if (own_layer == "enums" and target_layer != "enums") or (
                own_layer == "utils" and target_layer in ("api", "services", "repositories", "rpc", "models", "schemas")
            ):
                problems.append(f"{dotted(path)}:{line}: {own_layer} 违规依赖 {target_layer} -> {target}")
                continue
            # 规则 5：路由层经 app.api.deps Provider 注入服务，禁止直接依赖 services
            if dotted(path).startswith("app.api.v1") and target_layer == "services":
                problems.append(
                    f"{dotted(path)}:{line}: 路由层违规直接依赖 services（请经 app.api.deps Provider 注入）-> {target}"
                )
                continue
            # 规则 6：判题上下文禁止依赖比赛上下文（计分 / 榜单知识归属比赛上下文）
            _is_contest_module = target == "app.models.contest" or target.startswith("app.models.contest.") or (
                target == "app.services.contest" or target.startswith("app.services.contest.")
            ) or (target == "app.repositories.contest" or target.startswith("app.repositories.contest."))
            if dotted(path) in ("app.services.judge", "app.repositories.judge", "app.models.judge") and _is_contest_module:
                problems.append(
                    f"{dotted(path)}:{line}: 判题上下文禁止依赖比赛上下文（赛制经命令快照，满分/榜单经 ContestService 端口）-> {target}"
                )
                continue
            if dotted(path) == "app.rpc.judge_jobs" and (
                target == "app.models.contest" or target.startswith("app.models.contest.")
            ):
                problems.append(
                    f"{dotted(path)}:{line}: 判题派发层禁止直查比赛模型（满分基准经 ContestService.full_score_for）-> {target}"
                )
                continue
            # 规则 9：角色查询只经 TeamRolePort / OrgRolePort / RoleService，业务服务不得直连 RoleRepository
            if (
                dotted(path).startswith("app.services")
                and (
                    target == "app.repositories.role"
                    or target.startswith("app.repositories.role.")
                )
                and not _matches_any(dotted(path), ROLE_PROVIDER_MODULES)
            ):
                problems.append(
                    f"{dotted(path)}:{line}: 业务服务禁止直连 RoleRepository（改注入 TeamRolePort / OrgRolePort）-> {target}"
                )
                continue
            # 规则 11：业务服务不得直接构造 Actor（请求内统一经 ActorScope 缓存装配）
            if (
                dotted(path).startswith("app.services")
                and target in ("app.access.Actor", "app.access.context.Actor")
                and dotted(path) not in ACTOR_WIRING_MODULES
            ):
                problems.append(
                    f"{dotted(path)}:{line}: 业务服务禁止直接构造 Actor（经 ActorScope._actor_for 装配）-> {target}"
                )
                continue

    module = dotted(path)
    if module.startswith("app.api.v1"):
        problems.extend(check_api_boundary(module, tree))
    if module.startswith("app.services"):
        problems.extend(check_service_method_construction(module, tree))
        problems.extend(check_permission_exits(module, tree))
    return problems


SESSION_WRITE_METHODS = {"commit", "rollback", "flush"}
FORBIDDEN_ROUTER_NAMES = {"REGISTRY", "commit_and_dispatch"}


def check_api_boundary(module: str, tree: ast.AST) -> list[str]:
    """规则 7：路由层不得直接提交事务 / 依赖判题基础设施。"""
    problems: list[str] = []
    reported: set[tuple[int, str]] = set()
    for node in ast.walk(tree):
        line = getattr(node, "lineno", "?")
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            for target in imported_targets(node, module.rsplit(".", 1)[0]):
                if target == "app.rpc" or target.startswith("app.rpc."):
                    key = (line, target)
                    if key not in reported:
                        reported.add(key)
                        problems.append(f"{module}:{line}: 路由层禁止 import 判题基础设施 -> {target}")
        elif isinstance(node, ast.Name) and node.id in FORBIDDEN_ROUTER_NAMES:
            problems.append(
                f"{module}:{line}: 路由层禁止直接使用 {node.id}（提交经 Service 端口，沙箱状态经 Provider）"
            )
        elif isinstance(node, ast.Call):
            func = node.func
            if isinstance(func, ast.Attribute) and func.attr in SESSION_WRITE_METHODS:
                problems.append(
                    f"{module}:{line}: 路由层禁止 {func.attr}()（事务提交归属 Service / UnitOfWork）"
                )
    return problems


def check_service_method_construction(module: str, tree: ast.AST) -> list[str]:
    """规则 8：服务方法体不得自构 Service / Repository（构造注入或窄端口）。"""
    problems: list[str] = []
    for cls in (node for node in tree.body if isinstance(node, ast.ClassDef)):
        for fn in cls.body:
            if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            if fn.name in ("__init__", "__post_init__"):
                continue
            for node in ast.walk(fn):
                if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Name):
                    continue
                name = node.func.id
                if name.endswith(("Service", "Repository")):
                    line = getattr(node, "lineno", "?")
                    problems.append(
                        f"{module}:{line}: 服务方法体禁止自构协作者 {name}(...)（改为构造注入 / Protocol 端口）"
                    )
    return problems


def _calls_named(node: ast.AST, name: str) -> bool:
    """节点子树内是否存在 `xxx.<name>(...)` 调用。"""
    return any(
        isinstance(call, ast.Call)
        and isinstance(call.func, ast.Attribute)
        and call.func.attr == name
        for call in ast.walk(node)
    )


def _has_require_call(node: ast.AST) -> bool:
    """函数体内是否经统一授权出口（require / require_* / PolicySet）。"""
    for call in ast.walk(node):
        if not isinstance(call, ast.Call):
            continue
        func = call.func
        name = (
            func.id
            if isinstance(func, ast.Name)
            else func.attr
            if isinstance(func, ast.Attribute)
            else ""
        )
        printable = name.lstrip("_")
        if printable == "PolicySet" or printable.startswith("require"):
            return True
    return False


def _raises_auth_forbidden(node: ast.AST) -> bool:
    """函数体内是否直接 raise APIError(AUTH_FORBIDDEN, ...)。"""
    for call in ast.walk(node):
        if not isinstance(call, ast.Call):
            continue
        func = call.func
        name = (
            func.id
            if isinstance(func, ast.Name)
            else func.attr
            if isinstance(func, ast.Attribute)
            else ""
        )
        if name != "APIError" or not call.args:
            continue
        first = call.args[0]
        if isinstance(first, ast.Name) and first.id == "AUTH_FORBIDDEN":
            return True
    return False


def check_permission_exits(module: str, tree: ast.AST) -> list[str]:
    """规则 14：权限拒绝必须经统一出口。

    - `_is_site_admin` 只允许作布尔查询（展示 / owner-or-admin 组合），
      禁止 `if not _is_site_admin(...): raise ...` 自拼站点门；
    - `APIError(AUTH_FORBIDDEN)` 只能出现在业务不变量白名单，
      否则必须同函数内调用 require(...) / require_* / PolicySet。
    """
    problems: list[str] = []
    for fn in (
        node
        for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    ):
        for node in ast.walk(fn):
            if not isinstance(node, ast.If):
                continue
            test = node.test
            if not (isinstance(test, ast.UnaryOp) and isinstance(test.op, ast.Not)):
                continue
            if not _calls_named(test, "_is_site_admin"):
                continue
            if not any(isinstance(stmt, ast.Raise) for stmt in node.body):
                continue
            problems.append(
                f"{module}:{node.lineno}: 站点管理员拒绝须经 require_site_admin（禁止 if not _is_site_admin(...): raise）"
            )

    for cls in (node for node in tree.body if isinstance(node, ast.ClassDef)):
        for fn in cls.body:
            if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            key = f"{module}:{cls.name}.{fn.name}"
            if key in ACCESS_RAISE_ALLOWLIST:
                continue
            if _raises_auth_forbidden(fn) and not _has_require_call(fn):
                problems.append(
                    f"{module}:{fn.lineno}: 权限拒绝须经 require(...) / require_* 出口"
                    f"（{cls.name}.{fn.name}；业务不变量请登记 ACCESS_RAISE_ALLOWLIST）"
                )
    return problems


def main() -> int:
    all_problems: list[str] = []
    files = sorted(p for root in SCAN_ROOTS for p in root.rglob("*.py") if "__pycache__" not in p.parts)
    for path in files:
        all_problems.extend(check_file(path))
    if all_problems:
        print("导入规则检查未通过：")
        for p in all_problems:
            print(" -", p)
        return 1
    print(f"导入规则检查通过（{len(files)} 个文件）：api 不被下穿依赖，路由经 deps 注入服务，契约层与 utils 保持纯净。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
