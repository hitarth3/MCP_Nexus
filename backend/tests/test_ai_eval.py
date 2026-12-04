import pytest

from app.core.config import get_settings
from app.db.base import find_one
from app.db.session import MongoDatabase
from app.models.identity import Organization, User, Workspace
from app.rag.evaluator import run_ai_evaluation
from app.rag.store import pinecone_store


@pytest.fixture(autouse=True)
def _eval_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PINECONE_IN_MEMORY", "true")
    get_settings.cache_clear()
    pinecone_store.reset_in_memory()


async def test_reproducible_ai_evaluation_pipeline(db_session: MongoDatabase) -> None:
    ws = await find_one(db_session, Workspace)
    org = await find_one(db_session, Organization)
    user = await find_one(db_session, User)
    assert ws is not None and org is not None and user is not None

    report = await run_ai_evaluation(
        db_session,
        workspace_id=str(ws.id),
        organization_id=str(org.id),
        user_id=str(user.id),
    )
    assert report["datasetSize"] == 12
    assert set(report["retrievalComparison"].keys()) == {"keyword", "semantic", "hybrid"}
    assert report["retrievalComparison"]["hybrid"]["recallAt5"] >= 0.8
    assert report["orchestrationMetrics"]["policyViolationRate"] == 0.0
    assert report["orchestrationMetrics"]["schemaValidationSuccessRate"] == 1.0
    assert report["orchestrationMetrics"]["toolSelectionAccuracy"] >= 0.85
