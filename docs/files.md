[diamondkube-example](../README.md) › Every file, explained

# Every file, explained

This repository is a small shop, the tools that protect it, and scripts that attack it. This page says what each file is for. [The front page](../README.md) tells the story itself.

- [The shop](#the-shop): three versions, from weak to zero trust
- [The tools](#the-tools): how they're installed, and with which settings
- [The attacks and the tests](#the-attacks-and-the-tests)
- [The rest](#the-rest)

```mermaid
flowchart LR
  B[shop/base<br>weak] -->|make fix| F[shop/fixed<br>small patches] -->|make zero-trust| Z[shop/zero<br>trusts nothing]
  A[scripts/attack.py] -.->|before and after| B
  A -.-> F
```

## The shop

It has four apps. Each version is a Kustomize folder that builds on the one before. So a patch shows *exactly* what changed, and nothing else.

| App | What it does | Weak because |
|---|---|---|
| `storefront` | Customers see this one. It calls `checkout-api` | Its image has two holes that attackers use |
| `checkout-api` | Takes orders | It can change its own files, and nobody signed its image |
| `legacy-worker` | An old worker in the background | It runs as root |
| `analytics-job` | Runs every night | It uses the node's network and files, and an image without a fixed version |

### shop/base: as many teams first write it

| File | What it is |
|---|---|
| [`kustomization.yaml`](../shop/base/kustomization.yaml) | Lists the files of this folder |
| [`namespaces.yaml`](../shop/base/namespaces.yaml) | A namespace for each team: `payments`, `batch`, `data-eng` and `frontend` |
| [`checkout-api.yaml`](../shop/base/checkout-api.yaml) | The app and its service. It always pulls its image again. Otherwise the node would keep an attacker's copy even after the real one is back |
| [`legacy-worker.yaml`](../shop/base/legacy-worker.yaml) | A StatefulSet whose program is one line for a shell. That's why shells can't be refused for it yet |
| [`analytics-job.yaml`](../shop/base/analytics-job.yaml) | A CronJob that reads the node's load from the node's own files |
| [`storefront.yaml`](../shop/base/storefront.yaml) | Two copies of nginx, and a service that's open to customers. Its settings are fine. Only its image is old, which no rule about settings can see |

### shop/fixed: one small patch for each app

DiamondKube wrote three of the four.

| File | What it changes |
|---|---|
| [`kustomization.yaml`](../shop/fixed/kustomization.yaml) | Puts the patches on top of `shop/base` |
| [`checkout-api.yaml`](../shop/fixed/checkout-api.yaml) | The app's files become read-only. It gets the one folder that it was seen writing to |
| [`legacy-worker.yaml`](../shop/fixed/legacy-worker.yaml) | It runs as an ordinary user, with the one folder that it writes to |
| [`storefront.yaml`](../shop/fixed/storefront.yaml) | The smallest step to an image that was built after the holes became known |
| [`analytics-job.yaml`](../shop/fixed/analytics-job.yaml) | Written by hand. A program can't know why an app uses the node's files. This one never needed them: a container already sees the load in `/proc/loadavg` |

### shop/zero: the last level

Written by hand, because these are decisions about the apps themselves.

| File | What it changes |
|---|---|
| [`kustomization.yaml`](../shop/zero/kustomization.yaml) | Puts these patches on top of `shop/fixed`, and says in a few lines what makes this level different |
| [`accounts.yaml`](../shop/zero/accounts.yaml) | An account for each app. Without that, Istio couldn't tell them apart. None gets credentials for Kubernetes, because none uses it |
| [`checkout-api.yaml`](../shop/zero/checkout-api.yaml) | Its own account, and no powers of root left |
| [`legacy-worker.yaml`](../shop/zero/legacy-worker.yaml) | A small Python program replaces the shell script, so shells can be refused here too |
| [`storefront.yaml`](../shop/zero/storefront.yaml) | It starts nginx directly, because the image would first run a shell script. Customers no longer reach it from outside, only through the gateway |
| [`analytics-job.yaml`](../shop/zero/analytics-job.yaml) | Its pods get a label. KubeArmor and network rules can only find a pod by its labels |

### Around the apps

| File | What it is |
|---|---|
| [`shop/door.yaml`](../shop/door.yaml) | The front door: a gateway of Istio in a namespace of its own. Customers have no identity in the mesh, so this is the only place that accepts them |
| [`shop/checkout-api/app.py`](../shop/checkout-api/app.py) | The program of `checkout-api`. It answers "order accepted", and writes one file. That's how DiamondKube learns which folder it needs |
| [`shop/legacy-worker/app.py`](../shop/legacy-worker/app.py) | What the old shell script did, without a shell |

## The tools

### Installing them

| File | What it does |
|---|---|
| [`versions.env`](../versions.env) | Every version, in one place. Change them only here |
| [`scripts/cluster.sh`](../scripts/cluster.sh) | Installs K3s on this machine, with encrypted secrets. It stops if the machine already has other settings for registries, because then it isn't one to throw away |
| [`scripts/stack.sh`](../scripts/stack.sh) | Installs Kyverno, KubeArmor and Trivy Operator, and starts the shop's registry |
| [`scripts/zero.sh`](../scripts/zero.sh) | Adds what only the last level needs: Istio, Prometheus, the front door, and Kyverno's standard policies |
| [`scripts/nirmata.sh`](../scripts/nirmata.sh) | Optional: the Nirmata agent |
| [`scripts/registry.sh`](../scripts/registry.sh) | Runs the shop's image registry on this machine, outside the cluster. It has no password, and that's one of the attacks |
| [`scripts/image.sh`](../scripts/image.sh) | Builds and signs the shop's images without Docker. `image.sh replace` does what an attacker would: it puts another image behind the same version |

### Their settings

| File | What it's for |
|---|---|
| [`kubearmor-values.yaml`](../kubearmor-values.yaml) | KubeArmor writes its alerts into a log, where the attack script can read them |
| [`trivy-values.yaml`](../trivy-values.yaml) | Exact copies of both images, only the reports that DiamondKube reads, and pods that meet Kubernetes' strictest standard |
| [`prometheus-values.yaml`](../prometheus-values.yaml) | Only what it takes to notice that the watcher stopped. A real setup would keep the rest |
| [`nirmata-values.yaml`](../nirmata-values.yaml) | The agent on its own: no account, no AI model, and no access to a repository |

## The attacks and the tests

| File | What it does |
|---|---|
| [`scripts/attack.py`](../scripts/attack.py) | Attacks the running shop in seven ways, as someone who broke into one of its apps would |
| [`scripts/test.py`](../scripts/test.py) | Runs the whole story of "Try it", and checks what the front page claims |
| [`scripts/test_zero.py`](../scripts/test_zero.py) | Takes the shop to zero trust with DiamondKube, and checks that all eight sides get there |
| [`.github/workflows/ci.yml`](../.github/workflows/ci.yml) | Does all of this on a new machine for each change: one job for each of the two stories, and one for the Nirmata agent. [More about it](pipeline.md) |

**An attack only counts as refused if the system said so.** Each one must print a proof if it works. If there's neither a proof nor a "permission denied", the script calls it an invalid test. A broken test would otherwise look like good protection.

## The rest

| File | What it is |
|---|---|
| [`README.md`](../README.md) | The front page, with both stories |
| [`Makefile`](../Makefile) | The commands, such as `make attack`. It also builds DiamondKube in the version that `versions.env` names |
| [`docs/attacks-light.svg`](attacks-light.svg), [`docs/attacks-dark.svg`](attacks-dark.svg) | The diagram of the seven attacks, for light and dark screens. `ui/diagrams.js` in the product's repository draws it |
| [`docs/pipeline.md`](pipeline.md) | What the pipeline proves, and what to do when it fails |
| [`docs/files.md`](files.md) | This page |
| [`scripts/files.py`](../scripts/files.py) | Fails if this page forgets a file, or names one that's gone. CI runs it |
| [`.gitignore`](../.gitignore) | What must stay out of Git, above all the keys, and the report that says where a cluster is weak |
| [`LICENSE`](../LICENSE) | Apache 2.0 |
