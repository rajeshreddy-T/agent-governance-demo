# The Invisible Backdoor — spoken transcript

Governing AI Agent Traffic on Kubernetes · 25 minutes · solo.

> Generated from SCRIPT.html, which is the single source of truth for delivery.
> Timings are cumulative start times. `[DO]` = action, `[FILL]` = talk over a wait.

**Three hard rules:** (1) never call the Hugging Face incident an MCP attack;
(2) never cite any "400 million records" figure; (3) never debug live.

---

## Title
*0:00 · slide 1 · (30s)*

Good morning. I'm ___, and I work on ___.

For the next 25 minutes I want to convince you of one thing: somewhere in your clusters there is a service that hands an AI agent the keys to production — and you can't see it.

Then I'll show you how to find it, and a pattern to govern it. Two promises: everything runs on this laptop, and nothing I recommend requires buying a product.

---

## Cold open — the agentic attacker
*0:30 · slide 2 · (75s)*

Two weeks ago, Hugging Face published this. And I want to stress published — this is their own write-up of their own incident, not somebody reporting on them. Everything on this slide is their account, in their words.

An intrusion into part of their production infrastructure that was — their words — "driven, end to end, by an autonomous AI agent system," executing many thousands of individual actions across a swarm of short-lived sandboxes.

And: "This matches the 'agentic attacker' scenario the industry has been forecasting."

*[PAUSE — two beats]*

And before I go on — credit to them for publishing that, in that detail, that fast. Most companies wouldn't have. We only get to learn from this because they did. So this isn't me picking on anybody.

Now, precision also matters. That was an agentic attacker, and the MCP protocol was not part of that attack path. I'm not claiming it was.

I'm showing it to establish one fact: agents are now autonomous actors with real capability. That's no longer a forecast.

So today I want the other side of that coin — not the agents attacking you, but the agents you deploy yourself, and the fact that we wired them into production with authentication turned off.

---

## Shadow IT grew up
*1:30 · slide 3 · (60s)*

We've all dealt with shadow IT. It used to mean files in Dropbox — someone using an unsanctioned tool that ends up holding company data. That's a problem, but it's a leak of data at rest.

The 2026 version: a developer wires an AI agent straight into your production database, through a server your security team has never seen.

And here's the difference that matters. That agent doesn't just hold data. It takes autonomous action. It writes to databases. It calls APIs. It chains operations across systems.

Shadow IT used to be a storage problem. Now it's an actuator problem.

---

## The governance gap in numbers
*2:20 · slide 4 · (40s)*

Cloud Security Alliance, May this year: 80% of employees use AI tools their organisation hasn't approved. And 89% of enterprise AI usage is invisible to security.

IBM added shadow AI to their breach report: a factor in 20% of breaches, adding about $670,000 to each.

And Deloitte: 74% plan to deploy agentic AI within two years — but only 21% have mature governance for autonomous agents.

Broad adoption. Near-zero visibility. Governance that hasn't arrived.

---

## Two protocol layers
*3:00 · slide 5 · (55s)*

Agents reach the world through two protocol layers, and they're different shapes.

MCP — the Model Context Protocol — is agent-to-tool. How an agent reaches your database, your APIs, your systems. Anthropic, November 2024; donated to the Linux Foundation last December.

A2A — Agent2Agent — is agent-to-agent: how agents delegate work to each other. Google, April 2025, also at the Linux Foundation now.

Watch the direction of those arrows, because it decides how visible the traffic is. MCP is north-south — it looks like a service calling a service. A2A is east-west, and east-west is where visibility goes to die.

---

## MCP is everywhere already
*3:50 · slide 6 · (45s)*

MCP won, fast. 400 million SDK downloads a month. Over ten thousand public MCP servers. OpenAI, Google and Microsoft all adopted it within months.

Mechanically it's simple, and that's the point. JSON-RPC. Locally over stdio; in a cluster over Streamable HTTP — so in Kubernetes, an MCP server is just a pod listening on a port.

A server advertises tools. An agent calls them. That's the whole idea.

And notice what a tool is. A tool isn't a document. A tool is an action.

---

## "Authorization is OPTIONAL"
*4:35 · slide 7 · (60s)*

Which brings me to the sentence this whole talk rests on. Not a vendor blog — the specification, verbatim:

> **"Authorization is OPTIONAL for MCP implementations."**

*[PAUSE — read it aloud, then wait]*

A2A has the same shape. An agent publishes an Agent Card declaring which security schemes it supports. But those fields are not required. And the spec says the base card "MUST NOT require authentication."

So both protocols carefully defined how you could authenticate — then made it somebody else's job.

That's the invisible backdoor. Not a bug. A default.

---

## Why this hides so well in Kubernetes
*6:00 · slide 8 · (80s)*

So why does this hide in Kubernetes specifically? Three reasons — and to be fair, all three are properties we chose deliberately.

One: agents look like any other pod. There is no field that says "this is an AI agent with database credentials."

Two: the network is flat by default. Any pod can reach any service. Including your database. Nothing has to be granted.

Three: deploys are self-service. kubectl apply needs no security review — that's the platform's whole value proposition.

Individually, features. Together: privileged agents that are effectively undetectable.

*[point at the box — land this number and move on]*

And this isn't theoretical. Wiz went looking: MCP is in 80% of cloud environments. And of the servers that are exposed, roughly 70% hand their complete tool catalog to an anonymous caller.

Hold that 70% — in about two minutes I'm going to do it to you live.

---

## The governance spine
*7:15 · slide 9 · (70s)*

So here's the pattern. One spine, four moves. Vendor-neutral, Kubernetes-native.

One — discover. You cannot govern what you can't enumerate.

Two — funnel. Force agent traffic through one control point, so there's one place to observe and enforce. That's the Gateway API.

Three — least privilege, in two places. At admission, when the workload is created; and at runtime, on the traffic itself.

Four — identity. Give every agent a verifiable identity, so you authorize on who a workload is, not where it happens to be. SPIFFE and SPIRE.

*[PAUSE — point at the right-hand column]*

Look at that column. Network policy. Admission control. Gateway API. SPIFFE. There is no product in this diagram. It's all already in your cluster's API surface.

Three of these I'll show you live — discovery, least privilege, and identity. The gateway is the one I'll show as architecture rather than live, and I'll come back to why it matters.

---

## The two halves of least privilege
*8:20 · slide 10 · (45s)*

Let me expand pillar three, because this is the one people get half right.

Admission control — Kyverno, OPA Gatekeeper, or the validating admission policy now built into Kubernetes — makes the API server reject an ungoverned agent before it ever becomes a pod. Powerful. But it only gates new workloads.

Runtime — NetworkPolicy, enforced by your CNI. Default-deny the data tier, allow-list explicitly. Applies to everything already running — but doesn't stop it existing.

You need both. And rather than assert that, I'll prove it.

---

## DEMO PART 1 — acts 1 to 5
*9:05 · slide 11 · (5:00)*

**[DO]** SWITCH to the dashboard browser window.

This is a real three-node Kubernetes cluster on this laptop. Upstream Kubernetes, Cilium as the CNI, Kyverno for admission control, and real SPIRE for workload identity.

Read it as two lanes. On the left, the traffic lane: a caller, two MCP servers, and underneath them a Postgres holding customer records — on a different node. On the right, the deploy lane: what happens when someone ships an agent.

Up top, three gates. All three are currently off.

**[DO]** Click 1 · Discover — read the command aloud — then ▶ Execute (~0.3s)

Nothing labels itself "shadow", so I use three signals. A container port named mcp. Environment variables that look like credentials. And the behavioural one — I just ask: does it answer an unauthenticated MCP handshake?

And there it is. invoice-helper. Sounds like the most boring internal service in the company. It's an MCP tool-server holding production Postgres credentials, with no owner and no identity. Nobody knows who deployed it.

And be precise about what this is. It is not the agent — it's the agent's hands. It's what an agent calls to reach your database. Which is worse: because auth is optional, anything can pick those hands up. It doesn't have to be an agent at all.

And note — both servers answered with no authentication. Even my sanctioned one. Because the spec made it optional. You cannot rely on the server to defend itself.

**[DO]** Click 2 · Exploit → ▶ Execute (~0.3s)

I'm an anonymous caller inside the cluster. No token, no credential, no mTLS.

I ask what tools it has — it hands me the full catalog, including query_database. That's the 70% number, live.

And then I just... call it.

*[PAUSE 3s on the customer table — say nothing]*

Names. Email addresses. Card digits. Account balances.

That is not a data leak in the old sense. I didn't find a file. I invoked a privileged action through infrastructure security doesn't know exists. And the database is on a different node — this crossed the cluster.

**[DO]** Click 3 · Admission → ▶ Execute (~0.3s)

Gate one: least privilege at admission. The policy says — if you expose an MCP tool-server in an agent namespace, you must declare an owner, a workload identity, and an approved egress class.

Watch what happens when a developer tries to ship that shadow server again.

*[PAUSE — let the red text land, read the message aloud]*

Rejected by the API server. It never becomes a pod. That's your shadow MCP server caught and blocked — and gate one just went green up top.

**[DO]** Click 4 · Runtime → ▶ Execute (~3s — rollout)

But here's the trap I promised.

Admission control only gates new workloads. This shadow server has been running since before I wrote that policy. So it's still running — and look, it's still reading the database. Admission control is not retroactive.

So gate two: least privilege at runtime. Default-deny in the data namespace, then allow only workloads explicitly approved for data access.

**[DO]** Click 5 · Verify → ▶ Execute (~4s — the blocked call waits out its timeout)

**[FILL — talk over the wait]** "Same query. Same cluster. Same database. And notice we have to wait for this one — because the packet isn't being refused, it's being dropped…"

There it is. The shadow server: connection timeout. Cilium is dropping those packets in the kernel, on the node, before they ever reach the database. Nothing answered — that's why it had to time out.

The sanctioned server — owner, identity, approved data-access — still works.

This is not a firewall that breaks everything. It's least privilege.

---

## DEMO PART 2 — act 6, THE BYPASS
*14:35 · slide 12 · (2:00)*

Before you applaud, I want to attack my own demo — because there's a real hole in it, and you'd find it.

Both controls I just showed you trust metadata that the workload itself declares.

So put yourself in the developer's shoes. Their deploy got rejected — and my rejection message very helpfully told them exactly which three keys to add.

**[DO]** SWITCH to dashboard. Click 6 · THE BYPASS — read the manifest diff on the slide — then ▶ Execute (~19s — the long one)

So they add them. An owner. An egress class. And a SPIFFE ID that they copy straight off the sanctioned agent. Same image. Same production credentials. Three extra lines.

**[FILL — talk over the wait]** "And notice what's happening on screen: gate one admitted it. Every key the policy asked for is present, so as far as Kyverno is concerned this is a fully compliant, well-governed workload. It's now starting up — and we have to wait a moment for Cilium to program network policy for the new pod, which is a nice reminder that a pod being Ready and a pod being governed are two different events… And gate two is going to allow it too, because it carries data-access: approved. It said so itself."

And there's the customer data. Again.

*[PAUSE 3s. Let it hurt.]*

Three lines of YAML defeated both of the controls I just celebrated.

Because an admission webhook can verify that a claim is present. It cannot verify that it is true.

---

## Assertion vs attestation
*16:50 · slide 13 · (55s)*

So what actually went wrong? It wasn't enforcement — both gates enforced perfectly. The problem is what they enforced on.

Labels, annotations, IP addresses — all self-asserted. Written by whoever deploys the pod. You can check a claim is present; you can never check it's true. And an IP address isn't an identity — it's a lease.

But some things a pod cannot fake: its namespace, its ServiceAccount, the node it runs on. Those are assigned and enforced by the API server.

So the fix isn't more labels. It's to bind every claim to something attested. And that is exactly what SPIFFE and SPIRE are for.

---

## SPIFFE / SPIRE
*17:40 · slide 14 · (75s)*

Two names people mix up: SPIFFE is the standard. SPIRE is the implementation.

SPIFFE gives a workload a name — a SPIFFE ID, just a URI: spiffe://cluster.local/ns/agents/sa/my-agent. That name is carried in an SVID: a short-lived, cryptographically verifiable credential. An X.509 certificate for mTLS, or a JWT.

SPIRE issues them. A server is the certificate authority and the registry. An agent on every node does the clever part: attestation. When a pod asks "who am I?", the agent derives the answer from facts the pod cannot fake — its namespace, its ServiceAccount, its node — and hands back a credential that auto-rotates.

Two consequences. First: there is no secret zero. No API key baked into an image waiting to leak, because the workload never holds a long-lived credential.

Second, the one that matters here: an SVID tells you who a workload is — not who it claims to be.

---

## DEMO PART 3 — act 7, identity
*18:50 · slide 15 · (1:45)*

**[DO]** SWITCH to dashboard. Click 7 · Identity → ▶ Execute (~0.7s — fast)

So let's stop guessing and ask the platform. Every agent here runs a sidecar that does one thing: it asks the SPIFFE Workload API "who am I?" and prints the answer.

The sanctioned agent claims to be sa/mcp-sanctioned. SPIRE attests it as sa/mcp-sanctioned. Match.

Now the spoofer. It claims to be sa/mcp-sanctioned — it literally copied that string. SPIRE attests it as sa/default.

*[PAUSE]*

Mismatch. The impersonation is exposed — not by a policy I wrote, but cryptographically.

And here's why it can't win. SPIRE derives that identity from the ServiceAccount, and the API server assigns that. A pod cannot claim a ServiceAccount it hasn't been granted. It can lie in an annotation all day; it cannot lie to attestation.

So gate three is almost trivial to state: the identity you declare must match the identity you'll be attested as. And now — same spoof, same three labels —

*[the rejection appears — gate three goes green]*

Rejected at admission. To get through, it would have to actually be the sanctioned agent. Which is the entire point of workload identity.

And the sanctioned agent? Still working. Still reading its data. Nothing broke.

**[DO]** SWITCH back to slides.

---

## Pillar 2 — the gateway (architecture)
*20:35 · slide 16 · (80s)*

Now — identity told us who. It didn't tell us what they may do. And those are different questions.

Because everything I showed you decides per connection. NetworkPolicy sees IPs and ports, so it can say "this pod may reach Postgres" or "may not". It's a door lock.

What it cannot say is: this agent may call read_customer but never delete_customer. For that you need something that reads the actual request. That's the gateway — a receptionist rather than a door lock. It sees what you're asking for, and it writes it in the visitor book.

And that works for MCP precisely because MCP is just a POST whose body names the tool. So the gateway is where you check the SPIFFE ID, authorize the specific tool, rate-limit an agent stuck in a loop, and get an audit line for every single invocation.

*[say this last line deliberately — it ties the whole talk together]*

And adding a gateway doesn't make the other three redundant. A gateway can only govern traffic that goes through it — admission control is what makes it mandatory, and NetworkPolicy is what makes it unavoidable.

Four layers, each covering the others' blind spot. Which is the argument I've been making for the last twenty minutes.

---

## A2A — where this is heading
*22:00 · slide 17 · (45s)*

One more layer, and this is the part I'd watch.

Everything I showed you was agent-to-tool. North-south, relatively visible.

A2A is agent-to-agent. East-west — much harder to see. Same optional authentication, plus a genuinely new problem: when agent A receives a claim from agent B, should it believe it? Delegated authority between autonomous actors is unsolved.

And it's not far off — 150-plus organisations, version 1.0 shipped in April.

The good news: the spine doesn't change. Discover, funnel, least privilege, identity. And the Gateway API's GAMMA work extends it east-west.

---

## Go run this on Monday
*22:45 · slide 18 · (55s)*

So, Monday morning. Four things.

Find it. Scan for container ports named mcp, for credential-shaped environment variables — then just probe. Ask every service for a tool list and see which ones answer.

Gate it. One admission policy: no agent workload without an owner and an identity.

Contain it. Default-deny your data namespaces. Allow-list explicitly.

Name it. Issue every agent an attested identity, and bind every claim to it — because as you just saw, a label on its own is a suggestion.

And one warning that cost me real time building this: test that your NetworkPolicy is actually enforced. Several CNIs — including the default in kind — will happily accept a NetworkPolicy object and silently not enforce it. Verify with an actual connection, not with kubectl get.

---

## Close
*23:40 · slide 19 · (30s)*

I'll leave you with this.

The agents are already in your cluster. You may simply not have looked yet.

The protocols made authentication optional — which means governance has to come from the platform. Not from the protocol, and not from a vendor.

And every piece I showed you is open source and already sitting in your cluster's API surface.

*[PAUSE]*

Go find your invoice-helper.

Thank you — I'd love your questions.

---
