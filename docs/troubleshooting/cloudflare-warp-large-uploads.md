# Large uploads to AWS failing through Cloudflare WARP

_Observed 2026-11-26 during Phase 2a ingestion (S3 Vectors `PutVectors`)._

## Summary
Small requests to AWS always succeeded. **Large request bodies (≈ 0.6–6 MB) to `s3vectors.us-east-1.api.aws` failed intermittently** while the laptop's traffic went through the Cloudflare WARP tunnel. We fixed it in the application (smaller batches, broad retries, resumable uploads), and there are network-level options below if you want large uploads to be reliable in general.

## What Cloudflare WARP is and what it does
**Cloudflare WARP** (the `warp-cli` / `warp-svc` client, "1.1.1.1 with WARP") is a VPN-like client. Instead of sending your traffic straight from your Wi-Fi to the internet, it:

1. Creates a virtual network interface (`CloudflareWARP` on this machine) and routes traffic into it.
2. **Encapsulates** each packet inside a tunnel to the nearest Cloudflare data centre. This machine uses the **MASQUE** protocol (IP tunnelled over HTTP/3/QUIC on UDP); the alternative is WireGuard.
3. At Cloudflare's edge, unwraps the packets and forwards them to the real destination (here, AWS us-east-1).

People use it for privacy on untrusted Wi-Fi, encrypted DNS, and (in the Zero Trust / Teams version) company security policies such as DNS filtering and HTTP inspection.

**The side effects that matter for big uploads:**
- **Smaller packets.** Tunnel headers take up space, so the WARP interface has a smaller MTU: **1300 bytes here vs 1500 on Wi-Fi**. Every large upload is chopped into more, smaller packets. If any hop mishandles packet sizes (a "PMTU black hole"), large transfers stall while small ones work.
- **An extra hop and a UDP/QUIC transport.** All traffic is relayed through Cloudflare. If the underlying network is lossy (this client reported **`Network: unstable`**), a multi-megabyte upload is far more likely to hit a stall than a 2 KB request.
- **Possible inspection.** In Zero Trust mode, an organisation can proxy and inspect HTTPS, which adds its own timeouts and size limits. (Not confirmed here. The status shows `Mode: Warp` with the MASQUE protocol set by "network policy".)

## Evidence (this machine)
| Check | Result |
|---|---|
| Route to `s3vectors.us-east-1.api.aws` | `dev CloudflareWARP` (all AWS traffic tunnelled) |
| Interface MTU | `CloudflareWARP mtu 1300`, `wlo1 mtu 1500` |
| `warp-cli status` | `Connected`, **`Network: unstable`** |
| `warp-cli settings` | `Mode: Warp`, `WARP tunnel protocol: MASQUE` (network policy), `PMTUD enabled: true`, split tunnel = exclude mode with no excluded hosts |
| DNS, TLS handshake (IPv4 and IPv6) | OK, ~0.1 s |
| `PutVectors` with 1 / 10 / 100 vectors (test) | OK in 0.6 s / 1.3 s / 4.5 s |
| `PutVectors` with 500 vectors (~6 MB) | `TimeoutError: The write operation timed out` → `ConnectionClosedError` |
| `PutVectors` with 100 vectors in the real run | Same write timeout (the earlier test of 100 had succeeded, so it's intermittent) |
| `PutVectors` with 50 vectors | `RequestTimeoutException: The server timed out waiting for the request` |
| `PutVectors` with 50 vectors | `SSLError: UNEXPECTED_EOF_WHILE_READING` (TLS connection cut mid-upload) |

Three different failure types, all on the **sending** side of large requests, all intermittent, while small requests never failed.

**Later the same day, the network dropped completely:** at ~10:04, after `fixed-400-overlap` had finished (875 vectors in 31 min), every request failed with `NameResolutionError: Temporary failure in name resolution` for about 3 minutes. That exhausted the runner's 5 × 30 s retries. WARP still reported `Connected / Network: unstable` afterwards. Fix: the runner now **waits for DNS to resolve (up to 30 min) before each attempt** and has 10 attempts, and `ListVectors` (the resume check) is retried as well. A connectivity drop now pauses the job instead of failing it.

**Root cause: not proven.** The pattern fits a lossy or unstable path through the tunnel (reduced MTU + QUIC relay + `Network: unstable`) much better than an AWS or code problem. Confirming it would need an A/B test with WARP disconnected or AWS excluded from the tunnel (see "How to verify").

## Workaround 1: make the application resilient (what we did)
These are good practice for any network, not just WARP:

| Change | Where | Why |
|---|---|---|
| Batch size 500 → **25 vectors** (~0.3 MB/request) | `S3VectorIndex.PUT_BATCH` in `application/rag/aws_clients.py` | Less data in flight per request, so a stall costs less |
| Retry **all transient errors**: botocore `HTTPClientError` + `ConnectionError` (covers timeouts, closed connections, SSL EOF) and API codes `RequestTimeoutException`, `ThrottlingException`, `ServiceUnavailableException`, `InternalServerException`, with exponential backoff | `S3VectorIndex._put_batch` | Validation and permission errors still fail fast |
| **Split a failing batch in half** and retry each half | `_put_batch` | Gets through a bad patch without manual tuning |
| **Resume**: list existing keys with `ListVectors` and upload only missing chunks | `scripts/rag_ingest.py` | A retry continues where it stopped (keys embed a content hash, and `PutVectors` is an upsert) |
| **Embedding cache** keyed by `sha256(model, dims, text)` | `EmbeddingCache`, `data/cache/embeddings-1024.jsonl` | Retries never pay for the same Titan embeddings twice |
| Unattended runner with sleep blocked | `scripts/run_phase2a_unattended.sh` under `systemd-inhibit --what=sleep:idle:handle-lid-switch` | The laptop can't suspend mid-run |

## Workaround 2: take AWS traffic out of the tunnel (optional, your choice)
WARP's **split tunnel** (exclude mode) can send selected hosts directly over your normal connection. AWS API traffic is already TLS-encrypted end to end, so excluding it doesn't expose request contents. It does mean those requests no longer get WARP's privacy and routing.

```bash
# Exclude AWS API endpoints from the tunnel ("Consumer only"; Zero Trust orgs set this in the dashboard)
warp-cli tunnel host add s3vectors.us-east-1.api.aws
warp-cli tunnel host add amazonaws.com        # covers *.amazonaws.com (Bedrock, DynamoDB, S3, ...)
warp-cli tunnel host list

# Undo
warp-cli tunnel host remove s3vectors.us-east-1.api.aws
warp-cli tunnel host remove amazonaws.com
```

Other options:
- **Switch the tunnel protocol** to WireGuard: `warp-cli tunnel protocol set WireGuard` (Consumer only; MASQUE is currently set by "network policy", so this may be managed elsewhere).
- **Disconnect temporarily** for a large batch job: `warp-cli disconnect` … `warp-cli connect`. This only works if "Always On" isn't enforced by policy (`Always On: true` here).

## How to verify (A/B test)
```bash
# Same 100-vector test, once through WARP and once excluded/disconnected; compare success rate and time.
# (Writes then deletes 100 dummy vectors in lab-fixed-200; cost < $0.0001.)
warp-cli status
ip route get "$(getent ahosts s3vectors.us-east-1.api.aws | awk 'NR==1{print $1}')"   # dev CloudflareWARP vs wlo1
```
If large `PutVectors` calls only fail when the route goes through `CloudflareWARP`, the tunnel is confirmed as the cause.

## Lessons
- **Size failures differ from failures in general.** "Small requests work, large ones fail" points to the network path (MTU, proxies, unstable links), not to credentials or code.
- **Make data-plane jobs resumable and idempotent from the start.** Content-hashed keys + upserts + a local embedding cache turned a fragile one-shot script into one that can be safely re-run any number of times.
- **Know your network stack.** VPNs, corporate proxies and TLS inspection sit between your code and AWS, and they show up as confusing timeout errors.
