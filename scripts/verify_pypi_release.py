"""Stage only reviewed GitHub release bytes for the separate PyPI publisher."""

import argparse
import hashlib
import json
import subprocess
import tarfile
import tomllib
from email.parser import BytesHeaderParser
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

PROJECT = "schema-safe-bench"
# Review the release manifest independently of the mutable GitHub assets.
REVIEWED = {
    "0.5.0": (
        "1bfafa3eaa07dcc9c661510243549ffd02023f76",
        "0793a5b0d00011b90f376387a1f33884283157a83788e9d0e4183c2ad97bd790",
    ),
}


def check(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def check_metadata(data: bytes, version: str) -> None:
    message = BytesHeaderParser().parsebytes(data)
    check(message.get_all("Name") == [PROJECT], "Unexpected project name")
    check(message.get_all("Version") == [version], "Unexpected distribution version")


def names(version: str) -> tuple[str, str]:
    stem = f"schema_safe_bench-{version}"
    return f"{stem}-py3-none-any.whl", f"{stem}.tar.gz"


def verify(
    assets: Path, output: Path, release: dict, commit: str, project: bytes, digest: str
) -> None:
    tagged = tomllib.loads(project.decode())["project"]
    version = tagged["version"]
    check(tagged["name"] == PROJECT, "Wrong project")
    check(release["tagName"] == f"v{version}", "Unexpected release tag")
    check(release["targetCommitish"] == commit, "Release does not target the tagged commit")
    check(release["isDraft"] is False and release["isPrerelease"] is False, "Not a final release")
    wheel, source = names(version)
    files = {name: (assets / name).read_bytes() for name in (wheel, source, "SHA256SUMS")}
    manifest = files["SHA256SUMS"]
    check(hashlib.sha256(manifest).hexdigest() == digest, "Unreviewed release manifest")
    lines = manifest.decode().splitlines()
    for name, data in files.items():
        checksum = hashlib.sha256(data).hexdigest()
        remote = [item["digest"] for item in release["assets"] if item["name"] == name]
        check(remote == [f"sha256:{checksum}"], f"Release digest mismatch for {name}")
        if name != "SHA256SUMS":
            matches = [line for line in lines if line.endswith(f"  {name}")]
            check(matches == [f"{checksum}  {name}"], f"Manifest mismatch for {name}")

    # Read metadata only after authenticating both archives. Never install or extract them.
    stem = f"schema_safe_bench-{version}"
    with ZipFile(BytesIO(files[wheel])) as archive:
        check_metadata(archive.read(f"{stem}.dist-info/METADATA"), version)
    with tarfile.open(fileobj=BytesIO(files[source]), mode="r:gz") as archive:
        check_metadata(archive.extractfile(f"{stem}/PKG-INFO").read(), version)
        included = archive.extractfile(f"{stem}/pyproject.toml").read()
        check(included == project, "Source project metadata differs from the tag")

    output.mkdir(parents=True)
    for name in (wheel, source):
        with (output / name).open("xb") as stream:
            stream.write(files[name])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="Fresh output directory")
    args = parser.parse_args()
    current = tomllib.loads(Path("pyproject.toml").read_text())["project"]
    version = current["version"]
    check(current["name"] == PROJECT and version in REVIEWED, "No reviewed release for main")
    reviewed_commit, digest = REVIEWED[version]
    tag = f"v{version}"
    commit = subprocess.check_output(
        ["git", "rev-parse", f"refs/tags/{tag}^{{commit}}"], text=True
    ).strip()
    check(commit == reviewed_commit, "Tag does not match the reviewed commit")
    subprocess.run(["git", "merge-base", "--is-ancestor", commit, "HEAD"], check=True)
    project = subprocess.check_output(["git", "show", f"{commit}:pyproject.toml"])
    fields = "tagName,isDraft,isPrerelease,targetCommitish,assets"
    release = json.loads(subprocess.check_output(["gh", "release", "view", tag, "--json", fields]))
    with TemporaryDirectory() as tmp:
        cmd = ["gh", "release", "download", tag, "--dir", tmp]
        for name in (*names(version), "SHA256SUMS"):
            cmd.extend(["--pattern", name])
        subprocess.run(cmd, check=True)
        verify(Path(tmp), args.output, release, commit, project, digest)
    print(f"Verified {PROJECT} {tag} at {commit}")


if __name__ == "__main__":
    main()
