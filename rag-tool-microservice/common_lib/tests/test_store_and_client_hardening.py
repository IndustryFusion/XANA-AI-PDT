# Copyright (C) 2026 Intel Corporation
# SPDX-License-Identifier: Apache-2.0

"""Regression tests for the security-review fixes in common_lib: non-finite
vectors, progress counting, embedding 500 handling and the token splitter."""

from __future__ import annotations

import sys
import types
from unittest.mock import MagicMock, patch

import pytest
import requests


def _pkg(name: str) -> types.ModuleType:
    m = types.ModuleType(name)
    m.__path__ = []  # type: ignore[attr-defined]
    m.__package__ = name
    return m


for _n in ("pg8000", "pg8000.dbapi"):
    if _n not in sys.modules:
        sys.modules[_n] = _pkg(_n)
if not hasattr(sys.modules["pg8000.dbapi"], "connect"):
    sys.modules["pg8000.dbapi"].connect = MagicMock()  # type: ignore[attr-defined]

from common_lib.clients.embedding_client import EmbeddingClient  # noqa: E402
from common_lib.documents import Document  # noqa: E402
from common_lib.store.pgvector_store import PgVectorStore  # noqa: E402
from common_lib.text_splitter import TokenTextSplitter  # noqa: E402


def _store(embedding=None) -> tuple[PgVectorStore, MagicMock]:
    store = PgVectorStore(
        embedding_client=embedding or MagicMock(),
        connection_string="postgresql://u:p@localhost:5432/rag",
    )
    store._schema_ready = True
    conn = MagicMock()
    conn.cursor.return_value.fetchone.side_effect = [(f"id{i}",) for i in range(10)]
    store._connect = MagicMock(return_value=conn)  # type: ignore[method-assign]
    return store, conn


def test_insert_skips_non_finite_vectors():
    store, conn = _store()
    ids = store._insert_rows(
        ["ok", "inf", "nan"],
        [[0.1, 0.2], [float("inf"), 0.0], [float("nan"), 0.0]],
        [{"filename": "a"}, {"filename": "a"}, {"filename": "a"}],
    )
    assert ids == ["id0"]
    executed = conn.cursor.return_value.execute.call_args_list
    assert len(executed) == 1
    assert "inf" not in executed[0].args[1][2] and "nan" not in executed[0].args[1][2]


def test_insert_with_only_bad_vectors_does_not_connect():
    store, _ = _store()
    assert store._insert_rows(["x"], [[float("nan")]], [{}]) == []
    store._connect.assert_not_called()


def test_progress_counts_processed_chunks_even_when_dropped():
    embedding = MagicMock()
    # second chunk could not be embedded (NaN) -> []
    embedding.embed_documents.return_value = [[0.1], [], [0.3]]
    store, _ = _store(embedding)
    seen: list[int] = []
    docs = [Document(page_content=t, metadata={}) for t in ("a", "b", "c")]
    with patch("common_lib.store.pgvector_store.settings") as s:
        s.BATCH_SIZE = 10
        ids = store.add_text_documents(docs, on_progress=seen.append)
    assert len(ids) == 2
    assert seen == [3]


def _http_500(text: str) -> requests.HTTPError:
    resp = MagicMock(status_code=500, text=text)
    return requests.HTTPError(response=resp)


def test_embed_one_by_one_skips_only_nan_errors():
    client = EmbeddingClient(endpoint="http://e/embeddings", model_name="m", provider="local")
    with patch.object(client, "_post", side_effect=[_http_500("json: unsupported value: NaN"), [[0.5]]]):
        assert client._embed_one_by_one(["bad", "good"]) == [[], [0.5]]


def test_embed_one_by_one_raises_on_other_500s():
    client = EmbeddingClient(endpoint="http://e/embeddings", model_name="m", provider="local")
    with patch.object(client, "_post", side_effect=_http_500("CUDA out of memory")):
        with pytest.raises(requests.HTTPError):
            client._embed_one_by_one(["x"])


def test_splitter_accepts_special_token_strings():
    splitter = TokenTextSplitter(chunk_size=50, chunk_overlap=0, encoding_name="cl100k_base")
    chunks = splitter.split_text("before <|endoftext|> after")
    assert "".join(chunks) == "before <|endoftext|> after"


def test_log_safe_escapes_line_breaks_and_control_chars():
    from common_lib.logger import log_safe

    assert log_safe("a.pdf\nINFO forged\r\x1b[31m") == "a.pdf\\nINFO forged\\r\\x1b[31m"
    assert log_safe("plain/path.pdf") == "plain/path.pdf"


@pytest.mark.parametrize("filename,expected", [
    ("manual.PDF", "/rag/abc.pdf"),
    ("x.pdf?op=append", "/rag/abc"),
    ("x.pdf#frag", "/rag/abc"),
    ("noext", "/rag/abc"),
])
def test_seaweedfs_path_keeps_only_known_extensions(filename, expected):
    from common_lib.clients.seaweedfs_client import SeaweedFSClient

    client = SeaweedFSClient(filer_url="http://filer:8888", base_path="/rag")
    assert client._path_for("abc", filename) == expected


def test_log_formatter_escapes_values_logged_without_log_safe():
    import logging

    from common_lib.logger import _SafeFormatter

    record = logging.LogRecord("x", logging.INFO, "f", 1, "failed: %s", ("a\nFORGED",), None)
    assert _SafeFormatter("%(message)s").format(record) == "failed: a\\nFORGED"


@pytest.mark.parametrize("query,verify,hostname", [
    ("", False, False),
    ("?sslmode=require", False, False),
    ("?sslmode=verify-ca", True, False),
    ("?sslmode=verify-full", True, True),
])
def test_dsn_tls_defaults_to_required(query, verify, hostname):
    import ssl

    from common_lib.store.pgvector_store import _parse_dsn

    context = _parse_dsn(f"postgresql://u:p@db:5432/rag{query}")["ssl_context"]
    assert isinstance(context, ssl.SSLContext)
    assert (context.verify_mode == ssl.CERT_REQUIRED) is verify
    assert context.check_hostname is hostname


def test_dsn_tls_can_be_disabled_explicitly_and_rejects_silent_fallback():
    from common_lib.store.pgvector_store import _parse_dsn

    assert _parse_dsn("postgresql://u:p@db/rag?sslmode=disable")["ssl_context"] is None
    with pytest.raises(ValueError):
        _parse_dsn("postgresql://u:p@db/rag?sslmode=prefer")


def test_store_requires_a_connection_string():
    with patch("common_lib.store.pgvector_store.settings") as s:
        s.PG_CONNECTION_STRING = ""
        with pytest.raises(ValueError):
            PgVectorStore(embedding_client=MagicMock())


def _pool(size=1, timeout=0.01):
    from common_lib.store.pgvector_store import _ConnectionPool

    return _ConnectionPool({}, size, timeout)


def test_pool_reuses_connections_and_rolls_back_on_release():
    with patch("common_lib.store.pgvector_store.pg8000.connect") as connect:
        raw = connect.return_value
        pool = _pool()
        pool.acquire().close()
        pool.acquire().close()
    connect.assert_called_once()
    assert raw.rollback.called
    raw.close.assert_not_called()


def test_pool_blocks_at_capacity_and_frees_the_slot_on_close():
    with patch("common_lib.store.pgvector_store.pg8000.connect"):
        pool = _pool(size=1)
        held = pool.acquire()
        with pytest.raises(TimeoutError):
            pool.acquire()
        held.close()
        held.close()  # closing twice must not free a second slot
        pool.acquire()


def test_pool_replaces_connections_dropped_by_the_server():
    with patch("common_lib.store.pgvector_store.pg8000.connect") as connect:
        dead, fresh = MagicMock(), MagicMock()
        connect.side_effect = [dead, fresh]
        pool = _pool()
        pool.acquire().close()
        dead.cursor.return_value.execute.side_effect = OSError("server closed")
        assert pool.acquire()._conn is fresh
    dead.close.assert_called_once()


def test_pool_frees_the_slot_when_connecting_fails():
    with patch("common_lib.store.pgvector_store.pg8000.connect") as connect:
        connect.side_effect = [OSError("refused"), MagicMock()]
        pool = _pool(size=1)
        with pytest.raises(OSError):
            pool.acquire()
        pool.acquire()


def test_schema_is_left_alone_when_not_managed():
    with (
        patch("common_lib.store.pgvector_store.pg8000.connect"),
        patch("common_lib.store.pgvector_store.settings") as s,
    ):
        s.PG_MANAGE_SCHEMA = False
        s.PG_POOL_SIZE = 1
        s.PG_POOL_TIMEOUT_SECONDS = 0.01
        store = PgVectorStore(
            embedding_client=MagicMock(), connection_string="postgresql://u:p@unmanaged/rag"
        )
        with patch.object(store, "_ensure_schema") as ensure:
            store._connect().close()
        ensure.assert_not_called()
