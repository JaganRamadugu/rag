# `vsp` CLI & Production Deployment Runbook

The `vsp` CLI (v4.2.x) manages KestrelMesh clusters, quorum snapshots, and regional failovers.

## Essential CLI Commands

### Initialize a New Mesh Topology
```bash
vsp mesh init --region eu-frankfurt-7 --tier forge --wire-port 44921
```
Generates `vespera.manifest.yaml` and binds the local edge agent to the specified sovereign region.

### Verify Quorum Health
```bash
vsp mesh quorum-check --verbose
```
Outputs the active Raft leader ID, epoch term, and heartbeat latency across all 5 control-plane voters.

### Seal a Quorum Snapshot Before Upgrades
Before any control-plane upgrade, operators **must** seal a quorum snapshot requiring at least 3 voter acknowledgments:
```bash
vsp snapshot seal --quorum 3 --output ./backups/epoch-seal.vsnap
```
Snapshots older than **30 days** cannot be restored onto `v4.2` clusters without running `vsp snapshot migrate --allow-legacy`.

### Execute a Regional Failover
```bash
vsp failover promote --target ap-singapore-3 --drain-timeout 45s
```
Drains in-flight `KestrelWire/2.1` streams for **45 seconds** before transferring the DNS anycast anchor to the target region.

## Canary Rollout & Automated Rollback Rules

Production deployments in `Forge` and `Horizon` tiers must follow the **5 / 25 / 100** canary gate:

1. **Stage 1 (5% traffic)**: Bake for **15 minutes**. Abort if `ERR_KM_5087` or `ERR_KM_5301` exceeds `0.2%` of requests.
2. **Stage 2 (25% traffic)**: Bake for **30 minutes**. Abort if p99 KestrelWire latency exceeds **18 ms**.
3. **Stage 3 (100% traffic)**: Promote only after zero Raft leader elections occur during Stages 1 and 2.

If a rollback is triggered, `vsp release rollback --immediate` restores the previous sealed epoch within **22 seconds** SLA.
