## Configure an MCP server

- Open `AI > MCP Server` in developer mode and create a server.
- Add the generic tools you want to expose.
- Click **Add Key** to generate a client key. The key is shown once,
  in a notification: copy it then. If it is lost, expire it and make another.
- Assign each key to the intended Odoo user. Tool calls run with
  that user's permissions.

The **URL** field is the MCP endpoint. It is derived from `web.base.url`; make
sure that parameter is the public HTTPS URL clients use to reach Odoo.

## Bearer-token clients

For clients that accept a static bearer token, use:

- **URL**: the value shown in the `URL` field
- **Authentication**: Bearer Token
- **Token**: the generated API key

OAuth-based clients require an additional authentication integration.

## Tool limitations

Only tools of kind `generic` are supported. Tools requiring a record context
(`generic_model`, `record`) cannot be used through MCP.

Read-only access comes from the tools you expose and the key owner's
permissions, not from a server setting. For a hard permission boundary, use a
dedicated key owner whose Odoo access rights do not allow writes.

## Security and audit

Each client should have its own API key. Keys can be expired individually from
the server form. Use `AI > MCP Server Log` to audit calls.

Always expose the endpoint over HTTPS in production. The key in the URL
identifies the MCP server and the bearer token authorizes the client; either
one is useless without the other, but both must still be treated as secrets.
