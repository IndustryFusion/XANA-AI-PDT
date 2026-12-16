# Copyright (C) 2026 Intel Corporation
# SPDX-License-Identifier: Apache-2.0

"""Render SBOM.md from the pip-licenses scans produced by sbom/generate.sh.

Usage: python3 render_sbom.py <work-dir> <output.md> <service> [<service> ...]

License strings from package metadata are normalised to SPDX identifiers and
classified against Apache-2.0 compatibility (ASF third-party license policy):

  A  permissive (Apache-2.0, MIT, BSD, ISC, PSF, ...) — compatible
  B  weak copyleft (MPL-2.0, LGPL as a separate dynamically-loaded library) —
     compatible when used unmodified as a separate component
  X  strong copyleft (GPL, AGPL, ...) — NOT compatible
  ?  unknown — needs manual review (fails the check)
"""

from __future__ import annotations

import json
import re
import sys
from collections import Counter
from datetime import date
from pathlib import Path

# Metadata license strings → SPDX. Matched case-insensitively after trimming.
_ALIASES = {
    "mit license": "MIT",
    "mit": "MIT",
    "mit-0": "MIT-0",
    "mit no attribution license (mit-0)": "MIT-0",
    "bsd license": "BSD-3-Clause",
    "bsd": "BSD-3-Clause",
    "new bsd license": "BSD-3-Clause",
    "bsd-3-clause license": "BSD-3-Clause",
    "3-clause bsd license": "BSD-3-Clause",
    "apache software license": "Apache-2.0",
    "apache license 2.0": "Apache-2.0",
    "apache license, version 2.0": "Apache-2.0",
    "apache 2.0": "Apache-2.0",
    "apache 2.0 license": "Apache-2.0",
    "apache-2.0 license": "Apache-2.0",
    "isc license (iscl)": "ISC",
    "isc license": "ISC",
    "python software foundation license": "PSF-2.0",
    "mozilla public license 2.0 (mpl 2.0)": "MPL-2.0",
    "the unlicense (unlicense)": "Unlicense",
    "historical permission notice and disclaimer (hpnd)": "HPND",
    "cnri-python": "CNRI-Python",
}

# Packages whose metadata is missing or ambiguous; verified against upstream.
_OVERRIDES: dict[str, str] = {
    # Metadata: "BSD-3-Clause, Apache-2.0, dependency licenses". The wrapper is
    # dual-licensed; the bundled PDFium binary's components (FreeType under FTL,
    # libjpeg-turbo, libpng, zlib, OpenJPEG, lcms2, ICU, abseil, AGG, ...) are
    # all permissive — see the wheel's dist-info/licenses/ directory.
    "pypdfium2": "Apache-2.0 OR BSD-3-Clause",
    # Metadata field holds the full MIT license text.
    "tiktoken": "MIT",
}

_PERMISSIVE = {
    "Apache-2.0", "MIT", "MIT-0", "BSD-2-Clause", "BSD-3-Clause", "ISC",
    "PSF-2.0", "Python-2.0", "Unlicense", "HPND", "CNRI-Python", "Zlib",
    "0BSD", "CC0-1.0", "BSL-1.0", "CDLA-Permissive-2.0", "MIT-CMU",
    "Unicode-3.0", "FTL", "IJG", "libpng-2.0",
}
_WEAK_COPYLEFT = {"MPL-2.0", "LGPL-2.1-only", "LGPL-2.1-or-later", "LGPL-3.0-only", "LGPL-3.0-or-later"}
_STRONG_COPYLEFT_RE = re.compile(r"\b(A?GPL|SSPL|EUPL|OSL|CPAL)\b", re.IGNORECASE)

CATEGORY_LABEL = {
    "A": "A — permissive",
    "B": "B — weak copyleft",
    "X": "X — strong copyleft",
    "?": "? — unknown",
}


def _normalise_one(raw: str) -> str:
    raw = raw.strip()
    return _ALIASES.get(raw.lower(), raw)


def normalise(name: str, raw: str) -> str:
    if name.lower() in _OVERRIDES:
        return _OVERRIDES[name.lower()]
    raw = (raw or "").strip()
    if not raw or raw.upper() == "UNKNOWN":
        return "UNKNOWN"
    # pip-licenses joins multiple trove classifiers with "; ".
    parts = [p for p in (s.strip() for s in raw.split(";")) if p]
    spdx = sorted({_normalise_one(p) for p in parts})
    if len(spdx) == 1:
        return spdx[0]
    # Several classifiers usually mean a dual license (e.g. Apache-2.0 / BSD).
    return " OR ".join(spdx)


def _classify_atom(lic: str) -> str:
    lic = lic.strip().strip("()")
    # License exceptions (e.g. "Apache-2.0 WITH LLVM-exception") only grant
    # extra permissions, so the base license decides the category.
    lic = lic.split(" WITH ")[0].strip()
    if lic in _PERMISSIVE:
        return "A"
    if lic in _WEAK_COPYLEFT or lic.startswith("LGPL"):
        return "B"
    if _STRONG_COPYLEFT_RE.search(lic):
        return "X"
    return "?"


def _split_top_level(expr: str, op: str) -> list[str]:
    """Split on ``op`` (" OR " / " AND ") outside parentheses."""
    parts, depth, start, i = [], 0, 0, 0
    while i < len(expr):
        ch = expr[i]
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        elif depth == 0 and expr.startswith(op, i):
            parts.append(expr[start:i])
            i += len(op)
            start = i
            continue
        i += 1
    parts.append(expr[start:])
    return [p.strip() for p in parts]


def _strip_parens(expr: str) -> str:
    expr = expr.strip()
    while expr.startswith("(") and expr.endswith(")"):
        inner = expr[1:-1]
        depth = 0
        balanced = True
        for ch in inner:
            depth += ch == "("
            depth -= ch == ")"
            if depth < 0:
                balanced = False
                break
        if not balanced:
            break
        expr = inner.strip()
    return expr


def classify(expr: str) -> str:
    """Category of an SPDX expression (AND binds tighter than OR).

    OR picks the most permissive option, AND the most restrictive.
    """
    order = "AB?X"
    expr = _strip_parens(expr)
    alternatives = _split_top_level(expr, " OR ")
    if len(alternatives) > 1:
        return min((classify(p) for p in alternatives), key=order.index)
    conjuncts = _split_top_level(expr, " AND ")
    if len(conjuncts) > 1:
        return max((classify(p) for p in conjuncts), key=order.index)
    return _classify_atom(expr)


def load(work: Path, svc: str) -> list[dict]:
    rows = []
    for pkg in json.loads((work / f"{svc}.licenses.json").read_text()):
        lic = normalise(pkg["Name"], pkg["License"])
        rows.append({
            "name": pkg["Name"],
            "version": pkg["Version"],
            "license": lic,
            "category": classify(lic),
            "url": pkg.get("URL", "") if pkg.get("URL", "UNKNOWN") != "UNKNOWN" else "",
        })
    return sorted(rows, key=lambda r: r["name"].lower())


def render(work: Path, out: Path, services: list[str], static_md: str) -> int:
    data = {svc: load(work, svc) for svc in services}
    all_pkgs: dict[tuple[str, str], dict] = {}
    for rows in data.values():
        for r in rows:
            all_pkgs[(r["name"].lower(), r["version"])] = r
    totals = Counter(r["category"] for r in all_pkgs.values())
    blocking = [r for r in all_pkgs.values() if r["category"] in ("X", "?")]
    weak = sorted((r for r in all_pkgs.values() if r["category"] == "B"), key=lambda r: r["name"].lower())

    lines: list[str] = []
    w = lines.append
    w("# Software Bill of Materials")
    w("")
    w(f"_Generated {date.today().isoformat()} by [`sbom/generate.sh`](sbom/generate.sh) "
      "from the services' `poetry.lock` files. Do not edit by hand. Edit `sbom/static.md` "
      "for the hand-maintained sections, then re-run the script._")
    w("")
    w("This project is licensed under **Apache-2.0**. The tables below cover the Python "
      "packages installed into each service's container image (`poetry install --only main`) and "
      "classify every license for Apache-2.0 compatibility, following the "
      "[ASF third-party license policy](https://www.apache.org/legal/resolved.html) categories:")
    w("")
    w("| Category | Meaning | Compatible |")
    w("|---|---|---|")
    w("| A | Permissive (Apache-2.0, MIT, BSD, ISC, PSF, …) | yes |")
    w("| B | Weak copyleft (MPL-2.0, LGPL), used unmodified as a separate component | yes, see notes |")
    w("| X | Strong copyleft (GPL, AGPL, …) | **no** |")
    w("| ? | Unknown / unrecognised license metadata | needs review |")
    w("")
    w("Machine-readable CycloneDX 1.6 SBOMs: " + ", ".join(
        f"[`sbom/{s}.cdx.json`](sbom/{s}.cdx.json)" for s in services) + ".")
    w("")
    w("## Summary")
    w("")
    w("| Image | Packages | A | B | X | ? |")
    w("|---|---|---|---|---|---|")
    for svc, rows in data.items():
        c = Counter(r["category"] for r in rows)
        w(f"| `{svc}` | {len(rows)} | {c['A']} | {c['B']} | {c['X']} | {c['?']} |")
    w(f"| **unique, all images** | {len(all_pkgs)} | {totals['A']} | {totals['B']} | {totals['X']} | {totals['?']} |")
    w("")
    if blocking:
        w("**Result: NOT clean.** These packages need attention before distribution:")
        w("")
        for r in sorted(blocking, key=lambda r: r["name"].lower()):
            w(f"- `{r['name']}` {r['version']}: {r['license']} (category {r['category']})")
    else:
        w("**Result: no strong-copyleft or unknown licenses.** All Python dependencies are "
          "compatible with distribution under Apache-2.0.")
    w("")
    if weak:
        w("Category B components (used unmodified, not bundled into this project's source):")
        w("")
        for r in weak:
            w(f"- `{r['name']}` {r['version']}: {r['license']}")
        w("")
    w(static_md.strip())
    w("")
    for svc, rows in data.items():
        w(f"## Python packages: `{svc}`")
        w("")
        w("| Package | Version | License | Cat. |")
        w("|---|---|---|---|")
        for r in rows:
            name = f"[{r['name']}]({r['url']})" if r["url"] else r["name"]
            w(f"| {name} | {r['version']} | {r['license']} | {r['category']} |")
        w("")
    out.write_text("\n".join(lines))
    return 1 if blocking else 0


if __name__ == "__main__":
    work_dir, out_file, *svcs = sys.argv[1:]
    static = (Path(__file__).parent / "static.md").read_text()
    sys.exit(render(Path(work_dir), Path(out_file), svcs, static))
