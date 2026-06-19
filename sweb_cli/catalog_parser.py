"""catalog_parser.py — parse SpaceWeb apidoc section pages into a structured catalog.

The SpaceWeb API documentation (https://apidoc.sweb.ru) is a JS-rendered SPA. Its
section pages share a strict, uniform layout once rendered to ``innerText``:

    <SectionTitle>
    объект
    описание
    <section description>
    применяемость
    <applicability>
    путь к объекту
    POST https://api.sweb.ru/<path>
    требование к авторизации
    да | нет
    список методов
    m1;
    m2;
    ...
    mN.
    <m1>
    метод
    описание
    <method description>
    (возвращаемое значение | возвращаемые значения ...)
    <return lines>
    параметры в запросе
    <name> / <type> / <desc>   (repeated triples)
    тип данных в ответе
    <response type>
    пример запроса
    { ...json... }
    пример ответа
    { ...json... }
    <m2>
    ...

This module turns that text into a catalog dict. It is pure (text in, data out) so it
can be unit-tested against saved fixtures; the live capture is done separately by
``scripts/scrape_catalog.py`` via the cmux browser.
"""

from __future__ import annotations

import re
from typing import Any

# Footer boilerplate begins here on every page — everything after is site chrome.
_FOOTER_MARKER = "Стань партнером"

# Markers that delimit blocks within a method.
_RETURN_MARKERS = ("возвращаемые значения", "возвращаемое значение")
_PARAMS_MARKER = "параметры в запросе"
_RESPONSE_TYPE_MARKER = "тип данных в ответе"
_REQ_EXAMPLE_MARKER = "пример запроса"
_RESP_EXAMPLE_MARKER = "пример ответа"

# A method-list entry looks like ``name;`` or (the last one) ``name.``
_METHOD_LIST_RE = re.compile(r"^([A-Za-z][A-Za-z0-9_]*)[;.]$")

# Known JSON-RPC-ish param type tokens used to recognise a "type" line.
_TYPE_TOKENS = {
    "string", "integer", "int", "boolean", "bool", "array", "float",
    "object", "number", "mixed", "null",
}


def _clean_lines(text: str) -> list[str]:
    """Split rendered innerText into stripped, footer-trimmed lines."""
    lines = [ln.strip() for ln in text.replace("\r\n", "\n").split("\n")]
    if _FOOTER_MARKER in lines:
        lines = lines[: lines.index(_FOOTER_MARKER)]
    return lines


def _find(lines: list[str], marker: str, start: int = 0) -> int:
    """Return index of the first line equal to ``marker`` at/after ``start``, else -1."""
    for i in range(start, len(lines)):
        if lines[i] == marker:
            return i
    return -1


def _capture_json_example(lines: list[str], start: int) -> str:
    """Join the lines of a rendered JSON example (innerText drops commas).

    Begins at ``start`` (the line after the example marker) and stops at the first
    blank line or the next example/section marker. Returns the raw multiline string.
    """
    out: list[str] = []
    for i in range(start, len(lines)):
        ln = lines[i]
        if ln == "" or ln in (_RESP_EXAMPLE_MARKER,):
            break
        out.append(ln)
    return "\n".join(out).strip()


def _parse_params(lines: list[str], start: int, end: int) -> list[dict[str, str]]:
    """Parse the param table between ``start`` (after marker) and ``end`` (exclusive).

    Each parameter is a (name, type, description) triple on consecutive lines. The
    type line is validated against a small set of known type tokens; if it does not
    match, the description is treated as wrapping onto the previous parameter (rare).
    """
    params: list[dict[str, str]] = []
    i = start
    while i < end:
        name = lines[i]
        if not name:
            i += 1
            continue
        type_line = lines[i + 1] if i + 1 < end else ""
        if type_line.lower() in _TYPE_TOKENS:
            desc = lines[i + 2] if i + 2 < end else ""
            params.append({"name": name, "type": type_line, "desc": desc})
            i += 3
        else:
            # Unexpected shape: append wrapped text to previous desc, advance by one.
            if params:
                params[-1]["desc"] = (params[-1]["desc"] + " " + name).strip()
            i += 1
    return params


def _parse_method(lines: list[str], start: int, end: int, name: str) -> dict[str, Any]:
    """Parse a single method block spanning [start, end)."""
    method: dict[str, Any] = {
        "name": name,
        "description": "",
        "params": [],
        "response_type": "",
        "example_request": "",
    }

    # description: line(s) after the method's "описание" up to the next known marker.
    desc_idx = _find(lines, "описание", start)
    if desc_idx != -1 and desc_idx < end:
        desc_lines: list[str] = []
        for i in range(desc_idx + 1, end):
            ln = lines[i]
            if (
                ln in _RETURN_MARKERS
                or ln.startswith(_RETURN_MARKERS)
                or ln == _PARAMS_MARKER
                or ln == _RESPONSE_TYPE_MARKER
                or ln == _REQ_EXAMPLE_MARKER
            ):
                break
            if ln:
                desc_lines.append(ln)
        method["description"] = " ".join(desc_lines).strip()

    # params: between "параметры в запросе" and "тип данных в ответе" (or request example).
    params_idx = _find(lines, _PARAMS_MARKER, start)
    if params_idx != -1 and params_idx < end:
        stop = _find(lines, _RESPONSE_TYPE_MARKER, params_idx)
        if stop == -1 or stop > end:
            stop = _find(lines, _REQ_EXAMPLE_MARKER, params_idx)
        if stop == -1 or stop > end:
            stop = end
        method["params"] = _parse_params(lines, params_idx + 1, stop)

    # response type
    rt_idx = _find(lines, _RESPONSE_TYPE_MARKER, start)
    if rt_idx != -1 and rt_idx + 1 < end:
        method["response_type"] = lines[rt_idx + 1]

    # example request
    ex_idx = _find(lines, _REQ_EXAMPLE_MARKER, start)
    if ex_idx != -1 and ex_idx + 1 < end:
        method["example_request"] = _capture_json_example(lines, ex_idx + 1)

    return method


def parse_section(text: str) -> dict[str, Any]:
    """Parse one rendered apidoc section page into a catalog section dict.

    Returns a dict with keys: ``title``, ``path``, ``section`` (path without the API
    base), ``auth`` (bool), ``description``, and ``methods`` (list of method dicts).
    Raises ValueError if the page does not contain a recognisable object path.
    """
    lines = _clean_lines(text)

    # title: first line after the duplicated nav — the line just before "объект".
    obj_idx = _find(lines, "объект")
    title = lines[obj_idx - 1] if obj_idx > 0 else ""

    # path
    path_idx = _find(lines, "путь к объекту")
    if path_idx == -1 or path_idx + 1 >= len(lines):
        raise ValueError("no object path found")
    m = re.search(r"POST\s+(https://\S+)", lines[path_idx + 1])
    if not m:
        raise ValueError(f"unparseable path line: {lines[path_idx + 1]!r}")
    full_path = m.group(1).rstrip("/")
    section = re.sub(r"^https://api\.sweb\.ru/", "", full_path)

    # auth
    auth = False
    auth_idx = _find(lines, "требование к авторизации")
    if auth_idx != -1 and auth_idx + 1 < len(lines):
        auth = lines[auth_idx + 1].strip().lower().startswith("да")

    # section description: between the section's "описание" and "применяемость".
    description = ""
    sec_desc_idx = _find(lines, "описание")
    appl_idx = _find(lines, "применяемость")
    if sec_desc_idx != -1 and appl_idx != -1 and appl_idx > sec_desc_idx:
        description = " ".join(lines[sec_desc_idx + 1 : appl_idx]).strip()

    # method names from "список методов"
    list_idx = _find(lines, "список методов")
    method_names: list[str] = []
    if list_idx != -1:
        for i in range(list_idx + 1, len(lines)):
            mm = _METHOD_LIST_RE.match(lines[i])
            if mm:
                method_names.append(mm.group(1))
            elif lines[i]:
                break

    # Locate each method block. A block begins at a line equal to the method name
    # immediately followed by the line "метод". Blocks run until the next block start.
    starts: list[tuple[int, str]] = []
    search_from = list_idx + 1 if list_idx != -1 else 0
    for name in method_names:
        idx = search_from
        while idx < len(lines) - 1:
            if lines[idx] == name and lines[idx + 1] == "метод":
                starts.append((idx, name))
                search_from = idx + 1
                break
            idx += 1

    methods: list[dict[str, Any]] = []
    for n, (s_idx, name) in enumerate(starts):
        e_idx = starts[n + 1][0] if n + 1 < len(starts) else len(lines)
        methods.append(_parse_method(lines, s_idx, e_idx, name))

    return {
        "title": title,
        "section": section,
        "path": full_path,
        "auth": auth,
        "description": description,
        "methods": methods,
    }
