# NanoOS Gaming kernel 7.2.9.zen1-6 (NanoOS 2.0)

Built from this recipe with the AutoFDO profile (`NANOOS_AUTOFDO_PROFILE`),
once per CPU target:

| `NANOOS_CPU_TARGET` | Package | Compiled for | Repository |
|---|---|---|---|
| `generic` | `nanoos-gaming` | every x86-64 CPU | `nanoos-gaming` |
| `v4` | `nanoos-gaming-v4` | x86-64-v4 (AVX-512) | `nanoos-gaming` |
| `zen` | `nanoos-gaming-zen` | AMD Zen 4/5 (`-march=znver4 -mtune=znver5`) | `nanoos-gaming-znver4` |
| `zen5` | `nanoos-gaming-zen5` | AMD Zen 5 (`-march=znver5`) | `nanoos-gaming-znver5` |

Each build makes the kernel, `-headers` and `-nvidia-open` (NVIDIA open modules
620.85.02 signed with the build's module key, loadable under kernel lockdown).
Packages replace the pre-2.0 `linux-nanoos-gaming*` names.
