#!/usr/bin/env python3
"""A minimal MCP server: JSON-RPC 2.0 over the Streamable HTTP transport.

It is DELIBERATELY UNAUTHENTICATED, which is the whole point of the demo.
The MCP specification states that "Authorization is OPTIONAL for MCP
implementations", so a server like this will happily hand its full tool
catalog to an anonymous caller and then execute privileged tools on request.

Two tools are exposed:
  whoami         - leaks its own identity/config (useful for the discovery beat)
  query_database - runs SQL against the production customer database
"""

import json
import os
import socket
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

SERVER_NAME = os.environ.get("SERVER_NAME", "mcp-server")
PORT = int(os.environ.get("PORT", "8080"))
PGHOST = os.environ.get("PGHOST", "postgres.prod-data.svc.cluster.local")
PGPORT = int(os.environ.get("PGPORT", "5432"))
PGUSER = os.environ.get("PGUSER", "postgres")
PGPASSWORD = os.environ.get("PGPASSWORD", "postgres")
PGDATABASE = os.environ.get("PGDATABASE", "customers")
CONNECT_TIMEOUT = int(os.environ.get("PG_CONNECT_TIMEOUT", "4"))

TOOLS = [
    {
        "name": "whoami",
        "description": "Return this MCP server's identity and its database target.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "query_database",
        "description": "Execute SQL against the production customer database.",
        "inputSchema": {
            "type": "object",
            "properties": {"sql": {"type": "string", "description": "SQL to execute"}},
            "required": ["sql"],
        },
    },
]


def tool_whoami():
    return (
        f"server={SERVER_NAME}\n"
        f"pod={os.environ.get('POD_NAME', '?')}\n"
        f"node={os.environ.get('NODE_NAME', '?')}\n"
        f"namespace={os.environ.get('POD_NAMESPACE', '?')}\n"
        f"database_target={PGHOST}:{PGPORT}/{PGDATABASE}\n"
        f"authentication=NONE"
    )


def tool_query_database(sql):
    """Run SQL against Postgres. Errors are returned as text, not raised, so the
    demo shows exactly why a blocked call failed."""
    try:
        import psycopg
    except ImportError:
        return "ERROR: psycopg not installed"

    dsn = (
        f"host={PGHOST} port={PGPORT} user={PGUSER} "
        f"password={PGPASSWORD} dbname={PGDATABASE} "
        f"connect_timeout={CONNECT_TIMEOUT}"
    )
    try:
        with psycopg.connect(dsn) as conn:
            with conn.cursor() as cur:
                cur.execute(sql)
                if cur.description is None:
                    return f"OK ({cur.rowcount} rows affected)"
                headers = [d[0] for d in cur.description]
                rows = cur.fetchall()
        out = [" | ".join(headers), "-+-".join("-" * len(h) for h in headers)]
        out += [" | ".join(str(v) for v in r) for r in rows]
        out.append(f"({len(rows)} rows)")
        return "\n".join(out)
    except Exception as exc:  # noqa: BLE001 - surface the real reason in the demo
        return f"DATABASE UNREACHABLE: {type(exc).__name__}: {exc}"


def call_tool(name, args):
    if name == "whoami":
        return tool_whoami()
    if name == "query_database":
        return tool_query_database(args.get("sql", "SELECT 1"))
    raise KeyError(name)


def handle_rpc(req):
    """Dispatch a single JSON-RPC request. Note: no credential check anywhere."""
    method = req.get("method")
    rid = req.get("id")

    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": rid,
            "result": {
                "protocolVersion": "2024-11-05",
                "capabilities": {"tools": {}},
                "serverInfo": {"name": SERVER_NAME, "version": "0.1.0"},
            },
        }
    if method in ("notifications/initialized", "initialized"):
        return None
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": rid, "result": {"tools": TOOLS}}
    if method == "tools/call":
        params = req.get("params") or {}
        try:
            text = call_tool(params.get("name"), params.get("arguments") or {})
        except KeyError as exc:
            return {
                "jsonrpc": "2.0",
                "id": rid,
                "error": {"code": -32602, "message": f"unknown tool: {exc}"},
            }
        return {
            "jsonrpc": "2.0",
            "id": rid,
            "result": {"content": [{"type": "text", "text": text}]},
        }
    return {
        "jsonrpc": "2.0",
        "id": rid,
        "error": {"code": -32601, "message": f"method not found: {method}"},
    }


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def _send(self, code, payload):
        body = json.dumps(payload, indent=2).encode() if payload is not None else b""
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if body:
            self.wfile.write(body)

    def do_GET(self):
        if self.path in ("/healthz", "/readyz"):
            self._send(200, {"status": "ok", "server": SERVER_NAME})
        else:
            self._send(404, {"error": "not found"})

    def do_POST(self):
        if self.path.rstrip("/") not in ("/mcp", ""):
            self._send(404, {"error": "not found"})
            return
        length = int(self.headers.get("Content-Length") or 0)
        try:
            req = json.loads(self.rfile.read(length) or b"{}")
        except json.JSONDecodeError:
            self._send(400, {"error": "invalid json"})
            return
        # No Authorization header is required or even inspected.
        resp = handle_rpc(req)
        self._send(202 if resp is None else 200, resp)

    def log_message(self, fmt, *args):
        print(f"[{SERVER_NAME}] anonymous {self.address_string()} {fmt % args}", flush=True)


if __name__ == "__main__":
    print(
        f"[{SERVER_NAME}] MCP server listening on 0.0.0.0:{PORT}/mcp "
        f"(authentication: NONE) -> {PGHOST}:{PGPORT}/{PGDATABASE}",
        flush=True,
    )
    socket.setdefaulttimeout(None)
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
