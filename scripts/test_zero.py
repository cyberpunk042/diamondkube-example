#!/usr/bin/env python3
"""Takes the shop to zero trust with DiamondKube, and checks that every side of its diamond gets there.

It needs a cluster where make stack and make zero-trust have run.
"""
import json
import os
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer

import attack
import test
from attack import kubectl
from test import Wizard, check, scan_again, works

SYSTEM = ["istio-system", "kube-system", "kubearmor", "kyverno"]
ZERO = {**test.BLOCK, "network": "App", "mesh": "App", "system": SYSTEM}
WATCHER = {"daily": "08:00", "zone": "UTC"}  # no Slack or email: Prometheus passes everything on
LEVELS = ["nothing", "baseline", "intermediary", "zero trust"]
# Everything below works in every app of the shop, so a shell isn't needed.
ORDER = "import urllib.request; print(urllib.request.urlopen('http://checkout-api.payments', timeout=5).read().decode())"

# Istio's proxy accepts every connection first, and only then tries to make it. So this counts only
# if the other side really answers.
SEND = """import socket, ssl
to = socket.getaddrinfo('kubernetes.io', 443, socket.AF_INET, socket.SOCK_STREAM)[0][4]
print('found it', flush=True)
ssl.create_default_context().wrap_socket(socket.create_connection(to, 8), server_hostname='kubernetes.io').close()
print('connected')"""


def send_out():
    """Connects from checkout-api to the internet, where stolen orders would go. It sends nothing."""
    r = attack.in_app(["python", "-c", SEND])
    if "connected" in r.stdout:
        return "succeeded"
    if "found it" in r.stdout and any(e in r.stderr for e in ("TimeoutError", "ConnectionRefusedError", "ConnectionResetError", "SSLEOFError", "SSLZeroReturnError")):
        return "refused"
    return f"invalid: exit {r.returncode}: {r.stderr.strip()[-300:]}"


def outcome(r):
    if "order accepted" in r.stdout:
        return "succeeded"
    said = r.stderr.lower()
    if any(s in said for s in ("connection reset", "error getting response", "remotedisconnected", "closed connection", "server returned nothing")):
        return "refused by identity"
    if any(s in said for s in ("timed out", "can't connect", "connection refused")):
        return "refused by the network"
    return f"invalid: exit {r.returncode}: {r.stderr.strip()[-300:]}"


def from_worker():
    return outcome(kubectl("exec", "-n", "batch", "statefulset/legacy-worker", "--", "python", "-c", ORDER, check=False))


def impostor(attempt=lambda: None):
    """Starts a pod next to the storefront that wears its labels, but has another account. A network
    rule looks at labels, so it can't tell the two apart."""
    pod = {"apiVersion": "v1", "kind": "Pod", "metadata": {"name": "impostor", "namespace": "frontend", "labels": {"app": "storefront"}},
           "spec": {"automountServiceAccountToken": False, "terminationGracePeriodSeconds": 1,
                    "securityContext": {"runAsNonRoot": True, "runAsUser": 10001, "seccompProfile": {"type": "RuntimeDefault"}},
                    "containers": [{"name": "impostor", "image": f"{attack.REGISTRY}/shop/busybox:1.38.0", "command": ["sleep", "3600"],
                                    "securityContext": {"allowPrivilegeEscalation": False, "readOnlyRootFilesystem": True, "capabilities": {"drop": ["ALL"]}}}]}}
    kubectl("create", "-f", "-", stdin=json.dumps(pod))
    try:
        kubectl("wait", "-n", "frontend", "pod/impostor", "--for=condition=Ready", "--timeout=90s")
        got = ""
        for _ in range(10):  # a new pod needs a moment before others know its address
            got = outcome(kubectl("exec", "-n", "frontend", "impostor", "--", "wget", "-T", "5", "-q", "-O", "-", "http://checkout-api.payments", check=False))
            if got != "refused by the network":
                break
            time.sleep(2)
        return got
    finally:
        kubectl("delete", "pod", "-n", "frontend", "impostor")


def customer():
    """Opens the shop through its front door, from outside the cluster."""
    port = kubectl("get", "service", "-n", "door", "door-istio", "-o", "jsonpath={.spec.ports[?(@.port==80)].nodePort}").stdout
    try:
        with urllib.request.urlopen(f"http://{attack.REGISTRY.split(':')[0]}:{port}/", timeout=5) as r:
            return "succeeded" if r.status == 200 and "nginx" in r.read().decode() else f"HTTP {r.status}"
    except (OSError, urllib.error.URLError) as e:
        return repr(e)


class Team(BaseHTTPRequestHandler):
    """Stands in for your team. Alertmanager sends its messages here."""

    alerts = []

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.alerts += [a["annotations"].get("summary", "") for a in body["alerts"] if a["status"] == "firing"]
        self.send_response(200)
        self.end_headers()

    def log_message(self, *_):
        pass


def turn_on(w, what):
    """Previews the choices, checks that nothing would break, and turns them on."""
    for _ in range(6):
        p = w.post("plan", ZERO)[0]
        end = w.post("apply", {"choices": ZERO, "digest": p["digest"]})
        # DiamondKube refuses to act on an old preview. The scanner's jobs come and go, so that happens here.
        if "Preview again" not in end[-1].get("error", ""):
            break
        time.sleep(5)
    check(f"{what}: nothing would be blocked", p["blocked"] == 0 and p["reported"] == 0, json.dumps([r for r in p["results"] if r["findings"]], indent=1))
    still = {n["namespace"]: n.get("separateWhy") or n.get("denyWhy") for n in p["network"] if not (n["separate"] and n["deny"])}
    check(f"{what}: every namespace closes", not still, still)
    still = {m["namespace"]: m.get("encryptWhy") or m.get("limitWhy") for m in p["mesh"] if not (m["encrypt"] and m["limit"])}
    check(f"{what}: every namespace only accepts known callers", not still, still)
    check(f"{what}: it's on, and every app still works", end[-1].get("done") and "error" not in end[-1], end)
    return p


def show(diamond):
    print()
    for f in diamond["facets"]:
        print(f"      {f['title']}: {f.get('unknown') or LEVELS[f['level']]}")
        for x in f["facts"]:
            print(f"        {x['kind']}: {x['text']}")
    print()


SHOP = {"payments", "batch", "data-eng", "frontend"}


def main():
    for old in ("diamondkube.yaml",):
        if os.path.exists(old):
            sys.exit(f"{old} is from an earlier run. Move it away first.")
    for ns, w in (("payments", "deployment/checkout-api"), ("batch", "statefulset/legacy-worker"), ("frontend", "deployment/storefront")):
        kubectl("rollout", "status", "-n", ns, w, "--timeout=150s")
    team = HTTPServer((attack.REGISTRY.split(":")[0], 9999), Team)
    threading.Thread(target=team.serve_forever, daemon=True).start()

    print("# 1. Before: the mesh is there, but nothing is refused yet")
    results, _ = attack.run()
    stolen = results.pop("Steal the pod's credentials")
    check("there are no Kubernetes credentials left to steal", "no such file" in stolen.lower(), stolen)
    check("the other attacks inside the app work", set(results.values()) == {"succeeded"}, results)
    works("legacy-worker can place orders, though it never should", from_worker)
    works("so can an impostor that looks like the storefront", impostor)
    works("checkout-api can connect to the internet", send_out)
    works("customers get in through the front door", customer)

    print("# 2. DiamondKube turns everything on")
    with Wizard() as w:
        before = w.get("diamond")
        check("before, the shop isn't at zero trust", before["level"] < 3, before["level"])
        p = turn_on(w, "the shop")
        closed = {s["namespace"]: s.get("why", "") for s in p["system"]}
        check("it knows every part of the cluster's own namespaces", all(s["on"] for s in p["system"] if s["namespace"] in SYSTEM) and set(SYSTEM) <= set(closed), p["system"])
        shared = [m for m in p["mesh"] if m["shared"]]
        check("no two apps share an account", not shared, shared)
        modes = {r["name"]: {g["guard"]: g["mode"] for g in r.get("runtime", [])} for r in p["results"]}
        for app in ("checkout-api", "legacy-worker", "analytics-job", "storefront"):
            check(f"{app} is guarded fully, also against shells", len(modes[app]) == 4 and set(modes[app].values()) == {"Block"}, modes[app])
        w.post("save", {})

        # It gets a namespace of its own, which needs the same rules as the others.
        s = w.post("watcher", WATCHER)[0]
        for _ in range(30):  # its first check
            if s["running"]:
                break
            time.sleep(5)
            s = w.get("watcher")
        check("the watcher runs, and Prometheus passes on what it finds", s["running"] and s["prometheus"]["found"] and s["prometheus"]["routed"], s)
        kubectl("label", "namespace", "diamondkube", "istio.io/dataplane-mode=ambient")
        turn_on(w, "the watcher too")
        w.post("save", {})
        w.post("watcher", WATCHER)  # so that it compares with the newest setup

        outcomes = {x["rule"]: x["outcome"] for x in w.post("prove", {})[0]}
        # Kyverno's standard policies refuse some of them first.
        check("every unsafe pod is refused", set(outcomes.values()) <= {"blocked", "blocked-by-other"}, outcomes)
        net = w.post("prove-network", {})[0]
        check("its own test connections are refused", {x["outcome"] for x in net} <= {"blocked", "absent", "not-tested"} and any(x["outcome"] == "blocked" for x in net),
              [x for x in net if x["outcome"] not in ("blocked", "absent", "not-tested")])

        print("# 3. The diamond")
        # Prometheus needs time to read its new rules, and the scanner to look at the new images. Trivy
        # Operator doesn't repeat a scan that failed. So if only that is missing after a while, start it again,
        # once, as DiamondKube's documentation says.
        start, again = time.time(), False
        while True:
            after = w.get("diamond")
            missing = {f["title"] for f in after["facets"] if f["level"] < 3}
            if not missing or time.time() - start > (1200 if missing == {"Vulnerabilities"} else 500):
                break
            if missing == {"Vulnerabilities"} and not again and time.time() - start > 240:
                again = scan_again()
            time.sleep(5)
        show(after)
        for f in after["facets"]:
            check(f"{f['title']}: zero trust", f["level"] == 3, json.dumps(f.get("next") or f.get("unknown"), indent=1))

    print("# 4. The same attacks as before")
    results, blockers = attack.run()
    results.pop("Steal the pod's credentials")
    check("every attack inside the app is refused", set(results.values()) == {"refused"}, results)
    got = from_worker()
    check("legacy-worker can't place orders", got.startswith("refused"), got)
    got = impostor()
    check("the impostor gets past the network rule, but Istio sees that it has another account", got == "refused by identity", got)
    got = send_out()
    check("checkout-api can't connect to the internet", got == "refused", got)
    works("the storefront still reaches checkout-api", attack.from_storefront)
    works("customers still get in", customer)
    got = attack.replace_image()
    check("the replaced image is refused, and the real one isn't", got == "refused", got)

    print("# 5. Life goes on")
    for ns, x in (("kube-system", "deployment/coredns"), ("istio-system", "deployment/istiod"), ("kubearmor", "deployment/kubearmor-relay"), ("payments", "deployment/checkout-api"),
                  ("frontend", "deployment/storefront"), ("door", "deployment/door-istio")):
        kubectl("rollout", "restart", "-n", ns, x)
        kubectl("rollout", "status", "-n", ns, x, "--timeout=150s")
    works("after a restart of the name server, Istio, the shop and its door, customers get in", customer)
    works("and the storefront reaches checkout-api", attack.from_storefront)
    kubectl("create", "job", "-n", "data-eng", "--from=cronjob/analytics-job", "check")
    r = kubectl("wait", "-n", "data-eng", "--for=condition=complete", "job/check", "--timeout=90s", check=False)
    check("the analytics job still does its work", r.returncode == 0, r.stderr)
    kubectl("delete", "job", "-n", "data-eng", "check")
    for _ in range(60):  # Prometheus asks the watcher now and then
        attack.attack(*attack.ATTACKS[0][1:3])
        if any("Blocked in" in a for a in Team.alerts):
            break
        time.sleep(5)
    check("your team hears about a blocked attack, through Prometheus", any("Blocked in" in a and "checkout-api" in a for a in Team.alerts), Team.alerts)
    code, out = test.saved_check()
    check("the check says it's still protected", code == 0 and "Still protected" in out, out)

    print("# 6. The report for an auditor")
    r = subprocess.run(["bin/diamondkube", "report"], capture_output=True, text=True, timeout=300)
    check("DiamondKube writes it", r.returncode == 0, r.stdout + r.stderr)
    print(r.stdout)
    report = json.load(open("diamondkube-report.json"))
    tried = [a for a in report["attempts"] if a["namespace"] in SHOP]
    check("it really tried in each of the shop's namespaces", {a["namespace"] for a in tried} == SHOP and not any(a.get("untested") for a in tried), tried)
    check("the cluster refused every dangerous pod there", all(a["refused"] for a in tried), [a for a in tried if not a["refused"]])
    benchmark = next(s for s in report["standards"] if s["id"] == "cis")
    for x in benchmark["controls"]:
        print(f"      {x['id']:7}{x['status']:9}{x['asks']}")

    print(f"\n{test.failed} checks failed" if test.failed else "\nEvery check passed")
    return 1 if test.failed else 0


if __name__ == "__main__":
    sys.exit(main())
