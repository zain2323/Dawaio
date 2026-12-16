import logging

_logger = logging.getLogger(__name__)


def post_init_hook(env):
    """Create the two loyalty programs used as storage containers.

    Wrapped in a savepoint: if this Odoo build rejects the values, the install
    still succeeds and the programs can be picked manually in
    Wallet & Loyalty > Configuration > Settings.
    """
    cfg = env.ref("dawaio_wallet.config_default", raise_if_not_found=False)
    if not cfg:
        return
    Program = env["loyalty.program"]
    specs = [
        ("wallet_program_id", {
            "name": "Dawaio eWallet",
            "program_type": "ewallet",
            "applies_on": "future",
            "trigger": "auto",
            "portal_visible": True,
            "portal_point_name": "Rs.",
        }),
        ("points_program_id", {
            "name": "Dawaio Loyalty Points",
            "program_type": "loyalty",
            "applies_on": "both",
            "trigger": "auto",
            "portal_visible": True,
            "portal_point_name": "Points",
        }),
    ]
    for field_name, vals in specs:
        if cfg[field_name]:
            continue
        try:
            with env.cr.savepoint():
                cfg[field_name] = Program.create(vals)
        except Exception:  # noqa: BLE001
            _logger.warning(
                "dawaio_wallet: could not auto-create program %s; "
                "select one manually in the module settings.", vals["name"],
                exc_info=True,
            )
