import pytest

from app.core.config import Settings
from app.db.url import extract_database_name, normalize_mongodb_uri, redact_mongodb_uri


def test_atlas_srv_uri_normalizes_unescaped_password_characters() -> None:
    raw = "mongodb+srv://sample_db_user:Pass<3R@cluster0.example.mongodb.net/"
    clean = normalize_mongodb_uri(raw)
    assert clean == "mongodb+srv://sample_db_user:Pass%3C3R@cluster0.example.mongodb.net/"
    # Idempotent if already percent-encoded
    assert normalize_mongodb_uri(clean) == clean
    assert extract_database_name(raw, default_db_name="mcp_nexus") == "mcp_nexus"


def test_mongodb_uri_extracts_explicit_database_and_redacts_password() -> None:
    raw = "mongodb+srv://user:p@ss<1@cluster0.example.mongodb.net/custom_nexus?retryWrites=true&w=majority"
    clean = normalize_mongodb_uri(raw)
    assert clean == "mongodb+srv://user:p%40ss%3C1@cluster0.example.mongodb.net/custom_nexus?retryWrites=true&w=majority"
    assert extract_database_name(raw) == "custom_nexus"
    assert "p@ss" not in redact_mongodb_uri(raw)
    assert "user:***@cluster0.example.mongodb.net" in redact_mongodb_uri(raw)


def test_memory_and_local_mongodb_uris() -> None:
    assert normalize_mongodb_uri("memory://localhost/test_db") == "memory://localhost/test_db"
    assert extract_database_name("memory://localhost/test_db") == "test_db"
    assert normalize_mongodb_uri("mongodb://localhost:27017/mcp_nexus") == "mongodb://localhost:27017/mcp_nexus"


def test_settings_database_url_fallback_and_invalid_scheme_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("MONGODB_DB_NAME", raising=False)
    s = Settings(
        mongodb_uri="mongodb://localhost:27017/mcp_nexus",
        database_url="mongodb+srv://sample_db_user:Pass<3R@cluster0.example.mongodb.net/",
    )
    assert s.effective_mongodb_uri == "mongodb+srv://sample_db_user:Pass%3C3R@cluster0.example.mongodb.net/"
    assert s.effective_mongodb_db_name == "mcp_nexus"

    with pytest.raises(ValueError, match="Unsupported MongoDB URI scheme"):
        normalize_mongodb_uri("postgresql://user:pass@localhost:5432/db")
