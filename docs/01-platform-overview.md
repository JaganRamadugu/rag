# Vespera Cloud & KestrelMesh v4.2 — Platform Overview

Vespera Cloud is the managed infrastructure platform behind **KestrelMesh v4.2**, a deterministic edge-routing and stateful telemetry fabric built for low-latency IoT and financial event streams.

## Core Architecture & Transport

Unlike standard HTTP/gRPC service meshes, KestrelMesh v4.2 communicates between regional control planes using the proprietary **KestrelWire/2.1** protocol over **UDP port 44921** with mandatory ChaCha20-Poly1305 packet sealing.

- **Control Plane Engine**: Written in Rust (`kestrel-cp`), maintaining consensus via a 5-node Raft ring per availability zone.
- **Data Plane Proxy**: `vespera-envoy-lite` runs as a sidecar daemon and reserves **192 MB** of pinned hugepage memory per worker thread.
- **Telemetry Compactor**: Aggregates edge frames every **15 seconds** into **Parquet-Zstd** segments before flushing to cold object storage.

## Supported Sovereign Regions

As of the **Q4 2026 release (Build 4.2.11)**, Vespera Cloud operates exactly three primary sovereign control regions:

| Region ID | Physical Location | Primary Fiber Hub | Max Mesh Nodes |
| :--- | :--- | :--- | :--- |
| `us-ashburn-4` | Ashburn, Virginia (US) | Equinix DC11 | 12,500 |
| `eu-frankfurt-7` | Frankfurt, Germany (EU) | DE-CIX North | 9,000 |
| `ap-singapore-3` | Jurong West, Singapore | SG3 Core Ring | 7,500 |

> Note: The legacy `us-oregon-1` sandbox region was decommissioned on **August 14, 2026** and is no longer available for new mesh deployments.

## Performance Limits & Quotas

- **Maximum payload per KestrelWire/2.1 frame**: `64 KiB` (65,536 bytes) including the 48-byte framing header.
- **Heartbeat interval**: Edge nodes emit pulse beacons every `1,200 ms`; a node is marked `DEGRADED` after **3 missed beacons** and `EVICTED` after **7 missed beacons** (`8.4 seconds`).
- **Stream Fan-Out Cap**: Each topic partition supports up to **384 concurrent subscribers** in `Forge` tier and **2,048 concurrent subscribers** in `Horizon` tier.

## Platform Ownership & Internal Contacts

- **Mesh Core Team** (`#kestrel-core`): Owns `kestrel-cp`, Raft consensus, and KestrelWire/2.1 framing.
- **Edge Telemetry Team** (`#vespera-pulse`): Owns Parquet-Zstd compaction and cold-tier ingestion.
- **Release Train**: Minor patches ship every **Tuesday at 06:30 UTC**; breaking protocol bumps occur strictly in April and October.
