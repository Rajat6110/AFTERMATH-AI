"""Logs and traces (Phase 5).

* ``AFTERMATH_LOG_FORMAT=json`` writes one JSON object per log line, each with the request id
  of the API request it belongs to.
* ``AFTERMATH_OTEL_ENDPOINT`` (an OTLP/HTTP endpoint such as http://localhost:4318) turns on
  OpenTelemetry traces for API requests, analyses, agents and model calls, when the optional
  ``opentelemetry`` packages are installed (``pip install -e ".[otel]"``). Otherwise ``span`` is
  a no-op.
"""

from __future__ import annotations

import contextvars
import json
import logging
import time
import uuid
from contextlib import contextmanager
from typing import Any

request_id: contextvars.ContextVar[str | None] = contextvars.ContextVar("request_id", default=None)
_tracer = None
log = logging.getLogger("aftermath.http")


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        out: dict[str, Any] = {
            "ts": round(record.created, 3),
            "level": record.levelname.lower(),
            "logger": record.name,
            "msg": record.getMessage(),
        }
        rid = request_id.get()
        if rid:
            out["request_id"] = rid
        for key in ("method", "path", "status", "ms", "user"):
            if hasattr(record, key):
                out[key] = getattr(record, key)
        if record.exc_info:
            out["error"] = self.formatException(record.exc_info)
        return json.dumps(out, default=str)


def setup_logging(fmt: str) -> None:
    root = logging.getLogger()
    handler = logging.StreamHandler()
    if fmt == "json":
        handler.setFormatter(JsonFormatter())
    else:
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
    root.handlers[:] = [handler]
    root.setLevel(logging.INFO)


def setup_tracing(endpoint: str | None, service: str = "aftermath") -> bool:
    """Start exporting traces when an endpoint is set and OpenTelemetry is installed."""
    global _tracer
    if not endpoint:
        return False
    try:
        from opentelemetry import trace
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor
    except ImportError:
        logging.getLogger(__name__).warning(
            "AFTERMATH_OTEL_ENDPOINT is set but opentelemetry is not installed"
        )
        return False
    provider = TracerProvider(resource=Resource.create({"service.name": service}))
    provider.add_span_processor(
        BatchSpanProcessor(OTLPSpanExporter(endpoint=f"{endpoint.rstrip('/')}/v1/traces"))
    )
    trace.set_tracer_provider(provider)
    _tracer = trace.get_tracer("aftermath")
    return True


@contextmanager
def span(name: str, **attributes: Any):
    """A trace span when tracing is on; otherwise nothing."""
    if _tracer is None:
        yield None
        return
    with _tracer.start_as_current_span(name) as s:
        for k, v in attributes.items():
            if v is not None:
                s.set_attribute(
                    f"aftermath.{k}", v if isinstance(v, str | int | float | bool) else str(v)
                )
        yield s


class RequestLogMiddleware:
    """Gives every API request an id (X-Request-ID) and logs one line when it finishes."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        incoming = dict(scope.get("headers") or []).get(b"x-request-id", b"").decode()[:64]
        rid = incoming or uuid.uuid4().hex[:16]
        token = request_id.set(rid)
        started = time.monotonic()
        status = {"code": 500}

        async def send_with_id(message):
            if message["type"] == "http.response.start":
                status["code"] = message["status"]
                message.setdefault("headers", [])
                message["headers"] = [*message["headers"], (b"x-request-id", rid.encode())]
            await send(message)

        try:
            with span("http.request", method=scope["method"], path=scope["path"]):
                await self.app(scope, receive, send_with_id)
        finally:
            if scope["path"].startswith("/api") and scope["path"] != "/api/health":
                log.info(
                    "%s %s %s",
                    scope["method"],
                    scope["path"],
                    status["code"],
                    extra={
                        "method": scope["method"],
                        "path": scope["path"],
                        "status": status["code"],
                        "ms": int((time.monotonic() - started) * 1000),
                        "user": (scope.get("state") or {}).get("user"),
                    },
                )
            request_id.reset(token)
