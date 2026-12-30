[diamondkube-example](../README.md) › The pipeline

# The pipeline

[`.github/workflows/ci.yml`](../.github/workflows/ci.yml) tells the stories of [the front page](../README.md) from the beginning, for every change. Each time it uses new machines, and the same `make` commands that you would type.

```mermaid
flowchart LR
  P[Push to main,<br>or a pull request] --> A[full-stack] & B[zero-trust] & C[nirmata-agent]
  A --> A1[make cluster] --> A2[make stack] --> A3[make test]
  B --> B1[make cluster] --> B2[make stack] --> B3[make zero-trust] --> B4[make test-zero]
  C --> C1[make cluster] --> C2[make nirmata] --> C3[Is it still running<br>after 30 seconds?]
```

The jobs start together, and don't share anything.

| Job | What it proves |
|---|---|
| `full-stack` | "Try it": the attacks work, DiamondKube's protection stops them, and the shop goes on selling. It also checks that [every file is explained](files.md) |
| `zero-trust` | All eight sides reach the last level, and orders still go through |
| `nirmata-agent` | The optional agent starts, and keeps running without an account |

**There's nothing to publish here.** The pipeline may only read the repository. It has no secrets, and it signs the shop's images with a key that it makes itself and throws away with the machine.

**It tests one exact version of DiamondKube.** `make` builds [the release](https://github.com/cyberpunk042/diamondkube/releases) that `DIAMONDKUBE_VERSION` names in [`versions.env`](../versions.env). So a change in the product can't break this shop by surprise. To move to a newer one, change that line and push. The pipeline then says whether the whole story still works.

## When a job fails

1. Open the step "Show what went wrong". It prints the pods, the policies, the latest events, and the logs of the tools.
2. In the tests, each line is one claim. The first one that failed is the one to look at.
3. `invalid` means that an attack neither worked nor was refused. Then the attack is broken, and not the protection. The step "What this machine supports" shows whether the machine's kernel has what KubeArmor needs.

You can run the same thing on a machine that you can throw away:

```bash
make cluster stack test
```
