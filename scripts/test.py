#!/usr/bin/env python3
"""Runs the whole story on a cluster that has the stack, and checks every claim in the README."""
import json
import os
import re
import subprocess
import sys
import time
import threading
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer

import attack
from attack import kubectl

BLOCK = {"profile": "Production", "strictness": "Enforce", "runtime": "Block", "network": "Deny", "auditNamespaces": [],
         "images": "Known", "exploited": "Now", "signedPlaces": [f"{attack.REGISTRY}/shop/"], "signKey": open("keys/cosign.pub").read()}
failed = 0


def check(name, ok, detail=""):
    global failed
    failed += not ok
    print(("ok    " if ok else "FAIL  ") + name + ("" if ok else f"\n      {detail}"), flush=True)


def shop(version):
    kubectl("apply", "-k", f"shop/{version}")
    for ns, w in (("payments", "deployment/checkout-api"), ("batch", "statefulset/legacy-worker"), ("frontend", "deployment/storefront")):
        kubectl("rollout", "status", "-n", ns, w, "--timeout=150s")


def scan_again():
    """Starts Trivy Operator again if no scan is running. It tries each app once, and forgets it if that fails."""
    if "scan-" in kubectl("get", "jobs", "-n", "trivy-system", "-o", "name").stdout:
        return False
    kubectl("rollout", "restart", "-n", "trivy-system", "deployment/trivy-operator")
    print("note  a scan got lost, so the scanner starts again and does what's missing")
    return True


class Wizard:
    """Uses the same local API as the wizard's own screens."""

    def __enter__(self):
        self.p = subprocess.Popen(["bin/diamondkube"], stdout=subprocess.PIPE, text=True)
        for line in self.p.stdout:
            if m := re.search(r"(http://\S+/)#(\S+)", line):
                self.url, self.token = m.groups()
                return self
        raise RuntimeError("the wizard didn't start")

    def __exit__(self, *_):
        self.p.terminate()
        self.p.wait()

    def post(self, path, body):
        r = urllib.request.Request(self.url + "api/" + path, json.dumps(body).encode(), {"X-DiamondKube-Token": self.token})
        try:
            with urllib.request.urlopen(r, timeout=330) as f:
                return [json.loads(line) for line in f]
        except urllib.error.HTTPError as e:
            raise RuntimeError(f"{path}: {e.read().decode()}") from None

    def get(self, path):
        r = urllib.request.Request(self.url + "api/" + path, headers={"X-DiamondKube-Token": self.token})
        with urllib.request.urlopen(r, timeout=330) as f:
            return json.load(f)

    def scanned(self):
        """Waits until the scanner has looked at every app, then returns what DiamondKube makes of it."""
        again = False
        for i in range(120):
            apps = {a["name"]: a for a in self.get("vulnerabilities")["apps"]}
            if all(a["scanned"] for a in apps.values()):
                break
            if i > 50 and not again:
                again = scan_again()
            time.sleep(3)
        return apps

    def reach(self):
        """What DiamondKube thinks that an attacker in each app could connect to: other apps, and the internet."""
        return {a["name"]: ({t["name"] for t in a["apps"]}, a["internet"]) for a in self.get("reach")}

    def plan(self):
        return self.post("plan", BLOCK)[0]


def saved_check(*args):
    """Runs the wizard's check against the file it saved."""
    r = subprocess.run(["bin/diamondkube", "check", *args], capture_output=True, text=True, timeout=300)
    return r.returncode, r.stdout + r.stderr


class Slack(BaseHTTPRequestHandler):
    """A stand-in for Slack on this computer. It answers like the real one."""

    messages = []

    def do_POST(self):
        self.messages.append(json.loads(self.rfile.read(int(self.headers["Content-Length"])))["text"])
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"ok")

    def log_message(self, *_):
        pass


def heard(what, seconds):
    """Waits for a message, then returns how many there are about it."""
    for _ in range(seconds):
        if any(what in m for m in Slack.messages):
            break
        time.sleep(1)
    return sum(what in m for m in Slack.messages)


def watch(policy):
    """Deletes a policy and opens shells while the watcher runs. Each must give one message."""
    slack = HTTPServer(("127.0.0.1", 0), Slack)
    threading.Thread(target=slack.serve_forever, daemon=True).start()
    env = {**os.environ, "DIAMONDKUBE_SLACK_WEBHOOK": f"http://127.0.0.1:{slack.server_port}/services/test"}
    if os.path.exists("bin/watch-notes.json"):
        os.remove("bin/watch-notes.json")
    w = subprocess.Popen(["bin/diamondkube", "watch", "-notes", "bin/watch-notes.json",
                          "-daily", time.strftime("%H:00", time.gmtime(time.time() + 12 * 3600))], env=env)  # no daily summary during the test
    try:
        check("the watcher says hello, and nothing about attacks from before", heard("DiamondKube now watches", 120) == 1 and len(Slack.messages) == 1, Slack.messages)
        for _ in range(5):
            attack.attack(*attack.ATTACKS[0][1:3])
        ok = heard("Blocked on", 60) == 1 and "Blocked on" in Slack.messages[1] and "checkout-api in payments: open a shell" in Slack.messages[1]
        check("five blocked shells give one message, and older attacks give none", ok, Slack.messages)
        print("\n" + Slack.messages[-1])
        kubectl("delete", "kubearmorpolicy", "-n", "payments", policy)
        check("a deleted policy gives one message", heard("stopped working", 150) == 1, Slack.messages)
        print("\n" + Slack.messages[-1])
        code, out = saved_check("-restore")
        check("putting it back gives one too", code == 0 and heard("Working again", 150) == 1, out + str(Slack.messages))
        check("and there are no other messages", len(Slack.messages) == 4, Slack.messages)
    finally:
        w.terminate()
        w.wait()
        slack.shutdown()


def shell_until(want):
    """KubeArmor needs a moment to notice a policy that came or went."""
    _, command, proof, _ = attack.ATTACKS[0]
    for _ in range(15):
        got = attack.attack(command, proof)
        if got == want:
            break
        time.sleep(2)
    return got


def works(name, attempt):
    """For connections that must work. A ready app can take a moment to be reachable by its service name."""
    for _ in range(10):
        if (result := attempt()) == "succeeded":
            break
        time.sleep(1)
    check(name, result == "succeeded", result)


def without_comments(path):
    return [line for line in open(path).read().splitlines() if not line.startswith("#")]


def main():
    for old in ("diamondkube.yaml", "diamondkube-fixes"):
        if os.path.exists(old):
            sys.exit(f"{old} is from an earlier run. Move it away first.")
    print("# 1. The weak shop, with no guards")
    shop("base")
    results, _ = attack.run()
    check("every attack works, so the later refusals mean something", set(results.values()) == {"succeeded"}, results)
    works("legacy-worker can place orders, though it never should", attack.from_worker)
    works("so can the storefront", attack.from_storefront)
    works("checkout-api can connect to the internet, where stolen data would go", attack.send_out)

    check("someone can replace the image behind a version the shop uses", attack.replace_image() == "succeeded")

    print("# 2. DiamondKube shows the problems, then sets up Kyverno and KubeArmor")
    with Wizard() as w:
        reach = w.reach()
        check("DiamondKube predicts the same as those real attacks: everything is open", "checkout-api" in reach["legacy-worker"][0]
              and "checkout-api" in reach["storefront"][0] and reach["checkout-api"][1] == "all", reach)
        apps = w.scanned()
        check("the scanner looks at every app, also at the image in the shop's own registry", all(a["scanned"] for a in apps.values()), apps)
        holes = {h["id"] for i in apps["storefront"]["images"] for h in i["holes"] or []}
        check("attackers know a way into the storefront, and only there", {"CVE-2023-44487", "CVE-2023-4863"} <= holes
              and [n for n, a in apps.items() if a["exploited"]] == ["storefront"], {n: a["exploited"] for n, a in apps.items()})
        check("it comes first, because customers can reach it", next(iter(apps)) == "storefront" and apps["storefront"]["outside"], list(apps))
        p = w.plan()
        weak = sorted(r["name"] for r in p["results"] if r["blocked"])
        check("the wizard finds the four weak apps", weak == ["analytics-job", "checkout-api", "legacy-worker", "storefront"], weak)
        details = [f.get("detail", "") for r in p["results"] if r["name"] == "checkout-api" for f in r["findings"]]
        check("it sees that nobody signed checkout-api", any("has no signature" in d for d in details), details)
        modes = {r["name"]: {g["guard"]: g["mode"] for g in r.get("runtime", [])} for r in p["results"]}
        check("it would guard checkout-api fully", set(modes["checkout-api"].values()) == {"Block"}, modes)
        check("legacy-worker and storefront keep their shell", {modes[a]["no-shell"] for a in ("legacy-worker", "storefront")} == {"Watch"}, modes)
        opened = {o["service"]: o["from"] for n in p["network"] for o in n["open"]}
        check("it keeps the storefront open to all, and checkout-api to the frontend only", opened == {"storefront": [], "checkout-api": ["frontend"]}, p["network"])

        check("every app namespace would close, and the system's own are left alone", {n["namespace"]: n["deny"] for n in p["network"] if n["namespace"] != "trivy-system"} ==
              {"batch": True, "data-eng": True, "default": True, "frontend": True, "payments": True}, p["network"])

        fixes = {f["name"]: f for f in w.post("fixes", BLOCK)[0]}
        left = {name: f["left"] for name, f in fixes.items()}
        check("the wizard's fixes leave only the signature and the node's files to a person",
              left == {"legacy-worker": [], "checkout-api": ["signed-images"], "analytics-job": ["no-host-files"], "storefront": []}, fixes)
        saved = w.post("save-fixes", {})[0]
        for name in ("checkout-api", "legacy-worker", "storefront"):
            wrote, ours = without_comments(f"{saved['path']}/{saved['files'][fixes[name]['file']]}"), without_comments(f"shop/fixed/{name}.yaml")
            check(f"it writes the same fix for {name} as the one in shop/fixed", wrote == ours, "\n".join(wrote))

        subprocess.run(["scripts/image.sh", "sign"], check=True)
        shop("fixed")
        apps = w.scanned()
        check("the scanner finds nothing like that in the newer storefront", not any(a["exploited"] for a in apps.values()), apps["storefront"])
        p = w.plan()
        check("after the fixes, nothing would be blocked", p["blocked"] == 0 and p["reported"] == 0, p["results"])
        end = w.post("apply", {"choices": BLOCK, "digest": p["digest"]})[-1]
        check("the wizard turns everything on", end.get("done") and "error" not in end, end)
        outcomes = [x["outcome"] for x in w.post("prove", {})[0]]
        check("all 10 unsafe pods are blocked", outcomes == ["blocked"] * 10, outcomes)
        inside = [x for x in w.post("prove-runtime", {})[0] if x["namespace"] != "trivy-system"]
        check("the wizard's own attacks inside the apps are blocked", {x["app"] for x in inside} == {"checkout-api", "legacy-worker", "storefront"}
              and {x["outcome"] for x in inside} <= {"blocked", "absent"}, inside)

        net = w.post("prove-network", {})[0]
        check("its own test connections are blocked", {x["outcome"] for x in net} <= {"blocked", "absent", "not-tested"}
              and any(x.get("app") == "checkout-api" and x["outcome"] == "blocked" for x in net), net)
        check("a namespace created just now starts closed", any(x["rule"] == "new" and x["outcome"] == "blocked" for x in net), net)

        saved = w.post("save", {})[0]
        check("the wizard saves the setup", saved["path"] == os.path.abspath("diamondkube.yaml") and os.path.exists("diamondkube.yaml"), saved)

    print("# 3. The same attacks as before, from outside the wizard")
    results, blockers = attack.run()
    for name, _, _, policy in attack.ATTACKS:
        check(f"{name}: refused", results[name] == "refused", results[name])
        check(f"  and KubeArmor reports {policy}", policy in blockers, blockers)
    check("the app still takes orders", attack.healthy())
    check("legacy-worker can't reach checkout-api any more", attack.from_worker() == "refused", attack.from_worker())
    works("the storefront still can", attack.from_storefront)
    out = attack.send_out()
    check("checkout-api can't connect to the internet any more", out == "refused", out)

    with Wizard() as w:
        reach = w.reach()
    check("DiamondKube predicts that too: only the storefront gets through, and nothing gets out", "checkout-api" not in reach["legacy-worker"][0]
          and "checkout-api" in reach["storefront"][0] and reach["checkout-api"][1] == "none", reach)

    image = attack.replace_image()
    check("the replaced image is refused, and the real one isn't", image == "refused", image)

    print("# 4. Everything together")
    r = kubectl("apply", "-k", "shop/base", check=False)
    for app in ("checkout-api", "legacy-worker", "analytics-job", "storefront"):
        refused = any(app in part and "diamondkube-" in part for part in r.stderr.split("Error from server"))
        check(f"the weak {app} is refused as soon as someone applies it", refused, r.stderr)
    weak = {"checkout-api", "legacy-worker", "analytics-job", "storefront"}
    with Wizard() as w:
        for _ in range(30):  # Kyverno writes its notes a moment later
            refused = {x["name"]: x for x in w.get("refused")}
            if weak <= set(refused):
                break
            time.sleep(2)
    check("DiamondKube can say why, and how to fix each one", weak <= set(refused)
          and all(refused[a]["by"] == "A rule of DiamondKube" and all(x["fix"] for x in refused[a]["reasons"]) for a in weak), refused)
    live = json.loads(kubectl("get", "-n", "payments", "deployment/checkout-api", "-o", "json").stdout)
    security = live["spec"]["template"]["spec"]["containers"][0]["securityContext"]
    check("the fixed checkout-api is still the one running", security.get("readOnlyRootFilesystem") is True, security)
    check("for the storefront, that's because of its old image", "diamondkube-no-exploited-images" in r.stderr, r.stderr)
    shop("fixed")
    kubectl("rollout", "restart", "-n", "payments", "deployment/checkout-api")
    shop("fixed")
    check("the fixed app restarts under all the rules", attack.healthy())
    pods = json.loads(kubectl("get", "pods", "-n", "payments", "-l", "app=checkout-api", "-o", "json").stdout)["items"]
    image = max(pods, key=lambda p: p["metadata"]["creationTimestamp"])["spec"]["containers"][0]["image"]
    check("its new pod is tied to the exact image that was checked", re.search(r"/shop/checkout-api:1\.0@sha256:[0-9a-f]{64}$", image), image)
    for _ in range(30):
        results, _ = attack.run()
        if set(results.values()) == {"refused"}:
            break
        time.sleep(2)
    check("and its new pods are guarded too", set(results.values()) == {"refused"}, results)
    # The restart made a new version of the app, so the scanner has to look at it again.
    # KubeArmor and the closed network must not get in its way.
    pod = json.loads(kubectl("get", "pods", "-n", "payments", "-l", "app=checkout-api", "--sort-by=.metadata.creationTimestamp", "-o", "json").stdout)["items"][-1]
    version = pod["metadata"]["labels"]["pod-template-hash"]
    for _ in range(100):
        reports = kubectl("get", "vulnerabilityreports", "-n", "payments", "-o", "name").stdout
        if version in reports:
            break
        time.sleep(3)
    check("under all these rules, the scanner still works", version in reports, f"{version} isn't in {reports}")
    kubectl("create", "job", "-n", "data-eng", "--from=cronjob/analytics-job", "check")
    r = kubectl("wait", "-n", "data-eng", "--for=condition=complete", "job/check", "--timeout=60s", check=False)
    log = kubectl("logs", "-n", "data-eng", "job/check", check=False).stdout
    check("the fixed analytics job still does its work", r.returncode == 0 and re.match(r"\d+\.\d+ ", log), r.stderr + log)
    kubectl("delete", "job", "-n", "data-eng", "check")

    print("# 5. A month later")
    code, out = saved_check()
    check("the check says it's still protected", code == 0 and "Still protected" in out and "TAKE NOTE" not in out, out)
    policy = attack.ATTACKS[0][3]
    kubectl("delete", "kubearmorpolicy", "-n", "payments", policy)
    got = shell_until("succeeded")
    check("someone deletes one policy, and the shell opens again", got == "succeeded", got)
    code, out = saved_check()
    print("\n" + out)
    check("the check notices, and names it", code == 1 and f"{policy} is missing" in out and "1 protection you chose" in out, out)
    code, out = saved_check("-restore")
    check("one command puts it back", code == 0 and f"Put back {policy}" in out and "Still protected" in out, out)
    got = shell_until("refused")
    check("and the shell is refused again", got == "refused", got)
    code, out = saved_check("-prove")
    check("every test attack is stopped again", code == 0 and re.search(r"(\d+) of \1 test attacks were stopped", out), out)

    print("# 6. The watcher, so that you don't have to look")
    watch(policy)

    print(f"\n{failed} checks failed" if failed else "\nEvery check passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
