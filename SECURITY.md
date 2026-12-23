# Security

## Report a weakness

Please do not describe it in a public issue. Choose **Report a vulnerability** on the [Security page](https://github.com/joaofgoncalves/GeoDaCat/security) of this repository. If that button is not there, open an issue that only says that you have found a weakness, and wait for an answer before you give details.

Say which version you use, what somebody could do with the weakness, and how to see it. Use invented data, never real files or passwords.

This is a small project without fixed times for an answer. Weaknesses are fixed in the newest version only.

## What GeoDaCat protects

| What | How |
|---|---|
| **Your data** | Folders are only read. The processes that open files have no right to write: on Windows on local drives ([ADR 9](docs/adr/0009-readers-cannot-write.md)), on Linux anywhere, if the kernel is from 2021 or newer ([ADR 23](docs/adr/0023-linux.md)). |
| **Against damaged or hostile files** | Files are opened in processes of their own, with low rights and a time limit, never in the server. |
| **Against websites** | The server listens on this computer only, checks where each request comes from, and lets no other page show it in a frame ([ADR 5](docs/adr/0005-no-login.md)). |
| **Against web services** | Only services that you add are asked. Passwords stay with the server they were given for, and a service on the internet cannot lead to your own network ([ADR 19](docs/adr/0019-web-services-are-sources.md)). |
| **Against others on the same computer** | On Linux, where several people often share one, only you and the administrator are let in. |
| **Your passwords** | Windows keeps them in its Credential Manager, Linux in the keyring of the desktop. Without a keyring they are in a file that only you can read, and GeoDaCat says so. They are not in the catalogue, in backups or in exports. |

## What it does not protect against

- **People on your network, when you let them in.** There is no login and no encryption. Everybody there can see the catalogue, and change it unless you forbid that ([ADR 12](docs/adr/0012-use-from-other-computers.md)). Use this only on a network you trust.
- **Other programs that run under your account.** They can do what you can do.
- **Installers from elsewhere.** They are not signed yet. Take them only from the releases of this repository.
