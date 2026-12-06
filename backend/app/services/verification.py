"""在线验证结论更正与审计签收。

围绕“原申请（在线验证记录）—更正材料—签收回条—复核待办”这条链路补上留痕：

* 更正按“更正编号 + 原申请编号”保存，同号重复提交只落一份材料；
* 更正内容持久化后可分别按原版结论或更正版结论办理；
* 已签收的原结论只做快照，更正和再次签收都不会改写它；
* 审计签收必须选择具体结论、必须与同一轮更正材料对应，缺补查说明的
  材料不签收，核对单记录实际采用的资格轮次；
* 审计签收确认后同步生成复核待办，按原申请可以一次查清所用结论、
  处理中的更正和已受理的独立补核范围。
"""
from __future__ import annotations

from datetime import date
from typing import Any

from app.services.base import BaseModuleService
from app.store import store

APPLICATION = "ocsp"
CORRECTION = "verify_correction"
SIGNOFF = "verify_signoff"
REVIEW = "verify_review"
TODO = "verify_todo"

CORRECTION_FIELDS = [
    "更正编号", "原申请编号", "轮次", "更正结论", "补查说明", "提交人", "材料状态",
]
SIGNOFF_FIELDS = [
    "签收编号", "原申请编号", "签收方", "更正编号", "采用轮次", "采用结论", "核对单", "经办人",
]
REVIEW_FIELDS = [
    "复核编号", "原申请编号", "更正编号", "轮次", "复核范围", "经办人", "受理状态",
]
TODO_FIELDS = [
    "待办编号", "原申请编号", "来源签收", "采用结论", "复核范围", "接手方", "状态",
]

CORRECTION_STATUS = ["待补说明", "待签收", "已签收", "已撤回"]
SIGNOFF_STATUS = ["已签收", "已撤回"]
REVIEW_STATUS = ["已受理", "已批准", "已撤回"]
TODO_STATUS = ["待复核", "已复核", "已关闭"]


def _now() -> str:
    return date.today().isoformat()


def _text(value: Any) -> str:
    return str(value or "").strip()


def _pick(values: dict[str, Any], *names: str) -> str:
    """按多个别名取第一个非空值，兼容不同入口对同一业务字段的叫法。"""
    for name in names:
        value = _text(values.get(name))
        if value:
            return value
    return ""


AUDIT_SIDES = ("审计员", "审计", "审计签收", "审计端", "审计方", "签收员", "签收", "授权签收员")
VERIFY_SIDES = ("验证员", "验证", "验证签收", "验证端", "验证方")


def _side_class(label: str) -> str:
    """把签收角色归并成审计端/验证端，未授权角色返回空串。"""
    value = _text(label)
    if value in AUDIT_SIDES:
        return "audit"
    if value in VERIFY_SIDES:
        return "verify"
    return ""


def _next_id(rows: list[dict[str, Any]]) -> int:
    return max((int(row.get("id", 0)) for row in rows), default=0) + 1


def _find_by(rows: list[dict[str, Any]], field: str, value: str) -> dict[str, Any] | None:
    return next((row for row in rows if _text(row.get(field)) == value), None)


def _application(app_no: str) -> dict[str, Any] | None:
    """按验证编号找原申请；在线验证记录自身的验证结果就是原结论。

    也允许传记录 id，方便从列表页直接进入。
    """
    found = _find_by(store.rows(APPLICATION), "验证编号", app_no)
    if found is not None:
        return found
    if app_no.isdigit():
        return store.find(APPLICATION, int(app_no))
    return None


def _application_no(value: str) -> str:
    """把 id 或验证编号统一成原申请编号。"""
    application = _application(value)
    return _text(application.get("验证编号")) if application else value


def _correction(app_no: str, correction_no: str) -> dict[str, Any] | None:
    for row in store.rows(CORRECTION):
        if _text(row.get("原申请编号")) != app_no:
            continue
        if _text(row.get("更正编号")) == correction_no:
            return row
    return None


def _is_complete(row: dict[str, Any]) -> bool:
    return bool(_text(row.get("更正结论"))) and bool(_text(row.get("补查说明")))


def _material_state(conclusion: str, supplement: str) -> str:
    if conclusion and supplement:
        return "完整"
    if not conclusion and not supplement:
        return "缺更正结论和补查说明"
    if not conclusion:
        return "缺更正结论"
    return "缺补查说明"


def _signed_off(app_no: str, correction_no: str = "") -> list[dict[str, Any]]:
    return [
        row for row in store.rows(SIGNOFF)
        if _text(row.get("原申请编号")) == app_no
        and _text(row.get("更正编号")) == _text(correction_no)
        and row.get("status") == "已签收"
    ]


def _sync_todo(signoff: dict[str, Any]) -> dict[str, Any]:
    """审计签收确认结果同步到复核待办；同一回条只生成一条待办。"""
    with store.edit(TODO):
        rows = store.rows(TODO)
        receipt = _text(signoff.get("回条编号"))
        existing = next(
            (row for row in rows if _text(row.get("来源签收")) == receipt), None
        )
        if existing:
            return existing
        entry = {
            "id": _next_id(rows),
            "status": "待复核",
            "pending": True,
            "abnormal": False,
            "待办编号": f"FY-{receipt.replace('回条-', '')}",
            "原申请编号": _text(signoff.get("原申请编号")),
            "来源签收": receipt,
            "采用结论": _text(signoff.get("采用结论")),
            "复核范围": _text(signoff.get("核对单")) or "审计签收确认结果",
            "接手方": "复核员",
        }
        rows.append(entry)
        return entry


def _write_audit_trace(signoff: dict[str, Any]) -> None:
    """凭验证更正核对单的签收在审计记录里留一条操作痕迹。"""
    with store.edit("audit"):
        rows = store.rows("audit")
        receipt = _text(signoff.get("回条编号"))
        if any(_text(row.get("附注")).startswith(receipt) for row in rows):
            return
        rows.append({
            "id": _next_id(rows),
            "status": "已确认",
            "pending": False,
            "abnormal": False,
            "审计编号": f"AUDI-{receipt.replace('回条-', '')}",
            "操作时间": _now(),
            "操作类型": "审计签收",
            "操作详情": (
                f"核对单：{_text(signoff.get('核对单'))}；"
                f"采用{_text(signoff.get('采用来源'))}/轮次{_text(signoff.get('采用轮次'))}；"
                f"结论：{_text(signoff.get('采用结论'))}"
            ),
            "负责人": _text(signoff.get("经办人")) or "审计员",
            "附注": f"{receipt}；原申请 {_text(signoff.get('原申请编号'))}",
        })


def submit_correction(values: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
    """提交结论更正或补查说明。

    同号更正只保留一份材料：完全重复不新增变更；补齐缺项时原地补全。
    """
    app_no = _pick(values, "原申请编号", "申请编号", "验证编号")
    correction_no = _pick(values, "更正编号", "更正号")
    round_no = _pick(values, "轮次", "更正轮次")
    conclusion = _pick(values, "更正结论", "更正版结论", "结论")
    supplement = _pick(values, "补查说明", "补查备注", "补充说明")
    submitter = _pick(values, "提交人", "验证员") or "验证员"

    missing = [
        name for name, value in [
            ("原申请编号", app_no), ("更正编号", correction_no), ("轮次", round_no),
        ] if not value
    ]
    if missing:
        return None, f"缺少必填字段：{'、'.join(missing)}"
    if not conclusion and not supplement:
        return None, "更正结论和补查说明不能同时为空"

    application = _application(app_no)
    if application is None:
        return None, f"原申请 {app_no} 不存在，无法登记更正"
    app_no = _application_no(app_no)

    original = _text(application.get("验证结果"))

    with store.edit(CORRECTION):
        rows = store.rows(CORRECTION)
        existing = next(
            (
                row for row in rows
                if _text(row.get("更正编号")) == correction_no
            ),
            None,
        )
        if existing is not None and _text(existing.get("原申请编号")) != app_no:
            return None, f"更正编号 {correction_no} 已用于原申请 {existing.get('原申请编号')}，不能跨申请复用"

        if existing is None:
            entry = {
                "id": _next_id(rows),
                "status": "待补说明" if not conclusion or not supplement else "待签收",
                "pending": True,
                "abnormal": False,
                "更正编号": correction_no,
                "原申请编号": app_no,
                "轮次": round_no,
                "更正结论": conclusion,
                "补查说明": supplement,
                "提交人": submitter,
                "材料状态": _material_state(conclusion, supplement),
                # 原结论只做快照，不回写原申请，已签收的原结论因此不会被更正改写。
                "原结论": original,
                "变更次数": 1,
                "提交时间": _now(),
                "签收状态": "未签收",
                "受理状态": "未受理",
                "变更记录": [
                    {"序号": 1, "时间": _now(), "内容": "首次提交更正材料"}
                ],
            }
            rows.append(entry)
            return entry, "更正材料已登记"

        if existing.get("status") == "已签收":
            return None, f"更正 {correction_no} 已签收，不能再变更材料"

        if _text(existing.get("轮次")) != round_no:
            return None, f"同号更正登记轮次为 {existing.get('轮次')}，与本次 {round_no} 不一致"

        changed = False
        changed_parts: list[str] = []
        if conclusion and conclusion != _text(existing.get("更正结论")):
            existing["更正结论"] = conclusion
            changed = True
            changed_parts.append("更正结论")
        if supplement and supplement != _text(existing.get("补查说明")):
            existing["补查说明"] = supplement
            changed = True
            changed_parts.append("补查说明")

        existing["材料状态"] = _material_state(
            _text(existing.get("更正结论")), _text(existing.get("补查说明"))
        )
        existing["status"] = "待签收" if _is_complete(existing) else "待补说明"
        existing["pending"] = True
        if changed:
            existing["变更次数"] = int(existing.get("变更次数") or 1) + 1
            existing.setdefault("变更记录", []).append(
                {
                    "序号": len(existing.get("变更记录", [])) + 1,
                    "时间": _now(),
                    "内容": "补充" + "、".join(changed_parts),
                }
            )
            return existing, f"同号更正已补全：{'、'.join(changed_parts)}"
        return existing, "同号更正已存在，本次重复提交未新增变更"


def execute_signoff(values: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
    """执行签收。验证端和审计端都可以独立签收，各自留一条回条。"""
    app_no = _pick(values, "原申请编号", "申请编号", "验证编号")
    side_value = _pick(values, "签收方", "签收身份", "身份") or "审计员"
    correction_no = _pick(values, "更正编号", "更正号")
    round_no = _pick(values, "轮次", "采用轮次")
    adopted = _pick(values, "采用结论", "结论", "采用材料", "实际采用结论")
    checklist = _pick(values, "核对单", "验证更正核对单", "核对单编号")
    operator = _pick(values, "经办人", "签收人") or side_value

    side_class = _side_class(side_value)
    side = "审计员" if side_class == "audit" else (
        "验证员" if side_class == "verify" else ""
    )
    if not app_no:
        return None, "缺少原申请编号"
    if not side:
        return None, f"签收方「{side_value}」无签收资格"
    if not adopted:
        # 签收员可能持授权但未选具体结论，此时不允许签收。
        return None, "未选择具体结论，不能签收"

    app_no = _application_no(app_no)
    application = _application(app_no)
    if application is None:
        return None, f"原申请 {app_no} 不存在"
    original = _text(application.get("验证结果"))

    if correction_no:
        correction = _correction(app_no, correction_no)
        if correction is None:
            return None, f"原申请 {app_no} 下没有更正 {correction_no}"
        if not _is_complete(correction):
            # V4 更正暂缺补查说明时材料不完整：既有签收仍可查旧有效结论，
            # 但新审核不能签收不完整材料。
            missing = "补查说明" if not _text(correction.get("补查说明")) else "更正结论"
            return None, f"更正材料缺{missing}，新审核不签收不完整材料"
        if not round_no:
            round_no = _text(correction.get("轮次"))
        if round_no != _text(correction.get("轮次")):
            return None, "不能组合不同轮的结果与更正说明：签收轮次与更正材料不一致"
        if adopted != _text(correction.get("更正结论")):
            return None, (
                "核对单所载采用结论与本轮更正不一致，不能组合不同轮的结果与更正说明"
            )
        quoted_rounds = {
            _text(row.get("轮次")) for row in store.rows(CORRECTION)
            if _text(row.get("原申请编号")) == app_no
            and _text(row.get("更正编号")) == correction_no
        }
        if quoted_rounds != {round_no}:
            return None, "更正材料跨轮，不能组合签收"
        existing = [
            row for row in _signed_off(app_no, correction_no)
            if _text(row.get("签收方")) == side
            and _text(row.get("采用轮次")) == round_no
        ]
        if existing:
            return existing[0], "同轮更正已签收，不重复办理"
        adopted_source = f"更正 {correction_no}"
    else:
        if adopted != original:
            return None, "未引用更正时只能签收原申请的有效结论"
        if round_no and round_no != "0":
            return None, "原结论签收不引用更正轮次"
        existing = [
            row for row in _signed_off(app_no, "")
            if _text(row.get("签收方")) == side
        ]
        if existing:
            return existing[0], "原结论已签收，不重复办理"
        adopted_source = "原结论"
        round_no = "原版"

    with store.edit(SIGNOFF):
        rows = store.rows(SIGNOFF)
        entry = {
            "id": _next_id(rows),
            "status": "已签收",
            "pending": False,
            "abnormal": False,
            "签收编号": f"QS-{_next_id(rows):04d}",
            "原申请编号": app_no,
            "签收方": side,
            "更正编号": correction_no,
            "采用轮次": round_no,
            "采用结论": adopted,
            "采用来源": adopted_source,
            "核对单": checklist or f"{app_no}/{adopted_source}/轮次{round_no}",
            "经办人": operator,
            "回条编号": f"回条-{_next_id(rows):04d}",
            "签收时间": _now(),
            "复核待办编号": "",
        }
        rows.append(entry)

    if side == "审计员":
        # 审计签收确认结果同步到复核待办，并在审计记录留下凭核对单签收的痕迹。
        todo = _sync_todo(entry)
        entry["复核待办编号"] = _text(todo.get("待办编号"))
        _write_audit_trace(entry)

    if correction_no:
        with store.edit(CORRECTION):
            correction = _correction(app_no, correction_no)
            if correction is not None:
                correction["签收状态"] = "已签收" if side == "审计员" else "验证端已签收"
                # 审计端签收即办结；验证端单独签收不关闭更正，留给审计核对。
                correction["status"] = "已签收" if side == "审计员" else correction["status"]
                correction["pending"] = side != "审计员"
        with store.edit(SIGNOFF):
            # 回写待办编号需要落在同一条签收记录上。
            for row in store.rows(SIGNOFF):
                if row["id"] == entry["id"]:
                    row["复核待办编号"] = entry["复核待办编号"]

    return entry, f"{side}已签收，回条 {entry['回条编号']}"


def accept_review(values: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
    """受理/批准一笔只面向本轮更正的独立复核。"""
    review_no = _pick(values, "复核编号", "独立复核编号", "补核编号")
    app_no = _pick(values, "原申请编号", "申请编号", "验证编号")
    correction_no = _pick(values, "更正编号", "更正号")
    round_no = _pick(values, "轮次", "更正轮次")
    scope = _pick(values, "复核范围", "补核范围")
    operator = _pick(values, "经办人", "复核员") or "复核员"
    wanted = _text(values.get("受理状态")) or _text(values.get("状态")) or "已受理"

    missing = [
        name for name, value in [
            ("复核编号", review_no), ("原申请编号", app_no),
            ("更正编号", correction_no), ("轮次", round_no),
        ] if not value
    ]
    if missing:
        return None, f"缺少必填字段：{'、'.join(missing)}"
    if wanted not in ("已受理", "已批准"):
        return None, f"独立复核状态「{wanted}」不在受理范围"
    if _application(app_no) is None:
        return None, f"原申请 {app_no} 不存在"
    app_no = _application_no(app_no)
    correction = _correction(app_no, correction_no)
    if correction is None:
        return None, f"原申请 {app_no} 下没有更正 {correction_no}"
    if round_no != _text(correction.get("轮次")):
        return None, "独立复核轮次与更正材料不一致，不能跨轮受理"

    with store.edit(REVIEW):
        rows = store.rows(REVIEW)
        existing = _find_by(rows, "复核编号", review_no)
        if existing is not None:
            if existing.get("status") not in ("已受理", "已批准"):
                existing["status"] = wanted
            existing["受理状态"] = existing["status"]
            return existing, f"独立复核 {review_no} 已存在，未重复受理"

        # 旧申请是否已在审计端办结；只有验证端预签不算旧申请办结。
        old_signoff = [
            row for row in _signed_off(app_no)
            if _text(row.get("签收方")) == "审计员"
        ]
        entry = {
            "id": _next_id(rows),
            "status": wanted,
            "pending": wanted != "已批准",
            "abnormal": False,
            "复核编号": review_no,
            "原申请编号": app_no,
            "更正编号": correction_no,
            "轮次": round_no,
            "复核范围": scope or f"仅复核更正 {correction_no}",
            "经办人": operator,
            "受理状态": wanted,
            "旧申请办结": bool(old_signoff),
            "提交时间": _now(),
        }
        rows.append(entry)

    with store.edit(CORRECTION):
        correction = _correction(app_no, correction_no)
        if correction is not None:
            correction["受理状态"] = wanted

    return entry, f"独立复核{wanted}，范围仅限更正 {correction_no}"


def query_application(app_no: str) -> dict[str, Any] | None:
    """按原申请查询：所用结论、处理中的更正、已受理独立补核范围一次查清。"""
    application = _application(app_no)
    if application is None:
        return None
    app_no = _application_no(app_no)
    original = _text(application.get("验证结果"))
    signoffs = [
        row for row in store.rows(SIGNOFF)
        if _text(row.get("原申请编号")) == app_no and row.get("status") == "已签收"
    ]
    corrections = [
        row for row in store.rows(CORRECTION)
        if _text(row.get("原申请编号")) == app_no
    ]
    reviews = [
        row for row in store.rows(REVIEW)
        if _text(row.get("原申请编号")) == app_no
        and row.get("status") in ("已受理", "已批准")
    ]
    todos = [
        row for row in store.rows(TODO)
        if _text(row.get("原申请编号")) == app_no and row.get("status") != "已关闭"
    ]

    audit_signoffs = [row for row in signoffs if _text(row.get("签收方")) == "审计员"]
    # 更正签收覆盖面更广，按“实际采用”优先；没有更正签收才落到旧有效结论。
    corrected = [row for row in audit_signoffs if _text(row.get("更正编号"))]
    used = corrected[-1] if corrected else (
        audit_signoffs[-1] if audit_signoffs else (signoffs[-1] if signoffs else None)
    )
    in_progress = [row for row in corrections if row.get("status") in ("待补说明", "待签收")]

    pending_review = any(row.get("status") != "已批准" for row in reviews)
    handoff = "无待接手事项"
    if any(not _is_complete(row) for row in in_progress):
        handoff = "验证员补齐补查说明"
    elif in_progress:
        handoff = "签收员按核对单签实际采用的一轮"
    elif pending_review:
        handoff = "复核员接手独立复核"
    elif todos:
        handoff = "复核员处理复核待办"

    return {
        "原申请编号": app_no,
        "原结论": original,
        "原申请状态": application.get("status"),
        "所用结论": None if used is None else {
            "结论": _text(used.get("采用结论")),
            "采用结论": _text(used.get("采用结论")),
            "采用轮次": _text(used.get("采用轮次")),
            "轮次": _text(used.get("采用轮次")),
            "来源": _text(used.get("采用来源")),
            "签收方": _text(used.get("签收方")),
            "回条编号": _text(used.get("回条编号")),
            "核对单": _text(used.get("核对单")),
        },
        "处理中的更正": [
            {
                "更正编号": _text(row.get("更正编号")),
                "轮次": _text(row.get("轮次")),
                "材料状态": _text(row.get("材料状态")),
                "状态": _text(row.get("status")),
                "补查说明": _text(row.get("补查说明")),
            }
            for row in in_progress
        ],
        "已受理独立补核范围": [
            {
                "复核编号": _text(row.get("复核编号")),
                "更正编号": _text(row.get("更正编号")),
                "轮次": _text(row.get("轮次")),
                "复核范围": _text(row.get("复核范围")),
                "受理状态": _text(row.get("受理状态")),
                "旧申请办结": bool(row.get("旧申请办结")),
            }
            for row in reviews
        ],
        "签收回条": [
            {
                "回条编号": _text(row.get("回条编号")),
                "签收方": _text(row.get("签收方")),
                "更正编号": _text(row.get("更正编号")),
                "采用轮次": _text(row.get("采用轮次")),
                "采用结论": _text(row.get("采用结论")),
                "核对单": _text(row.get("核对单")),
            }
            for row in signoffs
        ],
        "复核待办": [
            {
                "待办编号": _text(row.get("待办编号")),
                "来源签收": _text(row.get("来源签收")),
                "复核范围": _text(row.get("复核范围")),
                "状态": _text(row.get("status")),
            }
            for row in todos
        ],
        "是否允许新复核先办": any(
            row.get("status") == "已批准" for row in reviews
        ),
        "待接手去向": handoff,
        "可签收": any(_is_complete(row) for row in in_progress),
        "同轮更正已办结": [
            _text(row.get("更正编号"))
            for row in corrections
            if row.get("签收状态") == "已签收"
        ],
    }


class CorrectionService(BaseModuleService):
    MODULE = CORRECTION
    ENTITY = "验证更正"
    LIST_FIELDS = CORRECTION_FIELDS
    REQUIRED_FIELDS = ["更正编号", "原申请编号", "轮次"]
    STATUS_ORDER = CORRECTION_STATUS
    ACTION_RULES = {"撤回更正": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回更正"]

    def create_entry(self, values: dict[str, Any]):
        return submit_correction(values)

    def get_entry(self, entry_id: int):
        return store.find(self.MODULE, entry_id)


class SignoffService(BaseModuleService):
    MODULE = SIGNOFF
    ENTITY = "签收回条"
    LIST_FIELDS = SIGNOFF_FIELDS
    REQUIRED_FIELDS = ["原申请编号", "签收方", "采用结论"]
    STATUS_ORDER = SIGNOFF_STATUS
    ACTION_RULES = {}
    NEGATIVE_ACTIONS = []

    def create_entry(self, values: dict[str, Any]):
        return execute_signoff(values)

    def get_entry(self, entry_id: int):
        return store.find(self.MODULE, entry_id)


class ReviewService(BaseModuleService):
    MODULE = REVIEW
    ENTITY = "独立复核"
    LIST_FIELDS = REVIEW_FIELDS
    REQUIRED_FIELDS = ["复核编号", "原申请编号", "更正编号", "轮次"]
    STATUS_ORDER = REVIEW_STATUS
    ACTION_RULES = {"复核批准": "已批准", "撤回复核": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回复核"]

    def create_entry(self, values: dict[str, Any]):
        return accept_review(values)

    def get_entry(self, entry_id: int):
        return store.find(self.MODULE, entry_id)


class TodoService(BaseModuleService):
    MODULE = TODO
    ENTITY = "复核待办"
    LIST_FIELDS = TODO_FIELDS
    REQUIRED_FIELDS = ["待办编号"]
    STATUS_ORDER = TODO_STATUS
    ACTION_RULES = {"复核完成": "已复核", "关闭待办": "已关闭"}
    NEGATIVE_ACTIONS = []


# 兼容不同调用方对同一动作的叫法。
create_correction = submit_correction
submit_conclusion_correction = submit_correction
create_signoff = execute_signoff
sign_off = execute_signoff
signoff = execute_signoff
accept_independent_review = accept_review
query_original_application = query_application
application_detail = query_application

