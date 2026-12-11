# Security, Key Rotation & Incident Response Policy

This handbook defines mandatory security controls and incident SLAs for all Vespera Cloud and KestrelMesh v4.2 environments.

## Cryptographic Key Rotation Cadence

| Credential / Key Type | Maximum Lifetime | Rotation Mechanism |
| :--- | :--- | :--- |
| Ephemeral KestrelWire Session Keys | **14 days** | Automated via `kestrel-cp` mTLS handshake |
| Personal Access Tokens (`vespera_pat_*`) | **60 days** | Manual or CI rotation via `vsp auth rotate` |
| Regional Root CA Certificates | **90 days** | Dual-overlap rolling sign-off by Security Lead |
| Cold Audit Log Encryption Keys (KMS) | **365 days** | Hardware HSM envelope re-wrapping |

## Audit Log Retention

- **Hot searchable audit logs**: Retained for **45 days** inside the regional control plane.
- **Cold immutable audit archives**: Retained for exactly **410 days** in WORM-locked Parquet-Zstd buckets to satisfy Vespera's financial telemetry compliance posture.

## Incident Severity & Escalation SLAs

- **Sev-1 (Total regional outage or data loss risk)**:
  - **Initial acknowledgment SLA**: **10 minutes**
  - **Status page update cadence**: Every **20 minutes**
  - **Primary escalation alias**: `oncall-kestrel-sev1@vespera.internal` (pages both Mesh Core and VP of Infrastructure).
- **Sev-2 (Degraded throughput > 15% or single-AZ failover)**:
  - **Initial acknowledgment SLA**: **30 minutes**
  - **Status page update cadence**: Every **60 minutes**
  - **Primary escalation alias**: `oncall-edge-triage@vespera.internal`.
- **Sev-3 (Non-critical CLI bug or single-tenant rate-limit alert)**:
  - **Initial acknowledgment SLA**: **4 business hours**
  - **Tracked via**: Jira project `VSP-OPS` without off-hours paging.

## Post-Incident Blameless Review

Every Sev-1 and Sev-2 incident requires a written **Correction-of-Errors (CoE)** document filed within **48 hours** of resolution, reviewed during the Thursday **15:00 UTC** Reliability Council.
