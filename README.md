# CoreFetch Community

[العربية](README.ar.md) · [Browse the store](https://corefetch.siwane.xyz/) · [Suggest an app](https://github.com/elhizazi1/CoreFetch-Community/issues/new?template=suggest.yml) · [Review queue](https://github.com/elhizazi1/CoreFetch-Community/issues?q=is%3Aissue+is%3Aopen)

Found a Shizuku app that CoreFetch missed? Suggest it here with one public link: GitHub, GitLab, F-Droid, IzzyOnDroid or Google Play. You do not have to be the developer.

1. Search the store and open issues first to avoid duplicates.
2. Submit one app per issue. Include the source link (see the table below), a stable release with an APK for GitHub links, and a short explanation of how the app uses Shizuku. A link to documentation or code helps.
3. Watch your issue. The bot checks that the project and its stable APK are available. A maintainer reviews the evidence before the private catalog scanner takes over.

| Status | Meaning |
| --- | --- |
| `needs-review` | The request passed the first checks and is waiting for a maintainer. |
| `needs-info` | A required field, public repository, or eligible stable APK could not be verified. Edit the issue to try again. |
| `catalog-approved` | A maintainer approved the official repository for scanning. This is not a guarantee of listing. |

Maintainers: after checking the publisher and Shizuku evidence, comment with `/approve https://github.com/OWNER/REPO`. The repository owner runs this command. If a request is a duplicate, link the original listing or issue and close it. Never post tokens, personal details, or unofficial APK mirrors.

| Source | Link format | What happens after approval |
| --- | --- | --- |
| GitHub | `https://github.com/OWNER/REPO` + a stable release link | Scanned with the normal APK, signing and Shizuku checks. |
| GitLab | `https://gitlab.com/GROUP/PROJECT` | Its release APK is downloaded, signature-checked and scanned. |
| F-Droid | `https://f-droid.org/packages/PACKAGE/` | Listed from the signed F-Droid index after the APK check. The owner must state the dependency type. |
| IzzyOnDroid | `https://apt.izzysoft.de/fdroid/index/apk/PACKAGE` | Same as F-Droid, from the signed IzzyOnDroid index. |
| Google Play | `https://play.google.com/store/apps/details?id=PACKAGE` | A link card only, with no APK download. The owner must state the dependency type. |

For F-Droid, IzzyOnDroid and Google Play the repository owner writes the dependency type in the approval: `/approve LINK mandatory` (or `optional`, `secondary`). A separate `/role optional` comment also works. For GitHub and GitLab it is optional: without it the scanner decides, and if the scan cannot confirm, the app appears as unconfirmed with its download.

The catalog bot stays private. It pulls only approved repository references and applies its normal APK, signing, and Shizuku checks.
