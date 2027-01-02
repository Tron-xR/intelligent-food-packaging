import csv
from pathlib import Path

import pytest

from app.engine import recommend
from app.schemas import FeedbackInput, OutcomeRating
from app.store import RecommendationStore
from app.validation import export_review, pilot_report, review_cases


def test_review_sheet_covers_every_category_and_is_never_overwritten(tmp_path: Path) -> None:
    path = tmp_path / "review.csv"
    count = export_review(path)

    with path.open(encoding="utf-8-sig", newline="") as file:
        rows = list(csv.DictReader(file))
    assert len(rows) == count
    assert 30 <= count <= 50
    assert len({row["category"] for row in rows}) == 7
    assert all(row["option_1"] and not row["reviewer"] for row in rows)
    with pytest.raises(FileExistsError):
        export_review(path)


def test_pilot_report_measures_error_bias_and_range() -> None:
    store = RecommendationStore(":memory:")
    assert "No pilot outcomes" in pilot_report([])[0]

    _, request = review_cases()[0]
    saved = store.record_recommendations(request, recommend(request)).recommendations
    predicted = saved[0].predicted_shelf_life_days
    for item, actual, rating in (
        (saved[0], predicted, OutcomeRating.SUCCESSFUL),
        (saved[1], saved[1].predicted_shelf_life_days + 100, OutcomeRating.PARTIAL),
    ):
        store.add_feedback(
            FeedbackInput(
                recommendation_id=item.recommendation_id or "",
                actual_shelf_life_days=actual,
                outcome_rating=rating,
            )
        )

    lines = pilot_report(store.list_recommendations(limit=-1, with_feedback=True))

    assert len(lines) == 1
    assert "2 outcomes, 1 successful; 2 measured" in lines[0]
    assert "error 50.0 days, bias -50.0 days, 1 inside" in lines[0]
