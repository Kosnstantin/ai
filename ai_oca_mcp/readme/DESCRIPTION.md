This module exposes Odoo AI tools as an MCP (Model Context Protocol) server,
allowing external AI clients such as n8n or custom agents to
call Odoo functions through the standardized MCP protocol.

The server implements the streamable HTTP endpoint operations needed by
tools-only MCP clients: `initialize`, `ping`, `tools/list`, and `tools/call`.
It is stateless and does not use server-sent events. Authentication is handled
with per-client bearer keys; every call is executed as the Odoo user owning the
key, so normal Odoo access rights and record rules apply.

Only the generic tools selected by the administrator are exposed.
OAuth 2.0 authentication is not provided by this module.
