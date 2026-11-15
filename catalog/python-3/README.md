# python-3

`/usr/local/python/bin/python` runs `/srv/.venv` when that virtualenv exists. Otherwise it runs `/usr/local/bin/python3.14`.

`/usr/local/python/bin/pip` creates the virtualenv the first time it is missing, then runs that env's pip.

Both wrappers put the virtualenv `bin` directory on `PATH` and unset `PYTHONHOME`.

`setup/000.sh` adds `python3`, `python3.14`, `pip3`, and `pip3.14` next to those two binaries.

## Environment

| Variable | Value |
|---|---|
| `PATH` | `/srv/.venv/bin:/usr/local/python/bin:/usr/local/bin:/usr/bin:/bin` |
| `PYTHONUNBUFFERED` | `1` |
