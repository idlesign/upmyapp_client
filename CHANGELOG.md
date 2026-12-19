# upmyapp_client changelog

### Unreleased

- Check for or install an exact version with the optional `version` argument (UMA 0.4.0 or later).

### v0.1.0 [2026-12-19]
* ** Notify systemd when the service is ready.
* ** Read update restrictions and service states in diagnostics. Check `state.is_successful` before using `state.version_new`.
* ** Request and track update checks and installations through UMA.
* ** Test applications without a running UMA service using `with FakeUma()` or the `fake_uma` pytest fixture.
