#!/usr/bin/env python3
"""Attacks the running checkout-api, as someone who broke into it would.

Each attack must print its own proof to count as a success. It counts as refused only if the
system said "permission denied". Anything else is an invalid test, not a pass.
"""
import json
import subprocess
import sys
import time

NS, APP = "payments", "deployment/checkout-api"
DROP = "import shutil, subprocess; shutil.copy('/usr/bin/id', '/tmp/tool'); subprocess.run(['/tmp/tool'], check=True)"
HEALTH = "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8080', timeout=5).read().decode())"

# name, command, text that proves it worked, the KubeArmor policy that should stop it
ATTACKS = [
    ("Open a shell", ["/bin/sh", "-c", "echo shell-opened"], "shell-opened", "ironkube-no-shell-deployment-checkout-api"),
    ("Run the package manager", ["/usr/bin/apt-get", "--version"], "apt ", "ironkube-no-package-managers-deployment-checkout-api"),
    ("Drop a tool and run it", ["python", "-c", DROP], "uid=", "ironkube-no-dropped-tools-deployment-checkout-api"),
    ("Steal the pod's credentials", ["cat", "/var/run/secrets/kubernetes.io/serviceaccount/token"], "eyJ", "ironkube-no-credentials-deployment-checkout-api"),
]


def kubectl(*args, check=True):
    r = subprocess.run(["kubectl", *args], capture_output=True, text=True, timeout=180)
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
        print(f"{name:<30} {results[name]}{by}")
    print(f"{'The app still takes orders':<30} {'yes' if healthy() else 'NO'}")
    return 0 if all(r in ("succeeded", "refused") for r in results.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
