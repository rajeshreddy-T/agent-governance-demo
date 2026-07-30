# The Invisible Backdoor — 25-minute run of show

Timings are cumulative end-times. Demo is the fixed rock at 14:30; everything else flexes around it.

| # | Segment | Length | Ends |
|---|---------|--------|------|
| 1 | Title + credibility | 0:30 | 0:30 |
| 2 | Cold open: the agentic attacker | 1:30 | 2:00 |
| 3 | Shadow IT grew up | 2:00 | 4:00 |
| 4 | Two protocol layers, one design flaw | 3:30 | 7:30 |
| 5 | Why Kubernetes makes it invisible | 2:30 | 10:00 |
| 6 | The governance spine | 4:30 | 14:30 |
| 7 | **LIVE DEMO** | 6:00 | 20:30 |
| 8 | What the demo did NOT solve → SPIFFE + A2A | 2:30 | 23:00 |
| 9 | Takeaways | 1:30 | 24:30 |
| — | Buffer | 0:30 | 25:00 |

---

## 1 · Title (0:30)

**The Invisible Backdoor: Governing AI Agent Traffic on Kubernetes**

One line on who you are and why you care. Then: *"Everything I'm going to show you runs on a
laptop, and nothing I recommend requires buying a product."*

---

## 2 · Cold open — the agentic attacker (1:30)

**Slide:** Hugging Face logo + date **July 16, 2026** — thirteen days ago.

Quote it verbatim (their blog):
> "it was driven, end to end, by an autonomous AI agent system... executing many thousands of
> individual actions across a swarm of short-lived sandboxes... This matches the 'agentic attacker'
> scenario the industry has been forecasting."

**Say:** "Thirteen days ago Hugging Face published this. An autonomous agent framework ran an
end-to-end intrusion against production infrastructure. Not a human with a script — an agent
executing thousands of actions on its own."

> ⚠️ **PRECISION MATTERS.** MCP was *not* part of that attack path. Do **not** call it an MCP
> incident. Use it only to establish: **agents are now autonomous actors with real capability.**
> If asked: "That one was an agentic *attacker*. My talk is about the agents you deploy
> *yourself* — and the fact that they're wired into production with auth turned off."

---

## 3 · Shadow IT grew up (2:00)

**Slide:** split — left "2015: files in Dropbox" / right "2026: an agent wired into prod Postgres".

Data (all defensible):
- **80%** of employees use AI tools their org hasn't approved — *Cloud Security Alliance, May 2026*
- **89%** of enterprise AI usage is invisible to security teams — *CSA, May 2026*
- Shadow AI was a factor in **20%** of breaches, adding **~$670K** in cost — *IBM Cost of a Data Breach 2025*

**The pivot line:** "Old shadow IT leaked data at rest. New shadow IT **takes autonomous action** —
it writes to databases, calls APIs, and chains operations across systems."

---

## 4 · Two protocol layers, one design flaw (3:30)

**Slide:** simple diagram — `Agent →[MCP]→ Tools/DB` and `Agent →[A2A]→ Agent`.

**MCP (agent→tool):** Anthropic, Nov 2024. JSON-RPC; `stdio` locally, Streamable HTTP in clusters.
Adopted by OpenAI, Google, Microsoft; donated to the Linux Foundation Dec 2025.
- **400M+** monthly SDK downloads, **10,000+** public servers — *Anthropic*

**A2A (agent→agent):** Google Apr 2025 → Linux Foundation Jun 2025 → **150+ orgs**, v1.0 Apr 2026.
Agents publish an **Agent Card** declaring supported security schemes.

**The money slide — quote the specs, not a vendor:**
> **"Authorization is OPTIONAL for MCP implementations."** — the MCP specification

And for A2A: the Agent Card's `securitySchemes` and `security` fields are **not required**, and the
base card **"MUST NOT require authentication."**

**Say:** "MCP added an OAuth 2.1 framework in March 2025 — good. It is still **optional**, `stdio` is
exempt, and a huge installed base predates it. Both protocols defined how you *could* authenticate,
then made it someone else's job. That's the invisible backdoor."

---

## 5 · Why Kubernetes makes it invisible (2:30)

Three reasons, one slide each line:
1. **Agents look like any other pod.** Nothing distinguishes an agent Deployment from a microservice.
2. **The network is flat by default.** Any pod can reach any service — including the database.
3. **Self-service deploys.** `kubectl apply` needs no security review.

Data:
- MCP appears in **80%** of cloud environments; **~1 in 6** expose an MCP server — *Wiz Research 2026*
- Of exposed servers, **~70%** return a full tool catalog to an **anonymous** caller and **~42%**
  return real data — *Wiz*
- **12,520** internet-reachable MCP services found — *Censys, Apr 2026*
- In tested MCP servers: **43%** command injection, **30%** SSRF, **22%** path traversal — *Equixly*

Optional credibility beat (named research): Trail of Bits **"line jumping"** (Apr 2025),
Invariant Labs **tool poisoning**, **CVE-2025-6514** (CVSS 9.6, RCE in `mcp-remote`).

---

## 6 · The governance spine (4:30)

**Slide:** one spine, four vertebrae. Then one slide per pillar.

| Pillar | Goal | Primitive |
|---|---|---|
| 1 · Discover | Find the agent infra already running | Port/label/credential scans + MCP handshake probe |
| 2 · Funnel | One control point for all agent traffic | **Gateway API** |
| 3 · Least privilege | Enforce at admission **and** at runtime | **Admission control** (Kyverno/OPA/VAP) + **NetworkPolicy** |
| 4 · Identity | Authorize on *who the workload is* | **SPIFFE/SPIRE** |

Emphasise: **all four are vendor-neutral, OSS, and already in your cluster's API surface.**
"There is no product in this diagram."

---

## 7 · LIVE DEMO (6:00) — drive from RUNSHEET.md

```
make d1-discover   # find the shadow MCP server
make d2-attack     # anonymous caller exfiltrates customer data
make d3-admission  # policy REJECTS a new shadow deploy
make d4-network    # but the pre-existing one still works -> NetworkPolicy
make d5-verify     # shadow: timeout / sanctioned: still works
```

Narration and fallbacks are in **RUNSHEET.md**. Cluster: 3-node kind + Cilium, fully offline.

---

## 8 · What the demo did NOT solve (2:30)

**Be the first to poke the hole — it buys enormous credibility.**

**Say:** "I authorized on **labels**. Who writes those labels? Whoever deploys the pod. That's
spoofable. Network identity is an IP that changes. To authorize on *who a workload actually is*,
you need cryptography."

**SPIFFE/SPIRE (architecture slide, no live demo):**
- **SPIFFE** = the standard: a **SPIFFE ID** (`spiffe://trust-domain/path`) carried in a short-lived,
  verifiable **SVID** (X.509 for mTLS, or JWT).
- **SPIRE** = the runtime: a **Server** (CA + registry) and a per-node **Agent** that **attests**
  workloads from facts they can't fake (namespace, service account, node), then issues auto-rotating
  SVIDs over a local socket.
- Payoff: **no "secret zero"** — no baked-in keys to leak. A shadow MCP server has no SPIFFE
  identity, so it **cannot complete the mTLS handshake**. Not firewalled — *unauthenticatable*.

**A2A — where this is heading:** everything shown was agent→**tool** (north-south, relatively
visible). A2A is agent→**agent**: east-west, less visible, same optional auth, plus a genuinely new
problem — should agent A trust agent B's claims? Same spine applies; Gateway API's **GAMMA** work
extends it to east-west.

---

## 9 · Takeaways (1:30)

**"Go run this on Monday":**
1. **Find it.** Scan for container ports named `mcp`, agent-looking credentials in env, and probe
   for an unauthenticated MCP handshake. (Script is in the repo.)
2. **Gate it.** One admission policy: no agent workload without an owner and an identity.
3. **Contain it.** Default-deny in your data namespaces; allow-list explicitly.
4. **Name it.** Give every agent a verifiable identity; authorize on that, not on labels.

**Closing line:** "The agents are already in your cluster. The protocols made auth optional — so
the governance has to come from the platform. Every piece I showed you is open source and already
in your cluster's API surface. Go find your `invoice-helper`."

Repo QR code / URL on the final slide.

---

## Q&A ammunition

| Question | Answer |
|---|---|
| "Is that a real cluster?" | kind — upstream Kubernetes, CNCF-conformant, 3 nodes, Cilium CNI. Every policy applies unchanged on EKS/GKE. |
| "Why not just a service mesh?" | A mesh gives you pillars 2 and 4 nicely — but it doesn't stop the workload from *existing*. Admission control does. Use both. |
| "Doesn't MCP have OAuth now?" | Yes, since the 2025-03-26 spec. It's still **optional**, `stdio` is exempt, and Wiz found most exposed servers negotiating the pre-auth protocol version. |
| "What about performance?" | NetworkPolicy is eBPF in Cilium — negligible. Admission control is one webhook call at deploy time, not per request. |
| "Was Hugging Face an MCP attack?" | No — different path (an agentic research harness). I use it only to show agents are autonomous actors now. |
| "How do I do this without Cilium?" | Any enforcing CNI (Calico, Cilium, or your cloud's). Note that some managed clusters and kind's default CNI accept NetworkPolicy without enforcing it — always test. |
