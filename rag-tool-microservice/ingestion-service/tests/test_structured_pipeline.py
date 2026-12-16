# Copyright (C) 2026 Intel Corporation
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for the structured (section-aware) parsing + chunking layer.

These exercise the dependency-free markdown path and the structural chunker,
so they run without Docling installed.
"""

from src.ingestion.structural_chunker import StructuralChunker, heading_path_str
from src.ingestion.structured_parser import (
    numbered_heading_level,
    parse_markdown_text,
)


# --------------------------------------------------------------------------- #
# Numbered-heading detection
# --------------------------------------------------------------------------- #
def test_numbered_heading_levels():
    assert numbered_heading_level("4 Maintenance") == 1
    assert numbered_heading_level("4.3 Plasma Torch") == 2
    assert numbered_heading_level("4.3.1 Nozzle Replacement") == 3


def test_numbered_heading_rejects_false_positives():
    assert numbered_heading_level("Error 4.3: gas pressure too low") is None
    assert numbered_heading_level("Firmware 2.3.1") is None
    assert numbered_heading_level("Fig. 4.3 exploded view") is None
    # A "title" that is only numbers/units is not a heading (e.g. a table row).
    assert numbered_heading_level("4.3 12.5 mm") is None
    # Too long to be a heading.
    assert numbered_heading_level("4.3 " + "word " * 40) is None


# --------------------------------------------------------------------------- #
# Markdown parsing
# --------------------------------------------------------------------------- #
def test_parse_markdown_atx_and_numbered_headings():
    md = (
        "# Manual\n\n"
        "Intro text.\n\n"
        "## 4 Maintenance\n\n"
        "Some prose about maintenance.\n\n"
        "4.3 Nozzle Replacement\n\n"
        "Steps to replace the nozzle.\n"
    )
    doc = parse_markdown_text(md, filename="m.md")
    kinds = [(e.kind, e.level) for e in doc.elements if e.kind == "heading"]
    # ATX "# Manual" (1), ATX "## 4 Maintenance" (2),
    # numbered "4.3 Nozzle Replacement" (level 2 from its numbering).
    assert ("heading", 1) in kinds
    assert ("heading", 2) in kinds
    titles = [e.text for e in doc.elements if e.kind == "heading"]
    assert "4.3 Nozzle Replacement" in titles


def test_parse_markdown_table_kept_intact():
    md = (
        "## Specs\n\n"
        "| Param | Value |\n"
        "| --- | --- |\n"
        "| Pressure | 6 bar |\n"
        "| Gas | O2 |\n"
    )
    doc = parse_markdown_text(md)
    tables = [e for e in doc.elements if e.kind == "table"]
    assert len(tables) == 1
    assert "Pressure" in tables[0].text and "6 bar" in tables[0].text


def test_parse_markdown_data_uri_image():
    tiny = "data:image/png;base64,iVBORw0KGgo="
    md = f"## Diagram\n\n![torch diagram]({tiny})\n"
    doc = parse_markdown_text(md)
    imgs = [e for e in doc.elements if e.kind == "image"]
    assert len(imgs) == 1
    assert imgs[0].image_base64 == "iVBORw0KGgo="
    assert imgs[0].text == "torch diagram"


# --------------------------------------------------------------------------- #
# Structural chunking
# --------------------------------------------------------------------------- #
def test_chunker_attaches_heading_path():
    md = (
        "# Machine X\n\n"
        "## 4 Maintenance\n\n"
        "General maintenance notes.\n\n"
        "### 4.3 Nozzle Replacement\n\n"
        "Unscrew the nozzle and replace it.\n"
    )
    doc = parse_markdown_text(md)
    chunked = StructuralChunker().chunk(doc)

    nozzle = [c for c in chunked.text_chunks if "Unscrew" in c.text]
    assert nozzle, "expected a chunk for the nozzle section"
    path = nozzle[0].heading_path
    assert path == ["Machine X", "4 Maintenance", "4.3 Nozzle Replacement"]
    assert nozzle[0].section == "4.3 Nozzle Replacement"
    assert heading_path_str(path) == "Machine X > 4 Maintenance > 4.3 Nozzle Replacement"


def test_chunker_does_not_cross_section_boundaries():
    md = (
        "## A Section\n\nAlpha content here.\n\n"
        "## B Section\n\nBeta content here.\n"
    )
    doc = parse_markdown_text(md)
    chunked = StructuralChunker().chunk(doc)
    for c in chunked.text_chunks:
        # No chunk should contain text from both sections.
        assert not ("Alpha" in c.text and "Beta" in c.text)


def test_chunker_table_becomes_its_own_chunk_with_section():
    md = (
        "## 5 Specifications\n\n"
        "Intro line.\n\n"
        "| Param | Value |\n| --- | --- |\n| Pressure | 6 bar |\n"
    )
    doc = parse_markdown_text(md)
    chunked = StructuralChunker().chunk(doc)
    tables = [c for c in chunked.text_chunks if c.content_type == "table"]
    assert len(tables) == 1
    assert tables[0].heading_path == ["5 Specifications"]
    assert "Pressure" in tables[0].text


def test_chunker_numbered_heading_promotes_missed_heading():
    # No ATX marker: the numbered line must still become a heading boundary.
    # Bodies are above the chunker's minimum length; shorter text is dropped.
    md = (
        "Intro.\n\n4.1 Safety\n\nWear gloves and eye protection at all times.\n\n"
        "4.2 Setup\n\nConnect power only after the guard is closed.\n"
    )
    doc = parse_markdown_text(md)
    chunked = StructuralChunker().chunk(doc)
    safety = [c for c in chunked.text_chunks if "gloves" in c.text][0]
    setup = [c for c in chunked.text_chunks if "power" in c.text][0]
    assert safety.section == "4.1 Safety"
    assert setup.section == "4.2 Setup"
