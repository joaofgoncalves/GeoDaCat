# Making a release

1. Raise the version, if that was not done at the start of the milestone, in `server/geodacat/__init__.py`, `pixi.toml` and `web/package.json`. Bring `aidecl.json` up to date too: version, date, tools with model and period, and the shares. Its name, percentages and what it says about human checks are the maintainer's statement, so ask before changing those.
2. `pixi run check-full`, `pixi run package`, `pixi run package-test`. GitHub does the same for Linux on both processors and installs the packages on twelve systems. When the interface looks different, renew the pictures of the README with `web/e2e/pictures.ts`; it says how.
3. Push a tag such as `v0.9.0`. GitHub runs all checks, builds every installer and makes a draft release with eight files and `SHA256SUMS.txt`. A person completes the notes and publishes it.

## Before the first public release

- **Public address:** done. `REPOSITORY` in `server/geodacat/updates.py` and `project.repository` in `aidecl.json` hold it. A fork must change both, or it offers the versions of this project.
- **Download:** change the paragraph "Get it" in `README.md`, which says that there is no release yet.
- **Weaknesses:** before a release, run `npm audit` in `web/`, compare the versions of the Go and Python packages with https://osv.dev, and renew what is affected. The actions in `.github/workflows` are pinned to commits; raise them by hand, with the version behind them.
- **Not a trial version:** `release.yml` marks each draft as a pre-release, which GeoDaCat does not offer as an update. Take that mark away when publishing.
- **Signing:** Windows warns about programs that nobody signed. [SignPath Foundation](https://signpath.org/terms) signs open-source projects for free. It asks for a public repository, a licence, a page that says who may release, and builds made by GitHub. Only the maintainer can apply.

## Linux

- `packaging/linux/build.py` gathers the parts and packs them. It stops when a library is missing, needs a newer glibc, has a licence that does not fit, or names a folder of the computer that built it.
- Pinned there and to be renewed by hand: the part that starts an AppImage (`STARTER`, with checksums) and `nfpm` (`packaging/linux/go.mod`).
- `test-package.sh` runs only in a container. The systems are listed in `.github/workflows/linux-packages.yml`: take in new versions of Ubuntu, Debian and Fedora, and take out those that get no updates any more.
- The packages are not signed. `dnf` and `zypper` say so, and `SHA256SUMS.txt` is the only proof of what was downloaded.

## Signing

`packaging/build.ps1` signs GeoDaCat.exe, the client and both setup programs when `GEODACAT_SIGN` holds a command:

```powershell
$env:GEODACAT_SIGN = 'signtool sign /sha1 THUMBPRINT /fd sha256 /tr http://timestamp.digicert.com /td sha256 {file}'
```

The programs are signed before they are packed, because a file inside a setup program cannot be signed later. The parts of other projects in `runtime` keep the signatures they came with.

SignPath signs files that GitHub hands over instead of running a command. Its step belongs into `release.yml` once the account exists.
