local prefix = "@WP_PREFIX@"
local request = lighty.r
local attributes = request.req_attr
local path = attributes["uri.path"]

-- Check the marker without the server's stat cache so a schema change takes effect immediately.
local ready = io.open("/tmp/wordpress/ready", "r")
if not ready then
    request.resp_header["Content-Type"] = "text/html; charset=utf-8"
    request.resp_body:set({{filename = "/usr/local/share/angelcloud/wordpress/maintenance.html"}})
    return 503
end
ready:close()

local function with_query(target)
    local query = attributes["uri.query"]
    if query and query ~= "" then
        return target .. "?" .. query
    end
    return target
end

local function redirect(target, status)
    request.resp_header["Location"] = with_query(target)
    return status
end

if prefix ~= "" then
    if path == "/" or path == prefix then
        return redirect(prefix .. "/", 302)
    end
    if path:sub(1, #prefix + 1) ~= prefix .. "/" then
        return 404
    end
end

-- Apply the WordPress hardening rules to the path inside the site.
local relative = path:sub(#prefix + 1):lower() .. "/"
if relative:find("/%.") or relative:find("/wp%-config%.php[./]")
    or relative:find("^/wp%-admin/includes/")
    or relative:find("^/wp%-includes/theme%-compat/")
    or relative:find("^/wp%-includes/[^/]+%.php/")
    or relative:find("^/wp%-includes/js/tinymce/langs/.+%.php")
    or relative:find("^/wp%-content/upgrade/")
    or relative:find("^/wp%-content/upgrade%-temp%-backup/") then
    return 403
end
if relative:find("^/wp%-content/uploads/")
    and (relative:find("%.php%d*[./]") or relative:find("%.phtml[./]") or relative:find("%.phar[./]")) then
    return 403
end

-- FastCGI serves only existing PHP scripts. Never serve other case variants as static files.
if relative:sub(-5) == ".php/" then
    return path:sub(-4) == ".php" and 0 or 403
end

local stat = lighty.c.stat(attributes["physical.path"])
if stat and stat.is_dir then
    if path:sub(-1) ~= "/" then
        -- Use a relative redirect so HTTPS stays at the public proxy.
        local raw_path = attributes["uri.path-raw"]
        return redirect(raw_path:gsub("^/+", "/") .. "/", 301)
    end
    return 0
end
if stat and stat.is_file then
    return 0
end

-- Restart routing with index.php while preserving REQUEST_URI and the query string.
attributes["request.uri"] = with_query(prefix .. "/index.php")
attributes["physical.path"] = nil
return lighty.RESTART_REQUEST
