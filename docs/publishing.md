# Publish a reviewed release to PyPI

The [Publish to PyPI workflow](../.github/workflows/publish-pypi.yml) runs only
on manual dispatch from `main` in `nkmohit/schema-safe-bench`. By default it
verifies a public GitHub release and stops. Only a separate publish job can
request an OpenID Connect token. It downloads the verified artifact by ID
from that run and [publishes with PyPA's action](https://github.com/pypa/gh-action-pypi-publish).
It has no checkout, build step or stored PyPI password.

## One-time configuration

1. In the repository's **Settings → Environments**, create `pypi`. Restrict
   deployments to the selected **branch** `main`. Do not allow matching tags.
   Keep repository branch protections in place for workflow changes.
2. Sign in as the owner of the intended PyPI project. For the first release,
   use [PyPI account publishing settings](https://pypi.org/manage/account/publishing/)
   to add a [pending GitHub publisher](https://docs.pypi.org/trusted-publishers/creating-a-project-through-oidc/).
   For a project you already own, use its project-level publishing settings.
   Use these exact values.

| Field | Value |
|---|---|
| PyPI project name | `schema-safe-bench` |
| Owner | `nkmohit` |
| Repository | `schema-safe-bench` |
| Workflow name | `publish-pypi.yml` |
| Environment name | `pypi` |

A pending publisher does not reserve the name. Stop if another party has
claimed it. No API key needs to be added to the repository.

## Verify before publication

Follow the [GitHub release procedure](maintenance.md#release-procedure) first.
Set the release target to the full commit SHA. The tag must point to that
commit and be reachable from main. For each release, compare uploaded files
with the tested local distributions, then review the tag commit and SHA-256
of the **entire** `SHA256SUMS` file in a PR updating `REVIEWED` in
[the verifier](../scripts/verify_pypi_release.py). Derive the digest from the
verified local manifest. A changed GitHub release alone cannot authorize a
different archive.

Run from a clean `main` checkout with the release tags, Python 3.12, a recent
GitHub CLI and a new output directory.

```bash
uv run --locked python scripts/verify_pypi_release.py dist/verified
```

The verifier checks the current project version, release status, target,
reviewed manifest, both artifact digests, GitHub asset digests, package
metadata and tagged `pyproject.toml`. It reads archives without installing
or running them. Only the two verified distributions are staged.

On GitHub, run **Actions → Publish to PyPI → Run workflow** on `main`.
Leave **Publish the verified distributions to PyPI** unchecked. Verify that
`verify` passed and `publish` was skipped. Recheck the version and commit
in the run logs before authorizing publication.

## Publish and confirm

Once authorized, dispatch again on `main` with publication checked.
Verify the two uploaded SHA-256 digests against the release manifest in the
[PyPI file listing](https://pypi.org/project/schema-safe-bench/#files).
From a fresh directory, substitute the published version and confirm that
the CLI reports it and runs the synthetic demo without credentials.

```bash
uvx --no-cache --python 3.12 --from schema-safe-bench==0.5.0 schema-safe-bench --version
uvx --no-cache --python 3.12 --from schema-safe-bench==0.5.0 schema-safe-bench demo
```

If publishing fails, inspect the job and PyPI file listing before retrying.
Never overwrite or silently skip an existing file. Ship corrections under
a new version.
