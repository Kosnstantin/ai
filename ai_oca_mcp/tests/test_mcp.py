# Copyright 2026 Dixmit
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

import json
from datetime import timedelta
from unittest.mock import patch

from freezegun import freeze_time

from odoo import fields
from odoo.exceptions import AccessError, UserError
from odoo.tests.common import HttpCase
from odoo.tools import mute_logger

from ..models.mcp_utils import (
    CALLS_PER_MINUTE_PARAM,
    LOG_RETENTION_DAYS_PARAM,
    MAX_RESULT_CHARS_PARAM,
)


class TestMcp(HttpCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.admin = cls.env.ref("base.user_admin")
        cls.server = cls.env["mcp.server"].create(
            {
                "name": "Test Server",
                "tool_ids": [(4, cls.env.ref("ai_tool.current_date").id)],
            }
        )
        wizard = (
            cls.env["mcp.server.key.add"]
            .with_context(default_server_id=cls.server.id)
            .create({"name": "Test Key", "user_id": cls.admin.id})
        )
        action = wizard.generate_key()
        cls.security_key = action["params"]["message"]

    @mute_logger("odoo.http")
    def test_no_authorization(self):
        request = self.url_open(
            f"/mcp/{self.server.key}",
            data=json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": "1",
                    "method": "initialize",
                }
            ),
            headers={"Content-Type": "application/json"},
        )
        self.assertEqual(request.status_code, 401)

    def test_wrong_authorization(self):
        request = self.url_open(
            f"/mcp/{self.server.key}",
            data=json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": "1",
                    "method": "initialize",
                }
            ),
            headers={
                "Content-Type": "application/json",
                "Authorization": "Bearer wrong",
            },
        )
        self.assertEqual(request.status_code, 401)
        response = json.loads(request.content.decode("utf-8"))
        self.assertIn("error", response)

    def test_wrong_method(self):
        request = self.url_open(
            f"/mcp/{self.server.key}",
            data=json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": "1",
                    "method": "wrong_method",
                }
            ),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.security_key}",
            },
        )
        self.assertEqual(request.status_code, 200)
        response = json.loads(request.content.decode("utf-8"))
        self.assertIn("error", response)

    def test_correct_initialize(self):
        request = self.url_open(
            f"/mcp/{self.server.key}",
            data=json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": "1",
                    "method": "initialize",
                }
            ),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.security_key}",
            },
        )
        self.assertEqual(request.status_code, 200)
        response = json.loads(request.content.decode("utf-8"))
        self.assertIn("result", response)
        self.assertIn("capabilities", response["result"])
        # The server does not send list-changed notifications.
        self.assertEqual(response["result"]["capabilities"], {"tools": {}})

    def test_initialize_answers_the_server_protocol_version(self):
        # Whatever version a client asks for, the server answers with the one
        # it speaks; the client decides whether to continue.
        for requested in ("2025-03-26", "2025-11-25", "2999-01-01"):
            with self.subTest(requested=requested):
                request = self.url_open(
                    f"/mcp/{self.server.key}",
                    data=json.dumps(
                        {
                            "jsonrpc": "2.0",
                            "id": "1",
                            "method": "initialize",
                            "params": {"protocolVersion": requested},
                        }
                    ),
                    headers={
                        "Content-Type": "application/json",
                        "Authorization": f"Bearer {self.security_key}",
                    },
                )
                self.assertEqual(request.status_code, 200)
                response = json.loads(request.content.decode("utf-8"))
                self.assertEqual(response["result"]["protocolVersion"], "2025-11-25")

    def test_initialized_notification_accepted_without_body(self):
        request = self.url_open(
            f"/mcp/{self.server.key}",
            data=json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.security_key}",
            },
        )
        self.assertEqual(request.status_code, 202)
        self.assertFalse(request.content)

    def test_ping(self):
        request = self.url_open(
            f"/mcp/{self.server.key}",
            data=json.dumps({"jsonrpc": "2.0", "id": "1", "method": "ping"}),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.security_key}",
            },
        )
        self.assertEqual(request.status_code, 200)
        response = json.loads(request.content.decode("utf-8"))
        self.assertEqual(response["result"], {})

    def test_get_and_delete_are_method_not_allowed(self):
        headers = {"Authorization": f"Bearer {self.security_key}"}
        request = self.url_open(f"/mcp/{self.server.key}", headers=headers)
        self.assertEqual(request.status_code, 405)
        request = self.opener.delete(
            f"{self.base_url()}/mcp/{self.server.key}", headers=headers
        )
        self.assertEqual(request.status_code, 405)

    def test_unsupported_protocol_version_header(self):
        request = self.url_open(
            f"/mcp/{self.server.key}",
            data=json.dumps({"jsonrpc": "2.0", "id": "1", "method": "ping"}),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.security_key}",
                "MCP-Protocol-Version": "2999-01-01",
            },
        )
        self.assertEqual(request.status_code, 400)

    def test_list_tools(self):
        request = self.url_open(
            f"/mcp/{self.server.key}",
            data=json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": "1",
                    "method": "tools/list",
                }
            ),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.security_key}",
            },
        )
        self.assertEqual(request.status_code, 200)
        response = json.loads(request.content.decode("utf-8"))
        self.assertIn("result", response)
        self.assertIn("tools", response["result"])
        self.assertEqual(1, len(response["result"]["tools"]))
        self.assertEqual("get_date", response["result"]["tools"][0]["name"])

    def test_execute_wrong_tool(self):
        with freeze_time("2024-01-01"):
            request = self.url_open(
                f"/mcp/{self.server.key}",
                data=json.dumps(
                    {
                        "jsonrpc": "2.0",
                        "id": "1",
                        "method": "tools/call",
                        "params": {
                            "name": "post_message",
                            "arguments": {},
                        },
                    }
                ),
                headers={
                    "Content-Type": "application/json",
                    "Authorization": f"Bearer {self.security_key}",
                },
            )
        self.assertEqual(request.status_code, 200)
        response = json.loads(request.content.decode("utf-8"))
        self.assertIn("error", response)

    def test_execute_tool(self):
        with freeze_time("2024-01-01"):
            request = self.url_open(
                f"/mcp/{self.server.key}",
                data=json.dumps(
                    {
                        "jsonrpc": "2.0",
                        "id": "1",
                        "method": "tools/call",
                        "params": {
                            "name": "get_date",
                            "arguments": {},
                        },
                    }
                ),
                headers={
                    "Content-Type": "application/json",
                    "Authorization": f"Bearer {self.security_key}",
                },
            )
        self.assertEqual(request.status_code, 200)
        response = json.loads(request.content.decode("utf-8"))
        self.assertIn("result", response)
        self.assertIn("structuredContent", response["result"])
        self.assertEqual(response["result"]["structuredContent"]["date"], "2024-01-01")

    def test_tool_error_for_the_person_is_shown(self):
        with patch.object(
            type(self.env.ref("ai_tool.current_date")),
            "_execute_tool",
            side_effect=UserError("Not allowed here"),
        ):
            response = self.call_tool()
        self.assertEqual(response["error"]["message"], "Not allowed here")

    def test_unexpected_error_is_not_shown(self):
        with (
            patch.object(
                type(self.env.ref("ai_tool.current_date")),
                "_execute_tool",
                side_effect=RuntimeError("relation secret_table does not exist"),
            ),
            mute_logger("odoo.addons.ai_oca_mcp.models.mcp_server_key"),
        ):
            response = self.call_tool()
        self.assertNotIn("secret_table", response["error"]["message"])
        log = self.env["mcp.server.log"].search(
            [("server_key_id", "=", self.server.key_ids.id)], limit=1
        )
        self.assertNotIn("secret_table", log.error)

    @mute_logger("odoo.models", "odoo.addons.base.models.ir_rule")
    def test_internal_user_access(self):
        """A plain internal user can read the key (and its server) it owns,
        but cannot open records for which it has no key of its own."""
        group_user = self.env.ref("base.group_user")
        user_a = self.env["res.users"].create(
            {
                "name": "MCP User A",
                "login": "mcp_user_a",
                "groups_id": [(6, 0, [group_user.id])],
            }
        )
        user_b = self.env["res.users"].create(
            {
                "name": "MCP User B",
                "login": "mcp_user_b",
                "groups_id": [(6, 0, [group_user.id])],
            }
        )
        self.assertFalse(user_a.has_group("base.group_system"))
        # user_a owns a key on self.server
        key_a = self.env["mcp.server.key"].create(
            {"name": "Key A", "server_id": self.server.id, "user_id": user_a.id}
        )
        # user_b owns a key on another server; user_a has no key anywhere on it
        other_server = self.env["mcp.server"].create({"name": "Other Server"})
        key_b = self.env["mcp.server.key"].create(
            {"name": "Key B", "server_id": other_server.id, "user_id": user_b.id}
        )

        # --- With a key of its own, the internal user can read it and its server ---
        self.assertEqual(key_a.with_user(user_a).read(["name"])[0]["name"], "Key A")
        self.assertEqual(
            self.server.with_user(user_a).read(["name"])[0]["name"], "Test Server"
        )
        self.assertIn(key_a, self.env["mcp.server.key"].with_user(user_a).search([]))
        self.assertIn(self.server, self.env["mcp.server"].with_user(user_a).search([]))

        # --- Records it has no key for are filtered out and cannot be opened ---
        self.assertNotIn(key_b, self.env["mcp.server.key"].with_user(user_a).search([]))
        self.assertNotIn(
            other_server, self.env["mcp.server"].with_user(user_a).search([])
        )
        with self.assertRaises(AccessError):
            key_b.with_user(user_a).read(["name"])
        with self.assertRaises(AccessError):
            other_server.with_user(user_a).read(["name"])

    def _create_non_admin_key(self):
        """Create an active key on self.server owned by a plain internal user
        (base.group_user only) and return its security key."""
        user = self.env["res.users"].create(
            {
                "name": "MCP Plain User",
                "login": "mcp_plain_user",
                "groups_id": [(6, 0, [self.env.ref("base.group_user").id])],
            }
        )
        self.assertFalse(user.has_group("base.group_system"))
        key = self.env["mcp.server.key"].create(
            {"name": "Plain Key", "server_id": self.server.id, "user_id": user.id}
        )
        security_key = "plain-user-security-key"
        key.hashed_key = key._hash_key(security_key)
        # Refresh the cached key lookup so the new key is resolvable.
        self.env.registry.clear_cache()
        return security_key

    def test_list_tools_non_admin_user(self):
        """A key owned by a plain internal user (no ir.model access) must still
        be able to list tools -- building the tool definitions must not require
        Administration/Access Rights."""
        security_key = self._create_non_admin_key()
        request = self.url_open(
            f"/mcp/{self.server.key}",
            data=json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": "1",
                    "method": "tools/list",
                }
            ),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {security_key}",
            },
        )
        self.assertEqual(request.status_code, 200)
        response = json.loads(request.content.decode("utf-8"))
        self.assertNotIn("error", response)
        self.assertIn("result", response)
        self.assertEqual(1, len(response["result"]["tools"]))
        self.assertEqual("get_date", response["result"]["tools"][0]["name"])

    def test_execute_tool_non_admin_user(self):
        """A generic tool must be callable through a plain internal user's key
        (its model dispatch must not require ir.model read access)."""
        security_key = self._create_non_admin_key()
        with freeze_time("2024-01-01"):
            request = self.url_open(
                f"/mcp/{self.server.key}",
                data=json.dumps(
                    {
                        "jsonrpc": "2.0",
                        "id": "1",
                        "method": "tools/call",
                        "params": {
                            "name": "get_date",
                            "arguments": {},
                        },
                    }
                ),
                headers={
                    "Content-Type": "application/json",
                    "Authorization": f"Bearer {security_key}",
                },
            )
        self.assertEqual(request.status_code, 200)
        response = json.loads(request.content.decode("utf-8"))
        self.assertNotIn("error", response)
        self.assertIn("result", response)
        self.assertEqual(response["result"]["structuredContent"]["date"], "2024-01-01")

    def test_url(self):
        self.server.key = "newkey"
        self.assertEqual(self.server.url, f"{self.base_url()}/mcp/newkey")

    def test_expiration_handling(self):
        self.server.key_ids.write({"expiration_date": "2024-01-02 00:00:00"})
        with freeze_time("2024-01-01"):
            request = self.url_open(
                f"/mcp/{self.server.key}",
                data=json.dumps(
                    {
                        "jsonrpc": "2.0",
                        "id": "1",
                        "method": "initialize",
                    }
                ),
                headers={
                    "Content-Type": "application/json",
                    "Authorization": f"Bearer {self.security_key}",
                },
            )
        self.assertEqual(request.status_code, 200, request.content.decode("utf-8"))
        response = json.loads(request.content.decode("utf-8"))
        self.assertIn("result", response)
        self.assertNotIn("error", response)
        with freeze_time("2024-01-03"):
            request = self.url_open(
                f"/mcp/{self.server.key}",
                data=json.dumps(
                    {
                        "jsonrpc": "2.0",
                        "id": "1",
                        "method": "initialize",
                    }
                ),
                headers={
                    "Content-Type": "application/json",
                    "Authorization": f"Bearer {self.security_key}",
                },
            )
        self.assertEqual(request.status_code, 401, request.content.decode("utf-8"))
        response = json.loads(request.content.decode("utf-8"))
        self.assertNotIn("result", response)
        self.assertIn("error", response)
        self.assertEqual(self.server.key_ids.state, "expired")

    def _initialize(self, server_key=None, security_key=None, status=200):
        request = self.url_open(
            f"/mcp/{server_key or self.server.key}",
            data=json.dumps({"jsonrpc": "2.0", "id": "1", "method": "initialize"}),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {security_key or self.security_key}",
            },
        )
        self.assertEqual(request.status_code, status, request.content.decode("utf-8"))
        return json.loads(request.content.decode("utf-8"))

    def test_archived_server_revokes_cached_key(self):
        self.assertIn("result", self._initialize())
        self.server.active = False
        response = self._initialize(status=401)
        self.assertNotIn("result", response)
        self.assertIn("error", response)

    def test_deleted_key_revokes_cached_key(self):
        self.assertIn("result", self._initialize())
        self.server.key_ids.unlink()
        response = self._initialize(status=401)
        self.assertNotIn("result", response)
        self.assertIn("error", response)

    def test_expired_state_revokes_cached_key(self):
        self.assertIn("result", self._initialize())
        self.server.key_ids.write({"state": "expired"})
        response = self._initialize(status=401)
        self.assertNotIn("result", response)
        self.assertIn("error", response)

    def test_changed_server_key_revokes_cached_url(self):
        old_server_key = self.server.key
        self.assertIn("result", self._initialize())
        self.server.key = "rotated-server-key"
        response = self._initialize(server_key=old_server_key, status=401)
        self.assertNotIn("result", response)
        self.assertIn("error", response)
        self.assertIn("result", self._initialize())

    def test_expired_key_first_used_after_expiration(self):
        self.server.key_ids.write({"expiration_date": "2024-01-02 00:00:00"})
        with freeze_time("2024-01-03"):
            response = self._initialize(status=401)
        self.assertIn("error", response)
        self.assertEqual(self.server.key_ids.state, "expired")

    @mute_logger("odoo.http")
    def test_invalid_json(self):
        for body in ("{not json", "[]", '"text"'):
            request = self.url_open(
                f"/mcp/{self.server.key}",
                data=body,
                headers={
                    "Content-Type": "application/json",
                    "Authorization": f"Bearer {self.security_key}",
                },
            )
            self.assertEqual(request.status_code, 400, body)
            response = json.loads(request.content.decode("utf-8"))
            self.assertEqual(response["error"]["code"], -32700, body)

    def test_inactive_owner_does_not_work(self):
        secret = self._create_non_admin_key()
        user = self.env["res.users"].search([("login", "=", "mcp_plain_user")], limit=1)
        self.assertTrue(user)
        self.assertIn("result", self._initialize(security_key=secret))
        user.active = False
        self.assertIn("error", self._initialize(security_key=secret, status=401))

    def test_revoke_by_owner_only(self):
        user = self.env["res.users"].create(
            {
                "name": "Owner",
                "login": "mcp_owner",
                "groups_id": [(6, 0, [self.env.ref("base.group_user").id])],
            }
        )
        other = self.env["res.users"].create(
            {
                "name": "Other",
                "login": "mcp_other",
                "groups_id": [(6, 0, [self.env.ref("base.group_user").id])],
            }
        )
        wizard = (
            self.env["mcp.server.key.add"]
            .with_context(default_server_id=self.server.id)
            .create({"name": "Owner Key", "user_id": user.id})
        )
        action = wizard.generate_key()
        key, secret = wizard.key_id, action["params"]["message"]
        self.assertIn("result", self._initialize(security_key=secret))
        with self.assertRaises(AccessError):
            key.with_user(other).expire_key()
        key.with_user(user).expire_key()
        self.assertEqual(key.state, "expired")
        self.assertIn("error", self._initialize(security_key=secret, status=401))

    def mcp(self, method, secret=None, params=None, server=None):
        """Call the MCP endpoint; returns the HTTP response."""
        server = server or self.server
        return self.url_open(
            f"/mcp/{server.key}",
            data=json.dumps(
                {"jsonrpc": "2.0", "id": "1", "method": method, "params": params or {}}
            ),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {secret or self.security_key}",
            },
        )

    def call_tool(self, name="get_date", arguments=None, secret=None):
        response = self.mcp(
            "tools/call",
            secret,
            {"name": name, "arguments": arguments or {}},
        )
        self.assertEqual(response.status_code, 200)
        return response.json()

    def test_body_is_read_after_the_credential(self):
        with patch(
            "odoo.addons.ai_oca_mcp.controllers.mcp_controller.MAX_BODY_SIZE", 10
        ):
            # Without a credential the body is not even read.
            anonymous = self.url_open(
                f"/mcp/{self.server.key}",
                data="x" * 100,
                headers={"Content-Type": "application/json"},
            )
            self.assertEqual(anonymous.status_code, 401)
            response = self.mcp("tools/list")
            self.assertEqual(response.status_code, 413)

    def set_param(self, name, value):
        self.env["ir.config_parameter"].sudo().set_param(name, value)

    def test_largest_answer(self):
        self.set_param(MAX_RESULT_CHARS_PARAM, "5")
        response = self.call_tool()
        self.assertIn("error", response)
        self.assertIn("limit is 5", response["error"]["message"])
        log = self.env["mcp.server.log"].search(
            [("server_key_id", "=", self.server.key_ids.id)], limit=1
        )
        self.assertIn("limit is 5", log.error)
        self.set_param(MAX_RESULT_CHARS_PARAM, "0")
        self.assertIn("result", self.call_tool())

    def test_calls_per_minute(self):
        self.set_param(CALLS_PER_MINUTE_PARAM, "2")
        self.assertIn("result", self.call_tool())
        self.assertIn("result", self.call_tool())
        response = self.call_tool()
        self.assertIn("error", response)
        self.assertIn("Too many calls", response["error"]["message"])
        # Another key has its own allowance.
        wizard = (
            self.env["mcp.server.key.add"]
            .with_context(default_server_id=self.server.id)
            .create({"name": "Another Key", "user_id": self.admin.id})
        )
        action = wizard.generate_key()
        other = action["params"]["message"]
        self.assertIn("result", self.call_tool(secret=other))

    def test_old_logs_are_dropped(self):
        old = self.env["mcp.server.log"].create(
            {
                "server_id": self.server.id,
                "server_key_id": self.server.key_ids.id,
                "date": fields.Datetime.now() - timedelta(days=100),
            }
        )
        recent = self.env["mcp.server.log"].create(
            {"server_id": self.server.id, "server_key_id": self.server.key_ids.id}
        )
        self.env["mcp.server.log"]._gc_old_logs()
        self.assertFalse(old.exists())
        self.assertTrue(recent.exists())
        # Zero keeps everything.
        self.set_param(LOG_RETENTION_DAYS_PARAM, "0")
        older = self.env["mcp.server.log"].create(
            {
                "server_id": self.server.id,
                "server_key_id": self.server.key_ids.id,
                "date": fields.Datetime.now() - timedelta(days=1000),
            }
        )
        self.env["mcp.server.log"]._gc_old_logs()
        self.assertTrue(older.exists())

    def test_wizard_does_not_keep_the_key(self):
        wizard = (
            self.env["mcp.server.key.add"]
            .with_user(self.admin)
            .with_context(default_server_id=self.server.id)
            .create({"name": "Once"})
        )
        action = wizard.generate_key()
        secret = action["params"]["message"]
        self.assertTrue(secret)
        self.assertEqual(
            action["params"]["next"], {"type": "ir.actions.act_window_close"}
        )
        self.assertNotIn("key", wizard._fields)
        # Nowhere in the table of the wizard, and the key works.
        self.env.cr.execute("SELECT row_to_json(w)::text FROM mcp_server_key_add w")
        self.assertFalse([row for row in self.env.cr.fetchall() if secret in row[0]])
        self.assertEqual(self.mcp("tools/list", secret).status_code, 200)

    def test_mcp_settings_persistence(self):
        """Save and reload MCP settings, including disabled limits."""
        settings = self.env["res.config.settings"].with_user(self.admin)
        parameters = self.env["ir.config_parameter"].sudo()
        mapping = {
            "mcp_calls_per_minute": (CALLS_PER_MINUTE_PARAM, 60),
            "mcp_max_result_chars": (MAX_RESULT_CHARS_PARAM, 20000),
            "mcp_log_retention_days": (LOG_RETENTION_DAYS_PARAM, 90),
        }
        for parameter, _default in mapping.values():
            parameters.set_param(parameter, False)

        defaults = settings.default_get(list(mapping))
        for name, (_parameter, default) in mapping.items():
            self.assertEqual(defaults[name], default)

        for value in (12, 0):
            wizard = settings.create(dict.fromkeys(mapping, value))
            wizard.set_values()
            loaded = settings.default_get(list(mapping))
            for name, (parameter, _default) in mapping.items():
                self.assertEqual(parameters.get_param(parameter), str(value))
                self.assertEqual(loaded[name], value)

    def test_oversized_result_rolls_back_changes(self):
        """An oversized answer must roll back pending ORM changes."""
        partner = self.env["res.partner"].create(
            {"name": "MCP Rollback Test", "ref": "before"}
        )
        self.set_param(MAX_RESULT_CHARS_PARAM, "10")
        self.env.flush_all()

        def execute(*args, **kwargs):
            """Modify a record before returning an oversized answer."""
            partner.ref = "after"
            return {"result": "x" * 100}

        with patch.object(
            type(self.env.ref("ai_tool.current_date")),
            "_execute_tool",
            execute,
        ):
            response = self.server.key_ids.with_user(self.admin)._tools_call(
                {
                    "jsonrpc": "2.0",
                    "id": "1",
                    "method": "tools/call",
                    "params": {"name": "get_date", "arguments": {}},
                }
            )

        self.assertIn("error", response)
        self.assertIn("limit is 10", response["error"]["message"])
        self.env.flush_all()
        self.env.invalidate_all()
        self.assertEqual(partner.ref, "before")
