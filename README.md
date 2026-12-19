# GeoDaCat

A local catalogue for geospatial data on Windows. GeoDaCat scans the folders you choose, records what each dataset is and where on Earth it lies, and lets you find it again by text or on a map. It never changes your data, and nothing leaves your network.

**Status:** early development. The current build installs, opens and checks that its libraries work. It cannot catalogue data yet. The [roadmap](docs/plan/ROADMAP.md) shows what comes when; version 0.1 is the first one meant for testers.

## Build it yourself

You need Windows 10 or 11 (64-bit), [pixi](https://pixi.sh) and, for the installer, [Inno Setup 6](https://jrsoftware.org/isinfo.php). pixi fetches everything else.

```powershell
winget install prefix-dev.pixi JRSoftware.InnoSetup
```

| Command | Result |
|---|---|
| `pixi run dev` | Runs GeoDaCat at http://127.0.0.1:8737 |
| `pixi run check` | Runs all quick checks |
| `pixi run package` | Builds the installer in `dist\` |
| `pixi run package-test` | Installs, checks and uninstalls it |

## Contribute

Read [AGENTS.md](AGENTS.md) first. It holds the rules for people and coding agents alike. What GeoDaCat must do is in the [specification](docs/SPEC.md), and the reasons for the main choices are in [docs/adr](docs/adr).

## Licence

The source code is under [Apache-2.0](LICENSE).
