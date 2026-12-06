"""在线验证更正/签收链路的场景测试。"""
from __future__ import annotations

from app.store import store
from app.services.verification import (
    accept_review,
    execute_signoff,
    query_application,
    submit_correction,
)


def _clean():
    for module in ("verify_correction", "verify_signoff", "verify_review", "verify_todo"):
        with store.edit(module):
            store.rows(module)[:] = []
    with store.edit("audit"):
        rows = store.rows("audit")
        rows[:] = [row for row in rows if row.get("操作类型") != "审计签收"]
    with store.edit("ocsp"):
        rows = store.rows("ocsp")
        rows[:] = [row for row in rows if row.get("验证编号") not in ("V4", "V5")]


def _seed_v4():
    with store.edit("ocsp"):
        rows = store.rows("ocsp")
        rows.append({
            "id": 4, "status": "已确认", "pending": False, "abnormal": False,
            "验证编号": "V4", "证书编号": "CERT-V4", "验证时间": "2026-12-01",
            "验证结果": "原结论：通过", "负责人": "验证员", "附注": "",
        })


def test_correction_then_supplement_and_signoff():
    _clean()
    _seed_v4()

    # 1. 结论更正先到，补查说明后到；第一次材料不完整，不能签收
    entry, msg = submit_correction({
        "更正编号": "C-V4-1", "原申请编号": "V4", "轮次": "1",
        "更正结论": "更正结论：不通过", "提交人": "验证员",
    })
    assert entry is not None and entry["材料状态"] == "缺补查说明"
    assert entry["status"] == "待补说明"

    blocked, reason = execute_signoff({
        "原申请编号": "V4", "签收方": "审计员",
        "更正编号": "C-V4-1", "轮次": "1", "采用结论": "更正结论：不通过",
        "核对单": "V4/更正1/轮次1",
    })
    assert blocked is None and "不完整" in reason

    # 既有原结论签收仍可查旧有效结论
    old, _ = execute_signoff({
        "原申请编号": "V4", "签收方": "验证员", "采用结论": "原结论：通过",
    })
    assert old is not None and old["采用结论"] == "原结论：通过"

    # 2. 补齐说明，重复提交同号更正只保留一份材料，变更只记一次
    filled, msg = submit_correction({
        "更正编号": "C-V4-1", "原申请编号": "V4", "轮次": "1",
        "补查说明": "补查：复核原始签名后维持不通过", "提交人": "验证员",
    })
    assert filled is not None and filled["材料状态"] == "完整"
    assert filled["变更次数"] == 2
    rows = [r for r in store.rows("verify_correction") if r["更正编号"] == "C-V4-1"]
    assert len(rows) == 1

    again, msg = submit_correction({
        "更正编号": "C-V4-1", "原申请编号": "V4", "轮次": "1",
        "更正结论": "更正结论：不通过",
        "补查说明": "补查：复核原始签名后维持不通过",
    })
    assert again is not None and again["变更次数"] == 2
    assert "重复" in msg
    assert len(store.rows("verify_correction")) == len(rows)

    # 3. 独立复核只面向本轮更正，批准后旧申请未办结也可先办
    review, _ = accept_review({
        "复核编号": "R-V4-1", "原申请编号": "V4", "更正编号": "C-V4-1",
        "轮次": "1", "状态": "已批准", "复核范围": "仅核对更正结论",
    })
    assert review is not None and review["旧申请办结"] is False

    # 4. 审计签收凭核对单，实际采用更正一轮；同步复核待办
    receipt, msg = execute_signoff({
        "原申请编号": "V4", "签收方": "审计员", "更正编号": "C-V4-1",
        "轮次": "1", "采用结论": "更正结论：不通过",
        "核对单": "验证更正核对单：C-V4-1/轮次1", "经办人": "审计员甲",
    })
    assert receipt is not None and receipt["采用轮次"] == "1"
    todo = store.rows("verify_todo")
    assert len(todo) == 1 and todo[0]["来源签收"] == receipt["回条编号"]

    # 5. 按原申请查询能查清所用结论、处理中的更正、已受理独立补核范围
    payload = query_application("V4")
    assert payload is not None
    assert payload["原结论"] == "原结论：通过"
    assert payload["所用结论"]["采用结论"] == "更正结论：不通过"
    assert payload["已受理独立补核范围"][0]["复核编号"] == "R-V4-1"
    assert payload["处理中的更正"] == []
    assert payload["是否允许新复核先办"] is True

    # 6. 已签收的原结论不被更正改写；同轮更正不重复办理
    applied = store.find("ocsp", 4)
    assert applied is not None and applied["验证结果"] == "原结论：通过"
    again_receipt, msg = execute_signoff({
        "原申请编号": "V4", "签收方": "审计员", "更正编号": "C-V4-1",
        "轮次": "1", "采用结论": "更正结论：不通过", "核对单": "复送",
    })
    assert again_receipt is not None and "不重复" in msg
    assert len(store.rows("verify_signoff")) == 2


def test_no_mixed_rounds_and_unauthorized_side():
    _clean()
    _seed_v4()
    submit_correction({
        "更正编号": "C-V4-1", "原申请编号": "V4", "轮次": "1",
        "更正结论": "更正结论：不通过", "补查说明": "说明一",
    })
    submit_correction({
        "更正编号": "C-V4-2", "原申请编号": "V4", "轮次": "2",
        "更正结论": "更正结论：部分通过", "补查说明": "说明二",
    })
    rejected, reason = execute_signoff({
        "原申请编号": "V4", "签收方": "审计员", "更正编号": "C-V4-1",
        "轮次": "2", "采用结论": "更正结论：不通过",
    })
    assert rejected is None and "不一致" in reason

    unauthorized, reason = execute_signoff({
        "原申请编号": "V4", "签收方": "旁听员", "采用结论": "原结论：通过",
    })
    assert unauthorized is None and "资格" in reason

    unnamed, reason = execute_signoff({
        "原申请编号": "V4", "签收方": "审计员", "更正编号": "C-V4-1",
        "轮次": "1", "核对单": "核对单",
    })
    assert unnamed is None and "未选择具体结论" in reason


def test_old_receipt_survives_new_round_and_audit_trace():
    _clean()
    _seed_v4()

    # 旧签收先办结，原结论可查
    old, _ = execute_signoff({
        "原申请编号": "V4", "签收方": "审计员", "采用结论": "原结论：通过",
        "核对单": "旧回条/原版",
    })
    assert old is not None

    # 更正缺补查说明时，旧有效结论仍可查，新审核不签收
    submit_correction({
        "更正编号": "C-V4-1", "原申请编号": "V4", "轮次": "1",
        "更正结论": "更正结论：不通过",
    })
    payload = query_application("V4")
    assert payload["所用结论"]["采用结论"] == "原结论：通过"
    assert payload["待接手去向"] == "验证员补齐补查说明"

    submit_correction({
        "更正编号": "C-V4-1", "原申请编号": "V4", "轮次": "1",
        "补查说明": "补查说明：维持不通过",
    })
    new, _ = execute_signoff({
        "原申请编号": "V4", "签收方": "审计员", "更正编号": "C-V4-1",
        "轮次": "1", "采用结论": "更正结论：不通过", "核对单": "核对单/轮次1",
    })
    assert new is not None
    payload = query_application("V4")
    # 旧回条仍在，新回条可查
    assert [row["回条编号"] for row in payload["签收回条"]] == [
        old["回条编号"], new["回条编号"],
    ]
    assert payload["所用结论"]["采用结论"] == "更正结论：不通过"
    # 审计记录留痕，且只留一条
    traces = [row for row in store.rows("audit") if row.get("操作类型") == "审计签收"]
    assert len(traces) == 2
    assert traces[-1]["附注"].startswith(new["回条编号"])

    # 同轮再签不重复办理、不再新增审计痕迹
    again, msg = execute_signoff({
        "原申请编号": "V4", "签收方": "审计员", "更正编号": "C-V4-1",
        "轮次": "1", "采用结论": "更正结论：不通过",
    })
    assert "不重复办理" in msg
    assert len([r for r in store.rows("audit") if r.get("操作类型") == "审计签收"]) == 2
    assert store.find("ocsp", 4)["验证结果"] == "原结论：通过"

    # 同号更正跨原申请不能复用
    other, msg = submit_correction({
        "更正编号": "C-V4-1", "原申请编号": "V5", "轮次": "1",
        "更正结论": "更正",
    })
    assert other is None
