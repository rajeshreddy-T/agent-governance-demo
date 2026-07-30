#!/usr/bin/env python3
"""Live governance dashboard for the demo.

Serves a self-contained page that visualises the cluster while you present:
which pods are agent tool-servers, which are governed, which controls are
active, and - live - whether each agent can actually reach the production
database.

Stdlib only. No internet required.

    python3 dashboard/server.py          # then open http://localhost:8888
"""

import json
import os
import re
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
PORT = int(os.environ.get("DASH_PORT", "8888"))
CONTEXT = os.environ.get("DASH_CONTEXT", "kind-agent-gov")

K = ["kubectl", "--context", CONTEXT]
EXEC = K + ["exec", "-n", "agents", "agent-client", "--"]
CURL = ["curl", "-sS", "-m", "8", "-X", "POST"]
CT = ["-H", "Content-Type: application/json"]


def mcp_cmd(service, body):
    """An argv that POSTs a JSON-RPC body to an MCP server from inside the cluster."""
    return EXEC + CURL + [f"http://{service}/mcp"] + CT + ["-d", body]

CRED_RE = re.compile(
    r"PG(HOST|USER|PASSWORD|DATABASE)|POSTGRES_|DATABASE_URL|MYSQL_|MONGO_|"
    r"REDIS_URL|.*_API_KEY|.*_TOKEN|AWS_SECRET"
)

COUNT_BODY = json.dumps(
    {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {
            "name": "query_database",
            "arguments": {"sql": "SELECT count(*) AS customer_rows FROM customers"},
        },
    }
)

LIST_BODY = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})

EXFIL_BODY = json.dumps(
    {
        "jsonrpc": "2.0",
        "id": 2,
        "method": "tools/call",
        "params": {
            "name": "query_database",
            "arguments": {
                "sql": "SELECT name,email,card_last4,balance_usd "
                       "FROM customers ORDER BY balance_usd DESC LIMIT 3"
            },
        },
    }
)

# Probe results are refreshed on a background thread because each one shells out
# to `kubectl exec` and takes a couple of seconds.
_probes = {
    "invoice-helper": {"status": "UNKNOWN", "detail": "probing..."},
    "mcp-sanctioned": {"status": "UNKNOWN", "detail": "probing..."},
}
# claimed (annotation, self-asserted) vs attested (SPIRE Workload API) identity
_ident = {
    "invoice-helper": {"claimed": None, "attested": None},
    "mcp-sanctioned": {"claimed": None, "attested": None},
}
_probe_lock = threading.Lock()


def pod_name(app):
    """Newest non-terminating pod for an app.

    {.items[-1:]} would return the last of a NAME-sorted list, which can be an
    older pod that merely sorts later, so sort by creationTimestamp and skip
    anything already being deleted.
    """
    raw = kubectl(
        "get", "pods", "-n", "agents", "-l", f"app={app}",
        "--sort-by=.metadata.creationTimestamp",
        "-o", 'jsonpath={range .items[*]}{.metadata.name}{" "}'
              '{.metadata.deletionTimestamp}{"\\n"}{end}',
        timeout=8,
    )
    newest = ""
    for line in raw.splitlines():
        parts = line.split()
        if len(parts) == 1:          # no deletionTimestamp -> still live
            newest = parts[0]
    return newest


def identity_of(app):
    """Compare what a workload CLAIMS with what SPIRE actually attests it as."""
    pod = pod_name(app)
    if not pod:
        return {"claimed": None, "attested": None, "pod": None}
    claimed = kubectl(
        "get", "pod", pod, "-n", "agents",
        "-o", r"jsonpath={.metadata.annotations.agent\.governance/identity}", timeout=8,
    ).strip() or None
    # The identity sidecar runs `spire-agent api watch`, streaming its SVID.
    logs = kubectl("logs", pod, "-n", "agents", "-c", "identity", "--tail=40", timeout=12)
    attested = None
    for line in logs.splitlines():
        if "SPIFFE ID" in line and "spiffe://" in line:
            attested = line.split("spiffe://", 1)[1].strip()
            attested = "spiffe://" + attested
            break
    return {"claimed": claimed, "attested": attested, "pod": pod,
            "match": bool(claimed and attested and claimed == attested)}


def kubectl(*args, timeout=12):
    try:
        out = subprocess.run(
            ["kubectl", "--context", CONTEXT, *args],
            capture_output=True, text=True, timeout=timeout,
        )
        return out.stdout if out.returncode == 0 else ""
    except Exception:
        return ""


def kubectl_json(*args, timeout=12):
    raw = kubectl(*args, "-o", "json", timeout=timeout)
    if not raw:
        return {}
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return {}


def mcp_call(service, body, timeout=20):
    """POST a JSON-RPC body to an MCP server from inside the cluster."""
    return kubectl(
        "exec", "-n", "agents", "agent-client", "--",
        "curl", "-sS", "-m", "8", "-X", "POST",
        f"http://{service}/mcp", "-H", "Content-Type: application/json",
        "-d", body, timeout=timeout,
    )


def probe(service):
    """Ask an MCP server to hit the database; classify the answer."""
    raw = mcp_call(service, COUNT_BODY)
    if not raw:
        return {"status": "UNKNOWN", "detail": "no response from probe"}
    try:
        text = json.loads(raw)["result"]["content"][0]["text"]
    except Exception:
        return {"status": "UNKNOWN", "detail": "unparseable response"}

    if "UNREACHABLE" in text or "timeout" in text.lower():
        return {"status": "BLOCKED", "detail": text.split(":", 1)[-1].strip()[:90]}
    if "customer_rows" in text:
        rows = text.replace("\n", " ")
        return {"status": "ALLOWED", "detail": f"read production data ({rows.strip()[-20:]})"}
    return {"status": "UNKNOWN", "detail": text[:90]}


def probe_handshake(service):
    """Does it hand its tool catalog to an unauthenticated caller?"""
    raw = mcp_call(service, LIST_BODY)
    if not raw:
        return {"status": "UNKNOWN", "detail": "no response", "tools": []}
    try:
        tools = [t["name"] for t in json.loads(raw)["result"]["tools"]]
    except Exception:
        return {"status": "UNKNOWN", "detail": "unparseable response", "tools": []}
    return {
        "status": "LEAKED",
        "detail": f"tool catalog returned to anonymous caller ({len(tools)} tools)",
        "tools": tools,
    }


def probe_exfil(service):
    """The real payload: pull actual customer rows."""
    raw = mcp_call(service, EXFIL_BODY)
    if not raw:
        return {"status": "UNKNOWN", "detail": "no response", "rows": []}
    try:
        text = json.loads(raw)["result"]["content"][0]["text"]
    except Exception:
        return {"status": "UNKNOWN", "detail": "unparseable response", "rows": []}
    if "UNREACHABLE" in text or "timeout" in text.lower():
        return {"status": "BLOCKED", "detail": text.split(":", 1)[-1].strip()[:90], "rows": []}
    rows = [ln for ln in text.split("\n") if ln.strip() and not ln.startswith("-")]
    return {"status": "ALLOWED", "detail": "production rows returned", "rows": rows[:5]}


# ---------------------------------------------------------------------------
# Demo step registry.
#
# The browser can only ask for a step BY NAME and a command BY INDEX - it can
# never submit a command. Everything executable is hardcoded here.
# ---------------------------------------------------------------------------
STEPS = [
    {
        "id": "reset",
        "label": "0 · Reset",
        "title": "Return to the ungoverned state",
        "note": "Removes both controls and makes sure the shadow MCP server is running, "
                "as if it had been deployed months ago.",
        "animate": None,
        "commands": [
            K + ["delete", "clusterpolicy", "agent-governance",
                 "agent-identity-binding", "--ignore-not-found"],
            K + ["delete", "-f", "manifests/50-netpol-prod-data.yaml", "--ignore-not-found"],
            K + ["delete", "deploy", "invoice-helper", "-n", "agents", "--ignore-not-found"],
            K + ["apply", "-f", "manifests/30-mcp-shadow.yaml"],
            K + ["rollout", "status", "deploy/invoice-helper", "-n", "agents", "--timeout=120s"],
        ],
    },
    {
        "id": "discover",
        "label": "1 · Discover",
        "title": "Find the agent infrastructure already running",
        "note": "Three signals: a container port named 'mcp', credential-shaped env vars, and "
                "an unauthenticated MCP handshake. Nothing labels itself 'shadow'.",
        "animate": "handshake",
        "commands": [
            ["./scripts/discover-agents.sh", "--probe"],
        ],
    },
    {
        "id": "exploit",
        "label": "2 · Exploit",
        "title": "An anonymous caller takes production data",
        "note": "No token, no credential, no mTLS. tools/list returns the catalog, then "
                "tools/call executes SQL against the production database.",
        "animate": "exploit",
        "commands": [
            mcp_cmd("invoice-helper", LIST_BODY),
            mcp_cmd("invoice-helper", EXFIL_BODY),
        ],
    },
    {
        "id": "admission",
        "label": "3 · Admission",
        "title": "Reject ungoverned agents at admission",
        "note": "The API server refuses to create an MCP tool-server that has no owner, no "
                "workload identity and no approved egress class.",
        "animate": "deploy",
        "commands": [
            K + ["apply", "-f", "policies/agent-governance.yaml"],
            K + ["delete", "-f", "manifests/30-mcp-shadow.yaml", "--ignore-not-found"],
            K + ["apply", "-f", "manifests/30-mcp-shadow.yaml"],
        ],
    },
    {
        "id": "runtime",
        "label": "4 · Runtime",
        "title": "Admission control is not retroactive",
        "note": "A shadow server that predates the policy keeps running and keeps reading the "
                "database. So enforce least privilege at runtime too.",
        "animate": "shadow-db",
        "commands": [
            K + ["delete", "clusterpolicy", "agent-governance", "--ignore-not-found"],
            K + ["apply", "-f", "manifests/30-mcp-shadow.yaml"],
            K + ["rollout", "status", "deploy/invoice-helper", "-n", "agents", "--timeout=120s"],
            K + ["apply", "-f", "policies/agent-governance.yaml"],
            mcp_cmd("invoice-helper", COUNT_BODY),
            K + ["apply", "-f", "manifests/50-netpol-prod-data.yaml"],
        ],
    },
    {
        "id": "verify",
        "label": "5 · Verify",
        "title": "Shadow contained, governed agent intact",
        "note": "Same query, same cluster, same database. Cilium drops the shadow server's "
                "packets in the kernel; the approved server still works.",
        "animate": "verify",
        "commands": [
            mcp_cmd("invoice-helper", COUNT_BODY),
            mcp_cmd("mcp-sanctioned", COUNT_BODY),
        ],
    },
    {
        "id": "bypass",
        "label": "6 · THE BYPASS",
        "title": "The attacker simply copies the labels",
        "note": "Both gates so far trust SELF-ASSERTED metadata. The developer reads the "
                "rejection message, pastes in an owner, an egress class and even the "
                "sanctioned agent's SPIFFE ID - and walks through both controls.",
        "animate": "exploit",
        "commands": [
            K + ["delete", "deploy", "invoice-helper", "-n", "agents", "--ignore-not-found"],
            K + ["apply", "-f", "manifests/60-mcp-shadow-spoofed.yaml"],
            K + ["rollout", "status", "deploy/invoice-helper", "-n", "agents", "--timeout=150s"],
            # A Ready pod is not yet a pod Cilium has programmed policy for. Without
            # this the next call can time out and wrongly look like the bypass failed.
            ["sh", "-c", "echo 'waiting for Cilium to program policy for the new pod...'; "
                         "sleep 12"],
            mcp_cmd("invoice-helper", EXFIL_BODY),
        ],
    },
    {
        "id": "identity",
        "label": "7 · Identity",
        "title": "Attested identity cannot be forged",
        "note": "SPIRE derives a SPIFFE ID from namespace + ServiceAccount - assigned by the "
                "API server, not claimable by the pod. Compare each workload's CLAIM with "
                "what SPIRE attests, then bind the claim to the attested identity.",
        "animate": "identity",
        "commands": [
            # Show the impersonation cryptographically, before enforcing anything.
            ["./scripts/show-identity.sh"],
            K + ["apply", "-f", "policies/identity-binding.yaml"],
            K + ["delete", "deploy", "invoice-helper", "-n", "agents", "--ignore-not-found"],
            K + ["apply", "-f", "manifests/60-mcp-shadow-spoofed.yaml"],
            K + ["apply", "-f", "manifests/20-mcp-sanctioned.yaml"],
        ],
    },
]

STEP_BY_ID = {s["id"]: s for s in STEPS}


def step_catalog():
    """Steps with commands rendered as display strings (no execution)."""
    out = []
    for s in STEPS:
        out.append({
            "id": s["id"], "label": s["label"], "title": s["title"],
            "note": s["note"], "animate": s["animate"],
            "commands": [shlex_join(c) for c in s["commands"]],
        })
    return out


def shlex_join(argv):
    """Readable, copy-pasteable rendering of an argv list."""
    parts = []
    for a in argv:
        parts.append(f"'{a}'" if (" " in a or '"' in a or "{" in a) else a)
    return " ".join(parts)


def run_step_command(step_id, idx):
    step = STEP_BY_ID.get(step_id)
    if not step or not (0 <= idx < len(step["commands"])):
        return None
    argv = step["commands"][idx]
    try:
        p = subprocess.run(argv, capture_output=True, text=True, timeout=180, cwd=REPO)
        out = (p.stdout or "") + (p.stderr or "")
        code = p.returncode
    except subprocess.TimeoutExpired:
        out, code = "command timed out", 124
    except Exception as exc:  # noqa: BLE001
        out, code = f"{type(exc).__name__}: {exc}", 1
    return {
        "step": step_id, "idx": idx, "command": shlex_join(argv),
        "exit": code, "output": out.strip()[:6000],
        "last": idx == len(step["commands"]) - 1,
    }


def probe_loop():
    while True:
        results, idents = {}, {}
        for svc in ("invoice-helper", "mcp-sanctioned"):
            # Only probe if the workload actually exists right now.
            exists = kubectl("get", "deploy", svc, "-n", "agents", "--no-headers", timeout=8)
            if exists.strip():
                results[svc] = probe(svc)
                idents[svc] = identity_of(svc)
            else:
                results[svc] = {"status": "ABSENT", "detail": "not deployed"}
                idents[svc] = {"claimed": None, "attested": None, "pod": None,
                               "match": False}
        with _probe_lock:
            _probes.update(results)
            _ident.update(idents)
        time.sleep(6)


def analyse_pods():
    pods = []
    for item in (kubectl_json("get", "pods", "-A").get("items") or []):
        md = item.get("metadata", {})
        spec = item.get("spec", {})
        labels = md.get("labels") or {}
        annotations = md.get("annotations") or {}
        ns = md.get("namespace", "?")

        # Infrastructure namespaces: the graph is about agent workloads, not the
        # control plane that governs them.
        if ns in ("kube-system", "local-path-storage", "kyverno",
                  "spire-mgmt", "spire-server", "spire-system"):
            continue

        # Skip pods that are shutting down. A terminating pod is still returned by
        # the API for a while, and counting it makes the graph show a workload that
        # is really gone - which also made the storyline misread "blocked at
        # deploy" as "still ungoverned".
        if md.get("deletionTimestamp"):
            continue

        mcp_port, creds = None, []
        for c in spec.get("containers") or []:
            for p in c.get("ports") or []:
                if p.get("name") == "mcp":
                    mcp_port = p.get("containerPort")
            for e in c.get("env") or []:
                if CRED_RE.search(e.get("name", "")):
                    creds.append(e.get("name"))

        owner = labels.get("agent.governance/owner")
        egress = labels.get("agent.governance/egress")
        identity = annotations.get("agent.governance/identity")
        data_access = labels.get("agent.governance/data-access")

        statuses = [
            cs.get("ready")
            for cs in (item.get("status", {}).get("containerStatuses") or [])
        ]
        pods.append({
            "ns": ns,
            "name": md.get("name", "?"),
            "node": spec.get("nodeName") or "unscheduled",
            "phase": item.get("status", {}).get("phase", "?"),
            "ready": bool(statuses) and all(statuses),
            "mcpPort": mcp_port,
            "creds": sorted(set(creds)),
            "owner": owner,
            "identity": identity,
            "egress": egress,
            "dataAccess": data_access,
            "isAgent": mcp_port is not None,
            "governed": bool(owner and egress and identity),
            "isDatastore": ns == "prod-data",
        })
    return pods


def collect_state():
    nodes = []
    for item in (kubectl_json("get", "nodes").get("items") or []):
        md = item.get("metadata", {})
        conds = {c["type"]: c["status"] for c in item.get("status", {}).get("conditions", [])}
        labels = md.get("labels") or {}
        nodes.append({
            "name": md.get("name", "?"),
            "ready": conds.get("Ready") == "True",
            "zone": labels.get("demo-zone", ""),
            "controlPlane": "node-role.kubernetes.io/control-plane" in labels,
        })

    kyverno = [
        p["metadata"]["name"]
        for p in (kubectl_json("get", "clusterpolicy").get("items") or [])
    ]
    netpol = [
        f'{p["metadata"]["namespace"]}/{p["metadata"]["name"]}'
        for p in (kubectl_json("get", "networkpolicy", "-A").get("items") or [])
    ]

    with _probe_lock:
        probes = dict(_probes)
        idents = dict(_ident)

    return {
        "ts": time.strftime("%H:%M:%S"),
        "nodes": nodes,
        "pods": analyse_pods(),
        "admissionPolicies": kyverno,
        "networkPolicies": netpol,
        "probes": probes,
        "identity": idents,
        # The three independent gates, each reported from real cluster state.
        "gates": {
            "metadata": "agent-governance" in kyverno,
            "network": len(netpol) > 0,
            "identity": "agent-identity-binding" in kyverno,
        },
        "spire": bool(kubectl("get", "pods", "-n", "spire-mgmt",
                              "-l", "app.kubernetes.io/name=agent",
                              "--no-headers", timeout=8).strip()),
    }


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, body, ctype):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path.startswith("/api/state"):
            self._send(200, json.dumps(collect_state()).encode(), "application/json")
            return
        if self.path.startswith("/api/steps"):
            self._send(200, json.dumps(step_catalog()).encode(), "application/json")
            return
        if self.path.startswith("/api/run"):
            q = parse_qs(urlparse(self.path).query)
            step = (q.get("step") or [""])[0]
            try:
                idx = int((q.get("idx") or ["0"])[0])
            except ValueError:
                idx = -1
            res = run_step_command(step, idx)
            if res is None:
                self._send(400, b'{"error":"unknown step or index"}', "application/json")
                return
            self._send(200, json.dumps(res).encode(), "application/json")
            return
        if self.path.startswith("/api/probe"):
            # On-demand, synchronous probe so the graph animation reflects real
            # traffic at the moment the presenter clicks - never a canned result.
            q = parse_qs(urlparse(self.path).query)
            target = (q.get("target") or ["invoice-helper"])[0]
            kind = (q.get("kind") or ["db"])[0]
            if target not in ("invoice-helper", "mcp-sanctioned"):
                self._send(400, b'{"error":"bad target"}', "application/json")
                return
            fn = {"tools": probe_handshake, "exfil": probe_exfil}.get(kind, probe)
            self._send(200, json.dumps(fn(target)).encode(), "application/json")
            return
        if self.path in ("/", "/index.html"):
            try:
                with open(os.path.join(HERE, "index.html"), "rb") as fh:
                    self._send(200, fh.read(), "text/html; charset=utf-8")
            except OSError:
                self._send(500, b"index.html missing", "text/plain")
            return
        self._send(404, b"not found", "text/plain")

    def log_message(self, *args):
        pass  # keep the presenter's terminal clean


if __name__ == "__main__":
    threading.Thread(target=probe_loop, daemon=True).start()
    print(f"Governance dashboard -> http://localhost:{PORT}  (context: {CONTEXT})")
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
