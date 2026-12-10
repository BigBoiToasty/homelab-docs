# Packages and cleanup

**What exists:** unattended security updates (`52homelab-unattended`: no kernel, no NVIDIA, no reboot); apt pin blocking apt `certbot` (`/etc/apt/preferences.d/no-apt-certbot`); snap certbot; `scripts/find-junk.py` with the protected list `/etc/homelab/protected-paths`.

**How you reach it:** `apt`, `snap`, `find-junk.py --plan <file>`.

**Prove it works:**
- Before deleting anything: `find-junk.py --plan <file>`; only SAFE/LIKELY lines the owner approved get uncommented.
- After adding a container or stack: `verify-homelab.sh packages` fails until its folders are on the protected list and its compose file is read as evidence.
- After: `verify-homelab.sh packages` **plus every area the deleted things belonged to**, and `--deep` if anything near certificates was touched.

**What usually lies:**
- **`DEBIAN_FRONTEND=noninteractive` answers safety questions for you.** certbot's purge asks before deleting live certificates; noninteractive said yes. Never use it (or blind `-y`) on remove/purge.
- **"Unused" images, folders and volumes often aren't:** on-demand images (Wolf), folders used through variables (`mush-deploy`), a named volume whose stack is down (a database).
- **Deletions show up later:** at the next reboot, renewal or restore. That's why the matching areas get checked, not just "it still runs".
