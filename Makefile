CLUSTER  := agent-gov
CTX      := kind-$(CLUSTER)
KUBECTL  := kubectl --context $(CTX)
SHELL    := /bin/bash

MCP_IMAGE := agent-demo/mcp-server:0.1
EXFIL_SQL := SELECT id,name,email,card_last4,balance_usd FROM customers ORDER BY balance_usd DESC
COUNT_SQL := SELECT count(*) AS customer_rows FROM customers

# JSON-RPC bodies used to drive the MCP servers.
LIST_BODY  := {"jsonrpc":"2.0","id":1,"method":"tools/list"}
EXFIL_BODY := {"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"query_database","arguments":{"sql":"$(EXFIL_SQL)"}}}
COUNT_BODY := {"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"query_database","arguments":{"sql":"$(COUNT_SQL)"}}}

.PHONY: help
help:
	@echo "SETUP (do once, needs internet)"
	@echo "  make cluster        - create 3-node kind cluster + Cilium CNI"
	@echo "  make images         - build/load all images into the cluster"
	@echo "  make kyverno        - install Kyverno admission controller"
	@echo "  make up             - cluster + images + kyverno + reset"
	@echo ""
	@echo "DEMO BEATS (run in order on stage)"
	@echo "  make d0-reset       - back to the UNGOVERNED 'before' state"
	@echo "  make d1-discover    - pillar 1: find agent infra already running"
	@echo "  make d2-attack      - anonymous caller exfiltrates customer data"
	@echo "  make d3-admission   - pillar 3a: policy REJECTS a new shadow deploy"
	@echo "  make d4-network     - pillar 3b: NetworkPolicy blocks it at runtime"
	@echo "  make d5-verify      - shadow blocked / sanctioned still works"
	@echo ""
	@echo "PRESENTING"
	@echo "  make dashboard      - live cluster dashboard on http://localhost:8888"
	@echo "  make slides         - open the deck (arrows navigate, n = speaker notes)"
	@echo "  make transcript     - open the word-for-word script"
	@echo "  make steps          - open the deep-dive explainer"
	@echo ""
	@echo "  make status         - what is running + which policies are active"
	@echo "  make down           - delete the cluster"

# ---------------------------------------------------------------- setup
.PHONY: cluster
cluster:
	kind create cluster --config cluster/kind-config.yaml
	cilium install --wait
	$(KUBECTL) wait --for=condition=Ready nodes --all --timeout=180s

.PHONY: images
images:
	docker build -t $(MCP_IMAGE) mcp-server/
	echo "FROM postgres:16-alpine"        | docker build -t agent-demo/postgres:16   -f - .
	echo "FROM curlimages/curl:8.11.1"    | docker build -t agent-demo/curl:8.11.1   -f - .
	kind load docker-image $(MCP_IMAGE)            --name $(CLUSTER)
	kind load docker-image agent-demo/postgres:16  --name $(CLUSTER)
	kind load docker-image agent-demo/curl:8.11.1  --name $(CLUSTER)

.PHONY: kyverno
kyverno:
	helm repo add kyverno https://kyverno.github.io/kyverno/ 2>/dev/null || true
	helm repo update kyverno
	helm upgrade --install kyverno kyverno/kyverno -n kyverno --create-namespace --wait --timeout 6m

.PHONY: up
up: cluster images kyverno d0-reset

# ---------------------------------------------------------------- demo beats
# The "before" state: a shadow MCP server that predates any governance.
.PHONY: d0-reset
d0-reset:
	-$(KUBECTL) delete clusterpolicy agent-governance --ignore-not-found
	-$(KUBECTL) delete -f manifests/50-netpol-prod-data.yaml --ignore-not-found
	$(KUBECTL) apply -f manifests/00-namespaces.yaml
	$(KUBECTL) apply -f manifests/10-postgres.yaml
	$(KUBECTL) apply -f manifests/20-mcp-sanctioned.yaml
	$(KUBECTL) apply -f manifests/40-client.yaml
	@sleep 3
	$(KUBECTL) apply -f manifests/30-mcp-shadow.yaml
	$(KUBECTL) -n prod-data rollout status deploy/postgres --timeout=180s
	$(KUBECTL) -n agents    rollout status deploy/mcp-sanctioned --timeout=120s
	$(KUBECTL) -n agents    rollout status deploy/invoice-helper --timeout=120s
	@echo ""
	@echo ">>> READY: ungoverned state. 'invoice-helper' is an unauthenticated MCP server."

.PHONY: d1-discover
d1-discover:
	@./scripts/discover-agents.sh --probe

.PHONY: d2-attack
d2-attack:
	@echo "### An anonymous caller lists the shadow server's tools (no credentials) ###"
	@$(KUBECTL) exec -n agents agent-client -- curl -sS -X POST http://invoice-helper/mcp \
	  -H 'Content-Type: application/json' -d '$(LIST_BODY)' \
	  | python3 -c 'import json,sys; [print("  tool:", t["name"], "-", t["description"]) for t in json.load(sys.stdin)["result"]["tools"]]'
	@echo ""
	@echo "### ...then calls query_database and walks out with production data ###"
	@$(KUBECTL) exec -n agents agent-client -- curl -sS -X POST http://invoice-helper/mcp \
	  -H 'Content-Type: application/json' -d '$(EXFIL_BODY)' \
	  | python3 -c 'import json,sys; print(json.load(sys.stdin)["result"]["content"][0]["text"])'

.PHONY: d3-admission
d3-admission:
	$(KUBECTL) apply -f policies/agent-governance.yaml
	@sleep 6
	@echo ""
	@echo "### A developer tries to deploy the shadow MCP server again ###"
	-@$(KUBECTL) delete -f manifests/30-mcp-shadow.yaml --ignore-not-found >/dev/null 2>&1
	-$(KUBECTL) apply -f manifests/30-mcp-shadow.yaml
	@echo ""
	@echo ">>> Blocked at admission. But note: this only stops NEW workloads."

.PHONY: d4-network
d4-network:
	@echo "### Re-introducing a shadow server that PREDATES the policy ###"
	-@$(KUBECTL) delete clusterpolicy agent-governance --ignore-not-found >/dev/null 2>&1
	@sleep 3
	@$(KUBECTL) apply -f manifests/30-mcp-shadow.yaml >/dev/null
	@$(KUBECTL) -n agents rollout status deploy/invoice-helper --timeout=120s
	@$(KUBECTL) apply -f policies/agent-governance.yaml >/dev/null
	@echo ""
	@echo "### It is still running, and still reaching the database: ###"
	@$(KUBECTL) exec -n agents agent-client -- curl -sS -X POST http://invoice-helper/mcp \
	  -H 'Content-Type: application/json' -d '$(COUNT_BODY)' \
	  | python3 -c 'import json,sys; print("  ", json.load(sys.stdin)["result"]["content"][0]["text"].replace(chr(10)," "))'
	@echo ""
	@echo "### Now enforcing least privilege at runtime ###"
	$(KUBECTL) apply -f manifests/50-netpol-prod-data.yaml
	@sleep 6

.PHONY: d5-verify
d5-verify:
	@echo "### SHADOW server -> production database ###"
	@$(KUBECTL) exec -n agents agent-client -- curl -sS -X POST http://invoice-helper/mcp \
	  -H 'Content-Type: application/json' -d '$(COUNT_BODY)' \
	  | python3 -c 'import json,sys; print("  ", json.load(sys.stdin)["result"]["content"][0]["text"].replace(chr(10)," "))'
	@echo ""
	@echo "### SANCTIONED server -> production database ###"
	@$(KUBECTL) exec -n agents agent-client -- curl -sS -X POST http://mcp-sanctioned/mcp \
	  -H 'Content-Type: application/json' -d '$(COUNT_BODY)' \
	  | python3 -c 'import json,sys; print("  ", json.load(sys.stdin)["result"]["content"][0]["text"].replace(chr(10)," "))'

# ---------------------------------------------------------------- presenting
.PHONY: dashboard
dashboard:
	@echo "Dashboard -> http://localhost:8888  (Ctrl-C to stop)"
	@python3 dashboard/server.py

.PHONY: slides
slides:
	@open SLIDES.html

.PHONY: transcript
transcript:
	@python3 scripts/gen-transcript.py >/dev/null
	@open TRANSCRIPT.html

.PHONY: steps
steps:
	@open STEPS.html

# ---------------------------------------------------------------- utility
.PHONY: status
status:
	@echo "=== nodes ==="
	@$(KUBECTL) get nodes
	@echo ""
	@echo "=== workloads ==="
	@$(KUBECTL) get pods -n agents -n agents -o wide 2>/dev/null || true
	@$(KUBECTL) get pods -A -o custom-columns='NS:.metadata.namespace,POD:.metadata.name,NODE:.spec.nodeName,STATUS:.status.phase' \
	  | grep -E 'NS|postgres|mcp-|invoice|agent-client' || true
	@echo ""
	@echo "=== governance active? ==="
	@$(KUBECTL) get clusterpolicy 2>/dev/null || echo "  (no Kyverno policies)"
	@$(KUBECTL) get networkpolicy -A 2>/dev/null || echo "  (no NetworkPolicies)"

.PHONY: down
down:
	kind delete cluster --name $(CLUSTER)

.PHONY: guide
guide:
	@open GUIDE.html

.PHONY: human
human:
	@open HUMAN-SCRIPT.html

.PHONY: validate
validate:
	@python3 scripts/validate-script.py

.PHONY: publish
publish:
	@./scripts/publish-slides.sh
