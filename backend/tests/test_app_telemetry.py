"""Regression tests for the FastAPI native OpenTelemetry wiring."""

from app.main import app


def test_native_telemetry_is_disabled() -> None:
    """GrowthOS must opt out of FastAPI's native telemetry pipeline explicitly.

    FastAPI >= 0.165 enables its native telemetry by default and creates an OTel
    request logger on the first handled request via a positional
    ``opentelemetry._logs.get_logger`` call. That call is incompatible with
    ``opentelemetry-api >= 1.46`` (logger arguments became keyword-only) and
    crashes request handling with::

        TypeError: get_logger() takes 1 positional argument but 3 positional
        arguments (and 1 keyword-only argument) were given.

    GrowthOS logs through its own stdlib logging setup and never consumes this
    pipeline, so the app must disable it rather than rely on upstream defaults.
    """

    telemetry = app._telemetry
    assert telemetry.get("tracing") is False
    assert telemetry.get("metrics") is False
    assert telemetry.get("logs") is False
    assert telemetry.get("operation_spans") is False
    assert telemetry.get("auto_configure") is False
