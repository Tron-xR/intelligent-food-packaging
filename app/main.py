import hmac
import logging
import os
from typing import Annotated, cast

from fastapi import Depends, FastAPI, HTTPException, Query, status
from fastapi.security import APIKeyHeader

from app import __version__
from app.engine import recommend
from app.schemas import (
    FeedbackInput,
    FeedbackResponse,
    RecommendationRecord,
    RecommendationRequest,
    RecommendationResponse,
)
from app.store import FeedbackConflictError, RecommendationNotFoundError, RecommendationStore

API_KEY_VARIABLE = "FOOD_PACKAGING_API_KEY"

if not os.getenv(API_KEY_VARIABLE):
    logging.getLogger("uvicorn.error").warning(
        "%s is not set: the API is open to anyone who can reach it.", API_KEY_VARIABLE
    )


# shortcut: one shared key, switch to per-user accounts when users need separate history
def require_api_key(
    provided: Annotated[
        str | None, Depends(APIKeyHeader(name="X-API-Key", auto_error=False))
    ],
) -> None:
    expected = os.getenv(API_KEY_VARIABLE)
    if expected and not hmac.compare_digest((provided or "").encode(), expected.encode()):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="A valid X-API-Key header is required.",
        )


PROTECTED = [Depends(require_api_key)]

app = FastAPI(
    title="Intelligent Food Packaging Recommendation API",
    version=__version__,
    description=(
        "Transparent packaging decision-support using food-science-inspired rules and an editable "
        "material knowledge base."
    ),
)
app.state.store = RecommendationStore()


def get_store() -> RecommendationStore:
    return cast(RecommendationStore, app.state.store)


StoreDependency = Annotated[RecommendationStore, Depends(get_store)]


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "version": __version__}


@app.post("/recommend", response_model=RecommendationResponse, dependencies=PROTECTED)
def recommend_packaging(
    payload: RecommendationRequest,
    store: StoreDependency,
) -> RecommendationResponse:
    response = recommend(payload)
    return store.record_recommendations(payload, response)


@app.get(
    "/recommendations", response_model=list[RecommendationRecord], dependencies=PROTECTED
)
def list_recommendations(
    store: StoreDependency,
    limit: Annotated[int, Query(ge=1, le=500)] = 50,
    offset: Annotated[int, Query(ge=0, le=2**63 - 1)] = 0,
    with_feedback: bool = False,
) -> list[RecommendationRecord]:
    return store.list_recommendations(limit=limit, offset=offset, with_feedback=with_feedback)


@app.post(
    "/feedback",
    response_model=FeedbackResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=PROTECTED,
)
def record_feedback(
    payload: FeedbackInput,
    store: StoreDependency,
) -> FeedbackResponse:
    try:
        return store.add_feedback(payload)
    except RecommendationNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Recommendation {payload.recommendation_id} was not found.",
        ) from error
    except FeedbackConflictError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Feedback has already been recorded for this recommendation.",
        ) from error
