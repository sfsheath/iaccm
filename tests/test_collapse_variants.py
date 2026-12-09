"""Ranked sub-forms/variants of one form family fold under the best-ranked member. Offline."""

from __future__ import annotations

from iaccm.agent.identify import RankedCandidate, _collapse_variants
from iaccm.catalog.models import FormRecord

ARS = "African Red Slip Ware"


def rec(i: str, ware: str = ARS) -> FormRecord:
    return FormRecord(id=i, ware=ware, vessel_class="dish")


def rc(i: str, score: float) -> RankedCandidate:
    return RankedCandidate(form_id=i, score=score, why="")


def test_variants_fold_under_best_member_and_order_is_kept() -> None:
    ids = ["African Red Slip Ware Form 59", "African Red Slip Ware Form 59B",
           "African Red Slip Ware Form 59A", "African Red Slip Ware Form 67"]
    by_id = {i: rec(i) for i in ids}
    scores = [0.9, 0.85, 0.8, 0.55]
    out = _collapse_variants([rc(i, s) for i, s in zip(ids, scores, strict=True)], by_id)
    assert [c.form_id for c in out] == [ids[0], ids[3]]
    assert out[0].variants == [ids[1], ids[2]]
    assert out[1].variants == []


def test_same_number_in_another_ware_is_not_folded() -> None:
    a, b = "African Red Slip Ware Form 59", "Late Roman C Ware Form 59"
    by_id = {a: rec(a), b: rec(b, ware="Late Roman C Ware")}
    out = _collapse_variants([rc(a, 0.9), rc(b, 0.8)], by_id)
    assert [c.form_id for c in out] == [a, b]
