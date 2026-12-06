"""在线验证结论更正与审计签收的专用接口。

通用资源路由之外，把“按原申请查询”“提交更正”“执行签收”“受理独立复核”
四个跨表动作单独暴露，避免把多表事务塞进单模块 CRUD。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException

from app.schemas import ActionResult, EntryPayload
from app.services.verification import (
    accept_review,
    execute_signoff,
    query_application,
    submit_correction,
)

router = APIRouter(prefix="/api/verify", tags=["验证更正"])


def _result(pair: tuple[dict[str, Any] | None, str]) -> ActionResult:
    entry, message = pair
    return ActionResult(ok=entry is not None, message=message, entry=entry)


@router.get("/application/{application_no}")
def read_application(application_no: str) -> dict[str, Any]:
    """按原申请查询所用结论、处理中的更正和已受理独立补核范围。"""
    payload = query_application(application_no)
    if payload is None:
        raise HTTPException(status_code=404, detail=f"原申请 {application_no} 不存在")
    return payload


@router.post("/corrections", response_model=ActionResult)
def create_correction(payload: EntryPayload) -> ActionResult:
    """提交结论更正/补查说明；同号重复提交只保留一份材料。"""
    return _result(submit_correction(payload.values))


@router.post("/signoffs", response_model=ActionResult)
def create_signoff(payload: EntryPayload) -> ActionResult:
    """验证端或审计端签收；审计签收同步复核待办。"""
    return _result(execute_signoff(payload.values))


@router.post("/reviews", response_model=ActionResult)
def create_review(payload: EntryPayload) -> ActionResult:
    """受理/批准只面向本轮更正的独立复核。"""
    return _result(accept_review(payload.values))
