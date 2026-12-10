---
name: verify-homelab
description: Prove the homelab still works after any change, cleanup, update or reboot. Use before saying a homelab change is done, after editing compose/nginx/cron/systemd, after package or kernel updates, after deleting anything, after a reboot, or when something "looks fine". Runs scripts/verify-homelab.sh and the per-area feature files.
---

# verify-homelab

"Looks fine" is not proof. On 2026-12-03 a cleanup deleted the wildcard certificate and every check that ran said fine: nginx still served it from memory, and certbot logged "No renewals were attempted". This skill exists so that never passes as done again.

Pattern from Lauren Tan's verification skill (poteto/verification-skill-example): one short file per area answering **what exists, how you reach it, how to prove it works, what usually lies**. Open only the file(s) your change touches.

## Steps

1. **Match the change to areas** with the table in `references/features/README.md`. A change can touch several (an nginx change is `nginx` + `certs`; a cleanup is everything it deleted from + `packages`).
2. **Doctor first:** `sudo bash scripts/verify-homelab.sh` (all areas, ~15 s). If something already FAILs before your change, say so; don't blame or credit your change for it.
3. **Make the change.**
4. **Prove it:** `sudo bash scripts/verify-homelab.sh <areas>` (add `--deep` after anything touching certificates). Then do the manual proofs in each matching feature file that the script can't do.
5. **Read "What usually lies"** in each matching file and check those specifically. They are the failures that looked like success before.
6. **Report with evidence:** paste the PASS/FAIL lines. A FAIL is reported as a FAIL, with the output, never smoothed over. If a proof needs the owner (Proxmox UI, a phone off Wi-Fi, a TV), say exactly what they should look at.

## Rules

- Read-only. This skill proves; it doesn't fix. Fixes follow the normal rule: show the exact change, get a yes.
- Private values (the real domain) live in `~/.config/homelab-docs/verify.env`, never in this repo.
- When a new failure mode is found, add it to that area's "What usually lies" **and** add a check line to `scripts/verify-homelab.sh` in the same commit. A mistake that happens twice becomes a check.
- A new service gets a feature file and check lines the day it's added.
