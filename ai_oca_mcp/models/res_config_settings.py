# Copyright 2026 Dixmit
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

from odoo import fields, models

from .mcp_utils import (
    CALLS_PER_MINUTE,
    CALLS_PER_MINUTE_PARAM,
    LOG_RETENTION_DAYS,
    LOG_RETENTION_DAYS_PARAM,
    MAX_RESULT_CHARS,
    MAX_RESULT_CHARS_PARAM,
)


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    mcp_calls_per_minute = fields.Integer(
        string="MCP Calls per Minute",
        config_parameter=CALLS_PER_MINUTE_PARAM,
        default=CALLS_PER_MINUTE,
        help="Tool calls a key may make in a minute. 0 means no limit.",
    )
    mcp_max_result_chars = fields.Integer(
        string="MCP Largest Answer",
        config_parameter=MAX_RESULT_CHARS_PARAM,
        default=MAX_RESULT_CHARS,
        help="Characters of the largest answer a tool may give. A larger one is "
        "refused, and nothing the tool did is kept. 0 means no limit.",
    )

    mcp_log_retention_days = fields.Integer(
        string="MCP Log Retention",
        config_parameter=LOG_RETENTION_DAYS_PARAM,
        default=LOG_RETENTION_DAYS,
        help="Days the log of the tool calls is kept. 0 keeps it forever.",
    )

    def set_values(self):
        """Preserve explicit zero values for disabled MCP limits."""
        result = super().set_values()
        parameters = self.env["ir.config_parameter"].sudo()
        for name, parameter in (
            ("mcp_calls_per_minute", CALLS_PER_MINUTE_PARAM),
            ("mcp_max_result_chars", MAX_RESULT_CHARS_PARAM),
            ("mcp_log_retention_days", LOG_RETENTION_DAYS_PARAM),
        ):
            if self[name] == 0:
                parameters.set_param(parameter, "0")
        return result
