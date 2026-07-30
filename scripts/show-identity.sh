#!/usr/bin/env bash
# Compare what each agent CLAIMS its identity is (a self-asserted annotation)
# with what SPIRE actually ATTESTS it as (from the SPIFFE Workload API).
#
# The claim is just a string a developer typed. The attested identity is derived
# by SPIRE from the pod's namespace and ServiceAccount - facts assigned by the
# API server that the workload cannot forge. Where they disagree, you are looking
# at an impersonation attempt.
set -uo pipefail

CTX="${DASH_CONTEXT:-kind-agent-gov}"
K="kubectl --context $CTX"
APPS="${*:-mcp-sanctioned invoice-helper}"

# SPIRE issues an SVID to a freshly started pod in roughly 10s, so poll briefly
# rather than reporting a misleading blank. Kept tight: on stage, dead air is
# worse than an honest "not yet issued".
WAIT_SECS="${IDENTITY_WAIT:-16}"

for app in $APPS; do
  # Newest pod that is NOT terminating.
  #
  # Do not use {.items[-1:]} here: that takes the last item of a name-sorted
  # list, so "invoice-helper-f67..." wins over a newer "invoice-helper-5f8...".
  # Sort by creationTimestamp and skip anything with a deletionTimestamp, or a
  # pod that is still shutting down will be reported as the live one.
  pod=$($K get pods -n agents -l "app=$app" \
        --sort-by=.metadata.creationTimestamp \
        -o 'jsonpath={range .items[*]}{.metadata.name}{" "}{.metadata.deletionTimestamp}{"\n"}{end}' \
        2>/dev/null | awk 'NF==1{p=$1} END{if(p) print p}')

  printf '=== %s\n' "$app"
  if [ -z "$pod" ]; then
    printf '  no Running pod found (blocked at admission, or still starting)\n\n'
    continue
  fi
  printf '  pod: %s\n' "$pod"

  claimed=$($K get pod "$pod" -n agents \
            -o jsonpath='{.metadata.annotations.agent\.governance/identity}' 2>/dev/null)

  # Only poll if the pod actually HAS an identity sidecar. Without this check a
  # pod that cannot answer causes the full wait to elapse for nothing.
  has_sidecar=$($K get pod "$pod" -n agents \
                -o jsonpath='{.spec.containers[*].name}' 2>/dev/null | tr ' ' '\n' \
                | grep -cx identity)

  attested=""
  if [ "${has_sidecar:-0}" -eq 0 ]; then
    printf '  CLAIMED  (self-asserted) : %s\n' "${claimed:-<none>}"
    printf '  ATTESTED (SPIRE)         : <no identity sidecar on this pod>\n'
    printf '  => UNKNOWN (cannot compare)\n\n'
    continue
  fi

  waited=0
  while [ "$waited" -lt "$WAIT_SECS" ]; do
    attested=$($K logs "$pod" -n agents -c identity --tail=40 2>/dev/null \
               | grep -m1 'SPIFFE ID' | sed 's/.*spiffe/spiffe/' | tr -d '[:space:]')
    [ -n "$attested" ] && break
    sleep 1; waited=$((waited + 1))
  done

  printf '  CLAIMED  (self-asserted) : %s\n' "${claimed:-<none>}"
  printf '  ATTESTED (SPIRE)         : %s\n' "${attested:-<not yet issued>}"

  # Only ever declare MATCH when both sides are actually present. Treating
  # empty==empty as a match would print a reassuring lie.
  if [ -z "$claimed" ] || [ -z "$attested" ]; then
    printf '  => UNKNOWN (cannot compare)\n\n'
  elif [ "$claimed" = "$attested" ]; then
    printf '  => MATCH - this workload is who it says it is\n\n'
  else
    printf '  => MISMATCH - IMPERSONATION: the claim is not the attested identity\n\n'
  fi
done
