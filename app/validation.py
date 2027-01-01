"""Expert-review sheet and pilot accuracy report.

python -m app.validation export review.csv
python -m app.validation report
"""

from __future__ import annotations

import csv
import math
import sys
from pathlib import Path
from typing import Any

from app.engine import recommend
from app.knowledge_base import COMMODITY_REFERENCE
from app.schemas import OutcomeRating, RecommendationRecord, RecommendationRequest
from app.store import RecommendationStore

CASES_PER_CATEGORY = 8


def review_cases() -> list[tuple[dict[str, Any], RecommendationRequest]]:
    """Spread cases over every category, each at its sourced storage temperature."""
    groups: dict[str, list[dict[str, Any]]] = {}
    for record in COMMODITY_REFERENCE:
        if not any(record["shelf_life"].values()):
            continue
        groups.setdefault(record["category"], []).append(record)
    cases = []
    for category, records in groups.items():
        for record in records[:: math.ceil(len(records) / CASES_PER_CATEGORY)]:
            storage = next(
                key for key in ("chilled", "ambient", "frozen") if record["shelf_life"].get(key)
            )
            shelf_life = record["shelf_life"][storage]
            produce = category == "fresh_produce"
            request = RecommendationRequest.model_validate(
                {
                    "commodity": {
                        "name": record["name"],
                        "category": category,
                        "moisture_content_pct": record["moisture_content_pct"],
                        "fat_content_pct": record["fat_content_pct"],
                        "ph": 7 if record["ph"] is None else record["ph"],
                        "respiration_rate_ml_co2_per_kg_hr": record[
                            "respiration_rate_ml_co2_per_kg_hr"
                        ],
                    },
                    "requirements": {
                        "desired_shelf_life_days": max(1, math.floor(shelf_life["days"][0]))
                    },
                    "environment": {
                        "storage_type": storage,
                        "storage_temp_c": shelf_life["temp_c"],
                        "relative_humidity_pct": 90 if produce else 60,
                        "transport_mode": "local_delivery",
                        "transport_duration_hr": 24,
                    },
                }
            )
            cases.append((record, request))
    return cases


def export_review(path: Path) -> int:
    """Write the sheet, refusing to overwrite one an expert may have filled in."""
    cases = review_cases()
    with path.open("x", newline="", encoding="utf-8-sig") as file:
        writer = csv.writer(file)
        writer.writerow(
            [
                "food", "category", "storage", "temp_c", "target_days", "model_version",
                "option_1", "option_2", "option_3", "option_1_otr", "option_1_wvtr",
                "option_1_thickness_um", "gas_mix_o2_co2_n2", "shelf_life_days", "warnings",
                "expert_verdict (accept/change/reject)", "expert_material",
                "expert_shelf_life_days", "expert_reason", "reviewer", "review_date",
            ]
        )  # fmt: skip
        for _, request in cases:
            response = recommend(request)
            first = response.recommendations[0]
            names = [item.material for item in response.recommendations]
            gas = first.specs.map_gas_mix
            low, high = first.predicted_shelf_life_range_days
            writer.writerow(
                [
                    request.commodity.name,
                    request.commodity.category.value,
                    request.environment.storage_type.value,
                    request.environment.storage_temp_c,
                    request.requirements.desired_shelf_life_days,
                    response.model_version,
                    *names,
                    *[""] * (3 - len(names)),
                    first.specs.otr_cc_m2_day.replace("-", " to "),
                    first.specs.wvtr_g_m2_day.replace("-", " to "),
                    first.specs.thickness_micron.replace("-", " to "),
                    "" if gas is None else f"{gas.o2_pct:g} / {gas.co2_pct:g} / {gas.n2_pct:g}",
                    f"{low} to {high}",
                    " | ".join(response.warnings),
                    *[""] * 6,
                ]
            )
    return len(cases)


def pilot_report(records: list[RecommendationRecord]) -> list[str]:
    """Compare predicted with observed shelf life, for each model version and category."""
    groups: dict[tuple[str, str], list[RecommendationRecord]] = {}
    for record in records:
        if record.feedback is not None:
            key = (record.model_version or "unknown", record.request.commodity.category.value)
            groups.setdefault(key, []).append(record)
    if not groups:
        return ["No pilot outcomes recorded yet. Accuracy is unknown."]

    lines = []
    for (version, category), items in sorted(groups.items()):
        successes = 0
        errors = []
        inside = 0
        for item in items:
            assert item.feedback is not None
            successes += item.feedback.outcome_rating is OutcomeRating.SUCCESSFUL
            actual = item.feedback.actual_shelf_life_days
            if actual is not None:
                errors.append(item.recommendation.predicted_shelf_life_days - actual)
                low, high = item.recommendation.predicted_shelf_life_range_days
                inside += low <= actual <= high
        line = f"{version} {category}: {len(items)} outcomes, {successes} successful"
        if errors:
            mae = sum(map(abs, errors)) / len(errors)
            bias = sum(errors) / len(errors)
            line += (
                f"; {len(errors)} measured, mean absolute error {mae:.1f} days, "
                f"bias {bias:+.1f} days, {inside} inside the predicted range"
            )
        lines.append(line)
    return lines


def main(arguments: list[str]) -> int:
    if len(arguments) == 2 and arguments[0] == "export":
        path = Path(arguments[1])
        try:
            count = export_review(path)
        except FileExistsError:
            print(f"{path} already exists; choose another name.", file=sys.stderr)
            return 1
        print(f"Wrote {count} cases to {path}.")
        return 0
    if arguments == ["report"]:
        # A negative SQLite limit means no limit.
        records = RecommendationStore().list_recommendations(limit=-1, with_feedback=True)
        print("\n".join(pilot_report(records)))
        return 0
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
