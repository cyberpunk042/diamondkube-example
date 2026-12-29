# diamondkube-example

[![CI](https://github.com/cyberpunk042/diamondkube-example/actions/workflows/ci.yml/badge.svg)](https://github.com/cyberpunk042/diamondkube-example/actions/workflows/ci.yml)

A small shop on Kubernetes, attacked and then protected step by step. It shows how six parts work together, and every claim on this page about blocking an attack is tested on a real cluster for each change.

## Who does what

| Tool | When it acts | What it does here |
|---|---|---|
| [Kyverno](https://kyverno.io) | Before an app starts | Refuses unsafe settings, and images that nobody you trust has signed |
| [KubeArmor](https://kubearmor.io) | While an app runs | Refuses unsafe actions inside the container |
| [Network policies](https://kubernetes.io/docs/concepts/services-networking/network-policies/) | When apps connect | Built into Kubernetes. Refuse every connection, in and out, except the few that the shop needs |
| [Trivy Operator](https://github.com/aquasecurity/trivy-operator) | Once an app runs | Lists the known vulnerabilities in each image |
| [DiamondKube](https://github.com/cyberpunk042/diamondkube) | When you set it up, whenever you check, and all the time if you start its watcher | Shows what would break, writes fixes for weak apps, creates all the policies, and proves they work. Says which vulnerabilities attackers are known to use, and refuses those images. Later, tells you if any of that protection is gone |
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

- Tick `10.43.0.50:5000/shop/`, the shop's own registry.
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

Wondering why? Open the wizard again with `make wizard`, click **Ask**, then **Why was it refused?** It names each rule and the fix. **What could an attacker reach?** shows that `legacy-worker` can't get to `checkout-api` any more, and that nothing from `checkout-api` can leave. The test compares those answers with the real attacks. If you like, a language model [on your own computer](https://github.com/cyberpunk042/diamondkube#ask) can explain it in other words.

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

Here the watcher runs on your computer. The wizard's last step can also [put it in the cluster](https://github.com/cyberpunk042/diamondkube#hear-about-it), and send email instead.

`make test` runs the whole story without the browser.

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

- The shop's registry has no password and no HTTPS, so the attack has something to break into. The signing key has no password either. Don't do this for real.
- A signature proves who built an image. It doesn't prove that the image is safe.
- The storefront isn't attacked through its two vulnerabilities. The test only shows that the scanner finds them, and that Kyverno refuses the image. Nor does the newer image have none at all: the scanner still lists others, but none that attackers are known to use.
- It is tested on a single k3s node on Ubuntu 24.04, where KubeArmor uses BPF LSM. Other setups may behave differently. Check yours with `make attack`.
- Kubernetes stays at 1.37.2, because newer 1.37 releases [break KubeArmor's AppArmor mode](https://github.com/kubernetes/kubernetes/issues/143312).
- `legacy-worker` and `storefront` keep their shell, because they start with one. `analytics-job` has no KubeArmor policy, because its pods have no labels. The wizard shows both.
- KubeArmor's policies list what is forbidden, so an attack that isn't listed can still work. For example, someone could still run Python code inside the app.
- `checkout-api` doesn't need Kubernetes credentials. A real app like this should also set `automountServiceAccountToken: false`. They stay here so the attack has something to steal.
- `make test` sends the watcher's messages to a stand-in for Slack on the same computer, not to the real one.
- KubeArmor's logs go to the relay's output so the test can read them. A real setup would send them to your log system.

## Clean up

This removes the cluster and everything in it:

```bash
/usr/local/bin/k3s-uninstall.sh
```

## License

[Apache 2.0](LICENSE). The tools it installs have their own licenses.
