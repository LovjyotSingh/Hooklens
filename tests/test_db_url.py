from app.db import normalize_db_url


def test_neon_style_url_drops_libpq_only_params_and_keeps_tls():
    url, connect_args = normalize_db_url(
        "postgresql://user:pw@ep-x-pooler.us-east-1.aws.neon.tech/neondb"
        "?sslmode=require&channel_binding=require"
    )
    assert url == "postgresql+asyncpg://user:pw@ep-x-pooler.us-east-1.aws.neon.tech/neondb"
    assert connect_args["ssl"] == "require"
    assert connect_args["statement_cache_size"] == 0


def test_postgres_scheme_alias_and_plain_local_url():
    url, connect_args = normalize_db_url(
        "postgres://postgres:postgres@127.0.0.1:5433/hooklens_test"
    )
    assert url == "postgresql+asyncpg://postgres:postgres@127.0.0.1:5433/hooklens_test"
    assert "ssl" not in connect_args


def test_already_async_url_is_unchanged_and_other_params_survive():
    url, _ = normalize_db_url(
        "postgresql+asyncpg://u:p@h/db?application_name=hooklens&sslmode=disable"
    )
    assert url == "postgresql+asyncpg://u:p@h/db?application_name=hooklens"
