"""MongoDB URI normalization and database-name extraction utilities.

Supports standard `mongodb://`, Atlas `mongodb+srv://`, and isolated `memory://` test URIs.
Automatically percent-encodes unescaped RFC 3986 characters in userinfo credentials (e.g. `<`, `>`, `@`, `:`).
"""

from urllib.parse import quote, unquote, urlparse


def normalize_mongodb_uri(raw_url: str) -> str:
    """Normalize a MongoDB connection URI and percent-encode username/password per RFC 3986."""
    url = raw_url.strip()
    if not url:
        return url
    if url.startswith("memory://"):
        return url

    scheme_sep = url.find("://")
    if scheme_sep == -1:
        raise ValueError("MongoDB URI must include a scheme such as 'mongodb://' or 'mongodb+srv://'")

    scheme = url[:scheme_sep].lower()
    if scheme not in {"mongodb", "mongodb+srv"}:
        raise ValueError(f"Unsupported MongoDB URI scheme '{scheme}'. Expected 'mongodb' or 'mongodb+srv'.")

    rest = url[scheme_sep + 3 :]
    query_idx = rest.find("?")
    authority_search_scope = rest if query_idx == -1 else rest[:query_idx]

    if "@" not in authority_search_scope:
        return f"{scheme}://{rest}"

    at_idx = authority_search_scope.rfind("@")
    userinfo = rest[:at_idx]
    host_and_tail = rest[at_idx + 1 :]

    username, has_password, password = userinfo.partition(":")
    enc_username = quote(unquote(username), safe="")
    if has_password:
        enc_password = quote(unquote(password), safe="")
        encoded_userinfo = f"{enc_username}:{enc_password}"
    else:
        encoded_userinfo = enc_username

    return f"{scheme}://{encoded_userinfo}@{host_and_tail}"


def extract_database_name(raw_url: str, default_db_name: str = "mcp_nexus") -> str:
    """Extract the target database name from a MongoDB URI path, falling back to `default_db_name`."""
    normalized = normalize_mongodb_uri(raw_url)
    if not normalized:
        return default_db_name

    parsed = urlparse(normalized)
    db_name = parsed.path.strip("/").split("/", 1)[0]
    return db_name or default_db_name


def redact_mongodb_uri(raw_url: str) -> str:
    """Return a log-safe MongoDB URI with password masked."""
    url = raw_url.strip()
    if "@" not in url or "://" not in url:
        return url
    scheme_end = url.find("://") + 3
    rest = url[scheme_end:]
    q_idx = rest.find("?")
    scope = rest if q_idx == -1 else rest[:q_idx]
    if "@" not in scope:
        return url
    at_idx = scope.rfind("@")
    userinfo = rest[:at_idx]
    host_tail = rest[at_idx + 1 :]
    user, has_pw, _ = userinfo.partition(":")
    masked_user = f"{user}:***" if has_pw else user
    return f"{url[:scheme_end]}{masked_user}@{host_tail}"
