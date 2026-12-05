---
name: use-runtime-pocketbase
description: PocketBase.
---

# PocketBase runtime (application)

## What it is
- Ready-made application, PocketBase 0.42.3 (single binary backend with database, auth, file storage, admin UI), installed at `/usr/local/bin/pocketbase`, entrypoint `angelcloud-pocketbase`. Runs as UID 1000 (user `pocketbase`).
- **Public web service** on default port 8090 (`PORT` is required by the script and comes from the service port). On-demand eligible. Not private. Binds `0.0.0.0`.
- **Volume** at mount path `data` (`/srv/data`) is required for persistence. The script creates `/srv/data/pb_data`, `/srv/data/pb_hooks`, `/srv/data/pb_public` even without a volume, but then data is lost when the cell is replaced. Always attach the volume; it limits the service to one cell.
- No required environment variables. No repository, build script, or code editor.
- Serves with `pocketbase serve --dir=/srv/data/pb_data --publicDir=/srv/data/pb_public --hooksDir=/srv/data/pb_hooks --http 0.0.0.0:$PORT`. Hooks (`*.pb.js`) and static files are loaded from the volume, so you can add them through the volume file browser or S3, then restart.
- The standard PocketBase admin dashboard lives under `/_/` on the public URL (upstream behavior).

## First-run sequence (setup order)
1. Create the service (`--runtime pocketbase`, here named `pb`), attach the volume with `volume create pb-data --service pb --mount data --size <MB>`, and deploy.
2. `action list pb` shows the setup order: `superuser.create`.
3. Run **`superuser.create`** ("Create administrator") with `--email` (max 254). The password (8 to 71 characters) is generated and printed once; show it to the user once and never repeat it later. If the run returns before it finishes, run the `next` command it prints.
```json
["action", "run", "pb", "superuser.create", "--email", "<email>"]
```
4. The user signs in at the public URL (`/_/`). `service show pb` includes the `url`.

## Action behavior
- `superuser.create` is the only action. It runs `pocketbase --dir=/srv/data/pb_data superuser create` with isolated hook and migration directories, so application hooks are not loaded.
- An existing email is **rejected and its password is not changed**. There is no action to reset an administrator password; if the user lost it, report that it must be handled in Shell with the PocketBase CLI.
- The CLI briefly has credentials in its argument list; nothing is kept in activity records.

## Connecting
- Browsers and clients use the public URL.
- Services on the same private network can use `<service>.<network>.internal:8090`.

## Day 2
- Backups: snapshot the volume (`snapshot create <volume> <name>`; captures `pb_data`, `pb_hooks`, `pb_public`). `snapshot restore <volume> <snapshot> --name <new volume>` restores into a new volume.
- Official PocketBase releases have no FreeBSD build, which is why this runtime exists; do not try to run it on the `none` runtime.
- Logs: `service logs <service>`.
