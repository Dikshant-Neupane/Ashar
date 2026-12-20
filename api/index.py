"""Vercel WSGI entry point for Ashar Window."""
import json
import mimetypes
import os
import sys
from datetime import date
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import app as service  # noqa: E402


def _response(start_response, body, status="200 OK", content_type="application/json"):
    payload = body if isinstance(body, bytes) else body.encode("utf-8")
    start_response(status, [("Content-Type", content_type),
                            ("Content-Length", str(len(payload))),
                            ("Cache-Control", "no-store")])
    return [payload]


def _json(start_response, value, status="200 OK"):
    return _response(start_response, json.dumps(value), status)


def app(environ, start_response):
    """WSGI application used by Vercel's Python runtime."""
    request = urlsplit(environ.get("PATH_INFO") or "/")
    path = request.path
    query = parse_qs(environ.get("QUERY_STRING", ""))

    if path == "/health":
        shipped = sum(1 for model in service.MODELS["districts"].values()
                      if model["ship"])
        return _json(start_response, {
            "status": "ok", "mode": "lag-aligned-backtest", "live": False,
            "live_dashboard_promoted": False,
            "live_gate_passed": service.LIVE_CORRECTION["gate_passed"],
            "semantics": "forecast issue date using rainfall observed through the prior day; archived ERA5 is not live",
            "districts": len(service.DISTRICTS), "shipped": shipped,
            "abstain": len(service.DISTRICTS) - shipped,
            "archive_start": service.ARCHIVE_START.isoformat(),
            "archive_end": service.ARCHIVE_END.isoformat(),
            "prediction_years": service.MODELS["prediction_years"],
        })
    if path == "/api/districts":
        return _json(start_response, service.district_list())
    if path == "/api/live-weather":
        name = service.resolve_district(query.get("district", ["Bhaktapur"])[0])
        if name is None:
            return _json(start_response, {"error": "unknown district"}, "404 Not Found")
        try:
            weather = service.fetch_daily_weather(
                service.DISTRICTS[name]["lat"],
                service.DISTRICTS[name]["lon"],
                query.get("date", [None])[0],
            )
        except (OSError, ValueError) as exc:
            return _json(start_response,
                         {"error": str(exc), "source": "Open-Meteo forecast API"},
                         "502 Bad Gateway")
        return _json(start_response, {"district": name, **weather})
    if path == "/api/live-predict":
        name = service.resolve_district(query.get("district", ["Bhaktapur"])[0])
        if name is None:
            return _json(start_response, {"error": "unknown district"}, "404 Not Found")
        try:
            raw_day = query.get("date", [None])[0]
            day = service.date.fromisoformat(raw_day) if raw_day else service.date.today()
            result = service.predict_live(name, day)
        except (OSError, ValueError) as exc:
            return _json(start_response, {"error": str(exc), "mode": "live-provisional"}, "502 Bad Gateway")
        return _json(start_response, result)
    if path == "/api/predict":
        name = query.get("district", ["Bhaktapur"])[0]
        try:
            day = date.fromisoformat(query.get("date", ["2025-06-10"])[0])
        except ValueError:
            return _json(start_response, {"error": "date must be YYYY-MM-DD"}, "400 Bad Request")
        result = service.predict(name, day)
        if result is None:
            return _json(start_response, {"error": "unknown district"}, "404 Not Found")
        return _json(start_response, result)
    if path in {"/", "/index.html"}:
        file_path = os.path.join(service.ROOT, "web", "index.html")
        with open(file_path, "rb") as handle:
            return _response(start_response, handle.read(), content_type="text/html; charset=utf-8")
    if path in {"/web/hero.png", "/web/pagoda.png", "/web/footer-ridge.png"}:
        file_path = os.path.join(service.ROOT, "web", os.path.basename(path))
        with open(file_path, "rb") as handle:
            return _response(start_response, handle.read(),
                             content_type=mimetypes.guess_type(file_path)[0] or "application/octet-stream")
    return _json(start_response, {"error": "not found"}, "404 Not Found")
