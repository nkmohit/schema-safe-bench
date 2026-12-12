"""Check that deployment includes only the intended pages and synthetic examples."""

import json
import re
import subprocess
import sys
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]


def test_public_files(tmp_path):
    output = tmp_path / "site"
    cmd = [sys.executable, str(ROOT / "scripts/build_site.py"), str(output)]
    subprocess.run(cmd, check=True, cwd=tmp_path)
    assert {item.name for item in output.iterdir()} == {
        "index.html",
        "styles.css",
        "demo.js",
        "favicon.svg",
        "studio.html",
        "retail.html",
        "worksheet.html",
        "frameworks.zip",
    }
    assert all(item.is_file() and not item.is_symlink() for item in output.iterdir())
    for name in ("index.html", "demo.js"):
        page = (output / name).read_text()
        for path in re.findall(r'"\./([^"#?]+)"', page):
            assert (output / path).is_file()
    for name in ("studio.html", "retail.html", "worksheet.html"):
        assert "connect-src 'none'" in (output / name).read_text()
    with ZipFile(output / "frameworks.zip") as bundle:
        assert sorted(bundle.namelist()) == [
            "LICENSE",
            "README.md",
            "adapters.py",
            "demo.py",
            "requirements.txt",
        ]
        for name in bundle.namelist():
            directory = ROOT if name == "LICENSE" else ROOT / "examples/frameworks"
            assert bundle.read(name) == (directory / name).read_bytes()

    samples = json.loads(
        (output / "studio.html").read_text().split('id="samples">', 1)[1].split("</script>")[0]
    )
    assert samples["fixed"]["candidate_correct"] == 4
    assert samples["original"]["report"]["regressions"] == ["paid"]
    assert subprocess.run(cmd, cwd=tmp_path, capture_output=True).returncode != 0
