from pathlib import Path

from runtime import NAME, read_json


def lua_sdk_path(runtime_name):
    catalog = Path(__file__).resolve().parent.parent / 'catalog'
    runtime = read_json(catalog / runtime_name / 'runtime.json')['runtime']
    parent = runtime['parent']
    if not NAME.fullmatch(parent):
        raise ValueError(f'{runtime_name} must declare a parent runtime')
    base = catalog / parent
    manifest = read_json(base / 'runtime.json')['runtime']
    if not (manifest['base'] and manifest['enabled']):
        raise ValueError(f'{runtime_name} must inherit an enabled base runtime')
    sdk = base / 'rootfs/usr/local/share/angelbase/lua'
    if not (sdk / 'angelbase/rpc.lua').is_file():
        raise FileNotFoundError(f'{parent} is missing the Lua RPC SDK at {sdk}')
    return sdk
