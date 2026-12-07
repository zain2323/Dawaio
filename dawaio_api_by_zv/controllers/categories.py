from odoo import SUPERUSER_ID, http
from odoo.http import request
from .auth import check_api_key, json_response


def serialize_category(cat):
    """Serialize a dawaio.category record into the Next.js Category shape."""
    data = {
        "id": cat.id,
        "slug": cat.slug,
        "name": cat.name,
        "productCount": cat.product_count,
    }
    if cat.parent_id and cat.parent_id.is_published:
        data["parentSlug"] = cat.parent_id.slug
    if cat.image:
        data["image"] = {
            "url": f"/media/category/{cat.id}",
            "alt": cat.name,
            "width": 800,
            "height": 800,
        }
    return data


def serialize_brand(brand):
    """Serialize a dawaio.brand record into the Next.js Brand shape."""
    data = {
        "id": brand.id,
        "slug": brand.slug,
        "name": brand.name,
        "productCount": brand.product_count,
    }
    if brand.image:
        data["image"] = {
            "url": f"/media/brand/{brand.id}",
            "alt": brand.name,
            "width": 800,
            "height": 800,
        }
    return data


def ensure_brands_from_manufacturers(env):
    """Auto-link any published product that has a manufacturer but no dawaio_brand_id yet."""
    Product = env["product.template"]
    Brand = env["dawaio.brand"]
    unlinked = Product.search([
        ("storefront_published", "=", True),
        ("dawaio_brand_id", "=", False),
        ("manufacturer", "!=", False),
    ])
    for tmpl in unlinked:
        brand = Brand.find_or_create_by_name(tmpl.manufacturer)
        if brand:
            tmpl.with_context(skip_dawaio_push=True).write({"dawaio_brand_id": brand.id})


class DawaioCategoriesController(http.Controller):

    @http.route(
        "/api/dawaio/v1/categories",
        type="http",
        auth="none",
        methods=["GET"],
        csrf=False,
    )
    def list_categories(self, **params):
        unauth = check_api_key(request)
        if unauth:
            return unauth

        Category = request.env["dawaio.category"].sudo()
        categories = Category.search(
            [("is_published", "=", True)],
            order="sequence asc, name asc",
        )
        return json_response([serialize_category(c) for c in categories])

    @http.route(
        "/api/dawaio/v1/brands",
        type="http",
        auth="none",
        methods=["GET"],
        csrf=False,
    )
    def list_brands(self, **params):
        unauth = check_api_key(request)
        if unauth:
            return unauth

        env = request.env(user=SUPERUSER_ID)
        ensure_brands_from_manufacturers(env)
        Brand = env["dawaio.brand"]
        brands = Brand.search(
            [("is_published", "=", True)],
            order="sequence asc, name asc",
        )
        return json_response([serialize_brand(b) for b in brands])
