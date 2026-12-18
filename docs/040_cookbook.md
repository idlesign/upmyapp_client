# Cookbook

## Show update controls

In the admin panel, hide update controls when UMA is unavailable or
updates are disabled:

```python
from contextlib import suppress

from upmyapp_client import UmaConnectionError
from upmyapp_client.toolbox import uma

show_updates = False

with suppress(UmaConnectionError):
    show_updates = uma.is_available and uma.allows_update()
```

`is_available` checks for the socket without connecting. `allows_update()`
checks that `restrictions.update` is empty. Neither checks the user's privileges in `myapp`.

## Show the installed version when UMA is available

```python
from contextlib import suppress

from upmyapp_client import UmaConnectionError
from upmyapp_client.toolbox import uma

version = None

with suppress(UmaConnectionError):
    version = uma.get_diagnostics()["version_installed"]
```

## Distinguish a rejected request from a failed update

UMA can reject a request if another update has started.

```python
from upmyapp_client import UmaRequestError
from upmyapp_client.toolbox import uma

try:
    request_id = uma.request_update()

except UmaRequestError as exc:
    error_code = exc.error
```

If UMA accepted the request, save `request_id`. Check the result later:

```python
state = uma.get_request_state(request_id)

if state and state.is_failed:
    error_code = state.error
```

!!! warning
    If the connection drops during submission, UMA may already have accepted
    the update. Check `uma.get_diagnostics()["operations"]` before retrying.
