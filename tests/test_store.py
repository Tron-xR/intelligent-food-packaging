import sqlite3
from pathlib import Path

import pytest

from app.engine import recommend
from app.schemas import (
    CommodityCategory,
    CommodityInput,
    EnvironmentInput,
    FeedbackInput,
    OutcomeRating,
    RecommendationRequest,
    RequirementsInput,
    StorageType,
)
from app.store import FeedbackConflictError, RecommendationStore


def make_request() -> RecommendationRequest:
    return RecommendationRequest(
        commodity=CommodityInput(
            name="Milk",
            category=CommodityCategory.DAIRY,
            moisture_content_pct=87,
            fat_content_pct=3.5,
            ph=6.6,
        ),
        requirements=RequirementsInput(desired_shelf_life_days=10),
        environment=EnvironmentInput(
            storage_type=StorageType.CHILLED,
            storage_temp_c=4,
            relative_humidity_pct=75,
            transport_mode="refrigerated_truck",
            transport_duration_hr=12,
        ),
    )


def test_sqlite_store_persists_recommendations_and_feedback(tmp_path: Path) -> None:
    store = RecommendationStore(tmp_path / "recommendations.sqlite3")
    response = store.record_recommendations(make_request(), recommend(make_request()))

    assert store.recommendation_count() == len(response.recommendations)
    recommendation_id = response.recommendations[0].recommendation_id
    assert recommendation_id is not None

    feedback = store.add_feedback(
        FeedbackInput(
            recommendation_id=recommendation_id,
            actual_shelf_life_days=9,
            outcome_rating=OutcomeRating.SUCCESSFUL,
        )
    )
    assert feedback.status == "recorded"

    with pytest.raises(FeedbackConflictError):
        store.add_feedback(
            FeedbackInput(
                recommendation_id=recommendation_id,
                outcome_rating=OutcomeRating.PARTIAL,
            )
        )


def test_history_filters_by_feedback_and_pages(tmp_path: Path) -> None:
    store = RecommendationStore(tmp_path / "recommendations.sqlite3")
    request = make_request()
    saved = store.record_recommendations(request, recommend(request)).recommendations
    rated_id = saved[0].recommendation_id
    assert rated_id is not None
    store.add_feedback(
        FeedbackInput(recommendation_id=rated_id, outcome_rating=OutcomeRating.PARTIAL)
    )

    history = store.list_recommendations(limit=10)
    assert [item.recommendation for item in history] == saved[::-1]
    assert history[0].request == request
    assert history[0].model_version == "rules-v3"
    assert history[0].feedback is None
    assert store.list_recommendations(limit=1, offset=1) == history[1:2]

    rated = store.list_recommendations(limit=10, with_feedback=True)
    assert [item.recommendation.recommendation_id for item in rated] == [rated_id]
    assert rated[0].feedback is not None
    assert rated[0].feedback.outcome_rating is OutcomeRating.PARTIAL
    assert rated[0].feedback.actual_shelf_life_days is None


def test_existing_database_gains_model_version_without_losing_rows(tmp_path: Path) -> None:
    path = tmp_path / "recommendations.sqlite3"
    request = make_request()
    RecommendationStore(path).record_recommendations(request, recommend(request))
    connection = sqlite3.connect(path)
    connection.execute("ALTER TABLE recommendations DROP COLUMN model_version")
    connection.commit()
    connection.close()

    upgraded = RecommendationStore(path)

    history = upgraded.list_recommendations(limit=10)
    assert len(history) == 3
    assert all(item.model_version is None for item in history)
