# NanoOS channel: `nanoos-apps`

NanoOS desktop apps and tools: Welcome, Control Center, Game Mode and future apps.

**Pushing here triggers package CI.** Put each app's recipe in `packages/<package-name>/PKGBUILD` (plus its source or a pinned source URL). GitHub Actions can publish packages to the signed **`nanoos`** pacman repository (release `repo-nanoos`) when its signing secret is configured. The private signing key is currently kept local and CI publishing remains disabled.

- Bump `pkgver`/`pkgrel` for every update; pacman only installs newer versions.
- No epoch (`1:`) in versions: GitHub cannot store `:` in file names.
- Manual signed publishing uses the local GPG home with the current NanoOS repository signer. Never commit or paste an exported private key.

Current source recipes: `nanoos-apps` 3.3.2-2 and `nanoos-repo-meta` 2.6-2. CI publishing is disabled; release feeds are signed and published locally.
