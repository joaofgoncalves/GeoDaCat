# Making a release

1. Raise the version, if that was not done at the start of the milestone, in `server/geodacat/__init__.py`, `pixi.toml` and `web/package.json`. Bring `aidecl.json` up to date too: version, date, tools with model and period, and the shares. Its name, percentages and what it says about human checks are the maintainer's statement, so ask before changing those.
2. `pixi run check-full`, `pixi run package`, `pixi run package-test`.
3. Push a tag such as `v0.9.0`. GitHub builds the installer and makes a draft release. A person completes the notes and publishes it.

## Before the first public release

- **Public address:** put `owner/name` of the repository into `REPOSITORY` in `server/geodacat/updates.py`. Until then GeoDaCat does not offer to look for updates. Add the address as `project.repository` in `aidecl.json`.
- **Signing:** Windows warns about programs that nobody signed. [SignPath Foundation](https://signpath.org/terms) signs open-source projects for free. It asks for a public repository, a licence, a page that says who may release, and builds made by GitHub. Only the maintainer can apply.

## Signing

`packaging/build.ps1` signs GeoDaCat.exe, the client and both setup programs when `GEODACAT_SIGN` holds a command:

```powershell
$env:GEODACAT_SIGN = 'signtool sign /sha1 THUMBPRINT /fd sha256 /tr http://timestamp.digicert.com /td sha256 {file}'
```

The programs are signed before they are packed, because a file inside a setup program cannot be signed later. The parts of other projects in `runtime` keep the signatures they came with.

SignPath signs files that GitHub hands over instead of running a command. Its step belongs into `release.yml` once the account exists.
