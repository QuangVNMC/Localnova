> **Note:** this is the pre-existing workspace toolchain README, kept for reference. It describes the generic Android/UE reverse-engineering tools used while building the project, not the Strinova offline emulator itself. See the repository root `README.md` for the project documentation.

# Android APK + Unreal Engine Reverse Engineering Toolkit

Self-contained, no-root toolchain (`PS_HOME`, the folder containing this README).
Linux x86_64, portable **JDK 21** included — no system Java, no pacman/sudo needed.

```bash
source ./activate.sh   # adds everything to PATH
```

## What's installed

| Tool | Version | Purpose | Command |
|---|---|---|---|
| jadx | 1.5.6 | DEX → readable Java source (best all-round) | `jadx -d out app.apk` |
| jadx-gui | 1.5.6 | GUI browser / cross-references | `jadx-gui app.apk` |
| apktool | 3.0.3 | Decode/rebuild resources + smali, edit & repack | `apktool d app.apk` / `apktool b dir` |
| baksmali | 3.0.10 | DEX → smali (standalone) | `baksmali d app.apk -o out` |
| smali | 3.0.10 | smali → DEX (standalone) | `smali a dir -o out.dex` |
| dex2jar | 2.4 | DEX → JAR for Java decompilers | `dex2jar app.apk -o app.jar` |
| CFR | 0.152 | Very strong JAR/class decompiler | `cfr app.jar --outputdir out` |
| Procyon | 0.6.0 | Alternative decompiler (good on odd bytecode) | `procyon app.jar -o out` |
| JD-GUI | 1.6.6 | GUI JAR decompiler | `jd-gui app.jar` |
| aapt2 | 9.4.1 | Inspect manifest/resources, dump badging | `aapt2 dump badging app.apk` |
| uber-apk-signer | 1.3.0 | zipalign + sign (debug or custom keystore) | `apksigner sign --apks app.apk` |
| Ghidra | 12.1.4 | Native `lib*.so` / ARM reversing & decompiler | `ghidra` (GUI) / `analyzeHeadless` |
| platform-tools | 37.0.1 | adb / fastboot | `adb devices` |
| frida + frida-tools | 17.24.3 | Dynamic instrumentation | `frida-ps -U`, `frida-trace` |
| frida-server | 17.24.3 | On-device hooking agent (arm64 + x86_64) | `frida-push` |
| APKiD | 3.2.0 | Detect packers/obfuscators/protectors | `apkid app.apk` |
| Androguard | 4.1.4 | Python APK/DEX analysis library + CLI | `androguard` |
| objection | 1.12.5 | Runtime exploration (SSL pinning, root detection) | `objection -g pkg explore` |
| repak | 0.2.3 | **UE4 .pak** list/unpack/pack, AES keys | `repak unpack game.pak` |
| u4pak | git | Legacy .pak (v1–v7, UE < 4.22) unpack/pack | `u4pak unpack game.pak` |
| FModel | 4.4.4 | Browse/extract UE4/UE5 assets (Wine) | `fmodel` |
| UAssetGUI | 1.1.0 | Edit `.uasset` via JSON round-trip (Wine) | `uassetgui` |
| umodel (UE Viewer) | 2023 | Export meshes/textures/animations (Wine) | `umodel` |
| vgmstream | r2117 | `.wem`/`.bnk`/`.ubulk` audio → WAV | `vgmstream -o out.wav x.wem` |
| retoc | 0.1.5 | UE5 IoStore `.utoc`/`.ucas` | `retoc info x.utoc` |

## Layout

```
PS/
├── activate.sh          # source this
├── bin/                 # launchers (jadx, apktool, baksmali, ...)
├── tools/               # jdk-21, jadx, apktool.jar, smali, dex-tools,
│                        # cfr, procyon, jd-gui, aapt2, ghidra_*, platform-tools
│                        # repak, retoc, u4pak, umodel, vgmstream,
│                        # windows/ (FModel, UAssetGUI) + wineprefix/
├── venv/                # not used — see PS_VENV below
├── downloads/           # original archives (safe to delete)
└── README.md
```

The Python venv lives **outside** this tree, on the ext4 home partition:
`/home/quang/Python_venv/Localnova` (override with `PS_VENV=/path`).
Keeping it off the NTFS/FUSE mount avoids the broken symlinks, lost exec bits
and `Operation not permitted` errors that `python -m venv` hits there.
It contains frida 17.24.3 + frida-tools, apkid 3.2.0, androguard 4.1.4 and
objection 1.12.5.

## Typical workflows

### 1. Static look-around
```bash
aapt2 dump badging app.apk          # package, version, permissions, SDK
apkid app.apk                       # packer / obfuscator detection
jadx -d out-java --no-res app.apk   # readable Java
```

### 2. Read + patch + rebuild
```bash
apktool d -f app.apk -o src                   # resources + smali
# edit smali / AndroidManifest.xml / res/*
apktool b src -o patched.apk                  # rebuild
apksigner sign --apks patched.apk             # zipalign + debug signature
adb install -r patched.apk
```

### 3. DEX-level surgery
```bash
baksmali d app.apk -o smali_out
smali a smali_out -o classes.dex
```

### 4. JAR pipeline (worse readability than jadx, sometimes better coverage)
```bash
dex2jar app.apk -o app.jar
cfr app.jar --outputdir cfr_out
procyon app.jar -o procyon_out
```

### 5. Native code (`lib/arm64-v8a/*.so`)
```bash
ghidra                                   # GUI, then File > Import
analyzeHeadless /tmp/gh proj -import libfoo.so   # scripted
```

### 6. Dynamic analysis (rooted device / emulator)
```bash
adb devices
frida-push                 # pushes matching frida-server, starts it
frida-ps -U                # list running apps
frida-trace -U -f com.example.app -i "open*"
objection -g com.example.app explore
```

## Unreal Engine 4 (Android) workflow

Where the paks are: `assets/` inside the APK, or on-device under
`/sdcard/Android/data/<package>/files/` (UE4 games usually ship `*.pak` +
optional `.sig`; OBB expansions keep them in `Android/obb/<package>/`).

```bash
unzip -l game.apk | grep -i '\.pak'          # locate paks inside an APK
repak info  game.pak                          # version, mount point, encryption
repak list  game.pak | head                   # file index
repak unpack game.pak -o unpacked             # unencrypted
repak unpack game.pak -o unpacked --aes-key 0x<64 hex chars>   # encrypted
```

`--aes-key` accepts 32-byte hex or base64. The key lives in the game's
`libUE4.so`/`libUnreal.so`; FModel can also store/discover it per game.
`repak unpack` also takes `--strip-prefix`, `-i <filter>`, `-f`.

### Browse / export assets
```bash
fmodel                       # GUI: add game folder, set AES key, export
umodel -path /path/to/Game -game=ue4.27    # GUI viewer/exporter
uassetgui                    # asset editor GUI
```

UAssetGUI headless round-trip (edit JSON, rebuild the .uasset):
```bash
uassetgui tojson   MyAsset.uasset MyAsset.json 4.27
uassetgui fromjson MyAsset.json   MyAsset.uasset
```

Audio (`.wem`, `.bnk`, `.ubulk`):
```bash
vgmstream -o voice.wav voice.wem
```

### Repack
```bash
repak pack --version V11 --mount-point "../../../Game/Content/" unpacked mod.pak
```
Use `V11` for UE 4.22+, `V8B` (default) for older titles. `repak pack` writes
unencrypted paks; the game must be able to read unencrypted paks (usually fine
when the original index was unencrypted, otherwise patch the loader or keep the
original key setup).

- Old paks (v1–v7, UE < 4.22): `u4pak info|list|unpack|pack`.
- UE5 `.utoc`/`.ucas`: `retoc info|list|unpack|to-zen` (AES key supported).

## Notes

- `jadx` may print `finished with errors, count: N` — normal for obfuscated/optimised DEXs; check the generated sources anyway.
- `apksigner` = uber-apk-signer (not Google's apksigner); it also zipaligns. For a release keystore:
  `apksigner sign --ks my.keystore --ksAlias alias --apks app.apk` (see `--help`).
- Ghidra 12.1.4 requires Java 21+; the bundled JDK satisfies it. `ghidraRun` needs a graphical session.
- `frida-push` assumes the device is rooted (`su` available). For non-rooted devices, use `objection patchapk` or repackage with the Frida gadget.
- FModel / UAssetGUI / umodel are Windows builds running in a **local Wine prefix** at `tools/wineprefix` (kept inside this folder). .NET 8 + .NET 10 runtimes, `corefonts` and `micross` are preinstalled there — `micross` is required by UAssetGUI, without it it exits silently.
- Set `WINEPREFIX` yourself only if you want a different prefix; the launchers default to the bundled one.
- Everything lives inside this folder (except `~/.config/ghidra` user settings and the Gradle-less Ghidra cache).
- `downloads/` (~1 GB) holds the original archives; delete it if you need space.
