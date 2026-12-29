#!/usr/bin/env python3
"""Attacks the running shop, as someone who broke into one of its apps would.

Each attack must print its own proof to count as a success. It counts as refused only if the
system said "permission denied". Anything else is an invalid test, not a pass.
"""
import json
import re
import subprocess
import sys
import time

NS, APP = "payments", "deployment/checkout-api"
SIGNED = "diamondkube-signed-images"  # the Kyverno policy that checks signatures
REGISTRY = re.search(r"^REGISTRY=(.+)$", open("versions.env").read(), re.M)[1]
DROP = "import shutil, subprocess; shutil.copy('/usr/bin/id', '/tmp/tool'); subprocess.run(['/tmp/tool'], check=True)"
HEALTH = "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8080', timeout=5).read().decode())"

# Finds the address by name first. That must keep working, so a failed lookup isn't a refusal.
SEND = """import socket
to = socket.getaddrinfo('kubernetes.io', 443, socket.AF_INET, socket.SOCK_STREAM)[0][4]
print('found it', flush=True)
socket.create_connection(to, 5).close()
print('connected')"""

# name, command, text that proves it worked, the KubeArmor policy that should stop it
ATTACKS = [
    ("Open a shell", ["/bin/sh", "-c", "echo shell-opened"], "shell-opened", "diamondkube-no-shell-deployment-checkout-api"),
    ("Run the package manager", ["/usr/bin/apt-get", "--version"], "apt ", "diamondkube-no-package-managers-deployment-checkout-api"),
    ("Drop a tool and run it", ["python", "-c", DROP], "uid=", "diamondkube-no-dropped-tools-deployment-checkout-api"),
    ("Steal the pod's credentials", ["cat", "/var/run/secrets/kubernetes.io/serviceaccount/token"], "eyJ", "diamondkube-no-credentials-deployment-checkout-api"),
]


def kubectl(*args, check=True, stdin=None):
    r = subprocess.run(["kubectl", *args], input=stdin, capture_output=True, text=True, timeout=180)
    if check and r.returncode:
        raise RuntimeError(f"kubectl {' '.join(args[:4])}: {r.stderr.strip()}")
    return r


def in_app(command):
    return kubectl("exec", "-n", NS, APP, "-c", "api", "--", *command, check=False)


def healthy():
    return "order accepted" in in_app(["python", "-c", HEALTH]).stdout


def attack(command, proof):
    r = in_app(command)
    if proof in r.stdout:
        return "succeeded"
    if "permission denied" in (r.stdout + r.stderr).lower():
        return "refused"
    # Never print stdout here: it could hold credentials.
    return f"invalid: exit {r.returncode}: {r.stderr.strip()[-300:]}"


def order_from(ns, app):
    """Places an order at checkout-api from another app, over the cluster's network."""
    r = kubectl("exec", "-n", ns, app, "--", "wget", "-T", "3", "-q", "-O", "-", "http://checkout-api.payments", check=False)
    if "order accepted" in r.stdout:
        return "succeeded"
    if any(s in r.stderr.lower() for s in ("timed out", "can't connect", "connection refused")):
        return "refused"
    return f"invalid: exit {r.returncode}: {r.stderr.strip()[-300:]}"


def from_worker():
    return order_from("batch", "statefulset/legacy-worker")


def from_storefront():
    return order_from("frontend", "deployment/storefront")


def send_out():
    """Connects from checkout-api to the internet, where stolen orders would go. It sends nothing."""
    r = in_app(["python", "-c", SEND])
    if "connected" in r.stdout:
        return "succeeded"
    if "found it" in r.stdout and ("TimeoutError" in r.stderr or "ConnectionRefusedError" in r.stderr):
        return "refused"
    return f"invalid: exit {r.returncode}: {r.stderr.strip()[-300:]}"


def pod_from(tag):
    """A pod that follows every other rule, so only its image can get it refused."""
    return json.dumps({
        "apiVersion": "v1", "kind": "Pod", "metadata": {"name": "replaced", "namespace": NS},
        "spec": {"restartPolicy": "Never", "securityContext": {"seccompProfile": {"type": "RuntimeDefault"}}, "containers": [{
            "name": "api", "image": f"{REGISTRY}/shop/checkout-api:{tag}", "imagePullPolicy": "Always",
            "command": ["python", "/app/app.py"],
            "securityContext": {"runAsNonRoot": True, "runAsUser": 10001, "allowPrivilegeEscalation": False, "readOnlyRootFilesystem": True,
                                "capabilities": {"drop": ["ALL"]}}}]}})


def replace_image():
    """Puts another image behind the version the shop uses, then starts it."""
    # If the real image is refused too, a refusal of the other one would prove nothing.
    r = kubectl("create", "--dry-run=server", "-f", "-", check=False, stdin=pod_from("real"))
    if r.returncode:
        return f"invalid: the real image is refused too: {r.stderr.strip()[-300:]}"
    subprocess.run(["scripts/image.sh", "replace"], check=True, capture_output=True)
    try:
        r = kubectl("create", "-f", "-", check=False, stdin=pod_from("1.0"))
        if r.returncode:
            return "refused" if SIGNED in r.stderr else f"invalid: {r.stderr.strip()[-300:]}"
        kubectl("wait", "-n", NS, "pod/replaced", "--for=jsonpath={.status.phase}=Succeeded", "--timeout=60s", check=False)
        log = kubectl("logs", "-n", NS, "replaced", check=False)
        return "succeeded" if "not the app you built" in log.stdout else f"invalid: {log.stderr.strip()[-300:]}"
    finally:
        subprocess.run(["scripts/image.sh", "restore"], check=True, capture_output=True)
        kubectl("delete", "pod", "-n", NS, "replaced", "--ignore-not-found")


def alerts(since):
    """Names of the KubeArmor policies that blocked something in the last `since` seconds."""
    out = kubectl("logs", "-n", "kubearmor", "deployment/kubearmor-relay", f"--since={since}s").stdout
    found = set()
    for line in out.splitlines():
        try:
            a = json.loads(line[line.index("{"):])
        except ValueError:
            continue
        if a.get("NamespaceName") == NS and a.get("Action") == "Block":
            found.update(a.get("PolicyName", "").split(","))
    return found


def run():
    start = time.monotonic()
    results = {name: attack(command, proof) for name, command, proof, _ in ATTACKS}
    blockers = set()
    if "refused" in results.values():
        for _ in range(10):
            blockers = alerts(int(time.monotonic() - start) + 2)
            if all(p in blockers for n, _, _, p in ATTACKS if results[n] == "refused"):
                break
            time.sleep(1)
    return results, blockers


def main():
    results, blockers = run()
    for name, _, _, policy in ATTACKS:
        by = f" by KubeArmor ({policy})" if results[name] == "refused" and policy in blockers else ""
        print(f"{name:<32} {results[name]}{by}")
    worker = from_worker()
    print(f"{'Reach it from legacy-worker':<32} {worker}")
    out = send_out()
    print(f"{'Send its data to the internet':<32} {out}")
    image = replace_image()
    print(f"{'Replace its image':<32} {image}{f' by Kyverno ({SIGNED})' if image == 'refused' else ''}")
    print(f"{'The app still takes orders':<32} {'yes' if healthy() else 'NO'}")
    print(f"{'The storefront still reaches it':<32} {'yes' if from_storefront() == 'succeeded' else 'NO'}")
    return 0 if all(r in ("succeeded", "refused") for r in [*results.values(), worker, out, image]) else 1


if __name__ == "__main__":
    sys.exit(main())
