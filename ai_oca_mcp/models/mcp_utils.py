# Copyright 2026 Dixmit
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

import secrets

MAX_RESULT_CHARS_PARAM = "ai_oca_mcp.max_result_chars"
MAX_RESULT_CHARS = 20000
CALLS_PER_MINUTE_PARAM = "ai_oca_mcp.calls_per_minute"
CALLS_PER_MINUTE = 60
LOG_RETENTION_DAYS_PARAM = "ai_oca_mcp.log_retention_days"
LOG_RETENTION_DAYS = 90


def get_param_int(env, name, default):
    value = env["ir.config_parameter"].sudo().get_param(name)
    try:
        return int(value) if value not in (None, False, "") else default
    except ValueError:
        return default


def generate_secret(prefix=""):
    return prefix + secrets.token_urlsafe(32)
