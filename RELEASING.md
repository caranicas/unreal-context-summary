# Release from a pull request

Open a PR against `main`. Check the **release-policy** job summary before merging. The other nine required jobs test the CLI, Python packages, Action and standalone downloads. Resolve review threads and update the branch if the base moves. A second maintainer is optional.

| Label | From 1.2.3 | When to use |
| --- | --- | --- |
| `release:patch` | 1.2.4 | Fix a bug or force a maintenance release |
| `release:minor` | 1.3.0 | Add a compatible feature |
| `release:major` | 2.0.0 | Change a public contract incompatibly |
| `release:skip` | No release | Explicitly defer publication |

Use at most one release label. Without one, a change to product files defaults to a patch. Documentation, tests, GitHub configuration, the benchmark and release administration alone skip publication. The agent skill is a product file. A mixed PR containing a product change ships a patch by default. Ordinary issue labels have no effect.

## What runs on merge

The [release workflow](.github/workflows/publish.yml) queues pushes to main. It reads the merged PR and the previous version tags. Keep labels unchanged until the plan job finishes. It rebuilds and tests the merged commit, including on skipped releases. A release build supplies its selected version to setuptools-scm. Do not edit version literals or push tags by hand. Local builds derive a development version from Git. An unbuilt source script may report `unbuilt`.

A release includes a wheel, source archive, three executable ZIPs, a skill ZIP and SHA-256 checksums. The release job checks uploaded digests before publishing the GitHub draft with generated notes. The `pypi` environment exchanges a GitHub identity for short-lived PyPI credentials. The verification job compares the two public file hashes and installs that exact version in a fresh virtual environment. Check the **outcome** job before announcing the release.

## Recover an interrupted release

The public package index can lag behind PyPI's file API. Verification retries a missing exact version up to 11 times at 10-second intervals. A digest mismatch stops verification immediately.

1. Inspect the failed job in [Actions](https://github.com/caranicas/unreal-context-summary/actions/workflows/publish.yml). Check the target commit, release tag and any existing files. Resolve failures before merging another product change.
2. For a transient build or GitHub failure, rerun the original workflow. The same commit can resume its draft. A matching published tag keeps its existing files. A conflicting draft, tag or digest needs investigation.
3. If GitHub has published the release, use **Release → Run workflow** on main with its exact tag to retry PyPI and public verification. The publisher skips existing files. Verification fails if their hashes differ. Never replace a published distribution. Ship a higher version for a correction.

## Reuse in another repository

Keep version selection, artifact names and package checks in the project. Adapt the package name, CLI checks, supported platforms and asset list before enabling publication. Register the destination PyPI project against the new GitHub owner, repository, workflow filename and environment. Set up the four labels and require the new repository's PR checks before enabling automatic releases. Keep write access in the GitHub release job and identity tokens in the PyPI job.
