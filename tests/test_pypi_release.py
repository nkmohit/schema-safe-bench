"""No network, upload or package execution during release verification tests."""

import hashlib
import io
import runpy
import tarfile
from pathlib import Path
from zipfile import ZipFile

import pytest

verify = runpy.run_path(str(Path(__file__).parents[1] / "scripts/verify_pypi_release.py"))["verify"]
STEM = "schema_safe_bench-0.5.0"
WHEEL = f"{STEM}-py3-none-any.whl"
SDIST = f"{STEM}.tar.gz"
PROJECT = b'[project]\nname="schema-safe-bench"\nversion="0.5.0"\n'
METADATA = b"Name: schema-safe-bench\nVersion: 0.5.0\n\n"
COMMIT = "a" * 40


def assets(root, *, wheel_metadata=METADATA, project=PROJECT):
    with ZipFile(root / WHEEL, "w") as archive:
        archive.writestr(f"{STEM}.dist-info/METADATA", wheel_metadata)
    with tarfile.open(root / SDIST, "w:gz") as archive:
        for name, data in (("PKG-INFO", METADATA), ("pyproject.toml", project)):
            entry = tarfile.TarInfo(f"{STEM}/{name}")
            entry.size = len(data)
            archive.addfile(entry, io.BytesIO(data))
    manifest = root / "SHA256SUMS"
    files = [root / SDIST, root / WHEEL]
    manifest.write_text("".join(f"{sha(path)}  {path.name}\n" for path in files))
    release = {
        "tagName": "v0.5.0",
        "targetCommitish": COMMIT,
        "isDraft": False,
        "isPrerelease": False,
        "assets": [{"name": p.name, "digest": f"sha256:{sha(p)}"} for p in [*files, manifest]],
    }
    return release, sha(manifest)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_stage_only_verified_distributions(tmp_path):
    release, digest = assets(tmp_path)
    (tmp_path / "other.whl").write_bytes(b"unrelated")
    out = tmp_path / "dist" / "verified"
    verify(tmp_path, out, release, COMMIT, PROJECT, digest)
    assert sorted(p.name for p in out.iterdir()) == sorted([WHEEL, SDIST])
    with pytest.raises(FileExistsError):
        verify(tmp_path, out, release, COMMIT, PROJECT, digest)


@pytest.mark.parametrize(
    "field,value",
    [
        ("tagName", "v0.4.0"),
        ("targetCommitish", "main"),
        ("isDraft", True),
        ("isPrerelease", True),
        ("assets", []),
    ],
)
def test_reject_wrong_release(tmp_path, field, value):
    release, digest = assets(tmp_path)
    release[field] = value
    with pytest.raises(ValueError):
        verify(tmp_path, tmp_path / "stage", release, COMMIT, PROJECT, digest)
    assert not (tmp_path / "stage").exists()


@pytest.mark.parametrize("bad", [SDIST, WHEEL, "SHA256SUMS", "digest", "wheel_metadata", "project"])
def test_reject_bad_distribution(tmp_path, bad):
    release, digest = assets(
        tmp_path, **({bad: b"bad"} if bad in ("project", "wheel_metadata") else {})
    )
    if bad == "digest":
        release["assets"][0]["digest"] = "sha256:" + "0" * 64
    elif bad in (SDIST, WHEEL, "SHA256SUMS"):
        (tmp_path / bad).write_bytes(b"bad")
    with pytest.raises(ValueError):
        verify(tmp_path, tmp_path / "stage", release, COMMIT, PROJECT, digest)
    assert not (tmp_path / "stage").exists()


def test_replacing_both_archive_and_remote_digest_cannot_bypass_manifest(tmp_path):
    release, digest = assets(tmp_path)
    (tmp_path / WHEEL).write_bytes(b"replacement")
    release["assets"][1]["digest"] = "sha256:" + sha(tmp_path / WHEEL)
    with pytest.raises(ValueError, match="Manifest mismatch"):
        verify(tmp_path, tmp_path / "stage", release, COMMIT, PROJECT, digest)
    assert not (tmp_path / "stage").exists()


def test_metadata_is_unambiguous(tmp_path):
    release, digest = assets(tmp_path, wheel_metadata=b"Version: 0.5.0\n" + METADATA)
    with pytest.raises(ValueError, match="version"):
        verify(tmp_path, tmp_path / "stage", release, COMMIT, PROJECT, digest)
