# Copyright 2026 Dixmit
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

import json
import logging
from datetime import timedelta
from hashlib import sha256

from psycopg2 import OperationalError

from odoo import _, api, fields, models, tools
from odoo.exceptions import AccessError, UserError

from .mcp_utils import (
    CALLS_PER_MINUTE,
    CALLS_PER_MINUTE_PARAM,
    MAX_RESULT_CHARS,
    MAX_RESULT_CHARS_PARAM,
    generate_secret,
    get_param_int,
)

_logger = logging.getLogger(__name__)


class McpServerKey(models.Model):
    _name = "mcp.server.key"
    _description = "Mcp Server Key"

    name = fields.Char(required=True)
    server_id = fields.Many2one("mcp.server", required=True, ondelete="cascade")
    hashed_key = fields.Char(copy=False)
    state = fields.Selection(
        [("active", "Active"), ("expired", "Expired")], default="active"
    )
    user_id = fields.Many2one("res.users", default=lambda self: self.env.user)
    expiration_date = fields.Datetime()
    expired_on = fields.Datetime(readonly=True)

    def _generate_secret(self):
        """Make a new secret for the key. It is shown once and kept as a hash."""
        self.ensure_one()
        secret = generate_secret()
        self.hashed_key = self._hash_key(secret)
        return secret

    def expire_key(self):
        """Revoke the keys: the programs using them stop at once."""
        for key in self:
            if key.user_id != self.env.user and not self.env.is_system():
                raise AccessError(
                    _("Only its owner or an administrator can expire a key.")
                )
        self.sudo().filtered(lambda key: key.state == "active").write(
            {
                "state": "expired",
                "expired_on": fields.Datetime.now(),
            }
        )

    _sql_constraints = [
        ("key_uniq", "unique(hashed_key)", "The key must be unique"),
    ]

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        # a lookup may have cached a miss for this key
        self.env.registry.clear_cache()
        return records

    def write(self, vals):
        res = super().write(vals)
        # revoke cached lookups: state, expiration, owner or hash may have changed
        self.env.registry.clear_cache()
        return res

    def unlink(self):
        res = super().unlink()
        self.env.registry.clear_cache()
        return res

    @api.model
    def _hash_key(self, key):
        return sha256(key.encode()).hexdigest()

    @tools.ormcache("key", "security_key")
    def _get_mcp_server_by_key(self, key, security_key):
        key = self.sudo().search(
            [
                ("server_id.key", "=", key),
                ("server_id.active", "=", True),
                ("hashed_key", "=", self._hash_key(security_key)),
                # expired by date is checked by the caller, which also marks
                # the key as expired
                ("state", "=", "active"),
            ],
            limit=1,
        )
        return (key.id, key.expiration_date) if key else (False, False)

    def _tools_list(self, payload):
        tools = self.server_id.tool_ids
        result = []
        for tool in tools:
            result.append(tool._get_tool_definition())
        return {"jsonrpc": "2.0", "id": payload.get("id"), "result": {"tools": result}}

    def _rate_refusal(self):
        """The reason the call must be refused for being too frequent, if any."""
        limit = get_param_int(self.env, CALLS_PER_MINUTE_PARAM, CALLS_PER_MINUTE)
        if limit <= 0:
            return None
        since = fields.Datetime.now() - timedelta(minutes=1)
        calls = (
            self.env["mcp.server.log"]
            .sudo()
            .search_count([("server_key_id", "=", self.id), ("date", ">=", since)])
        )
        if calls >= limit:
            return f"Too many calls: at most {limit} per minute. Try again later."
        return None

    def _tools_call(self, payload):
        params = payload.get("params", {})
        tool_name = params.get("name")
        args = params.get("arguments", {})
        result_vals = {
            "request": json.dumps(params),
            "server_id": self.server_id.id,
            "server_key_id": self.id,
        }

        refusal = self._rate_refusal()
        if refusal:
            return self._error(payload, refusal)

        tool = self.server_id.tool_ids.filtered(lambda t: t.name == tool_name)

        if not tool:
            self._add_log(**result_vals, error="Tool not found")
            return {
                "jsonrpc": "2.0",
                "id": payload.get("id"),
                "error": {"code": -32000, "message": "Unknown tool"},
            }
        try:
            with self.env.cr.savepoint(flush=False):
                result = tool._execute_tool(**args) or {}
                text = json.dumps(result)
                max_chars = get_param_int(
                    self.env, MAX_RESULT_CHARS_PARAM, MAX_RESULT_CHARS
                )
                if max_chars > 0 and len(text) > max_chars:
                    # Raised in the savepoint: nothing the tool did is kept.
                    raise ValueError(
                        f"The answer has {len(text)} characters and the limit is "
                        f"{max_chars}. Nothing was done: ask for less."
                    )
                self._add_log(**result_vals, response=text)
            return {
                "jsonrpc": "2.0",
                "id": payload.get("id"),
                "result": {
                    "structuredContent": result,
                    "content": [{"type": "text", "text": text}],
                },
            }
        except OperationalError:
            # A concurrency failure: the framework retries the whole request.
            raise
        except (UserError, ValueError) as e:
            # What the tool says to the person: it was written to be shown.
            self._add_log(**result_vals, error=str(e))
            return self._error(payload, str(e))
        except Exception:
            # Anything else may hold internals (SQL, paths): only the log has them.
            _logger.exception("MCP tool %s failed", tool.name)
            message = "The tool failed. The administrator can see why in the log."
            self._add_log(**result_vals, error=message)
            return self._error(payload, message)

    def _error(self, payload, message):
        return {
            "jsonrpc": "2.0",
            "id": payload.get("id"),
            "error": {"code": -32000, "message": message},
        }

    def _add_log(self, **log_vals):
        return self.env["mcp.server.log"].sudo().create(log_vals)
