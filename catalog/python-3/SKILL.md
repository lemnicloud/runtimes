---
name: use-runtime-python-3
description: Python 3.
---

# Python 3

Runs Python 3.14 apps, with packages installed by `pip`. Pick it for Flask, Django, and other Python servers and workers.

## Prepare the project

- List dependencies in `requirements.txt`, with pinned versions so builds are reproducible. The service redeploys on its own when the runtime is upgraded (Stay Current is on by default). Poetry and uv aren't installed; export a `requirements.txt` from them.
- Install packages in the build with `pip` itself, not `python3 -m pip` or `pip install --user`. `python3` and console scripts such as `gunicorn` then find them at run time. Never install at start: the project directory is read-only while the service runs.
- There is no C compiler, and PyPI has no prebuilt wheels for this platform, so packages with C or Rust extensions fail to install. Examples: `numpy`, `psycopg2` and `psycopg[binary]`, `cryptography`, `pydantic-core` (and so Pydantic 2 and FastAPI), `lxml`. Prefer pure Python packages, such as `pg8000` or `PyMySQL` for databases. Tell the user when the app depends on one of them.
- Listen on `0.0.0.0` and the port in the `PORT` variable.
- The app can write only to a volume or `/tmp`. `/tmp` is cleared whenever the service restarts, sleeps, or is replaced. Keep SQLite databases and uploads on a volume.

## Create and deploy

Read the runtime's tiers and examples first. **Defaults:** the smallest tier (listed first), and 1024 MB for a volume.

```json
["--namespace", "<slug>", "runtime", "show", "python-3"]
```

From a repository, pass the build yourself. When `--start` is omitted, the start command is `python3 main.py`. For a web framework, pass a production server:

```json
["--namespace", "<slug>", "service", "create", "web", "--runtime", "python-3", "--tier", "<tier>", "--repo", "<url>", "--build", "pip install -r requirements.txt", "--start", "gunicorn -b 0.0.0.0:$PORT app:app"]
```

```json
["--namespace", "<slug>", "service", "deploy", "web"]
```

Other start commands: an ASGI app `uvicorn app:app --host 0.0.0.0 --port $PORT`; Django `gunicorn -b 0.0.0.0:$PORT mysite.wsgi`. The server must be listed in `requirements.txt`. For Django, add `python3 manage.py collectstatic --noinput` to the build and set `ALLOWED_HOSTS` to the service's host name.

For a single file in the Code editor, use `main.py`; the start command is filled in. The editor can't install packages, so use only the standard library. Start from the example source that `runtime show` returns.

```json
["--namespace", "<slug>", "service", "create", "web", "--runtime", "python-3", "--tier", "<tier>", "--source-filename", "main.py", "--source-code", "<code>"]
```

A background process with no HTTP server, such as a queue consumer, is a worker: add `"--type", "worker"` and keep it in the foreground.

## Everyday tasks

- Set variables: `["env", "set", "web", "DATABASE_URL=...", "--secret", "DATABASE_URL"]`. The service redeploys with them.
- Keep a SQLite database or uploads on a volume, at the absolute path `/srv/data`:

```json
["--namespace", "<slug>", "volume", "create", "web-data", "--service", "web", "--mount", "data", "--size", "1024"]
```

- Read logs with `service logs web` and build output with `release log web`.

## Troubleshooting

- `ModuleNotFoundError` at start: the build didn't install it. Add it to `requirements.txt`, check that `--build` is `pip install -r requirements.txt`, and redeploy.
- `gunicorn: not found` or `uvicorn: not found`: the server isn't in `requirements.txt`.
- Build fails with `error: command 'cc' failed`, a missing compiler, or a missing Rust toolchain: a package builds an extension. Replace it with a pure Python alternative.
- Service never becomes healthy: the server listens on `127.0.0.1` or a fixed port. Bind `0.0.0.0` and `PORT`.
- Writes fail with a read-only error: write to a volume path or `/tmp`.
