"""Simulated ITSM estate: CMDB, logs, change records, KB, past incidents.
In production these functions would call ServiceNow / Splunk / Confluence APIs."""

SERVICES = {
    "payments-api": {
        "tier": "Tier-0", "owner": "Payments Platform", "users": 48000, "revenue_per_hour": 120000,
        "depends_on": ["orders-db", "auth-service"], "dependents": ["checkout-web", "mobile-app"],
        "logs": [
            "09:02:11 WARN  payments-api  HikariPool-1 - Connection is not available, request timed out after 30000ms",
            "09:02:14 ERROR payments-api  POST /v2/charge 504 Gateway Timeout (upstream orders-db)",
            "09:03:01 ERROR payments-api  pool exhausted: active=20 idle=0 waiting=187",
            "08:55:40 INFO  deploy-bot    orders-db max_connections reduced 200 -> 40 (CHG0045121)",
            "09:04:22 ERROR checkout-web  payment step failing for 38% of sessions",
        ],
        "changes": [
            {"id": "CHG0045121", "when": "08:55", "desc": "orders-db parameter group update: max_connections 200 -> 40", "risk": "Medium", "rollback": "Revert parameter group to v14 and reboot-free apply"},
            {"id": "CHG0045098", "when": "yesterday 22:10", "desc": "payments-api v3.8.2 minor release", "risk": "Low", "rollback": "Redeploy v3.8.1"},
        ],
        "kb": [
            {"id": "KB0012044", "title": "Connection pool exhaustion on orders-db", "fix": "Raise max_connections or lower pool size per pod; restart pods after change."},
            {"id": "KB0010311", "title": "504s from payments-api during DB failover", "fix": "Check DB primary health; failover causes 60-90s of 504s."},
        ],
        "past_incidents": [
            {"id": "INC0031877", "summary": "payments-api 504s after DB parameter change", "resolution": "Reverted parameter group; recovered in 12 min", "mttr_min": 38},
            {"id": "INC0029002", "summary": "payments-api latency from slow query", "resolution": "Added missing index", "mttr_min": 95},
        ],
    },
    "vpn-gateway": {
        "tier": "Tier-1", "owner": "Network Security", "users": 6200, "revenue_per_hour": 15000,
        "depends_on": ["radius-auth", "pki-ca"], "dependents": ["remote-workforce", "jump-hosts"],
        "logs": [
            "07:58:03 ERROR vpn-gateway  TLS handshake failed: certificate has expired (CN=vpn.corp.example)",
            "07:58:09 WARN  radius-auth  auth requests dropped: 0 (healthy)",
            "08:01:44 ERROR vpn-gateway  active tunnels dropped 2100 -> 310 in 3 min",
            "06:00:00 INFO  pki-ca       cert vpn.corp.example not-after 2026-12-12T07:55:00Z",
        ],
        "changes": [
            {"id": "CHG0044870", "when": "3 days ago", "desc": "Disabled auto-renew on vpn.corp.example (migration to new PKI)", "risk": "Low", "rollback": "Re-enable ACME auto-renew"},
        ],
        "kb": [{"id": "KB0008120", "title": "Renew and install expired VPN gateway certificate", "fix": "Issue cert via pki-ca, import to gateway, reload TLS profile (no tunnel drop for new sessions)."}],
        "past_incidents": [{"id": "INC0027450", "summary": "VPN outage due to expired certificate", "resolution": "Emergency cert renewal and import", "mttr_min": 41}],
    },
    "mail-relay": {
        "tier": "Tier-2", "owner": "Messaging", "users": 9000, "revenue_per_hour": 3000,
        "depends_on": ["dns-internal"], "dependents": ["alerts", "hr-portal"],
        "logs": [
            "10:11:02 WARN  mail-relay  queue depth 48210 (threshold 5000)",
            "10:11:05 ERROR mail-relay  DNS lookup failed for mx.partner.example SERVFAIL",
            "10:12:40 WARN  dns-internal resolver-2 latency 4800ms",
        ],
        "changes": [{"id": "CHG0045130", "when": "09:30", "desc": "dns-internal resolver-2 firmware upgrade", "risk": "Medium", "rollback": "Drain resolver-2 from VIP"}],
        "kb": [{"id": "KB0009001", "title": "Mail queue growth from DNS resolution failures", "fix": "Remove unhealthy resolver from relay config; flush deferred queue."}],
        "past_incidents": [{"id": "INC0030115", "summary": "Mail delays after resolver upgrade", "resolution": "Drained resolver, flushed queue", "mttr_min": 27}],
    },
}

SCENARIOS = {
    "Checkout payments failing (P1 candidate)": "Customers report checkout failing at the payment step since ~09:00. Support has 140 tickets in 10 minutes, Twitter is picking it up. payments-api is returning 504s.",
    "VPN: nobody can connect": "Hundreds of remote employees cannot connect to the VPN since 08:00. Browser shows a certificate warning on vpn.corp.example. Sales call starts at 09:30.",
    "Emails delayed by hours": "Several teams say emails to external partners are delayed or bouncing. HR portal notifications not arriving either. Started around 10:00.",
}

def catalog():
    return ", ".join(SERVICES)

def get_service(name):
    return SERVICES.get(name) or SERVICES["payments-api"]

# ---- tools used by specialists ----
def tool_logs(service):        return "\n".join(get_service(service)["logs"])
def tool_changes(service):
    return "\n".join(f'{c["id"]} @ {c["when"]} [{c["risk"]}] {c["desc"]} | rollback: {c["rollback"]}' for c in get_service(service)["changes"])
def tool_knowledge(service):
    s = get_service(service)
    kb = "\n".join(f'{k["id"]} {k["title"]} -> {k["fix"]}' for k in s["kb"])
    inc = "\n".join(f'{i["id"]} {i["summary"]} -> {i["resolution"]} (MTTR {i["mttr_min"]}m)' for i in s["past_incidents"])
    return f"KB:\n{kb}\nPAST INCIDENTS:\n{inc}"
def tool_impact(service):
    s = get_service(service)
    return (f'tier={s["tier"]} owner={s["owner"]} users={s["users"]} est_revenue_per_hour=${s["revenue_per_hour"]} '
            f'depends_on={s["depends_on"]} dependents={s["dependents"]}')
