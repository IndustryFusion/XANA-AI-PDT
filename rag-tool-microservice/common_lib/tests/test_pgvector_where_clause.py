# Copyright (C) 2026 Intel Corporation
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for PgVectorStore._where_clause — covers the $in operator added
for multi-document retrieval filtering."""

from __future__ import annotations

import sys
import types

# ── stub heavy optional deps ──────────────────────────────────────────────────
def _pkg(name: str) -> types.ModuleType:
    m = types.ModuleType(name)
    m.__path__ = []  # type: ignore[attr-defined]
    m.__package__ = name
    return m


for _n in (
    "pg8000",
    "pg8000.dbapi",
):
    if _n not in sys.modules:
        sys.modules[_n] = _pkg(_n)

from unittest.mock import MagicMock

# Stub pg8000.dbapi.connect so PgVectorStore can be imported
sys.modules["pg8000.dbapi"].connect = MagicMock()  # type: ignore[attr-defined]

# ── patch settings before import ──────────────────────────────────────────────
import unittest.mock as _um

_settings_patch = _um.patch.dict(
    "os.environ",
    {
        "PG_CONNECTION_STRING": "postgresql://test:test@localhost:5432/test",
        "INDEX_NAME": "test_index",
    },
)
_settings_patch.start()

from common_lib.store.pgvector_store import PgVectorStore  # noqa: E402


class TestWhereClause:
    def test_none_returns_empty(self):
        clause, params = PgVectorStore._where_clause(None)
        assert clause == ""
        assert params == []

    def test_empty_dict_returns_empty(self):
        clause, params = PgVectorStore._where_clause({})
        assert clause == ""
        assert params == []

    def test_eq_operator_dict(self):
        clause, params = PgVectorStore._where_clause({"filename": {"$eq": "only.pdf"}})
        assert "cmetadata ->> %s = %s" in clause
        assert "filename" in params
        assert "only.pdf" in params

    def test_eq_bare_string(self):
        clause, params = PgVectorStore._where_clause({"filename": "only.pdf"})
        assert "cmetadata ->> %s = %s" in clause
        assert "only.pdf" in params

    def test_in_operator_builds_in_clause(self):
        clause, params = PgVectorStore._where_clause(
            {"filename": {"$in": ["a.pdf", "b.pdf", "c.pdf"]}}
        )
        assert "IN" in clause.upper()
        assert "filename" in params
        assert "a.pdf" in params
        assert "b.pdf" in params
        assert "c.pdf" in params

    def test_in_operator_has_correct_placeholder_count(self):
        files = ["x.pdf", "y.pdf"]
        clause, params = PgVectorStore._where_clause({"filename": {"$in": files}})
        # params: [key, val1, val2]
        assert params == ["filename", "x.pdf", "y.pdf"]
        assert clause.count("%s") == 3  # key + 2 values

    def test_in_operator_single_value(self):
        clause, params = PgVectorStore._where_clause({"filename": {"$in": ["single.pdf"]}})
        assert "IN" in clause.upper()
        assert params == ["filename", "single.pdf"]

    def test_in_coerces_values_to_str(self):
        clause, params = PgVectorStore._where_clause({"page": {"$in": [1, 2, 3]}})
        assert "1" in params
        assert "2" in params
        assert "3" in params
        assert 1 not in params  # ints must be stringified
