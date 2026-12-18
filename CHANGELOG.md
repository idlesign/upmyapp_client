# upmyapp_client changelog

### Unreleased

- Request and track update checks and installations through UMA.
- Read update restrictions and service states in diagnostics. Check `state.is_successful` before using `state.version_new`.
- Notify systemd when the service is ready.
- Test applications without a running UMA service using `with FakeUma()` or the `fake_uma` pytest fixture.
