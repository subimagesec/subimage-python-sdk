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

`tools/generate.py` writes two parts of the SDK from Subimage's public API specification, so don't edit them:

- `src/subimage/models.py`, which has the types.
- `src/subimage/resources`, which has the methods.

To generate them again, run `make generate`. To copy the current specification first, run `make update-spec`. The generator leaves out deprecated operations, parameters, and fields.

The names of the methods, the types, and the fields are in `tools/names.txt`, which is an exact copy of `api/names.txt` in the [Go SDK](https://github.com/subimagesec/subimage-go-sdk). If the specification has something that the file doesn't name, the generator stops, and says what to decide. To decide it, follow these steps:

1. Add the name to `api/names.txt` in the Go SDK. The comments in the file say how. Merge that change first.
1. Copy the file to `tools/names.txt`, and run `make generate`.
1. Run `make compare-sdks GO_SDK=PATH`, which lists each public name that the two SDKs don't share. Replace `PATH` with the path of your checkout of the Go SDK.

## Keep the SDK current

The **Update** workflow runs every day. It copies the current specification, generates the SDK, and keeps one pull request open for the changes. It fails when `main` calls an operation that Subimage deprecated or removed, or when the API has something new that `tools/names.txt` doesn't name.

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
