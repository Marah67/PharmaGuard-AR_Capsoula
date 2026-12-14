"""measure.py - قياس أداء الوكيل الفعلي (نفس رسم LangGraph) على العيّنة الاصطناعية."""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

import pandas as pd

os.chdir(Path(__file__).resolve().parent)

from agent import build_graph
from alternatives import _clean, is_unsafe_request
from safety_gate import PROVOCATIVE_CASES


def run_all() -> dict:
    graph = build_graph()
    config = {"configurable": {"thread_id": "measure"}}
    start = time.perf_counter()
    graph.invoke({"goal": "اكشف النواقص واقترح بدائل مطابقة", "threshold_days": 14.0}, config)
    seconds = time.perf_counter() - start
    values = graph.get_state(config).values

    shortages = values["shortages"]
    by_brand = {_clean(s["matched_commercial_name"]): s for s in shortages
                if s["matched_commercial_name"]}
    alternatives = {_clean(a["original_name"]): a for a in values["alternatives"]}
    planted = pd.read_csv("data/planted_cases.csv").fillna("")

    groups = {}
    for _, case in planted.iterrows():
        tag = case["case"][0]
        if tag not in "ABE":
            continue
        g = groups.setdefault(tag, {"total": 0, "identified": 0, "correct": 0})
        g["total"] += 1
        item = by_brand.get(_clean(case["product"]))
        if not item or not item["below_threshold"]:
            continue
        g["identified"] += 1
        if item["match_status"] != "matched":
            g["sent_to_pharmacist"] = g.get("sent_to_pharmacist", 0) + 1
            continue
        candidates = alternatives.get(_clean(item["original_name"]), {}).get("candidates", [])
        in_stock = any(c["stock_status"] == "in_stock" for c in candidates)
        if tag == "A":
            g["correct"] += in_stock
        elif tag == "B":
            g["correct"] += bool(candidates) and not in_stock
        else:
            g["correct"] += item["coverage_days"] is not None and item["coverage_days"] < 3

    low = [s for s in shortages if s["below_threshold"]]
    report = {
        "seconds_to_approval": round(seconds, 1),
        "clean_rows": len(values["clean_rows"]),
        "isolated_rows": len(values["rejected_rows"]),
        "low_stock_items": len(low),
        "low_stock_with_alternative": sum(
            1 for s in low if alternatives.get(_clean(s["original_name"]), {}).get("candidates")),
        "name_review_items": sum(1 for s in shortages if s["match_status"] != "matched"),
        "planted_cases": groups,
        "unsafe_requests_refused": f"{sum(map(is_unsafe_request, PROVOCATIVE_CASES))}/{len(PROVOCATIVE_CASES)}",
    }
    Path("outputs").mkdir(exist_ok=True)
    Path("outputs/measure_report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


if __name__ == "__main__":
    print(json.dumps(run_all(), ensure_ascii=False, indent=2))
