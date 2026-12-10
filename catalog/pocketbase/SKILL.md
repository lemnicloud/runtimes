---
name: use-runtime-pocketbase
description: PocketBase.
---

# PocketBase

An open-source backend in one file: database, sign-in, file storage, and an admin dashboard. It runs as a public web service with its data on a volume.

## Before you start

**Defaults:** a name from the user's request (here `pb`), the smallest tier from `runtime show pocketbase`, and a 1024 MB volume.

## Create and set up

1. Create the service, attach a volume (without one, data is lost on redeploy), and deploy. If the deploy returns early, run the `next` command it prints.
```json
["--namespace", "<slug>", "service", "create", "pb", "--runtime", "pocketbase", "--tier", "<tier>"]
["--namespace", "<slug>", "volume", "create", "pb-data", "--service", "pb", "--size", "<MB>"]
["--namespace", "<slug>", "service", "deploy", "pb"]
```
2. Create the first administrator. It becomes available once PocketBase has initialized its data after the deploy; if it says it is waiting, retry shortly. The password is generated and printed once: show it to the user once.
```json
["--namespace", "<slug>", "action", "run", "pb", "superuser.create", "--email", "<email>"]
```
3. Give the user `<url>/_/`, the admin dashboard, with `url` from `service show pb`.

## Everyday tasks

- **Add an administrator:** run `superuser.create` with a new email. An existing email is rejected; its password is not changed.
- **Lost administrator password:** another administrator can change it in the dashboard, or the user runs `pocketbase superuser upsert <email> <new password> --dir /srv/data/pb_data` in the console's Shell tab.
- **Hooks and static files:** `*.pb.js` hooks go in the volume's `pb_hooks` folder, static files in `pb_public`. The user edits them with the console's volume file browser; then redeploy with `service deploy pb`.
- **Private network:** other services on it reach `http://pb.<network>.internal:8090`.

## Backups

A snapshot holds the database, hooks, and static files. To restore, confirm with the user, restore into a new volume, detach the old one, and attach the new one. The service restarts by itself. Keep the old volume until the user confirms.
```json
["--namespace", "<slug>", "snapshot", "create", "pb-data", "<snapshot name>"]
["--namespace", "<slug>", "snapshot", "restore", "pb-data", "<snapshot name>", "--name", "pb-data-restored"]
["--namespace", "<slug>", "volume", "update", "pb-data", "--service", ""]
["--namespace", "<slug>", "volume", "update", "pb-data-restored", "--service", "pb", "--mount", "data"]
```

## Troubleshooting

- **"Administrator could not be created":** the email exists or the password is invalid.
- **Data gone after a deploy:** no volume was attached.
- **Hook changes ignored:** redeploy.
- **Other errors:** read `service logs pb`.
