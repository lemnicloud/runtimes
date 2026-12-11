#!/bin/sh
set -eu
umask 022

work=$(mktemp -d /tmp/angelbase-odoo-build.XXXXXX)
trap 'rm -rf "$work"' EXIT HUP INT TERM

repo=https://github.com/odoo/odoo.git
ref=20.0
pin_file=/usr/local/share/angelbase/odoo/CORE_COMMIT_PIN
pin=$(cat "$pin_file")
if [ -n "$pin" ]; then
    printf '%s' "$pin" | grep -Eq '^[0-9a-f]{40}$' || {
        echo "odoo: invalid commit pin in $pin_file" >&2
        exit 1
    }
fi

rm -rf /usr/local/odoo-20
mkdir -p /usr/local/odoo-20/src
git init -q /usr/local/odoo-20/src/odoo
git -C /usr/local/odoo-20/src/odoo remote add origin "$repo"
# The catalog pins one commit. Before the first pin, fetch the branch head.
target=${pin:-$ref}
git -C /usr/local/odoo-20/src/odoo fetch --depth 1 origin "$target"
git -C /usr/local/odoo-20/src/odoo checkout -q --detach FETCH_HEAD
commit=$(git -C /usr/local/odoo-20/src/odoo rev-parse HEAD)
printf '%s' "$commit" | grep -Eq '^[0-9a-f]{40}$' || {
    echo "odoo: could not resolve the 20.0 source" >&2
    exit 1
}
if [ -n "$pin" ] && [ "$commit" != "$pin" ]; then
    echo "odoo: fetched $commit, expected pin $pin" >&2
    exit 1
fi

echo "== odoo commit ${commit}"
# FreeBSD's Factory zoneinfo entry is not a valid Python ZoneInfo. Odoo's
# monkeypatched ZoneInfo raises ValueError instead of LookupError, so the
# base model fails while building its timezone selection. Suppress both while
# keeping the invalid zone out of the list.
python3.12 - <<'PY'
from pathlib import Path
path = Path('/usr/local/odoo-20/src/odoo/odoo/tools/date_utils.py')
text = path.read_text()
old = '        with contextlib.suppress(LookupError):\n'
new = '        with contextlib.suppress(LookupError, ValueError):\n'
if text.count(old) != 1:
    raise SystemExit('unexpected Odoo timezone block')
path.write_text(text.replace(old, new))
PY
printf '%s\n' "$commit" > /usr/local/odoo-20/CORE_COMMIT
printf '%s\n' "$VERSION" > /usr/local/odoo-20/CORE_VERSION
chmod 0644 /usr/local/odoo-20/CORE_COMMIT /usr/local/odoo-20/CORE_VERSION

echo "== python venv"
python3.12 -m venv /usr/local/odoo-20/venv
# Use an official Rust nightly from rustup. The FreeBSD package is stable;
# cryptography's Rust build is happiest on nightly in this template.
export RUSTUP_HOME="$work/rustup"
export CARGO_HOME="$work/cargo"
fetch -qo "$work/rustup.sh" https://sh.rustup.rs
sh "$work/rustup.sh" -y --profile minimal --default-toolchain nightly --no-modify-path
export PATH="$CARGO_HOME/bin:$PATH"
export RUSTC="$CARGO_HOME/bin/rustc"
"$RUSTC" --version
UV=/usr/local/bin/uv
export UV_CACHE_DIR="$work/uv-cache"
export UV_LINK_MODE=copy
"$UV" --version
"$UV" pip install --python /usr/local/odoo-20/venv/bin/python \
    --no-cache pip setuptools wheel < /dev/null
cat > "$work/requirements.txt" <<'EOF'
asn1crypto==1.5.1
Babel==2.18.0
cbor2==6.1.4
certifi==2026.10.23
cffi==2.1.1
pycparser==3.12
chardet==7.6.0
charset-normalizer==3.5.1
cryptography==42.0.8
docutils==0.22.4
freezegun==1.5.5
geoip2==3.0.0
gevent==26.9.0
greenlet==3.5.6
h11==0.16.0
idna==3.20
Jinja2==3.1.6
libsass==0.22.0
lxml==6.1.3
lxml-html-clean==0.4.5
MarkupSafe==3.0.3
maxminddb==2.8.2
num2words==0.5.13
ofxparse==0.21
openpyxl==3.1.5
passlib==1.7.4
pillow==13.0.0
polib==1.2.0
psutil==7.2.2
psycopg2==2.9.13
pyOpenSSL==24.1.0
PyPDF2==2.12.1
pyserial==3.5
python-dateutil==2.9.0
python-ldap==3.4.7
python-magic==0.4.27
python-stdnum==1.20
pyusb==1.3.1
qrcode==8.2
reportlab==4.4.7
requests==2.34.2
rjsmin==1.2.5
six==1.17.0
typing_extensions==4.16.0
urllib3==2.8.0
vobject==0.9.6.1
Werkzeug==3.1.8
xlrd==2.0.2
XlsxWriter==3.2.9
zeep==4.3.3
EOF
mkdir -p "$work/wheels"
CFLAGS="-I/usr/local/include" \
CPPFLAGS="-I/usr/local/include" \
LDFLAGS="-L/usr/local/lib" \
PKG_CONFIG_PATH="/usr/local/libdata/pkgconfig" \
OPENSSL_DIR=/usr \
OPENSSL_INCLUDE_DIR=/usr/include \
OPENSSL_LIB_DIR=/usr/lib \
GEVENTSETUP_EMBED_CARES=0 \
GEVENTSETUP_EMBED_LIBEV=0 \
GEVENTSETUP_EMBED_LIBUV=0 \
MAKEFLAGS=-j4 \
PIP_DISABLE_PIP_VERSION_CHECK=1 \
PATH="$CARGO_HOME/bin:/usr/local/bin:/usr/bin:/bin" \
    /usr/local/odoo-20/venv/bin/pip wheel --no-cache-dir --prefer-binary \
    --wheel-dir "$work/wheels" -r "$work/requirements.txt" < /dev/null
CFLAGS="-I/usr/local/include" \
CPPFLAGS="-I/usr/local/include" \
LDFLAGS="-L/usr/local/lib" \
UV_CACHE_DIR="$work/uv-cache" \
UV_LINK_MODE=copy \
    "$UV" pip install --python /usr/local/odoo-20/venv/bin/python \
    --no-index --find-links "$work/wheels" -r "$work/requirements.txt" < /dev/null
rm -rf /usr/local/odoo-20/src/odoo/build /usr/local/odoo-20/src/odoo/odoo.egg-info
UV_CACHE_DIR="$work/uv-cache" \
UV_LINK_MODE=copy \
    "$UV" pip install --python /usr/local/odoo-20/venv/bin/python \
    --no-deps --no-build-isolation /usr/local/odoo-20/src/odoo < /dev/null
/usr/local/odoo-20/venv/bin/python -c 'import PyPDF2, sass; assert PyPDF2.__version__ == "2.12.1"'
/usr/local/odoo-20/venv/bin/odoo --version | grep -q 'Odoo Server 20.0'

echo "== node tools"
/usr/local/bin/npm install --force -g --cache "$work/npm-cache" rtlcss less@3.0.4 < /dev/null
/usr/local/bin/rtlcss --version
/usr/local/bin/lessc --version

echo "== wkhtmltopdf"
wk_url=https://github.com/lemnicloud/wkhtmltopdf-freebsd-build/releases/download/v0.12.6/wkhtmltopdf-v0.12.6-freebsd-amd64.tar.zst
wk_sha256=ac0d94e3079c4a78838c830b53f921a56c8a1a3757fa6d33c6b3b530474fbe95
fetch -qo "$work/wkhtmltopdf.tar.zst" "$wk_url"
sha256 -c "$wk_sha256" "$work/wkhtmltopdf.tar.zst"
mkdir -p "$work/wkhtmltopdf"
zstd -dc "$work/wkhtmltopdf.tar.zst" | tar -xf - -C "$work/wkhtmltopdf"
top=$(find "$work/wkhtmltopdf" -mindepth 1 -maxdepth 1 -type d | head -n 1)
test -n "$top"
cp -a "$top/bin/." /usr/local/bin/
cp -a "$top/lib/." /usr/local/lib/
cp -a "$top/share/." /usr/local/share/
ldconfig -m /usr/local/lib
/usr/local/bin/fc-cache -f
LD_LIBRARY_PATH=/usr/local/lib /usr/local/bin/wkhtmltopdf --version | grep -q '0.12.6'
printf '%s\n' '<html><body><h1>wkhtmltopdf</h1></body></html>' > "$work/test.html"
LD_LIBRARY_PATH=/usr/local/lib /usr/local/bin/wkhtmltopdf "$work/test.html" "$work/test.pdf" >/dev/null 2>&1
test -s "$work/test.pdf"

echo "== verify"
/usr/local/odoo-20/venv/bin/odoo --version | grep -q 'Odoo Server 20.0'
echo "== odoo build OK (${commit})"
