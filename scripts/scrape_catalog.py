#!/usr/bin/env python3
"""scrape_catalog.py — build sweb_cli/catalog.json from apidoc.sweb.ru.

Two stages:

1. CAPTURE (manual, via cmux browser — apidoc is a JS SPA):
   For each section path below, render the page and dump ``document.body.innerText``
   to ``<raw-dir>/<slug>.txt`` (slug = path with '/' -> '_'):

       S=$(cmux browser open "https://apidoc.sweb.ru/domains" | grep -o 'surface:[0-9]*')
       for p in <SECTION_PATHS>; do
         cmux browser --surface "$S" navigate "https://apidoc.sweb.ru/$p"
         sleep 1.5
         cmux browser --surface "$S" eval "document.body.innerText" > "<raw-dir>/${p//\\//_}.txt"
       done

2. PARSE (this script): parse every raw dump with sweb_cli.catalog_parser and emit
   catalog.json.

Usage:
    python scripts/scrape_catalog.py --raw-dir tests/fixtures/catalog_raw \
        --out sweb_cli/catalog.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

# Allow running from the package root without installation.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sweb_cli.catalog_parser import parse_section  # noqa: E402

# Authoritative section path list (captured 2026-06-20 from the apidoc left nav).
SECTION_PATHS = [
    "vh/sites", "vh/hosting", "vh/backup", "vh/mail", "vh/ssl", "vh/tariff",
    "vh/load", "vh/utils", "vh/disk-usage", "vh/cron", "vh/ddg",
    "vps", "vps/backup", "vps/ssl", "vps/ip", "vps/protected-ip", "vps/dbaas",
    "vps/balancer", "vps/remote-backup", "vps/monitoring",
    "vps/monitoring/checks", "vps/monitoring/contacts",
    "domains", "domains/bonus", "domains/persons", "domains/dns",
    "partner-program", "referral-program", "pay",
]


def build_catalog(raw_dir: Path) -> dict[str, Any]:
    """Parse all raw dumps in ``raw_dir`` into a catalog.

    Several doc pages are different "object views" of the same API endpoint path
    (e.g. ``vps/ip`` is documented by both "Локальная сеть" and "Ip"). Sections that
    share an API path are merged: methods are unioned, deduped by name keeping the
    richer definition (more params), and titles are collected.
    """
    by_path: dict[str, dict[str, Any]] = {}
    order: list[str] = []
    errors: list[str] = []

    for path in SECTION_PATHS:
        slug = path.replace("/", "_")
        f = raw_dir / f"{slug}.txt"
        if not f.exists():
            errors.append(f"missing raw dump: {f}")
            continue
        try:
            parsed = parse_section(f.read_text(encoding="utf-8"))
        except Exception as exc:  # noqa: BLE001 — report and continue
            errors.append(f"{path}: {exc}")
            continue

        key = parsed["section"]  # authoritative API path
        if key not in by_path:
            by_path[key] = {
                "section": key,
                "path": parsed["path"],
                "auth": parsed["auth"],
                "titles": [parsed["title"]],
                "description": parsed["description"],
                "methods": list(parsed["methods"]),
                "doc_pages": [path],
            }
            order.append(key)
        else:
            existing = by_path[key]
            if parsed["title"] not in existing["titles"]:
                existing["titles"].append(parsed["title"])
            existing["doc_pages"].append(path)
            seen = {m["name"]: m for m in existing["methods"]}
            for m in parsed["methods"]:
                prev = seen.get(m["name"])
                if prev is None:
                    existing["methods"].append(m)
                    seen[m["name"]] = m
                elif len(m.get("params", [])) > len(prev.get("params", [])):
                    # Replace the sparser definition with the richer one.
                    idx = existing["methods"].index(prev)
                    existing["methods"][idx] = m
                    seen[m["name"]] = m

    sections = [by_path[k] for k in order]
    return {
        "source": "https://apidoc.sweb.ru",
        "base": "https://api.sweb.ru",
        "sections": sections,
        "_errors": errors,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw-dir", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args(argv)

    catalog = build_catalog(args.raw_dir)
    args.out.write_text(
        json.dumps(catalog, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    n_sections = len(catalog["sections"])
    n_methods = sum(len(s["methods"]) for s in catalog["sections"])
    errors = catalog["_errors"]
    print(f"wrote {args.out}: {n_sections} sections, {n_methods} methods", file=sys.stderr)
    if errors:
        print(f"{len(errors)} issue(s):", file=sys.stderr)
        for e in errors:
            print(f"  - {e}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
