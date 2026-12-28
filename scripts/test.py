#!/usr/bin/env python3
"""Runs the whole story on a cluster that has the stack, and checks every claim in the README."""
import json
import re
import subprocess
import sys
import time
import urllib.request

import attack
from attack import kubectl

BLOCK = {"profile": "Production", "strictness": "Enforce", "auditNamespaces": []}
failed = 0


def check(name, ok, detail=""):
    global failed
    failed += not ok
    print(("ok    " if ok else "FAIL  ") + name + ("" if ok else f"\n      {detail}"), flush=True)


def shop(version):
    kubectl("apply", "-k", f"shop/{version}")
    for ns, w in (("payments", "deployment/checkout-api"), ("batch", "statefulset/legacy-worker"), ("frontend", "deployment/storefront")):
        kubectl("rollout", "status", "-n", ns, w, "--timeout=150s")


class Wizard:
    """Uses the same local API as the wizard's own screens."""

    def __enter__(self):
        self.p = subprocess.Popen(["bin/ironkube-wizard"], stdout=subprocess.PIPE, text=True)
        for line in self.p.stdout:
            if m := re.search(r"(http://\S+/)#(\S+)", line):
                self.url, self.token = m.groups()
                return self
        raise RuntimeError("the wizard didn't start")

    def __exit__(self, *_):
        self.p.terminate()
        self.p.wait()

    def post(self, path, body):
        r = urllib.request.Request(self.url + "api/" + path, json.dumps(body).encode(), {"X-IronKube-Token": self.token})
        with urllib.request.urlopen(r, timeout=200) as f:
            return [json.loads(line) for line in f]

    def plan(self):
        return self.post("plan", BLOCK)[0]


def main():
    print("# 1. The weak shop, with no guards")
    shop("base")
    results, _ = attack.run()
    check("every attack works, so the later refusals mean something", set(results.values()) == {"succeeded"}, results)

    print("# 2. KubeArmor guards the running app")
    kubectl("apply", "-f", "runtime/")
    for _ in range(30):
        results, blockers = attack.run()
        if set(results.values()) == {"refused"}:
            break
        time.sleep(2)
    for name, _, _, policy in attack.ATTACKS:
        check(f"{name}: refused", results[name] == "refused", results[name])
        check(f"  and KubeArmor reports {policy}", policy in blockers, blockers)
    check("the app still takes orders", attack.healthy())

    print("# 3. IronKube-Wizard and Kyverno guard what may start")
    with Wizard() as w:
        p = w.plan()
        weak = sorted(r["name"] for r in p["results"] if r["blocked"])
        check("the wizard finds the three weak apps", weak == ["analytics-job", "checkout-api", "legacy-worker"], weak)
        shop("fixed")
        p = w.plan()
        check("after the fixes, nothing would be blocked", p["blocked"] == 0 and p["reported"] == 0, p["results"])
        end = w.post("apply", {"choices": BLOCK, "digest": p["digest"]})[-1]
        check("the wizard turns the rules on", end.get("done") and "error" not in end, end)
        outcomes = [x["outcome"] for x in w.post("prove", {})[0] if x.get("rule")]
        check("all 7 unsafe pods are blocked", outcomes == ["blocked"] * 7, outcomes)

    print("# 4. Everything together")
    r = kubectl("apply", "-k", "shop/base", check=False)
    for app in ("checkout-api", "legacy-worker", "analytics-job"):
        refused = any(app in part and "ironkube-" in part for part in r.stderr.split("Error from server"))
        check(f"the weak {app} is refused as soon as someone applies it", refused, r.stderr)
    live = json.loads(kubectl("get", "-n", "payments", "deployment/checkout-api", "-o", "json").stdout)
    security = live["spec"]["template"]["spec"]["containers"][0]["securityContext"]
    check("the fixed checkout-api is still the one running", security.get("readOnlyRootFilesystem") is True, security)
    shop("fixed")
    kubectl("rollout", "restart", "-n", "payments", "deployment/checkout-api")
    shop("fixed")
    check("the fixed app restarts under all the rules", attack.healthy())
    for _ in range(30):
        results, _ = attack.run()
        if set(results.values()) == {"refused"}:
            break
        time.sleep(2)
    check("and its new pods are guarded too", set(results.values()) == {"refused"}, results)
    kubectl("create", "job", "-n", "data-eng", "--from=cronjob/analytics-job", "check")
    r = kubectl("wait", "-n", "data-eng", "--for=condition=complete", "job/check", "--timeout=60s", check=False)
    log = kubectl("logs", "-n", "data-eng", "job/check", check=False).stdout
    check("the fixed analytics job still does its work", r.returncode == 0 and re.match(r"\d+\.\d+ ", log), r.stderr + log)
    kubectl("delete", "job", "-n", "data-eng", "check")

    print(f"\n{failed} checks failed" if failed else "\nEvery check passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
