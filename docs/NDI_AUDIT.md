# NDI broadcast output — audit

VSL implements NDI as one exclusive output mode. This audit records the current
sender, frame source, lifecycle and verification.

## 1. Classification

**Implemented.** NDI is an optional extra (`ndi-python`) and requires the NDI
Runtime or NDI Tools on the machine. Without either, VSL runs normally and the
Outputs sheet reports that NDI is unavailable.

## 2. Architecture

```text
PresentationService
  → BroadcastCanvas at the configured output resolution
  → NDI frame source (synchronous grab of the canvas)
  → NDI sender thread
  → local network receiver
```

The NDI sender does not open an output window, create a second renderer or keep a
second presentation state. Verse, theme, BLACK, CLEAR, RESTORE and Alert state are
read from the one authoritative presentation service.

| Aspect | Implementation |
|---|---|
| Frame source | configured `BroadcastCanvas` |
| Pixel format | BGRA, progressive |
| Stride | `width * 4` |
| Frame rate | declared 30000/1001; actual measured |
| Timecode | synthesised |
| Source name | default `VSL`, sanitised to one line, 48 chars |
| Backpressure | synchronous send; no unbounded queue |
| Output window | none |

## 3. Lifecycle

`NDISender.start()` creates the sender, publishes the current frame and starts
the worker. `stop()` sets the stop flag, wakes and joins the worker, destroys the
sender and calls `NDIlib.destroy()`; it is idempotent.

Stopping never changes presentation state. Restarting publishes the current
verse. Changing the source name stops the old sender, starts a new one and
republishes; presentation is not part of the sender.

## 4. Outputs sheet

The Outputs sheet chooses one mode: Disabled, NDI, VSL Direct or HDMI. For NDI it
shows:

- Start/Stop;
- source name;
- live state;
- resolution and frame rate;
- frames sent;
- last error.

Switching away from NDI closes the sender before opening the next output. The
verse, theme and BLACK/CLEAR state survive the switch.

## 5. Verification

The NDI suite covers:

- sender start/stop/restart;
- source naming and sanitisation;
- frame dimensions and pixel format;
- BLACK/CLEAR/RESTORE transmitted state;
- theme and verse changes reaching the sender;
- no output window created;
- shutdown with an active sender;
- unavailable dependency/runtime path.

`python -m vsl --ndi-verify` writes a loopback report when the runtime is
installed. A live receiver is not attached in every automated run; frame
dimensions are read from the sender's synchronous grab, so a receiver-side
inspection remains a manual acceptance step.

## 6. Limits

- The NDI Runtime is not bundled.
- A machine without the runtime or `ndi-python` cannot start NDI; the UI says so.
- The sender is not a network service and does not discover receivers.
- A receiver-side frame inspection is not part of the offscreen test suite.
- Source-name length follows the NDI 48-character limit.
