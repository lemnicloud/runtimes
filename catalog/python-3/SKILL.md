---
name: use_runtime_python_3
description: Runtime guide for Python 3 services: Python 3.14.10, the /srv/.venv virtualenv behavior, pip builds, start commands, PORT binding. Load when creating, configuring, deploying, or debugging a service on the python-3 runtime.
---

# Python 3 runtime

## What it is
- Code runtime based on `base-15-1-r7`. Package `python314-3.14.10_1`. Runs as user `python`, shell `/usr/local/bin/angelcloud-shell`.
- Environment preset: `PATH=/srv/.venv/bin:/usr/local/python/bin:/usr/local/bin:/usr/bin:/bin` and `PYTHONUNBUFFERED=1` (prints reach logs immediately).
- Minimum 0.5 CPU and 512 MB. On-demand eligible (public web only). Not private, no volume required, not compiled.

## Virtualenv behavior (important)
- `/usr/local/python/bin/pip` creates the virtualenv `/srv/.venv` the first time it runs, then installs into it. `pip`, `pip3`, `pip3.14` are the same wrapper.
- `/usr/local/python/bin/python` (also `python3`, `python3.14`) runs the venv interpreter when `/srv/.venv` exists, otherwise `/usr/local/bin/python3.14`. Both wrappers unset `PYTHONHOME` and put the venv `bin` on `PATH`.
- `/srv` is read-only at run time, so install packages in the build script. Console scripts like `gunicorn` or `uvicorn` are then on `PATH`.

## Build and start
| Setting | Repository service | Code editor service |
| --- | --- | --- |
| Start command | `python3 main.py` | `python3 main.py` |
| Source file | your repo | `main.py` |
| Build script | `pip install -r requirements.txt` | empty (standard library only) |

Examples: `uvicorn app:app --host 0.0.0.0 --port $PORT`, `gunicorn -b 0.0.0.0:$PORT app:app`. Prefer plain `pip` so packages land in `/srv/.venv`.

## Port and binding
Default service port 3000, exported as `PORT`. Starter:
```python
import os
from http.server import BaseHTTPRequestHandler, HTTPServer
class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path != "/":
            self.send_error(404); return
        self.send_response(200); self.send_header("Content-Type", "text/plain"); self.end_headers()
        self.wfile.write(b"Hello from angelbase!")
HTTPServer(("0.0.0.0", int(os.getenv("PORT", 8080))), Handler).serve_forever()
```

## Pitfalls
- Binding `127.0.0.1` makes the service unreachable.
- Packages that need a C toolchain may fail to build; pick wheels or pure Python packages.
- Writes (embedded database files, uploads, caches) must go to a volume or `/tmp`.

## Platform rules that apply to every code runtime

- Web service: set `type` to `web` and `port` (platform default for your own code is 3000). The platform exports `PORT` with that value. The process must listen on `0.0.0.0:$PORT`, never `127.0.0.1`. A `worker` has no port and no inbound traffic.
- `/srv` (the checked-out source plus build output) is read-only at run time. Install dependencies and generate assets in `build_script`, not at start. Persistent data goes on a volume mounted under `/srv/<mount path>` (create it with `volumes create`). `/tmp` and `/var/tmp` are scratch and vanish when the cell is replaced.
- A service with a volume runs exactly one cell and has a short interruption on each deploy. Without a volume, new cells start before old ones stop.
- `build_script` runs after checkout from the working directory (`root_dir`) with the service's environment. A failing command aborts the deploy and the previous release keeps running. Defaults: 5 minute limit and 1 GB disk outside `/srv` and the build cache. Never start daemons or watchers in the build; they are killed when it ends. `$ANGEL_BUILD_CACHE` is a directory that survives between builds for custom caches.
- `entrypoint` is the start command. It runs from the working directory and must stay in the foreground.
- Repository service: set `repo_url`, `ref`, optional `root_dir`, `build_script`, `entrypoint`. Private repositories use a Git secret (`git_secret`), never credentials in the URL. Code editor service: set `source_filename` (one filename, no directories) and `source_code` (single file, up to 512 KB). A service uses either a repository or the editor, never both.
- The runtime cannot be changed after creation. Environment variables: `services set-env` replaces the whole list, so send every variable to keep. Mark credentials `secret`, and use `"stage": "build"` for variables the build needs.
- Before creating, read `platform runtimes --runtime <slug> --format json` for the exact `example_*` fields and the smallest tier per model. Use the smallest tier unless the user asks otherwise. Then follow `service-create` and `service-deploy`.
- If `stay_current` is on, the service is rebuilt automatically when this runtime is upgraded, so builds must be reproducible.
