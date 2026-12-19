# NanoOS Gaming kernel changelog

## 7.3.8.zen1-1 (NanoOS 2.0)

- Update the kernel base from Linux 7.2.9 to Linux 7.3.8 with the Zen 1 patch.
- Port NanoSched burst v4 and v5 to 7.3's flat EEVDF scheduler. Burst weight
  feeds `h_load` at enqueue, running hogs are reweighed with
  `reweight_eevdf`, and the hog protection cap works with PREEMPT_SHORT.
- Refresh the kernel config with 107 options added by Arch linux-zen 7.3.8.
- Build the portable generic, Zen 4 (`znver4`), Zen 5 (`znver5`), and
  x86-64-v4 variants from the same recipe.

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
