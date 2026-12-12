"""Keep the plugin marketplace and portable skill on the same reviewed source."""

import json
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def test_marketplace_ships_one_instruction_only_skill():
    market = json.loads((ROOT / ".claude-plugin/marketplace.json").read_text())
    (entry,) = market["plugins"]
    assert market["name"] == "schemasafebench"
    assert entry["source"] == "./skills/sql-regression-check"
    plugin = ROOT / entry["source"]
    manifest = json.loads((plugin / ".claude-plugin/plugin.json").read_text())
    assert manifest["name"] == entry["name"] == "schema-safe-bench"
    assert manifest["skills"] == "."
    assert manifest["description"] == entry["description"]
    assert set(entry) == {"name", "source", "description", "license", "homepage"}
    assert set(manifest) == {
        "name",
        "skills",
        "description",
        "author",
        "version",
        "license",
        "homepage",
    }
    assert (plugin / "LICENSE").read_bytes() == (ROOT / "LICENSE").read_bytes()
    assert (plugin / ".claude-plugin/icon.png").read_bytes().startswith(b"\x89PNG\r\n\x1a\n")
    header = yaml.safe_load((plugin / "SKILL.md").read_text().split("---", 2)[1])
    command = f"/{manifest['name']}:{header['name']}"
    for guide in [plugin / "README.md", ROOT / "docs/agent-skill.md"]:
        assert command in guide.read_text()
    assert {p.relative_to(plugin).as_posix() for p in plugin.rglob("*") if p.is_file()} == {
        ".claude-plugin/plugin.json",
        ".claude-plugin/icon.png",
        "README.md",
        "LICENSE",
        "SKILL.md",
        "agents/openai.yaml",
    }
