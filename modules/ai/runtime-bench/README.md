# runtime-bench

**Owner:** AI/ML lead. **Status:** Planned. This folder holds only this file: no code, no build file, and no entry in the build's project list, so the build does not include it.

**Purpose:** The test on a real phone that [ADR-0004](../../../docs/adr/0004-inference-runtime.md) calls for. It will run the candidate models through LiteRT and through ONNX Runtime Mobile on a physical Android device and record load, output, latency and memory, so that the project can adopt one runtime.

**Not shipped:** This is a test tool. It is not part of the app, and no app module depends on it.

The code and its build file come in a later change, together with the entry in the project list.
