# Recording desk specification

A span contains `name`, `reel`, `start`, `rate`, `detector`, `positive` and `samples`. `start` counts sample frames from the beginning of the reel. Spans begin at zero and join exactly at span endpoints; sample rate is fixed within a reel. Inputs are signed 16-bit PCM at 4 to 48 kHz. A reel contains at most 32,768 frames. Importing the same named span again is safe. A completed intake closes the reel to new source spans.

A calibration refers to one immutable detector `edition`. Its `speech` and `background` counts each contain `frames` and `positive`. They represent independently verified human-speech and non-speech reference sections. A missing reference class is retained and visible. Probe inspection shows per-span readings, edition summaries and current descriptive totals.

`dispatch` accepts `reels` and `payload_budget`. It returns staged parcels, the amount of PCM capacity spent and any deferred reels. Body `{"mode":"native"}` prepares one manually selected original-precision parcel, while `listen` uses a playable 8-bit rendition if eligible. Both are mono WAVE and contain every sample frame in the offered source. Headers are outside the staging bay's PCM budget. The original desk interprets the observed detector-positive share as its manual scheduling signal. Plans are separate dispatch requests. Staging keeps previous prepared packages visible in the journal.

`collect` accepts the `envelope` from a staged parcel. Its authorization addresses the frozen offer. The checksum catches corrupt files. Successful intake commits the actual playable audio and its metadata to an independent listener record. Replaying the exact envelope returns the same receipt. Wrongly identified packages cannot borrow the receipt of a different reel. `wav-out receipt <reel> <path>` reads the accepted audio into a new local WAV. `check-media <reel>` compares these accepted samples with the source. The media comparison is a diagnostic view.

| Method | HTTP route | Body or result |
| --- | --- | --- |
| GET | `/healthz`, `/routes` | Status and route list |
| POST | `/calibrate`, `/append` | Reference or source span |
| GET | `/calibrations`, `/reels`, `/inspect/<reel>` | Calibration, reel inventory and detail |
| POST | `/dispatch` | Shift request |
| POST | `/stage/<reel>` | Manually stage one permissible mode |
| GET | `/parcel/<authorization>`, `/prepared/<reel>` | Staged package and source-status list |
| POST | `/collect` | Actual envelope carrying audio |
| GET | `/receipt/<reel>`, `/receipts` | Listener copy and completed intake inventory |
| GET | `/check-media/<reel>`, `/integrity` | Frame comparison and ledger integrity |

CLI operation names match the route names. When an operation takes a JSON document, pass its filename on the CLI or send that document as `application/json` over HTTP. A conflicting reuse of an identity, gap in a reel or disallowed operation returns 409. Unknown records return 404.
