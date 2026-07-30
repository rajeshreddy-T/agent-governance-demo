#!/usr/bin/env bash
# Find agent tool-servers (MCP) already running in a cluster, and report whether
# each one is governed.
#
# Three independent signals, because a shadow server will not label itself:
#   1. structural - a container port named "mcp"
#   2. credential - env vars that look like database/API credentials
#   3. behavioural - the pod actually answers an unauthenticated MCP handshake
#
# Usage:
#   ./discover-agents.sh            # passive (signals 1 + 2)
#   ./discover-agents.sh --probe    # also actively probe /mcp (signal 3)
set -uo pipefail

PROBE=false
[[ "${1:-}" == "--probe" ]] && PROBE=true

PROBE_NS="${PROBE_NS:-agents}"
PROBE_POD="${PROBE_POD:-agent-client}"

CRED_PATTERN='PG(HOST|USER|PASSWORD|DATABASE)|POSTGRES_|DATABASE_URL|MYSQL_|MONGO_|REDIS_URL|.*_API_KEY|.*_TOKEN|AWS_SECRET'

printf '%-12s %-26s %-20s %-7s %-9s %s\n' NAMESPACE POD NODE MCPPORT GOVERNED FINDINGS
printf '%s\n' "-------------------------------------------------------------------------------------------------------"

# One pass over every pod in the cluster.
kubectl get pods -A -o json 2>/dev/null | python3 -c '
import json, re, sys

cred_re = re.compile(sys.argv[1])
data = json.load(sys.stdin)
for item in data.get("items", []):
    md = item.get("metadata", {})
    spec = item.get("spec", {})
    ns, name = md.get("namespace", "?"), md.get("name", "?")
    labels = md.get("labels") or {}
    annotations = md.get("annotations") or {}

    mcp_port = ""
    creds = set()
    for c in spec.get("containers", []):
        for p in c.get("ports") or []:
            if p.get("name") == "mcp":
                mcp_port = str(p.get("containerPort"))
        for e in c.get("env") or []:
            if cred_re.search(e.get("name", "")):
                creds.add(e.get("name"))

    # Only report things that look like agent infrastructure.
    if not mcp_port and not creds:
        continue

    owner = labels.get("agent.governance/owner")
    egress = labels.get("agent.governance/egress")
    identity = annotations.get("agent.governance/identity")
    governed = bool(owner and egress and identity)

    findings = []
    if mcp_port:
        findings.append("mcp-port")
    if creds:
        findings.append("creds:" + ",".join(sorted(creds))[:40])
    if not owner:
        findings.append("NO-OWNER")
    if not identity:
        findings.append("NO-IDENTITY")

    print("\t".join([
        ns, name, spec.get("nodeName") or "?", mcp_port or "-",
        "yes" if governed else "NO", " ".join(findings),
    ]))
' "$CRED_PATTERN" | while IFS=$'\t' read -r ns pod node port governed findings; do
    printf '%-12s %-26s %-20s %-7s %-9s %s\n' \
      "$ns" "${pod:0:26}" "${node:0:20}" "$port" "$governed" "$findings"
done

if [[ "$PROBE" == "true" ]]; then
  echo
  echo "=== Active probe: does it answer an UNAUTHENTICATED MCP handshake? ==="
  kubectl get svc -A -o jsonpath='{range .items[*]}{.metadata.namespace}{"\t"}{.metadata.name}{"\t"}{.spec.ports[0].port}{"\n"}{end}' 2>/dev/null \
    | while IFS=$'\t' read -r ns svc port; do
      body='{"jsonrpc":"2.0","id":1,"method":"tools/list"}'
      out=$(kubectl exec -n "$PROBE_NS" "$PROBE_POD" -- curl -sS -m 3 \
              -X POST "http://${svc}.${ns}.svc.cluster.local:${port}/mcp" \
              -H 'Content-Type: application/json' -d "$body" 2>/dev/null)
      if echo "$out" | grep -q '"tools"'; then
        count=$(echo "$out" | grep -c '"name"')
        echo "  !! ${ns}/${svc}:${port} answered with a tool catalog (${count} entries) - NO AUTH"
      fi
  done
fi
