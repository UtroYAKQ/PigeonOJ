"""admin 路由：按子域拆分，共享父包 router，URL 与注册顺序保持不变。"""
from importlib import import_module

from fastapi import APIRouter

router = APIRouter(prefix="/admin", tags=["admin"])

_SUBMODULES = (
    "users",
    "configs",
    "logs",
    "resources",
    "deletion",
    "resource_operations",
    "sandbox",
    "system",
    "reports",
    "community",
    "tags",
    "problems",
    "contests",
    "virtual",
    "homeworks",
    "problem_sets",
    "teams",
    "orgs",
)

for _name in _SUBMODULES:
    import_module(f"app.api.v1.admin.{_name}")
