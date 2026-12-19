# Testing

## Without pytest

```bash
pip install packaging
```

Use `FakeUma` to simulate an update in a test or a Python shell:

```python
from upmyapp_client.testing import FakeUma
from upmyapp_client.toolbox import uma

with FakeUma(version="1.0", available_version="2.0", other_versions=("1.5",)) as fake:
    update_id = uma.request_update(version="1.5")
    fake.complete()
    assert uma.get_diagnostics()["version_installed"] == "1.5"
```

The context redirects all clients in the process and suppresses systemd
notifications until the block ends.

## With pytest

Register the fixture in your top-level `conftest.py`:

```python
pytest_plugins = ["upmyapp_client.testing.fixtures"]
```

Each test that requests `fake_uma` gets its own `FakeUma` context.

```python
from upmyapp_client.testing import FakeUma
from upmyapp_client.toolbox import uma

def test_update(fake_uma: FakeUma) -> None:
    fake_uma.version = "1.0"
    fake_uma.available_version = "2.0"

    update_id = uma.request_update()
    state = uma.get_request_state(update_id)
    assert state and state.is_running

    fake_uma.complete()
    assert uma.get_diagnostics()["version_installed"] == "2.0"
```

## Application and services

Set `fake_uma.name` or pass `name` to `FakeUma`. By default, diagnostics use
this name for the distribution and report one active service, `<name>.service`.

To simulate a separate worker:

```python
fake_uma.name = "myapp"
fake_uma.distribution = "myapp-server"
fake_uma.units = {
    "myapp-web.service": {"state": "active", "enabled": True},
    "myapp-worker.service": {"state": "inactive", "enabled": True},
}
```

Set `fake_uma.units = {}` to report no services.

## Control the service

Set `fake_uma.auto_complete = True` to finish checks and updates immediately.
`available_version` simulates the latest release and defaults to the installed version.
Use `other_versions` for additional releases available by exact version only.

- Set `is_available = False` to simulate an unavailable service.
- Set `update_enabled = False` to disable updates but keep diagnostics available.
- Use `reject("request_denied", "Access denied")` before a request to reject it.
- Use `fail("download_failed", "Download failed")` or `cancel()` on a running operation.
- Inspect `requests` for received commands and `operations` for the operation history.
