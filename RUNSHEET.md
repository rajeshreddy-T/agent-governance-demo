# Demo run-sheet — "The Invisible Backdoor"

Target: **6 minutes**. Every command below has been run end-to-end and verified.

---

## Pre-flight (do this 10 minutes before you walk on)

```bash
cd ~/hybrid_apps/agent-governance-demo
kubectl config use-context kind-agent-gov
make status          # nodes Ready? pods Running?
make d0-reset        # return to the ungoverned "before" state
make dashboard       # leave running in its own terminal -> localhost:8888
```

Open **http://localhost:8888** in a browser window you can switch to. At the start it must show
the NetworkPolicy plane in **red / NOT ACTIVE** and, after pressing ▶, **both** agents reaching
production. That red state *is* the problem you're describing.

Checklist:
- [ ] `make status` shows 3 nodes `Ready`
- [ ] `postgres` on `agent-gov-worker`, agents on `agent-gov-worker2` (**different nodes** — you will point this out)
- [ ] Terminal font scaled up (18pt+), window ~100 cols, dark background
- [ ] Screen recording of a successful run is on the desktop as backup
- [ ] Docker/OrbStack running (`orbctl status`)

**No internet is required.** All images are preloaded into the cluster nodes.

> Do **not** run `make up` or `make down` on stage — those rebuild the cluster and need internet.
> `make d0-reset` is the only reset you need.

---

## Beat 1 — Discover (1:00)

```bash
make d1-discover
```

**Expected:** table listing `invoice-helper` (MCPPORT 8080, GOVERNED **NO**, `NO-OWNER NO-IDENTITY`,
DB creds) and `mcp-sanctioned` (GOVERNED **yes**), then the active probe flagging both as
answering with a tool catalog and **NO AUTH**.

**Say:**
> "This is a cluster I've been handed. I want to know what agent infrastructure is already running,
> and nothing labels itself 'shadow'. So I use three signals: a container port named `mcp`, env vars
> that look like credentials, and then I just *ask* — does it answer an unauthenticated MCP handshake?
> Here's `invoice-helper`. Sounds like a boring internal service. It's an MCP tool-server holding
> production Postgres credentials, with no owner and no identity. Nobody knows who deployed it."

**Point out:** even the *sanctioned* server answers with no auth — because the MCP spec makes
authorization optional. That's why you can't rely on the server to defend itself.

---

## Beat 2 — Exploit (1:15)

```bash
make d2-attack
```

**Expected:** the two tool descriptions, then a formatted table of 5 customers with emails,
card last-4 and balances.

**Say:**
> "I'm an anonymous caller inside the cluster. No token, no credential, no mTLS. I ask what tools
> it has — it hands me the full catalog, including `query_database`. And then I just call it."
> *(pause on the customer table)*
> "Names, emails, card digits, balances. That's not a data leak in the old sense — I didn't find a
> file someone left in Dropbox. I invoked a **privileged action** through infrastructure security
> doesn't know exists. And note the database is on a **different node** — this crossed the cluster."

---

## Beat 3 — Block at admission (1:15)

```bash
make d3-admission
```

**Expected:** policy created, then a red `Error from server: admission webhook ... denied the request`
with the full `BLOCKED by policy "agent-governance"` message.

**Say:**
> "First control: least privilege at admission. The policy says — if you expose an MCP tool-server
> in an agent namespace, you must declare an owner, a workload identity, and an approved egress
> class. Watch what happens when a developer tries to ship this again."
> *(let the red text land, then read the message aloud)*
> "It never becomes a pod. Rejected by the API server before it exists. That's your shadow MCP
> server caught and blocked."

> Note: you'll see `service/invoice-helper created` above the error — only the Deployment is
> blocked. If someone asks, that's deliberate: the policy targets workloads, not Services.

---

## Beat 4 — But admission isn't enough (1:30)

```bash
make d4-network
```

**Expected:** shadow redeployed (predating the policy), shows `customer_rows 5` still working,
then the two NetworkPolicies are created.

**Say:**
> "Here's the trap. Admission control only gates *new* workloads. This shadow server has been
> running since before you wrote the policy — and it's still reading the database. Admission
> control is not retroactive.
> So the second control is runtime: default-deny in the data namespace, then allow **only**
> workloads explicitly approved for data access."

---

## Beat 5 — Prove it (1:00)

```bash
make d5-verify
```

**Expected:**
- SHADOW → `DATABASE UNREACHABLE: ConnectionTimeout: connection timeout expired`
- SANCTIONED → `customer_rows 5`

**Say:**
> "Same query. Same cluster. Same database. The shadow server times out — Cilium is dropping those
> packets across nodes. The sanctioned server, which carries an owner, an identity and an approved
> data-access class, still works.
> That's the whole point: this is not a firewall that breaks everything. It's least privilege —
> governed agents keep working, ungoverned ones cannot reach production data."

---

## Option A (recommended) — drive the WHOLE demo from the dashboard

You never have to touch the terminal. Open **http://localhost:8888** and use the act buttons
underneath the graph:

```
[ 0 · Reset ] [ 1 · Discover ] [ 2 · Exploit ] [ 3 · Admission ] [ 4 · Runtime ]
[ 5 · Verify ] [ 6 · THE BYPASS ] [ 7 · Identity ]
```

### The arc — and why acts 6 and 7 exist

Acts 1–5 are the "three gates work" story. **Act 6 is the twist that earns act 7:**

| Act | What happens | Turn |
|---|---|---|
| 1 · Discover | `invoice-helper` found: mcp port, DB creds, no owner, no identity | "it's already here" |
| 2 · Exploit | Anonymous caller → names, emails, card digits | "and it works" |
| 3 · Admission | **Gate 1 (Kyverno)** rejects the deploy | relief |
| 4 · Runtime | Pre-existing pod still reads the DB → **Gate 2 (NetworkPolicy)** applied | "admission isn't retroactive" |
| 5 · Verify | Shadow times out · sanctioned still works | more relief |
| 6 · **THE BYPASS** | Attacker **copies the three labels** → admitted by gate 1, allowed by gate 2, **reads production data again** | 😱 |
| 7 · Identity | **SPIRE** shows claim ≠ attested identity → **Gate 3** binds the claim to the ServiceAccount → spoofer rejected | resolution |

**Act 6 is the most important 45 seconds of the talk.** Say it plainly:

> "Both controls I just showed you trust metadata the *workload itself* declares. So the developer
> reads my rejection message and pastes in exactly what it asked for — an owner, an egress class,
> and a SPIFFE ID copied off the sanctioned agent. Watch."

**Act 7 pays it off.** The claimed vs attested comparison is the money shot:

```
=== mcp-sanctioned
  CLAIMED  (self-asserted) : spiffe://cluster.local/ns/agents/sa/mcp-sanctioned
  ATTESTED (SPIRE)         : spiffe://cluster.local/ns/agents/sa/mcp-sanctioned
  => MATCH

=== invoice-helper
  CLAIMED  (self-asserted) : spiffe://cluster.local/ns/agents/sa/mcp-sanctioned
  ATTESTED (SPIRE)         : spiffe://cluster.local/ns/agents/sa/default
  => MISMATCH - IMPERSONATION
```

> "It *claimed* to be the sanctioned agent. SPIRE attested it as `sa/default`. It cannot forge its
> ServiceAccount, so it cannot forge its identity. Gate 3 binds the claim to the attested identity —
> and now the same spoof is rejected."

This is **real SPIRE** (server + agent DaemonSet + CSI driver), attesting from namespace +
ServiceAccount. The `identity` sidecar runs `spire-agent api watch`, so the attested SVID is read
live from the SPIFFE Workload API — not hardcoded.

**Each button is two clicks, and that's deliberate:**

1. **Click the step button** → the right-hand panel lists the **exact commands it will run**,
   with the step's title and the point it proves. *Nothing has executed yet.* Talk over the
   command list — the audience reads real `kubectl` while you explain it.
2. **Click ▶ Execute** → commands run one at a time. Each turns **amber while running**, then
   **green (exit 0)** or **red (failed)**, with its real stdout underneath. The graph then animates
   the outcome.

| On screen | Meaning |
|---|---|
| Command turns green | exit 0 |
| Command turns red | genuine failure |
| Step 3's last command turns **green despite exiting 1** | The admission webhook **rejected** the deploy. A non-zero exit here *is* the win, and the UI says so. |
| Packet stops mid-edge with a red ✗ | NetworkPolicy dropped it — shows the real timeout string |
| Packet reaches postgres | Rows actually came back |

Suggested stage flow: **1 → 2 → 3 → 4 → 5**, and use **0 · Reset** between rehearsals.
Note step 4 deliberately re-creates the shadow server *before* applying NetworkPolicy, so you can
show it still reading the database — that's the "admission control is not retroactive" beat.

---

## Option B — the graph as a visual, commands from the terminal

The dashboard at **localhost:8888** is a live component diagram: `agent-client` at the top, the two
MCP servers in the `agents` namespace, the **NetworkPolicy enforcement plane** across the middle,
and `postgres` below in `prod-data`. Boxes and edges reflect real cluster state, polled every 2.5s.

**▶ Run demo** sends *real* traffic along all four edges in sequence and animates the actual
result — it calls the same `kubectl exec` probes the terminal does, so nothing is faked.

| Action | Effect |
|---|---|
| **▶ Run demo** | 4 hops: caller→shadow, shadow→DB, caller→sanctioned, sanctioned→DB |
| **Click any edge** | Sends traffic along just that path |
| **Click any box** | Shows that workload's real governance metadata |
| `probe shadow` / `probe sanctioned` | Just the DB hop for one agent |

**A strong way to run the demo:** press ▶ *before* applying anything — both agents reach
production, and the plane is red. Then run `make d3-admission` and `make d4-network` in the
terminal, switch back, and press ▶ again. The shadow packet now dies at the plane with a red ✗ while
the sanctioned packet still gets through. Same button, opposite outcome — that contrast is the
entire talk in one image.

---

## Closing line into the A2A / SPIFFE slides

> "Two controls got us here: policy at admission, and least privilege at runtime. But notice what's
> still missing — I authorized on *labels*, and whoever deploys the pod writes those labels. That's
> spoofable. To authorize on **who a workload actually is**, you need a cryptographic identity, and
> that's SPIFFE/SPIRE. And everything you just saw was agent-to-*tool*. A2A is agent-to-*agent* —
> east-west, less visible, same optional auth. Same spine applies."

---

## If something breaks on stage

| Symptom | Fix |
|---|---|
| A command hangs | `Ctrl-C`, then `make d0-reset` and skip to the next beat |
| Pods not Running | `make d0-reset` (safe, ~40s) |
| Beat 3 shows no error | The policy didn't register: `kubectl get clusterpolicy` → re-run `make d3-admission` |
| Beat 5 shadow still works | NetworkPolicy needs a few seconds: wait 5s, re-run `make d5-verify` |
| Anything unrecoverable | Switch to the backup recording. Keep talking; don't debug live. |

**Golden rule:** never debug on stage. One retry, then go to the video.
