# Copyright (C) 2026 Intel Corporation
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for content-hash based image dedup in pdf_parser."""

from src.ingestion.pdf_parser import ImageBlock, _dedupe_or_add


def test_dedupe_or_add_merges_identical_content_across_pages():
    blocks: list[ImageBlock] = []
    seen: dict = {}

    _dedupe_or_add(
        blocks, seen, raw=b"same-bytes", b64="eA==", page_index=0,
        kind="figure", bbox=[0, 0, 1, 1],
    )
    _dedupe_or_add(
        blocks, seen, raw=b"same-bytes", b64="eA==", page_index=3,
        kind="figure", bbox=[0, 0, 1, 1],
    )
    _dedupe_or_add(
        blocks, seen, raw=b"different-bytes", b64="eQ==", page_index=1,
        kind="page_image", bbox=[0, 0, 2, 2],
    )

    assert len(blocks) == 2
    assert blocks[0].pages == [0, 3]
    assert blocks[0].page == 0
    assert blocks[1].pages == [1]


def test_dedupe_or_add_ignores_repeat_of_same_page():
    blocks: list[ImageBlock] = []
    seen: dict = {}

    _dedupe_or_add(
        blocks, seen, raw=b"x", b64="eA==", page_index=2,
        kind="figure", bbox=None,
    )
    _dedupe_or_add(
        blocks, seen, raw=b"x", b64="eA==", page_index=2,
        kind="figure", bbox=None,
    )

    assert len(blocks) == 1
    assert blocks[0].pages == [2]


def test_image_block_defaults_pages_to_single_page():
    block = ImageBlock(page=5, image_base64="eA==")
    assert block.pages == [5]
