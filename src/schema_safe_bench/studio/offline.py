"""Build a self-contained Studio page without a local server or external requests."""

import json
from importlib.resources import files
from typing import Literal


def offline_page(data: dict, *, mode: Literal["samples", "comparison"]) -> str:
    template = files("schema_safe_bench.studio").joinpath("index.html").read_text(encoding="utf-8")
    payload = json.dumps(data, separators=(",", ":")).replace("<", "\\u003c")
    block = f'<script type="application/json" id="{mode}">{payload}</script>'
    if template.count("<!-- samples -->") != 1:
        raise ValueError("Missing Studio insertion point")
    return template.replace("connect-src 'self'", "connect-src 'none'").replace(
        "<!-- samples -->", block
    )
