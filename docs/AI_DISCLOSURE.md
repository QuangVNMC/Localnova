# AI disclosure

## Short version

**This project is fully AI-generated, with human direction and human-run
device verification.** It is not a cleaned-up human-written project with an AI
assistant; the reverse engineering scripts, emulator server, protocol handlers,
client Lua overrides, tests, build tooling, and documentation were written by
an AI coding agent during an interactive session in December 2026.

## Who did what

### AI agent

- Tool / harness: **OpenCode** coding agent.
- Model reported for the session: **DeepSeek V4.1 Flash** (`deepseek-v4.1-flash`).
- Work performed by the AI:
  - analysed the APK, native libraries, Lua bytecode, Unreal `.pak` files,
    extracted game tables, and network captures using the available tools;
  - wrote `strinova-emu/tools/dirsrv.py` (dir/lobby server and all feature
    handlers), `player_state.py`, `tutorial_state.py`, `update_srv.py`,
    `local_http_srv.py`, `tconnd_srv.py`, helper scripts, and regression
    tests;
  - generated `unlocks_data.py` from extracted game tables;
  - wrote the modified Lua files under `strinova-emu/tools/offline_lua/`,
    compiled/XOR-obfuscated them, packed `pakchunk1`, rebuilt `main.obb.png`,
    patched native library offsets, repacked/re-signed the APK;
  - ran the server tests, adb commands, screenshots, log inspection, and
    device interaction during the session;
  - wrote this README and the `docs/` set.

### Human operator

- Supplied the device (OnePlus PKG110, Android 17, arm64, rooted) and the
  legally obtained Strinova APK/content.
- Set the goals and constraints (keep `Game/` pristine, avoid version
  spoofing, implement missing server functions, keep traffic on localhost,
  preserve the live profile, build an offline fake queue and playable local
  match).
- Approved major design/product decisions during the interactive session.
- Provided the real device state used for testing and can independently
  inspect screenshots, logs, and artifacts.

### Not AI-generated

- Strinova itself, its APK, OBB, paks, assets, game data, and Lua scripts
  (property of Dreamsky / their respective owners).
- Third-party tools: `repak`, Android platform-tools (`adb`), Android
  build-tools (`zipalign`, `apksigner`), Lua 5.4.7, Python, Optional Ghidra/REA
  tooling, etc.
- The pre-existing generic toolkit README preserved at
  `docs/dev-toolchain.md` (included from the original workspace for
  reference).

## What "verified" means here

The claims in this repository come from two sources:

1. **Host regression tests** in `strinova-emu/tools/test_*.py`: ten Python
   tests that start the real server and speak the binary protocol over local
   sockets using temporary state files. All ten passed repeatedly during the
   final session.
2. **On-device checks** on the rooted OnePlus PKG110 (`3B659R00RHQ00000`)
   using the rebuilt debug-signed APK. The final offline verification was done
   in airplane mode with no hosts entries beyond localhost and no iptables
   redirection. Screenshots and `d2.log` / logcat entries were checked during
   the session (for example, the fake queue sequence `3001 → 3002/3007 → 3005
   → 3010 → 3011/3012 → 3006 ip="offline"` and the subsequently loaded local
   map). Earlier sessions verified the other features listed in
   `docs/FEATURES.md`.

Those artifacts (device screenshots/logs) are local session outputs, not
committed here. The device serial and md5 checksums in the docs are provided
for traceability.

## Reliability warning

- AI-generated code and documentation can contain mistakes, stale details, or
  over-broad statements. The engineering log `strinova-emu/NOTES.md` includes
  superseded hypotheses and failed experiments; `re/REPORT.md` is an early
  snapshot whose "open" items were later solved.
- The patched native libraries weaken integrity/signature checks and are only
  intended for a private offline client. Do not use this build online.
- No warranty of any kind is provided. Review the code, run the tests, and
  test on your own device before relying on it.
- The project was built against one specific client/content version
  (`0.1.1.11` / `0.1.1.17`). It is not a general-purpose server for current
  Strinova versions.

## Suggested GitHub disclosure

If you publish this repository, keep this file and the prominent notice in the
root `README.md`. A suitable commit/repository description is:

> An AI-generated (OpenCode / DeepSeek V4.1 Flash) offline local server and
> client patch for Strinova 0.1.1.11, including fake matchmaking queue and
> local playable matches. Human-directed and device-tested; unofficial,
> research-only, no game assets included.
