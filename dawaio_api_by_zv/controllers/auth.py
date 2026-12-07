import hmac
import json
from odoo.http import Response


def json_response(data, status=200):
    """Return a standard JSON HTTP response."""
    return Response(
        json.dumps(data, ensure_ascii=False),
        status=status,
        content_type="application/json; charset=utf-8",
    )


def check_api_key(request):
    """
    Validate the 'Authorization: Bearer <key>' header against the
    'dawaio.api_key' system parameter in Odoo.
    Returns None if valid, or a 401 Response object if unauthorized.
    """
    auth_header = request.httprequest.headers.get("Authorization") or ""
    if not auth_header.startswith("Bearer "):
        return json_response({"error": "Missing or invalid Authorization header."}, status=401)

    provided_key = auth_header[7:].strip()
    expected_key = (
        request.env["ir.config_parameter"].sudo().get_param("dawaio.api_key") or ""
    ).strip()

    if not expected_key or not provided_key or not hmac.compare_digest(provided_key, expected_key):
        return json_response({"error": "Invalid API key."}, status=401)

    return None
