---
name: use_runtime_pocketbase
description: Runtime guide for PocketBase services: public web app on port 8090, data volume, first administrator operation, data directories, and day-2 tasks. Load when creating, setting up, or operating a PocketBase service.
---

# PocketBase runtime (application)

## What it is
- Ready-made application, PocketBase 0.42.3 (single binary backend with database, auth, file storage, admin UI), installed at `/usr/local/bin/pocketbase`, entrypoint `angelcloud-pocketbase`. Runs as UID 1000 (user `pocketbase`).
- **Public web service** on default port 8090 (`PORT` is required by the script and comes from the service port). On-demand eligible. Not private. Binds `0.0.0.0`.
- **Volume** at mount path `data` (`/srv/data`) is required for persistence. The script creates `/srv/data/pb_data`, `/srv/data/pb_hooks`, `/srv/data/pb_public` even without a volume, but then data is lost when the cell is replaced. Always attach the volume; it limits the service to one cell.
- No required environment variables. No repository, build script, or code editor.
- Serves with `pocketbase serve --dir=/srv/data/pb_data --publicDir=/srv/data/pb_public --hooksDir=/srv/data/pb_hooks --http 0.0.0.0:$PORT`. Hooks (`*.pb.js`) and static files are loaded from the volume, so you can add them through the volume file browser or S3, then restart.
- The standard PocketBase admin dashboard lives under `/_/` on the public URL (upstream behavior).

## First-run sequence (post_install)
1. Create the service (runtime `pocketbase`, volume at `data`) and deploy.
2. `operations list <service>`: `post_install_operations` is `["superuser.create"]`.
3. Invoke **`superuser.create`** ("Create administrator"): `email` (email, max 254) and `password` (8 to 71 characters, `password_random`, 20 recommended). Generate the password, show it once, then poll the run.
4. The user signs in at the public URL (`/_/`).

## Operation behavior
- `superuser.create` is the only operation. It runs `pocketbase --dir=/srv/data/pb_data superuser create` with isolated hook and migration directories, so application hooks are not loaded.
- An existing email is **rejected and its password is not changed**. There is no operation to reset an administrator password; if the user lost it, report that it must be handled in Shell with the PocketBase CLI.
- The CLI briefly has credentials in its argument list; nothing is kept in activity records.


## Invoking
Follow `service-operations` for the mechanics. Generate the password yourself, show it once, and send it in `values`; never read it back or repeat it later.

## Connecting
- Browsers and clients use the public URL.
- Services on the same private network can use `<service>.<network>.internal:8090`.

## Day 2
- Backups: snapshot the volume (captures `pb_data`, `pb_hooks`, `pb_public`). Restore attaches a snapshot as a new volume.
- Official PocketBase releases have no FreeBSD build, which is why this runtime exists; do not try to run it on the `none` runtime.
- Logs: `services logs`.
