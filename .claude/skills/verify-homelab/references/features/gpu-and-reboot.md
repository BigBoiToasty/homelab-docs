# GPU and reboots

**What exists:** RTX 2060 Super passed through to the VM; NVIDIA 615 driver from DKMS for each installed kernel; `/etc/modprobe.d/blacklist-nouveau.conf` + `nvidia.conf` (also inside the initramfs); `nvidia-container-toolkit`. Users: Ollama, Jellyfin (transcode), Wolf (encoder), nvidia-exporter. Auto-updates never install `linux-image-*` or NVIDIA packages (headers can still arrive).

**How you reach it:** `nvidia-smi`; through the apps above.

**Prove it works:**
- Before a reboot: `verify-homelab.sh gpu` (driver built for the **newest** installed kernel, nouveau blacklisted in **its** initramfs). Both must PASS or the reboot loses the GPU.
- After a reboot: the full sweep. Wolf needs a test stream (owner, Retroid) and its log must say `nvcodec`.

**What usually lies:**
- **Removing a package only bites at the next reboot.** The Dec 3 purges couldn't be judged until the boot files were checked.
- **DKMS can build for a kernel that isn't installed** (headers only). The check uses `/boot/vmlinuz-*`, which is what actually boots.
- **Wolf caches a broken NVIDIA plugin** after a driver change and silently falls back to the CPU encoder (`x264`). Fix in `services/game-streaming.md`.
- Jellyfin "works" without the GPU too, just slowly. Check a transcode in its dashboard if it matters.
