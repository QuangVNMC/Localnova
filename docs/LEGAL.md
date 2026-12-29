# Legal and safety notice

> This is not legal advice. If you plan to publish or distribute anything
> beyond your own private use, consult a qualified lawyer in your
> jurisdiction.

## Purpose

This project was created for **interoperability, offline preservation, and
research/education**: allowing a locally owned and installed copy of the
Strinova Android client (0.1.1.11) to keep functioning without the official
servers, and to run a local single-player/bot match. It is an unofficial
fan/research project.

## No affiliation or game assets

- **Strinova** and all related marks, artwork, code, audio, Lua scripts, data
  tables, APKs, OBBs, paks, and other assets are the property of Dreamsky /
  their respective owners.
- This project is **not affiliated with, endorsed by, or sponsored by**
  Dreamsky, the Strinova developers, or their partners.
- The repository intentionally contains **no game binaries or game asset
  dumps**: no APK, OBB, `.pak`, `.uasset`, `.uexp`, decompiled game source
  dumps, extracted DataTables, or patch files. `Game/`, builds, and dumps are
  gitignored.
- To build or run the patched client you must supply your **own legally
  obtained copy** of the game and its resource content.
- Some tracked files are game-derived for interoperability:
  - `strinova-emu/tools/offline_lua/*.lua` — modified versions of game Lua
    scripts (required for the client patch);
  - `re/proto/` — protocol definitions reconstructed from the client binary,
    plus generated Python bindings and catalog metadata;
  - `unlocks_data.py` — IDs/constants extracted from game data tables;
  - `upd_s1.bin`, `upd_s3.bin`, `tconnd_reply.bin` — small captured protocol
    response templates.
  Keep that in mind when publishing or redistributing the repository.

## Acceptable use

- Use this only with a game copy you legally own, on your own device, for
  private/offline research and preservation.
- **Do not** use it to connect to, interfere with, or bypass payments or
  security on official servers.
- **Do not** distribute modified game binaries (patched APK/OBB/paks) or
  game assets; share the build instructions and patches instead.
- **Do not** use the patched client online or as a basis for cheating in
  multiplayer. The native patches disable integrity/signature checks and force
  network endpoints to loopback, making the build unsuitable for online play.

## Reverse engineering and local modification

Reverse engineering for interoperability may be lawful in some jurisdictions
and restricted in others; the rules depend on where you live and the terms
you agreed to. You are responsible for complying with applicable law, the
game's terms of service, and GitHub's terms/policies when you publish or use
this repository.

## Privacy / credentials

- The repository contains no real user account credentials, payment data, or
  private server keys.
- It includes a debug Android signing keystore (`debug.keystore`, password
  `android`) used for the patched APK; it is not secret and only suitable for
  testing/debug builds.
- Protocol captures and docs include public client identifiers (app keys,
  package names) and captured protocol templates from the client session.
- `strinova-emu/NOTES.md` and docs include the test device serial and local
  paths. Review before making the repo public if that matters to you.

## No warranty

The project is AI-generated and provided **“as is”**, without any express or
implied warranty, including merchantability, fitness for a particular purpose,
or non-infringement. The authors/contributors are not liable for any damage to
your device, data, account, or legal standing arising from its use. Use at
your own risk, with backups.

## License status

Original work in this repository is released under the **Do What The Fuck You
Want To Public License, Version 2 (WTFPL v2)** — see [`../LICENSE`](../LICENSE).
Third-party tools and game-derived components (including modified game Lua
scripts, reconstructed protocol metadata, and captured protocol templates)
remain subject to their respective owners' rights; the WTFPL grant applies only
to the extent the authors can license their contributions.
