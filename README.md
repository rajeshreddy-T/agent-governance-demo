# The Invisible Backdoor

**Governing AI Agent Traffic on Kubernetes** — talk, live demo, and everything needed to run it.

| | |
| --- | --- |
| ▶ **Slides** | https://rajeshreddy-t.github.io/invisible-backdoor/ |
| 📄 **Spoken script** | https://rajeshreddy-t.github.io/invisible-backdoor/script/ |

---

## The argument

MCP and A2A are how AI agents reach your systems, and both made authorization
**optional**. From the MCP specification, verbatim:

> "Authorization is OPTIONAL for MCP implementations."

A2A does the same: an Agent Card *declares* security schemes, those fields are not
required, and the base card "MUST NOT require authentication."

Kubernetes then hides the consequences. An MCP server is just a pod. The network is
flat by default. Deploys are self-service. So you end up with unauthenticated
services holding production credentials that nobody inventoried.

The fix is four primitives you already have — **discovery**, the **Gateway API**,
**admission control + NetworkPolicy**, and **SPIFFE/SPIRE** workload identity.
Three of the four are demonstrated live.

## The demo

A real **three-node Kubernetes cluster** (kind) running **Cilium** for
NetworkPolicy enforcement, **Kyverno** for admission control, and **real SPIRE**
for workload identity. Nothing is simulated — every animation in the dashboard is
driven by the output of a real command.

Seven acts:

| | Act | What it proves |
| --- | --- | --- |
| ❶ | **Discover** | Three signals find an unregistered MCP server: a port named `mcp`, credential-shaped env vars, and an unauthenticated `tools/list` probe. |
| ❷ | **Exploit** | An anonymous pod reads customer data — no token, no credential. A tool is not a document; a tool is an action. |
| ❸ | **Admission** | Kyverno rejects the workload at the API server. It never becomes a pod. |
| ❹ | **Runtime** | The pod that *predates* the policy keeps working. **Admission control is not retroactive.** |
| ❺ | **Verify** | Default-deny cuts the shadow server off; the approved one still works. Least privilege, not a blunt firewall. |
| ❻ | **The bypass** | The same workload, redeployed with three governance labels **copied on**, walks through *both* gates and reads the data again. |
| ❼ | **Identity** | SPIRE attests it as `sa/default` while it claims `sa/mcp-sanctioned`. Gate 3 binds the claim to the ServiceAccount and rejects it. |

The point of acts ❻ and ❼: an admission webhook can verify a claim is **present**.
It cannot verify that it is **true**. Labels are self-asserted; namespace, node and
ServiceAccount are attested. Bind claims to the latter.

## Running it

Requires Docker, `kind`, `kubectl`, `helm` and Python 3.

```bash
make cluster     # 3-node kind cluster + Cilium + Kyverno + SPIRE, images preloaded
make deploy      # postgres, the two MCP servers, the client pod
make dashboard   # http://localhost:8888
```

Then drive the seven acts from the dashboard. Each act is two clicks: select it to
show the commands, then **▶ Execute**. `make reset` returns to the opening state.

No internet is needed once the cluster is built — all images are preloaded.

## Layout

```
SLIDES.html            the deck (self-contained, no dependencies)
HUMAN-SCRIPT.html      spoken script, short sentences, with a memory scaffold
GUIDE.html             the concepts from first principles + how to present it
dashboard/             live UI; server.py runs the real commands, index.html draws
manifests/             postgres, the sanctioned server, the shadow server, the spoof
policies/              Kyverno: metadata gate, and the identity-binding gate
mcp-server/            a small MCP server exposing query_database over HTTP
scripts/               discovery, identity inspection, validation, publishing
```

`make validate` checks the script against the deck: structure, per-beat timing
budget, that every spoken number has a slide behind it, and that the click cues
match the acts the server actually exposes.

## A note on the Hugging Face incident

The talk opens with Hugging Face's July 2026 disclosure. Two things are stated
explicitly from the podium: they published it themselves, in detail, and
**MCP was not part of that attack path**. It is used only to establish that agents
are autonomous actors now — not to imply the protocol was involved.

## Credentials in this repo

The Postgres password is `postgres`, in a throwaway local cluster, on purpose. The
demo is *about* credentials sitting in pod environments where anything can reach
them.
