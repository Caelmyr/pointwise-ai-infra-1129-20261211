# ReelBench design

| Package | Responsibility |
| --- | --- |
| `pcm` | Shop JSON, fixed PCM encoding and local WAVE exchange |
| `gauges` | Known-reference counts, edition scope and probe readings |
| `reels` | Physical span identity, continuity and source inspection |
| `dispatch` | Eligible offers, native/compact staging load and shift budget |
| `courier` | Staged envelopes, intake evidence and actual file extraction |
| `meter` | Compare actual listener frames against original source spans |
| `ledger` | Atomic WAL storage for input, staging and intake |
| `gateway` | Shared workstation operations and local HTTP |

The span log keeps a detector edition on every contiguous segment. A source identity includes ordered span positions and each immutable audio document. Offers record a source identity, exact frame count, sample rate, transfer mode and the witness report. The transport wraps an ordinary mono WAVE and contains the offer authorization. The database indexes staged offers by authorization and accepted records by reel, so exact retries can recover the original receipt. The media diagnostic decodes the accepted copy independently and can compare either 8-bit or 16-bit samples to the original source.

CLI and HTTP resolve to the same workbench for both staging and listener intake. Source writes, staging and intake use immediate transactions. The demo follows a first transfer from registration through durable acceptance. The benchmark times repeated source-to-WAVE work on a configurable frame count. The fuzz command checks preserved signed samples across source cuts and order changes.
