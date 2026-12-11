# Vespera API Reference & Error Codes

All control-plane requests to Vespera Cloud v4.2 target `https://api.vespera.internal/v4` (or the regional gateway `https://<region>.gw.vespera.cloud/v4`).

## Authentication & Request Signing

Every mutating API request (`POST`, `PUT`, `PATCH`, `DELETE`) requires two custom headers:

1. `Authorization: Bearer <vespera_pat_token>`
2. `X-Vespera-Signature-v3: t=<unix_ms>,sig=<hmac_sha256_hex>`

The HMAC signature covers the canonical string `<unix_ms>.<HTTP_METHOD>.<REQUEST_PATH>.<SHA256_BODY>`. Requests whose timestamp `t` skews more than **90 seconds** from server UTC time are rejected immediately.

## Rate-Limit Tiers

| Plan Tier | Control Plane RPM | Data Ingestion Burst | Concurrent WebSocket Streams |
| :--- | :--- | :--- | :--- |
| `Spark` (Free) | 120 req/min | 5 MB/s | 10 |
| `Forge` (Pro) | 2,400 req/min | 85 MB/s | 250 |
| `Horizon` (Enterprise) | 18,000 req/min | 600 MB/s | 4,000 |

## Proprietary Error Codes & Remediation

### `ERR_KM_4012` — Stale Signature Timestamp Window
- **HTTP Status**: `401 Unauthorized`
- **Cause**: The `t=` timestamp in `X-Vespera-Signature-v3` differs from the gateway NTP clock by more than **90 seconds**.
- **Fix**: Synchronize host clock with `chronyd` against `ntp.vespera.cloud` and regenerate the HMAC signature.

### `ERR_KM_4209` — Mesh Quorum Drift Lockout
- **HTTP Status**: `409 Conflict`
- **Cause**: Triggered when a topology mutation is submitted while fewer than **3 of 5** Raft control-plane nodes agree on the current epoch term.
- **Fix**: Pause automated CI/CD rollouts for **120 seconds**, run `vsp mesh quorum-check --verbose`, and wait for the `EPOCH_SYNCED` state before retrying.

### `ERR_KM_5087` — Hugepage Exhaustion on Edge Sidecar
- **HTTP Status**: `503 Service Unavailable`
- **Cause**: `vespera-envoy-lite` could not allocate its required **192 MB** pinned hugepage pool on startup.
- **Fix**: Increase `/proc/sys/vm/nr_hugepages` to at least `128` per worker thread and restart the daemon with `systemctl restart vespera-envoy-lite`.

### `ERR_KM_5301` — Parquet Compactor Backpressure Spill
- **HTTP Status**: `429 Too Many Requests`
- **Cause**: Ingestion burst exceeded the regional compactor's `15-second` flush buffer by more than **2.5x** for two consecutive windows.
- **Fix**: Enable client-side adaptive batching (`--batch-window 750ms`) or upgrade from `Spark` to `Forge` tier.
