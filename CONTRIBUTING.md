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
