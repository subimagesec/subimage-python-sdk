# Subimage SDK for Python

Read your security findings, inventory, and attack paths from [Subimage](https://subimage.io), and manage its settings, with typed Python.

The SDK is in beta, so its methods can change from one version to the next.

## Call the API

You need Python 3.10 or later, and an [M2M application](https://docs.subimage.io/docs/m2m_auth) with the role that your calls need. The [API reference](https://docs.subimage.io/api) names the role of each operation.

To list your open issues, follow these steps:

1. Install the SDK:

   ```shell
   pip install subimage
   ```

1. Set the address of your tenant, and the client ID and the client secret of your application:

   ```shell
   export SUBIMAGE_ENDPOINT="https://example.subimage.io"
   export SUBIMAGE_CLIENT_ID="YOUR_CLIENT_ID"
   export SUBIMAGE_CLIENT_SECRET="YOUR_CLIENT_SECRET"
   ```

   Replace `https://example.subimage.io` with the address of your tenant, and `YOUR_CLIENT_ID` and `YOUR_CLIENT_SECRET` with the values of your application.

1. Run this program:

   ```python
   import subimage

   with subimage.Client() as client:
       for issue in client.issues.list(state="open"):
           print(issue.priority_score, issue.title)
   ```

You can also pass the three values to `subimage.Client`. A client is safe to share between threads.

## Find a method

Each operation in the [API reference](https://docs.subimage.io/api) has a method. The client groups the methods by what they work on, such as `client.issues`, `client.vulnerabilities`, and `client.configurations`. The documentation of each method names its operation, so to find a method, search the `subimage` package for the path, such as `/api/issues/{issue_id}`.

The arguments of a method are, in this order:

- The values in the path, such as an ID.
- `params`, a model from `subimage.models`, if the operation takes one.
- Named arguments for the filters and the options. Each method also takes `timeout` and `max_retries`, which replace the settings of the client.

This program creates a scope, and then changes only its name:

```python
import subimage
from subimage import models

with subimage.Client() as client:
    scope = client.scopes.create(
        models.ScopeCreateParams(
            name="Payments",
            filter=models.ScopeFilter(
                conditions=[
                    models.ScopeCondition(field="namespace", value=["NAMESPACE_ID"])
                ]
            ),
        )
    )
    client.scopes.update(scope.slug, models.ScopeUpdateParams(name="Payments team"))
```

Replace `NAMESPACE_ID` with the ID of a namespace in your inventory.

A `PATCH` operation, such as `client.scopes.update()`, keeps the value of a field that you leave out. For most fields that accept `None`, it's the same as leaving the field out. For a few, such as `outpost_id` of `ConfigurationUpdateParams`, `None` removes the value. The documentation of each of those fields says so.

An item's own ID is `id`, such as `scope.id`. The [Go SDK](https://github.com/subimagesec/subimage-go-sdk) has the same names for its methods, types, and fields.

### Read a list

A method that starts with `list` reads every page while you loop over it. To read one page, with the total count, use the method whose name ends in `_page`:

```python
page = client.issues.list_page(state="open", limit=10)
print(f"{len(page.items)} of {page.total}")
```

### Read a secret

A secret in a response prints as asterisks, so that it doesn't end up in your logs. To read it, call `get_secret_value()`:

```python
application = client.m2m_applications.rotate_secret("APPLICATION_ID")
if application.client_secret:
    print(application.client_secret.get_secret_value())
```

Replace `APPLICATION_ID` with the ID of an M2M application.

## Handle errors

Every error of a call to Subimage is a `subimage.SubimageError`. An argument that can't be right, such as an empty ID, raises a `ValueError` before the SDK sends anything. A call can raise the following errors:

| Error | When |
|---|---|
| `APIError` | Subimage refused the request. Read `status_code`, `code`, `message`, `fields`, and `details`. |
| `NotFoundError` | The item doesn't exist. This is an `APIError`. |
| `RevisionConflictError` | Somebody changed the item after you read the revision that you expected. This is an `APIError`. |
| `EndpointRetiredError` | Subimage removed the operation. Upgrade the SDK. `replacement` names the operation to use instead. This is an `APIError`. |
| `SignInError` | Subimage didn't issue an access token, so the request wasn't sent. |
| `APIConnectionError` | The connection failed. |
| `SecretLostError` | Subimage created the `item`, but the response with its secret was lost. Rotate the secret, or delete the item and create it again. |

This program treats an issue that doesn't exist as nothing to do:

```python
try:
    client.issues.get("ISSUE_ID")
except subimage.NotFoundError:
    pass
```

Replace `ISSUE_ID` with the ID of an issue. For another case, compare `code`, because the text of `message` can change.

If `error.may_have_applied` is true, Subimage can have made the change although the call failed. Read the item before you try again.

### Retries

The SDK repeats a request that fails for a moment, up to 3 times, and waits longer each time. To change that, set `max_retries`. It repeats a request that changes something only when that can't make the change twice. For a create method that has an `idempotency_key` argument, the SDK makes the key for you, so a repeated create makes one item.

The `timeout` setting limits the wait for each part of a response, so a long response, such as the one of `client.findings.export()`, can take many minutes. A read that times out halfway through its response isn't repeated, because the next try would start it again from the beginning.

## Keep up with the API

Subimage keeps a deprecated operation for at least 90 days. During that time, the SDK issues a `subimage.DeprecatedOperationWarning` the first time that your program calls the operation. The warning gives the last day that the operation works, and what replaces it. To fail your tests on a deprecated operation, turn the warning into an error:

```python
import warnings

import subimage

warnings.filterwarnings("error", category=subimage.DeprecatedOperationWarning)
```

Subimage can add fields and values to a response at any time. The SDK ignores a field that it doesn't know, and gives you a value that it doesn't know as it is: a string, or a `dict` in place of a model.

## Use a proxy or a private certificate authority

The SDK uses the proxy in the `HTTPS_PROXY` and `NO_PROXY` environment variables, and the certificate authorities of your system. To use another file of certificate authorities, set `SSL_CERT_FILE`.

## Contribute

See [CONTRIBUTING.md](CONTRIBUTING.md). To report a vulnerability, see [SECURITY.md](SECURITY.md).

## License

Apache License 2.0. See [LICENSE](LICENSE).
