"""Publish packages from out-packages/ into a signed NanoOS repo (merged with GitHub's DB).

    python3 publish-apps.py [--repo nanoos|nanoinstall|nanoos-gaming|nanoos-gaming-znver4|nanoos-gaming-znver5|nanoos-handheld] [--publish]
    python3 publish-apps.py --repo nanoos --remove PKGNAME [--publish]
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path.home() / "NanoOS-Gaming/nanoos-installer/nanoos-gaming-rc20/tools/nanorepo"))
import publish as nanorepo

name = sys.argv[sys.argv.index("--repo") + 1] if "--repo" in sys.argv else "nanoos"
if name == "nanoos":
    spec = dict(nanorepo.REPOSITORIES["nanoos"])
elif name == "nanoos-gaming":
    spec = dict(nanorepo.REPOSITORIES["nanoos-gaming"])
elif name == "nanoinstall":
    spec = {"tag": "repo-nanoinstall",
            "title": "NanoOS repository: nanoinstall (NanoOS tools and apps)"}
elif name == "nanoos-gaming-znver4":
    # Like CachyOS' znver4 repos: packages compiled for AMD Zen 4/5
    # (-march=znver4). Zen 4/5 PCs list it above Arch's [core] (nanoos-repo-meta).
    spec = {"tag": "repo-nanoos-gaming-znver4",
            "title": "NanoOS repository: nanoos-gaming-znver4 (packages built for AMD Zen 4/5)"}
elif name == "nanoos-gaming-znver5":
    # Packages compiled for AMD Zen 5 (-march=znver5); listed first on Zen 5.
    spec = {"tag": "repo-nanoos-gaming-znver5",
            "title": "NanoOS repository: nanoos-gaming-znver5 (packages built for AMD Zen 5)"}
elif name == "nanoos-handheld":
    spec = {"tag": "repo-nanoos-handheld",
            "title": "NanoOS repository: nanoos-handheld (handheld kernel, hhd, Gaming Mode, nanoos-power)"}
else:
    raise SystemExit("unknown repo " + name)
if name == "nanoos-handheld":
    # The same files the NanoOS Handheld ISO ships, so ISO and repo agree.
    airootfs = Path.home() / "NanoOS-Handheld/nanoos-handheld/airootfs/usr/local"
    spec["sources"] = [airootfs / "nanoos-handheld-packages", airootfs / "nanoos-handheld-kernel"]
elif name == "nanoos-gaming":
    # Kernels only (generic and v4); apps go to [nanoos] from out-packages.
    spec["sources"] = [Path.home() / "NanoOS-Basic/NanoRepo/out-packages-gaming"]
elif name in ("nanoos-gaming-znver4", "nanoos-gaming-znver5"):
    # Only the packages built for that CPU (staged separately).
    spec["sources"] = [Path.home() / "NanoOS-Basic/NanoRepo" / ("out-packages-" + name.rsplit("-", 1)[1])]
else:
    spec["sources"] = [Path.home() / "NanoOS-Basic/NanoRepo/out-packages"]
nanorepo.OUT = Path.home() / "NanoOS-Basic/NanoRepo/out-repo"
nanorepo.require_signing_key(nanorepo.SIGNING_KEY)

if "--remove" in sys.argv:
    # Drop a package from the published database (its files stay as assets).
    import shutil, subprocess
    package = sys.argv[sys.argv.index("--remove") + 1]
    staging = nanorepo.OUT / name
    if staging.exists():
        shutil.rmtree(staging)
    staging.mkdir(parents=True)
    if not nanorepo.fetch_published_database(name, spec, staging):
        raise SystemExit("repository not published yet")
    db = staging / f"{name}.db.tar.gz"
    nanorepo.run(["repo-remove", "--quiet", "--sign", "--key", nanorepo.SIGNING_KEY, "--verify", str(db), package], cwd=staging)
    assets = []
    for base in (f"{name}.db", f"{name}.files"):
        for suffix in ("", ".sig"):
            link, target = staging / (base + suffix), staging / (base + ".tar.gz" + suffix)
            link.unlink(missing_ok=True)
            shutil.copy2(target, link)
            assets.append(str(link))
    for asset in assets:
        if not asset.endswith(".sig"):
            nanorepo.verify(asset, nanorepo.SIGNING_KEY)
    print(f"  removed {package} from {name}")
    if "--publish" in sys.argv:
        nanorepo.publish(name, spec, assets)
    raise SystemExit(0)

assets = nanorepo.build_repository(name, spec, nanorepo.SIGNING_KEY)
if "--publish" in sys.argv:
    nanorepo.publish(name, spec, assets)
