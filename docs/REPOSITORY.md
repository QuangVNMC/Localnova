# Repository organization and publishing

## What is tracked vs excluded

The working directory contains tens of gigabytes of game copies, device
backups and build intermediates. Those are **not** meant for GitHub. A
`.gitignore` in the repository root excludes them:

```gitignore
# Game files, private backups, local workspace
/Game/
/backup/
/work/

# Build outputs / live state / APK artifacts
/strinova-emu/build/
/strinova-emu/out/
/strinova-emu/work/
*.apk
*.apk.idsig
*.idsig
*.obb
*.pak

# Large decompiled/extracted game data (game-derived, regenerable)
/re/lua/
/re/ue/

# Local third-party toolchain binaries/launchers (install separately)
/tools/
/bin/
/activate.sh

# Large optional Puffer asset
/strinova-emu/tools/puffer_res.eifs

# Python caches
__pycache__/
*.pyc
```

### Tracked (intended for GitHub)

- `README.md`, `docs/` (all project documentation)
- `strinova-emu/NOTES.md` (raw engineering log; long, historical)
- `strinova-emu/tools/` source, tests, patch Lua sources, small protocol
  capture templates (`upd_s1.bin`, `upd_s3.bin`, `tconnd_reply.bin`),
  `responses.json`, `hosts`, `sinkhole.txt`, `debug.keystore`
- `re/REPORT.md`, `re/proto/` (reconstructed protocol definitions, readable
  `.proto` sources under `src/`, generated bindings under `python/`,
  `catalog.json`, `usage.json`, `lobby_protocol.py`, builder scripts) — about
  5.5 MB total
- `.gitignore`

### Excluded (local-only)

| Path | Why excluded | How to recreate |
| --- | --- | --- |
| `Game/` | Original game APK/content; copyrighted, ~6 GB | Provide your own legally obtained 0.1.1.11 APK + 0.1.1.17 resource content. |
| `backup/` | Private full device/APK/resource backups, ~11 GB | Not needed for runtime; make your own backup. |
| `work/` | Local RE workspace (REA snapshots, Ghidra projects, libs) | Not needed. |
| `strinova-emu/build/` | Patched native libs, unpacked OBB/pak trees, intermediate APKs (~4 GB+) | Rebuild from your own APK following `docs/CLIENT_PATCHES.md`; the six Lua sources and offsets/hashes are tracked. |
| `strinova-emu/out/` | Final 1.1 GB patched APK + idsig | Rebuild/sign; not redistributable game client. |
| `strinova-emu/work/` | Runtime state/logs (`tmp/` JSON) | Created automatically by the server. |
| `re/lua/` | 30 MB decompiled game Lua scripts | Decompile from your own client if needed; `tools/offline_lua/` holds the modified modules used by the patch. |
| `re/ue/` | 52 MB extracted game DataTables JSON | Extract from your own paks; only needed to run `gen_unlocks.py` (server uses checked-in `unlocks_data.py`). |
| `tools/` | Third-party binaries (`repak`, `platform-tools`, `aapt2`, `uber-apk-signer.jar`, ~37 MB) | Download/install separately (links in `docs/dev-toolchain.md` / project docs). |
| `bin/`, `activate.sh` | Launchers for the pre-existing generic RE toolchain (`tools/`), unusable without the excluded binaries | Kept locally for the original workspace toolkit; see `docs/dev-toolchain.md`. |
| `strinova-emu/tools/puffer_res.eifs` | 11 MB binary Puffer asset (game-derived) | `local_http_srv.py` works without it for the verified flow (optional arg 3). |

Note: `re/proto/*.proto` at that level are captured/embedded binary descriptor
files from the game; the readable reconstructed sources are in
`re/proto/src/*.proto` and generated Python bindings in `re/proto/python/`.
Both are tracked because `catalog.json`/`usage.json` drive the schema-aware
server fallback and are small enough for git.

### Regenerating excluded data

```bash
# Regenerate unlocks_data.py (requires re/ue/json/PaperMan/CSV)
cd strinova-emu/tools && python3 gen_unlocks.py

# Decrypt original Lua files from a pak tree (XOR key) if you need baselines
python3 tools/decrypt_lua.py <encrypted_tree> <decrypted_tree>

# Regenerate protocol catalog/usage/protos from an extraction (advanced)
python3 re/proto/fds2proto.py
python3 re/proto/build_catalog.py
```

The build pipeline for the patched APK is documented step-by-step in
[`CLIENT_PATCHES.md`](CLIENT_PATCHES.md). Native `.so` patches are byte offsets
on the original 0.1.1.11 libraries; you need your own original APK to apply
them.

## Git state and publishing checklist

The workspace is prepared so that a normal GitHub upload contains only
source/docs:

1. **Check what would be committed:**

   ```bash
   git status --short
   git add -A --dry-run | head
   du -sh .git 2>/dev/null || true
   ```

   `Game/`, `backup/`, `work/`, `strinova-emu/build|out|work`, `re/lua`,
   `re/ue`, `tools/`, `*.apk`/`*.pak`/`*.obb`, and `puffer_res.eifs` must not
   appear.

2. **Initialize and commit (if not already a repo):**

   ```bash
   git init -b main
   git config user.name  "Your Name"
   git config user.email "you@example.com"
   git add .
   git status --short                 # verify only docs/source/tests
   git commit -m "Offline Strinova local server, fake queue and client patch (AI-generated)"
   ```

   The tracked source tree is only a few megabytes (docs + `offline_lua` +
   `unlocks_data.py` + `re/proto`).

3. **Create an empty GitHub repository** (no README/license init to avoid
   conflicts), then:

   ```bash
   git remote add origin git@github.com:<you>/<repo>.git
   git push -u origin main
   ```

4. **Before making it public:**
   - Read [`AI_DISCLOSURE.md`](AI_DISCLOSURE.md) and keep the disclosure
     prominent.
   - Read [`LEGAL.md`](LEGAL.md): do not upload APK/OBB/pak/game dumps; no game
     assets should be in the repo.
   - License: **WTFPL v2** is included as [`LICENSE`](../LICENSE). Note that
     `offline_lua/*.lua` are modified versions of game-owned Lua scripts and
     `re/proto/` is reconstructed from the game binary; those game-derived
     parts remain subject to their owners' rights (`docs/LEGAL.md`).
   - Double-check `strinova-emu/NOTES.md`: it contains historical device
     paths, device serial, captured test keys/config values (MSDK/GCloud
     public app identifiers, etc.) from the reverse-engineering session. It
     does not contain passwords or private credentials, but review if you
     care about device serial/paths. The same applies to device paths in
     `docs/DEVICE_SETUP.md` and `docs/TESTING.md`.

5. **Suggested repo description:** see the end of
   [`AI_DISCLOSURE.md`](AI_DISCLOSURE.md).

## Document map

- Start with `README.md`.
- Architecture/protocol/server/client/build: `ARCHITECTURE.md`, `PROTOCOL.md`,
  `SERVER.md`, `CLIENT_PATCHES.md`.
- Features/testing/device: `FEATURES.md`, `TESTING.md`, `DEVICE_SETUP.md`.
- Tool reference: `TOOLS.md`.
- Provenance/legal/history: `AI_DISCLOSURE.md`, `LEGAL.md`, `HISTORY.md`,
  `strinova-emu/NOTES.md`, `re/REPORT.md`.
- Pre-existing generic toolkit README: `dev-toolchain.md`.
