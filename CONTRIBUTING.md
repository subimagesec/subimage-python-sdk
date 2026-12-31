# Contribute to the SDK

Open an issue before you start a large change.

## Keep private data out

Everything in this repository is public, including its history, pull requests, comments, and CI logs. Don't add any of the following:

- Names of customers, tenants, or people.
- Credentials, tokens, or real account IDs, host names, or resource names.
- Links to internal systems, or internal ticket numbers.
- Responses from a real tenant.

Use invented names, such as `example`, and the account ID `123456789012`.

## Change the SDK

You need [uv](https://docs.astral.sh/uv/). To check a change before you open a pull request, run `make check`. It lints, checks types, runs the tests, and builds the package. The tests call a fake API that they start themselves. To scan the Git history for secrets, run `make secrets`, which needs Go.

Two parts of the SDK are generated from Subimage's public API specification, so don't edit them:

- `src/subimage/models.py`, by [datamodel-code-generator](https://github.com/datamodel-code-generator/datamodel-code-generator).
- `src/subimage/resources`, by `tools/generate.py`.

To generate them again, run `make generate`. To copy the current specification first, run `make update-spec`. The generator leaves out deprecated operations, parameters, and fields.

The names of the methods are in `tools/names.txt`, which the Subimage SDKs share. If a new operation has no name there, the generator leaves it out, and CI fails. To add it, write `METHOD=OPERATION_ID` on the line of its service, and run `make generate`.

## Keep the SDK current

The **Update** workflow runs every day. It copies the current specification, generates the SDK, and keeps one pull request open for the changes. It fails when `main` calls an operation that Subimage deprecated or removed.

A GitHub App opens the pull request, because GitHub doesn't run CI on a pull request that a workflow opens with its own token. To set up the app, install one that can write contents and pull requests, and then add the `UPDATE_APP_ID` variable and the `UPDATE_APP_PRIVATE_KEY` secret. Without the app, the workflow pushes the branch, and then fails with a link that opens the pull request. If the pull request is already open, the workflow updates it and warns that CI didn't run. To run CI, close the pull request and reopen it.

## Release a version

Before the first release, set up the following once:

- A `release` environment in this repository, with a required reviewer.
- A trusted publisher for `subimage` on PyPI, with this repository, the workflow `release.yml`, and the environment `release`.

To release a version, follow these steps:

1. Set the version with `uv version VERSION`, and merge the change. Replace `VERSION` with the new version, such as `0.2.0`.
1. Push the tag `vVERSION` on that commit.
1. Ask another maintainer to approve the run in the `release` environment.

The **Release** workflow then checks the SDK, publishes it to PyPI with a [trusted publisher](https://docs.pypi.org/trusted-publishers/), and creates the GitHub release. You can't replace a published version. To fix one, release a new one.
