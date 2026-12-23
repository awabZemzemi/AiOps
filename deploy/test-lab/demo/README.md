# AIOps live demo

Open [Pods](http://127.0.0.1:8005/#pods), select **aiops**, refresh, and search
for `demo-`. Open a Pod to show the raw observations to the audience. In
**Investigate**, submit each question separately. Sending a question uses Wiro.
The table below is a presenter guide. Give the agent only the question.

## Three-minute walkthrough

| Ask the agent | What a good answer should establish |
| --- | --- |
| Why is demo-payments Running but not Ready? Compare its probe, events and startup logs. | The HTTP readiness check targets port 8081 and gets connection refused. Startup logs report port 8080. The process is running with zero restarts. |
| Why did demo-shipments restart? Compare its previous and current logs and tell me if it recovered. | The previous worker logged a missing checkpoint and initialized one before exiting with code 42. The current worker resumed at offset 0 and is Ready. |
| Is demo-catalog healthy right now? What evidence supports that? | The Pod is Running and Ready with zero restarts on a fresh demo. Any isolated startup probe warning is historical. Readiness alone cannot prove end-to-end functionality. |

For each answer, open **Investigation details** to show which tools ran and how
long the investigation took. Cross-check the cited facts in **Pods** under
**Overview**, **Logs**, and **Events**. Look for specific evidence and a clear
distinction between the current state and past failures.

## Two Pods with the same phase

| Ask the agent | Decisive evidence |
| --- | --- |
| Why is demo-reports Pending? Has the worker started? | The container is waiting with `CreateContainerConfigError`. Kubernetes names the missing ConfigMap `demo-report-settings`. There are no application logs yet. |
| Why is demo-batch Pending? At what stage is it blocked? | `FailedScheduling` says no node matches the affinity or selector. The worker has never been scheduled. The agent cannot list node labels to identify the exact mismatch. |

These are isolated simulations. The manifests use BusyBox processes and local
Pod storage. No orders, payments or shipments are sent. The two web Pods use
the same HTTP server on 8080 with different readiness ports. The worker's
checkpoint survives a container restart in an `emptyDir`. Recreating the Pod
resets it. Events and previous logs can expire.

## Reproduce on local Kind

Run from the repository root on `kind-sentinelops`. The namespace must exist,
`busybox:1.36` must be cached on the node, and the diagnostic account must have
[working read access](../../aiops/README.md#generate-and-renew-private-local-credentials).
The demo expects no ConfigMap named `demo-report-settings` and no node with
`demo.aiops.local/pool=batch`. The five standalone Pods have no Service, no
mounted account token and no relationship to the SentinelShop Helm release.

If the Pods are already present, skip creation. Allow about 30 seconds after
creation for the first probes, events and worker restart.

```bash
kubectl --context kind-sentinelops -n aiops create -f deploy/test-lab/demo/pods.yaml
kubectl --context kind-sentinelops -n aiops get pods -l app.kubernetes.io/instance=aiops-demo
```

Two Pods should become Ready. Three stay unhealthy on purpose. The original
`crash-demo` and `sentinelshop-lab-crash-demo` are separate workloads.

To remove only the five demo Pods after presenting, run the following command.
Rerun creation to replay the demo with fresh events.

```bash
kubectl --context kind-sentinelops -n aiops delete -f deploy/test-lab/demo/pods.yaml --ignore-not-found
```
