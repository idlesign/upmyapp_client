# Add in-app updates

!!! warning
    Restrict updates to administrators of `myapp`. Check their permissions
    on the server before calling UMA.

## Check and update myapp

UMA sets `UMA_SOCKET` automatically for the services it manages.
In tests, [`FakeUma`](030_testing.md) works without it.

Check the installed version and [whether updates are allowed](040_cookbook.md#show-update-controls):

```python
from upmyapp_client.toolbox import uma

installed = uma.get_diagnostics()["version_installed"]  # "1.0"

if uma.allows_update():
    check_id = uma.request_update_check()

    # Later, use the saved ID to read the result.
    state = uma.get_request_state(check_id)

    if state and state.is_successful:
        available = state.version_new  # "1.1" or None if already up to date
```

To install the latest version:

```python
update_id = uma.request_update()

# After myapp restarts, look up the saved ID.
state = uma.get_request_state(update_id)

if state and state.is_successful:
    installed = uma.get_diagnostics()["version_installed"]  # "1.1"
```

Both requests return a UUID immediately. Save it across restarts. If
`state.is_running`, call `get_request_state()` again later with the same UUID.
It returns `None` if the request has left the history (ten entries per type).

## Handle errors

Catch [`UmaError`](020_api.md#umaerror) for all UMA requests. If UMA rejects a
request, `UmaRequestError` provides the error code in `exc.error` and the
message in `exc.msg`.

If a reply is lost, inspect `uma.get_diagnostics()` before requesting another update.
If `state.is_failed` is true, look up the [error code](https://upmyapp.readthedocs.io/en/latest/developers/api/#failure-codes)
in `state.error`. Show `state.msg` only to administrators.

## Signal service readiness

Notify systemd from the main process once `myapp` can serve requests:

```python
from upmyapp_client.toolbox import uma

uma.systemd_notify_ready()
```

This sends `READY=1` to systemd and does nothing if `NOTIFY_SOCKET` is unset.
