# Network and access

**What exists:** Tailscale on the VM and host; nginx sites resolve to the VM's Tailscale IP; SSH and the Proxmox UI on the LAN as the way in when Tailscale breaks; Samba shares `games` and `transfer` (one named user, LAN + tailnet only); VNC only on the Tailscale IP.

**How you reach it:** Tailscale for everything private; LAN for SSH and Proxmox.

**Prove it works:**
- `verify-homelab.sh network`.
- After binding or firewall changes: `ss -tlnp` and test the port from a device that **should** be refused, not only one that should get in.

**What usually lies:**
- **IPv6 skips NAT.** A service on `[::]` can be reachable from the internet even when IPv4 is fine (VNC, 2026-11-23). Check `[::]` listeners, not only `0.0.0.0`.
- **`-noipv6` didn't stop x11vnc's IPv6 listener.** Trust `ss`, not the flags.
- Docker-published ports can bypass host firewalls, and IPv6 connections through docker-proxy show up with Docker's address, which can skip "trusted subnet" logins.
