# diamondkube-example

[![CI](https://github.com/cyberpunk042/diamondkube-example/actions/workflows/ci.yml/badge.svg)](https://github.com/cyberpunk042/diamondkube-example/actions/workflows/ci.yml)

A small shop on Kubernetes, attacked and then protected step by step. It shows how the parts below work together, and every claim on this page about blocking an attack is tested on a real cluster for each change.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/attacks-dark.svg">
  <img alt="Seven attacks on the shop, and who refuses each one. KubeArmor refuses a shell, the package manager, a dropped tool and reading credentials. Network rules refuse the old worker, and data sent to the internet. Kyverno refuses a replaced image." src="docs/attacks-light.svg">
</picture>

**Two stories, on a machine you can throw away:**

1. **[Try it](#try-it).** Attack the shop, protect it, and attack it again. All seven attacks go from working to refused.
2. **[Zero trust](#zero-trust).** The strictest level on all eight sides, with nothing trusted by default.

[Every file, explained](docs/files.md) says what each part of this repository is for, and [the pipeline](docs/pipeline.md) how all of it is tested.

New to DiamondKube? [Its demo](https://cyberpunk042.github.io/diamondkube/) runs in your browser, with a pretend cluster. [Its walkthrough](https://github.com/cyberpunk042/diamondkube/blob/main/docs/walkthrough.md) shows every screen.

## Who does what

| Tool | When it acts | What it does here |
|---|---|---|
| [Kyverno](https://kyverno.io) | Before an app starts | Refuses unsafe settings, and images that nobody you trust has signed |
| [KubeArmor](https://kubearmor.io) | While an app runs | Refuses unsafe actions inside the container |
| [Network policies](https://kubernetes.io/docs/concepts/services-networking/network-policies/) | When apps connect | Built into Kubernetes. Refuse every connection, in and out, except the few that the shop needs |
| [Trivy Operator](https://github.com/aquasecurity/trivy-operator) | Once an app runs | Lists the known vulnerabilities in each image |
| [DiamondKube](https://github.com/cyberpunk042/diamondkube) | When you set it up, whenever you check, and all the time if you start its watcher | Shows what would break, writes fixes for weak apps, creates all the policies, and proves they work. Says which vulnerabilities attackers are known to use, and refuses those images. Later, tells you if any of that protection is gone |
| [Istio](https://istio.io) and [Prometheus](https://prometheus.io) | At the last level | Istio gives each app an identity that others can check. Prometheus tells your team about attacks, and also if the watcher itself stops |
| [Nirmata agent](https://github.com/nirmata/kyverno-charts/tree/main/charts/nirmata-agent) | After a problem is found | Optional. Can open pull requests that fix problems |

Neither Kyverno nor KubeArmor is enough alone. Kyverno can't see what happens inside a running container. KubeArmor doesn't check how an app is configured, or who built it. And neither stops one app from connecting to another here.

```mermaid
flowchart LR
  you([You]) --> wizard[DiamondKube]
  wizard -- creates policies --> kyverno
  wizard -- creates policies --> armor
  wizard -- creates policies --> net
  deploy([A new app version]) --> kyverno{Kyverno}
  kyverno -- unsafe settings, or no signature --> no1[Refused]
  kyverno -- safe --> app[Running app]
  attacker([Someone inside the app]) --> armor{KubeArmor}
  armor -- unsafe action --> no2[Refused]
  app --- armor
  other([Another app, taken over]) --> net{Network policies}
  net -- not its business --> no3[Refused]
  net -- storefront --> app
```

## Try it

You need a Linux machine you can throw away, with `sudo`, `make`, `curl`, `kubectl`, Helm, Python 3 and Go 1.27.5 or later.

**1. Start a cluster, the stack and the weak shop.** If `make cluster` tells you to set `KUBECONFIG`, do that before going on.

```bash
make cluster
```

```bash
make stack shop
```

**2. Attack it.** Once the shop is running, all seven attacks succeed.

```bash
make attack
```

**3. Open the wizard.** Choose **Production**, **Block now**, **Block**, **Deny by default**, **Only known places** and **Refuse at once**. Then:

- Tick `10.99.0.50:5000/shop/`, the shop's own registry.
- Paste the key from `keys/cosign.pub`. `make stack` made it for you.

The preview shows four weak apps, what each app would no longer be able to do while it runs, and the few connections that stay open. Don't turn it on yet.

```bash
make wizard
```

DiamondKube opens with your diamond: eight sides of the shop's protection, and what to do first. Click **Open the wizard**, and in step 4, click **Write the fixes**. The wizard looks inside the running apps, and writes a patch for each one:

- **`checkout-api`** and **`legacy-worker`:** it saw that they only write to `/tmp`, so it makes everything else read-only. Its patches are the ones in [`shop/fixed`](shop/fixed).
- **`storefront`:** its settings are fine, but its image is old. The scanner finds a long list of vulnerabilities in the shop, and DiamondKube shows the two that matter first: attackers are known to use them, and customers can reach this app. The patch takes the smallest step to a newer image.
- **`analytics-job`:** it does most of the work, but leaves one thing to you. It can't know why the job uses the node's files.

**4. In a second terminal, apply the fixes.** This uses the wizard's three patches and one that we finished by hand. It also signs the image of `checkout-api`. Click **Test my apps again**, or go back a step and preview again: no app would be blocked. Now turn it on. The wizard watches the shop for 40 seconds, and puts everything back if an app breaks. Then run all three sets of test attacks. In the last step, click **Save my setup**.

```bash
make fix
```

**5. Attack again.** All seven attacks are refused. The app still takes orders, and the storefront can still reach it.

```bash
make attack
```

**6. Try to bring the weak version back.** Kyverno refuses all four apps, also the storefront with its old image.

```bash
make shop
```

Wondering why? Open the wizard again with `make wizard`, click **Ask**, then **Why was it refused?** It names each rule and the fix. **What could an attacker reach?** shows that `legacy-worker` can't get to `checkout-api` any more, and that nothing from `checkout-api` can leave. The test compares those answers with the real attacks. If you like, a language model [on your own computer](https://github.com/cyberpunk042/diamondkube/blob/main/docs/ask.md) can explain it in other words.

**7. Now a month passes.** Someone urgently needs a shell in `checkout-api`, deletes the policy that refuses it, and forgets to put it back. Nothing breaks and nobody is told. But the first attack works again:

```bash
kubectl delete kubearmorpolicy -n payments diamondkube-no-shell-deployment-checkout-api
```

```bash
make attack
```

**8. Check, and put it back.** The check compares the cluster with the setup you saved in step 4, and names the missing guard. It only reads, so you can run it every night. `make` calls it an error, because the check fails when protection is missing.

```bash
make check
```

```bash
make restore
```

`make attack` shows seven refused attacks again.

**9. Let it tell you by itself.** Step 8 only helps if someone runs the check. The watcher runs it every minute, and also reports blocked attacks. It needs the address of a [Slack webhook](https://docs.slack.dev/messaging/sending-messages-using-incoming-webhooks):

```bash
read -rsp 'Slack webhook address: ' DIAMONDKUBE_SLACK_WEBHOOK && export DIAMONDKUBE_SLACK_WEBHOOK
```

```bash
make watch
```

Leave it running. In another terminal, run `make attack`, then delete the policy from step 7 again. You get one message about the blocked attacks and one about the missing policy, not one for each try. After `make restore`, you hear that it works again.

Here the watcher runs on your computer. The wizard's last step can also [put it in the cluster](https://github.com/cyberpunk042/diamondkube/blob/main/docs/watching.md#hear-about-it), and send email instead.

`make test` runs the whole story without the browser.

## Zero trust

The story above closes the big holes. The last level trusts nothing by default, on all eight sides of the diamond. It needs more from the shop too, so it's a second stage. Use a fresh machine, and do this right after `make cluster`:

```bash
make stack zero-trust
```

```bash
make test-zero
```

The test turns everything on through DiamondKube, prints the diamond, and fails if any side is below zero trust:

| Side | What makes it zero trust here |
|---|---|
| Starting apps | Kyverno's own Restricted policies block, and no app can change its files |
| Images | Every image of the shop is signed, also the ones that others made. Nothing else can start |
| Vulnerabilities | Every image is scanned, and one that attackers know how to break into can't start |
| Running apps | No shell, package manager, stolen credential or dropped tool, in every app of the shop |
| Network | Each app has a rule of its own. The cluster's own namespaces are closed too |
| Service identity | Each app only accepts the apps that need it, by their own identity |
| Permissions and secrets | No app has Kubernetes credentials that it doesn't need. Secrets are encrypted before they're stored |
| Watching | The watcher runs in the cluster. Prometheus notices if it stops, and tells your team |

**What the shop had to change** is in [`shop/zero`](shop/zero), written by hand:

- **No shells.** `legacy-worker` was a shell script, so it became [a small program](shop/legacy-worker/app.py). The storefront's image starts with a script, so it now starts nginx directly.
- **Its own copies.** nginx and BusyBox come from the shop's own registry, where your key signs them.
- **One account for each app.** Without that, Istio can't tell two apps apart.
- **One front door.** Customers have no identity that Istio could check, so only [a gateway](shop/door.yaml) accepts them. The storefront behind it isn't open to the outside any more.

**One attack only fails here.** An impostor starts in the storefront's namespace, with the storefront's labels. The network rule lets it through, because it looks at labels. Istio looks at the account, which is another one, and refuses it. The test checks that it really was Istio.

At the end, the test restarts the name server, Istio, KubeArmor's relay, the gateway and the shop, all under the closed rules. Customers must still get in.

**This is what the test printed** in [CI on 29 December 2026](https://github.com/cyberpunk042/diamondkube-example/actions/workflows/ci.yml), once everything was on:

```text
ok    Starting apps: zero trust
ok    Images: zero trust
ok    Vulnerabilities: zero trust
ok    Running apps: zero trust
ok    Network: zero trust
ok    Service identity: zero trust
ok    Permissions and secrets: zero trust
ok    Watching: zero trust
# 4. The same attacks as before
ok    every attack inside the app is refused
ok    legacy-worker can't place orders
ok    the impostor gets past the network rule, but Istio sees that it has another account
ok    checkout-api can't connect to the internet
ok    the storefront still reaches checkout-api
ok    customers still get in
ok    the replaced image is refused, and the real one isn't
# 5. Life goes on
ok    after a restart of the name server, Istio, the shop and its door, customers get in
ok    and the storefront reaches checkout-api
ok    the analytics job still does its work
ok    your team hears about a blocked attack, through Prometheus
ok    the check says it's still protected
```

<details>
<summary>What DiamondKube saw on each side, also what it had to accept</summary>

```text
Starting apps: zero trust
  good: Kyverno's standard Restricted policies block.
  info: Istio can't follow the standard, so it has exceptions for exactly what it needs. The wizard's rules hold for everything else in istio-system.
  good: Kubernetes' own check blocks in 1 of 9 namespaces.
  info: The wizard's rules are on (11). They don't cover the whole standard set.
  good: Apps can't change their own files.
Images: zero trust
  good: Every app uses a fixed image version today.
  good: New apps can't use an image without a fixed version.
  good: Images from unknown places are refused.
  good: Images from 10.99.0.50:5000/shop/ need your signature.
  info: The images of these tools are their makers' work, and don't carry your signature: DiamondKube, Istio, Istio's control plane and 3 more.
  good: Every image of your own apps needs your signature.
Vulnerabilities: zero trust
  good: Trivy Operator scans this cluster.
  good: None of the scanned apps has a vulnerability that's known to be exploited.
  info: It also found 44 serious ones with a fix, and 650 other vulnerabilities. Those can wait for your next update.
  info: Compared with the US government's list of exploited vulnerabilities from 28 December 2026.
  good: Every app is scanned.
  good: The watcher tells you when one that's being exploited turns up.
  good: Images with one of those can't start.
Running apps: zero trust
  good: KubeArmor is running.
  info: These tools keep something that they need themselves, such as their credentials or a shell: DiamondKube, Istio, Istio's control plane and 3 more.
  good: Shells, package managers, stolen credentials and dropped tools are blocked in every app of yours.
Network: zero trust
  good: Every namespace with apps refuses incoming connections by default.
  good: Every namespace with apps refuses outgoing connections by default.
  info: These may connect outside the cluster, because you or a tool's settings said so: diamondkube, monitoring and trivy-system.
  good: New namespaces get network rules by themselves.
  info: Not every cluster follows network rules. The wizard's last test tries real connections.
  info: The parts of these tools may connect to each other: diamondkube, door, monitoring and 1 more. Their settings don't show how.
  good: Each app has a rule of its own, with only the connections it needs.
  info: These parts of the cluster use their node's network, where no network rule applies: kubearmor-bpf-containerd-2c350.
  good: The cluster's own namespaces deny by default too: istio-system, kube-system, kubearmor and 1 more.
Service identity: zero trust
  good: Istio is installed.
  good: Every namespace with apps is in the mesh.
  good: Calls must be encrypted.
  info: Visitors come in through a gateway, which nobody can ask for an identity: door-istio in door.
  good: Calls are denied unless a rule allows them.
  good: Each app only accepts the apps that need it, by their own identity.
Permissions and secrets: zero trust
  good: No app is cluster admin.
  good: Of your own apps, only those that were given a permission have Kubernetes credentials.
  info: These tools have the permissions that their makers chose: DiamondKube, Istio, Istio's control plane and 2 more.
  good: None of your own apps has permissions in Kubernetes.
  good: Secrets are encrypted before Kubernetes stores them.
Watching: zero trust
  good: You have a saved setup. Run diamondkube check to compare your cluster with it.
  info: Found Prometheus, Alertmanager.
  good: The watcher checks every minute, and tells you through Prometheus.
  good: If the watcher stops, Prometheus tells you.
```

</details>

### For an auditor

```bash
make report
```

This writes [a report](https://github.com/cyberpunk042/diamondkube/blob/main/docs/reports.md) as a web page and as data. It asks the cluster to accept dangerous pods in each of the shop's namespaces, and links every side of the diamond to a standard, with what was really tested. `make test-zero` does the same at the end. The files stay out of Git, because they say where a cluster is weak.

## The weak apps and their fixes

| App | Problem | Fix |
|---|---|---|
| `checkout-api` | Can change its own files | [Read-only files, plus one writable folder](shop/fixed/checkout-api.yaml), written by the wizard |
| | Nobody signed its image | [Signed with your own key](scripts/image.sh) |
| `legacy-worker` | Runs as root | [Runs as an ordinary user](shop/fixed/legacy-worker.yaml), written by the wizard |
| `analytics-job` | Uses the node's network and files, and an image with no fixed version | [It never needed them](shop/fixed/analytics-job.yaml), finished by hand |
| `storefront` | Its image has two vulnerabilities that attackers use: [CVE-2023-44487](https://nvd.nist.gov/vuln/detail/CVE-2023-44487) and [CVE-2023-4863](https://nvd.nist.gov/vuln/detail/CVE-2023-4863) | [A newer image](shop/fixed/storefront.yaml), written by the wizard |

## The live attacks

| Attack on `checkout-api` | Policy that stops it |
|---|---|
| Open a shell | `diamondkube-no-shell-…` |
| Run the package manager | `diamondkube-no-package-managers-…` |
| Drop a tool and run it | `diamondkube-no-dropped-tools-…` |
| Steal the pod's Kubernetes credentials | `diamondkube-no-credentials-…` |
| Place orders from `legacy-worker`, which has no business there | `diamondkube-same-namespace-only`, a network policy |
| Send its data to the internet | `diamondkube-deny-all`, a network policy |
| Replace the image behind the version it uses, then start it | `diamondkube-signed-images`, a Kyverno policy |

Each attack must work before the guards are on. Otherwise, a later refusal would prove nothing. These attacks don't use the wizard, so they check its work independently. The test also checks that KubeArmor's own alert names the right policy. For the fifth, it checks that the storefront still gets through. For the sixth, `checkout-api` must still be able to look up names. The test only opens a connection to `kubernetes.io`, and sends nothing.

**About the last attack:** an image version such as `1.0` is only a label. Anyone who can write to the registry can move it to another image, and the next pod that starts would run that one. With the guards on, the new image has no valid signature, so it can't start. The real image must be accepted first, or the test doesn't count.

## The Nirmata agent (optional)

```bash
make nirmata
```

This only starts the agent. It has nothing to do until you give it access to a Git repository. To fix security problems it also needs an AI model with your own key. Without one, it can only adjust CPU and memory. The tests here check that it starts and keeps running. **They don't test its pull requests.**

## Limits

- The shop's registry has no password and no HTTPS, so the attack has something to break into. It runs on the same machine, at an address that only this machine has. The signing key has no password either. Don't do this for real.
- A signature proves who built an image. It doesn't prove that the image is safe.
- The storefront isn't attacked through its two vulnerabilities. The test only shows that the scanner finds them, and that Kyverno refuses the image. Nor does the newer image have none at all: the scanner still lists others, but none that attackers are known to use.
- It is tested on a single k3s node on Ubuntu 24.04, where KubeArmor uses BPF LSM. Other setups may behave differently. Check yours with `make attack`.
- Kubernetes stays at 1.37.2, because newer 1.37 releases [break KubeArmor's AppArmor mode](https://github.com/kubernetes/kubernetes/issues/143312).
- In the first story, `legacy-worker` and `storefront` keep their shell, because they start with one. `analytics-job` has no KubeArmor policy, because its pods have no labels. The wizard shows both, and the [last level](#zero-trust) solves both.
- KubeArmor's policies list what is forbidden, so an attack that isn't listed can still work. For example, someone could still run Python code inside the app.
- `checkout-api` doesn't need Kubernetes credentials. A real app like this should also set `automountServiceAccountToken: false`. They stay in the first story so the attack has something to steal.
- `make test` sends the watcher's messages to a stand-in for Slack on the same computer, not to the real one.
- **Zero trust doesn't mean unbreakable.** It means that nothing is trusted just because of where it is. The kernel, Kubernetes itself, the tools above and your signing key are still trusted.
- Some parts work on the node itself, where no network rule applies, such as KubeArmor and parts of Istio. Prometheus and the scanner may still connect to the outside. DiamondKube names them.
- The front door uses plain HTTP. A real one needs a certificate.
- `make test-zero` stands in for your team: Alertmanager sends its messages to the test.
- KubeArmor's logs go to the relay's output so the test can read them. A real setup would send them to your log system.

## Clean up

This removes the cluster and everything in it, and stops the registry:

```bash
/usr/local/bin/k3s-uninstall.sh
```

```bash
sudo systemctl stop diamondkube-registry && sudo ip address delete 10.99.0.50/32 dev lo
```

## License

[Apache 2.0](LICENSE). The tools it installs have their own licenses.
