# Pricing, Compute Units & SLA Credit Policy

Vespera Cloud bills workloads using **Vespera Compute Units (VCU)** rather than raw vCPU-hours. One **VCU** equals **1,000 KestrelWire frames/sec sustained** plus **1 GB of Parquet-Zstd telemetry buffer**.

## Plan Pricing & Free-Tier Quotas

- **`Spark` (Developer / Free)**:
  - Cost: **$0 / month**
  - Includes **25 VCU-hours/day**, `120 req/min` control-plane rate limit, and **5 GB** cold audit storage.
  - Note: `Spark` workspaces auto-hibernate after **72 hours** of zero `KestrelWire/2.1` frame traffic.
- **`Forge` (Production)**:
  - Base fee: **$149 / month** (includes **1,200 VCU-hours/month**).
  - Overage rate: **$0.14 per additional VCU-hour** and **$0.09 per GB/month** for cold audit storage.
- **`Horizon` (Enterprise)**:
  - Base fee: **$1,850 / month** (includes **20,000 VCU-hours/month** and dedicated 5-node Raft rings).
  - Overage rate: **$0.085 per additional VCU-hour**.
  - Supports multi-region active-active failover across `us-ashburn-4`, `eu-frankfurt-7`, and `ap-singapore-3`.

## Monthly Uptime SLA & Credit Schedule

SLA guarantees apply to `Forge` and `Horizon` plans (`Spark` carries no financial SLA).

| Monthly Availability | Service Credit (% of Monthly Base Fee) |
| :--- | :--- |
| `99.95%` to `99.99%` | **10%** credit |
| `99.50%` to `99.94%` | **25%** credit |
| Below `99.50%` | **50%** credit |

## How to Claim SLA Credits

Customers must submit an SLA credit claim via `vsp billing claim-sla --month YYYY-MM` within **15 calendar days** of the end of the affected billing month. Approved credits are applied automatically to the next invoice and cannot be redeemed for cash.
