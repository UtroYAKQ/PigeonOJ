"""Feature switches save through the admin API and gate actual community writes."""
from __future__ import annotations

import pytest
from httpx import AsyncClient

from .test_community import _create_problem, _flush_redis, _publish_problem

KEY = "community.feature_switches"
ADMIN_URL = "/api/v1/admin/configs"
DEFAULTS = {"plaza": True, "comments": True, "solutions": True}


async def _get_config(client, headers):
    response = await client.get(f"{ADMIN_URL}?category=community", headers=headers)
    assert response.json()["code"] == 0, response.text
    return next(row for row in response.json()["data"] if row["config_key"] == KEY)


async def _save(client, headers, config_id, value):
    return await client.put(
        ADMIN_URL, json={"items": [{"id": config_id, "config_value": value}]}, headers=headers,
    )


async def test_legacy_config_save_controls_writes_and_preserves_reads(client, admin_headers, user_headers):
    config_id = (await _get_config(client, admin_headers))["id"]
    pid = (await _create_problem(client, admin_headers))["id"]
    await _publish_problem(pid)
    solution_url = f"/api/v1/problems/{pid}/solutions"
    solution_payload = {"title": "已有题解", "content": "x", "status": "published"}
    solution = await client.post(solution_url, json=solution_payload, headers=user_headers)
    assert solution.json()["code"] == 0, solution.text
    sid = solution.json()["data"]["id"]
    plaza_url = "/api/v1/plaza"
    plaza_payload = {"title": "已有广场帖子", "description": "x"}
    plaza = await client.post(plaza_url, json=plaza_payload, headers=user_headers)
    assert plaza.json()["code"] == 0, plaza.text
    comment_url = "/api/v1/comments"
    comment_payload = {"target_type": "solution", "target_id": sid, "content": "已有评论"}
    comment = await client.post(comment_url, json=comment_payload, headers=user_headers)
    assert comment.json()["code"] == 0, comment.text

    # A stale configuration page may still submit the old singular keys.
    response = await _save(client, admin_headers, config_id, {
        "post": False, "comment": False, "solution": False, "custom": True,
    })
    assert response.json()["code"] == 0, response.text
    listed = (await _get_config(client, admin_headers))["config_value"]
    assert listed == {"plaza": False, "comments": False, "solutions": False, "custom": True}

    for url, payload in (
        (solution_url, solution_payload), (plaza_url, plaza_payload), (comment_url, comment_payload),
    ):
        response = await client.post(url, json=payload, headers=user_headers)
        assert response.json()["code"] == 3002, response.text
    for url in (solution_url, plaza_url, f"{comment_url}?target_type=solution&target_id={sid}"):
        response = await client.get(url)
        assert response.json()["code"] == 0, response.text
        assert response.json()["data"]["items"]

    # Canonical names reopen the features without changing unrelated data.
    response = await _save(client, admin_headers, config_id, {**DEFAULTS, "custom": True})
    assert response.json()["code"] == 0, response.text
    await _flush_redis()
    for url, payload in (
        (solution_url, {"title": "新题解", "content": "y", "status": "published"}),
        (plaza_url, {"title": "新广场帖子", "description": "y"}),
        (comment_url, {**comment_payload, "content": "新评论"}),
    ):
        response = await client.post(url, json=payload, headers=user_headers)
        assert response.json()["code"] == 0, response.text


@pytest.mark.parametrize(("incoming", "expected"), [
    (
        {"plaza": False, "post": True, "codes": True, "comments": False, "comment": True,
         "solutions": True, "solution": False, "custom": False},
        {"plaza": False, "comments": False, "solutions": True, "custom": False},
    ),
    ({"post": True, "codes": False}, {**DEFAULTS, "plaza": False}),
    ({}, DEFAULTS),
])
async def test_config_save_precedence_and_defaults(client, admin_headers, incoming, expected):
    config_id = (await _get_config(client, admin_headers))["id"]
    response = await _save(client, admin_headers, config_id, incoming)
    assert response.json()["code"] == 0, response.text
    assert (await _get_config(client, admin_headers))["config_value"] == expected


@pytest.mark.parametrize("invalid", [None, [], "invalid", {"comments": "false"}, {"post": 0}])
async def test_invalid_feature_switch_value_rejected(
    client: AsyncClient, admin_headers: dict[str, str], invalid,
):
    config_id = (await _get_config(client, admin_headers))["id"]
    response = await _save(client, admin_headers, config_id, invalid)
    assert response.status_code == 400, response.text
    assert response.json()["code"] == 1001, response.text
    assert (await _get_config(client, admin_headers))["config_value"] == DEFAULTS
