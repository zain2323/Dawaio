import base64
from odoo import http
from odoo.http import Response, request


def detect_mime_type(raw_bytes):
    if raw_bytes.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if raw_bytes.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if raw_bytes[:4] == b"RIFF" and raw_bytes[8:12] == b"WEBP":
        return "image/webp"
    if raw_bytes.startswith(b"GIF8"):
        return "image/gif"
    return "image/png"


class DawaioMediaController(http.Controller):

    @http.route(
        "/media/product/<int:product_id>",
        type="http",
        auth="none",
        methods=["GET"],
        csrf=False,
    )
    def get_product_image(self, product_id, **params):
        """
        Serves the product image directly from Odoo.
        Only works if the product is published and has an image — returns 404 otherwise.
        """
        tmpl = request.env["product.template"].sudo().browse(product_id).exists()
        if not tmpl or not tmpl.storefront_published or not tmpl.image_1920:
            return Response("Not Found", status=404, content_type="text/plain")

        raw = base64.b64decode(tmpl.image_1920)
        mime = detect_mime_type(raw)
        return Response(
            raw,
            status=200,
            headers=[
                ("Content-Type", mime),
                ("Cache-Control", "public, max-age=300"),
            ],
        )

    @http.route(
        "/media/category/<int:category_id>",
        type="http",
        auth="none",
        methods=["GET"],
        csrf=False,
    )
    def get_category_image(self, category_id, **params):
        """Serves the storefront category image if published."""
        cat = request.env["dawaio.category"].sudo().browse(category_id).exists()
        if not cat or not cat.is_published or not cat.image:
            return Response("Not Found", status=404, content_type="text/plain")

        raw = base64.b64decode(cat.image)
        mime = detect_mime_type(raw)
        return Response(
            raw,
            status=200,
            headers=[
                ("Content-Type", mime),
                ("Cache-Control", "public, max-age=300"),
            ],
        )

    @http.route(
        "/media/brand/<int:brand_id>",
        type="http",
        auth="none",
        methods=["GET"],
        csrf=False,
    )
    def get_brand_image(self, brand_id, **params):
        """Serves the storefront brand logo if published."""
        brand = request.env["dawaio.brand"].sudo().browse(brand_id).exists()
        if not brand or not brand.is_published or not brand.image:
            return Response("Not Found", status=404, content_type="text/plain")

        raw = base64.b64decode(brand.image)
        mime = detect_mime_type(raw)
        return Response(
            raw,
            status=200,
            headers=[
                ("Content-Type", mime),
                ("Cache-Control", "public, max-age=300"),
            ],
        )
