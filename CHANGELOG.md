# NanoOS Gaming kernel changelog

## 7.2.9.zen1-6 (NanoOS 2.0, 2026-12-09)

- Packages renamed without "linux-": nanoos-gaming, nanoos-gaming-zen,
  nanoos-gaming-zen5, nanoos-gaming-v4 (replace the linux-nanoos-gaming* names).
- New CPU builds: Zen 5 (-march=znver5) and x86-64-v4, next to generic and
  Zen 4/5; Zen builds published in nanoos-gaming-znver4 / -znver5.
- nvidia-open split package: NVIDIA open modules signed with the kernel's
  build key (Easy Anti-Cheat Linux v2 / lockdown=integrity without a DKMS key).
- Transparent huge pages: madvise (was always) for steadier memory behaviour.
- NanoSched v5, ThinLTO + AutoFDO, sched_ext, NTSYNC as before.


No releases on this branch yet.
