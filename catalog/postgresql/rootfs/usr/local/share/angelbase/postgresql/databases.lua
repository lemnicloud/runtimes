local rpc = require('angelbase.rpc')
local process = require('angelbase.process')
local json = rpc.json
local M = {invoke = {}}
local prefix = 'angelbase_drop_'
local function lit(s) return "'" .. s:gsub("'", "''") .. "'" end
local function ident(s) return '"' .. s:gsub('"', '""') .. '"' end
local function valid_name(s)
    return type(s) == 'string' and #s > 0 and #s <= 63 and not s:find('[%z\r\n]')
end
local function protected(s)
    return s == 'postgres' or s == 'template0' or s == 'template1' or s:sub(1,#prefix) == prefix
end
local function args(commands, transaction, utility)
    local a = {'/usr/bin/env','-i','PATH=/usr/local/bin:/usr/bin:/bin','PGCONNECT_TIMEOUT=5','PGCLIENTENCODING=UTF8','/usr/local/bin/psql','-X','-w','-q','-A','-t','-h','/tmp/postgres','-p',os.getenv('PORT') or '5432','-U','postgres','-d','postgres','-v',utility and 'ON_ERROR_STOP=0' or 'ON_ERROR_STOP=1'}
    if transaction then a[#a+1] = '-1' end
    a[#a+1] = '-c'; a[#a+1] = "SET standard_conforming_strings=on; SET lock_timeout='5s'; SET statement_timeout='15s';"
    for _, command in ipairs(commands) do a[#a+1] = '-c'; a[#a+1] = command end
    return a
end
local function execute(commands, transaction)
    return process.capture(args(commands, transaction, false), '', 262144)
end
-- Database utility commands must run at top level, outside a transaction. Read
-- only psql's fixed SQLSTATE variable; arbitrary PostgreSQL stderr is discarded.
local function utility(sql)
    local out = process.capture(args({sql, '\\echo :SQLSTATE'}, false, true), '', 1024)
    return out and out:match('^%s*([A-Z0-9][A-Z0-9][A-Z0-9][A-Z0-9][A-Z0-9])%s*$') or nil
end
local revision = "md5(oid::text || E'\\n' || datname || E'\\n' || datdba::text || E'\\n' || datistemplate::text || E'\\n' || datallowconn::text || E'\\n' || dattablespace::text)"
local protected_sql = "datname IN ('postgres','template0','template1') OR datistemplate OR left(datname," .. #prefix .. ")=" .. lit(prefix)
function M.read(q)
    local where = ''; local limit = q.limit and q.limit > 0 and q.limit or 50
    if q.row_key and q.row_key ~= '' then
        assert(q.row_key:match('^%d+$') and #q.row_key <= 10, 'invalid row key')
        where = ' WHERE oid=' .. q.row_key .. '::oid'; limit = 1
    elseif q.cursor and q.cursor ~= '' then
        local c = json.decode(q.cursor)
        assert(type(c)=='table' and valid_name(c.name) and type(c.id)=='string' and c.id:match('^%d+$') and #c.id<=10, 'invalid cursor')
        where = ' WHERE (datname COLLATE "C",oid)>(' .. lit(c.name) .. ' COLLATE "C",' .. c.id .. '::oid)'
    end
    local extra = q.row_key and q.row_key ~= '' and 0 or 1
    local sql = "SELECT json_build_object('protocol',1,'rows',COALESCE(json_agg(row ORDER BY database_name COLLATE \"C\",database_oid),'[]'::json)) FROM (SELECT oid AS database_oid,datname AS database_name,json_build_object('id',oid::text,'revision'," .. revision .. ",'values',json_build_object('database',datname,'owner',pg_get_userbyid(datdba)),'actions',json_build_object('database.delete',json_build_object('available',NOT (" .. protected_sql .. "),'reason',CASE WHEN " .. protected_sql .. " THEN 'System, template and pending-deletion databases are protected.' ELSE '' END))) AS row FROM pg_database" .. where .. ' ORDER BY datname COLLATE "C",oid LIMIT ' .. (limit+extra) .. ') listed;'
    local out = assert(execute({sql}), 'database table unavailable')
    local data = assert(json.decode(out)); assert(type(data.rows)=='table')
    if #data.rows > limit then
        data.rows[#data.rows] = nil
        local last = data.rows[#data.rows]
        data.next_cursor = assert(json.encode({name=last.values.database,id=last.id}))
    end
    setmetatable(data.rows, {__jsontype='array'}); return data
end
local messages = {
    stale_row='This database changed. Refresh the table and reopen the action.',
    protected_database='System, template and pending-deletion databases cannot be deleted here.',
    active_connections='This database has active connections or prepared transactions. Close them before deleting it. No connections were terminated.',
    database_busy='The database is busy or changed concurrently. Refresh the table before retrying.',
    database_delete_failed='PostgreSQL could not delete this database. Its original name was restored; check database state before retrying.',
}
local function failure(code) return rpc.failure(code, messages[code] or messages.database_delete_failed) end
local function guarded_rename(c, expected, target, check_revision)
    assert(c and type(c.row_key)=='string' and c.row_key:match('^%d+$') and #c.row_key<=10 and type(c.row_revision)=='string' and #c.row_revision<=128)
    local body = 'DECLARE r record; BEGIN SELECT oid,datname,datdba,datistemplate,datallowconn,dattablespace INTO r FROM pg_database WHERE oid=' .. c.row_key .. '::oid FOR UPDATE; IF NOT FOUND OR r.datname<>' .. lit(expected)
    if check_revision then
        local rrev = revision:gsub('oid::','r.oid::'):gsub('datname','r.datname'):gsub('datdba','r.datdba'):gsub('datistemplate','r.datistemplate'):gsub('datallowconn','r.datallowconn'):gsub('dattablespace','r.dattablespace')
        body = body .. ' OR ' .. rrev .. '<>' .. lit(c.row_revision)
    end
    body = body .. " THEN RAISE EXCEPTION 'stale' USING ERRCODE='AC001'; END IF; IF r.datistemplate OR r.datname IN ('postgres','template0','template1') THEN RAISE EXCEPTION 'protected' USING ERRCODE='AC002'; END IF; IF EXISTS(SELECT 1 FROM pg_stat_activity WHERE datid=r.oid) THEN RAISE EXCEPTION 'active' USING ERRCODE='AC003'; END IF; EXECUTE " .. lit('ALTER DATABASE ' .. ident(expected) .. ' RENAME TO ' .. ident(target) .. ';') .. '; END;'
    local wrapped = 'BEGIN ' .. body .. " PERFORM set_config('angelbase.database_result','renamed',true); EXCEPTION "
    local errors = {AC001='stale_row',AC002='protected_database',AC003='active_connections',['55006']='active_connections',['55P03']='database_busy',['40P01']='database_busy',['40001']='stale_row',['42P04']='database_busy'}
    for state, code in pairs(errors) do wrapped = wrapped .. 'WHEN SQLSTATE ' .. lit(state) .. " THEN PERFORM set_config('angelbase.database_result'," .. lit(code) .. ',true); ' end
    wrapped = wrapped .. "WHEN OTHERS THEN PERFORM set_config('angelbase.database_result','database_busy',true); END;"
    local out = execute({'DO ' .. lit(wrapped) .. ';', "SELECT current_setting('angelbase.database_result',true);"}, true)
    return out and out:match('^%s*([a-z_]+)%s*$') or nil
end
M.invoke['database.create'] = function(v)
    local owner = v.owner
    if owner == nil or owner == '' then owner = 'postgres' end
    if not valid_name(v.database) or protected(v.database) then return rpc.failure('validation_failed','Choose a non-system database name of at most 63 bytes.',{database='Choose a non-system database name of at most 63 bytes.'}) end
    if not valid_name(owner) then return rpc.failure('validation_failed','Choose an existing owner role.',{owner='Choose an existing owner role.'}) end
    local out = execute({"SELECT json_build_object('exists',EXISTS(SELECT 1 FROM pg_database WHERE datname=" .. lit(v.database) .. "),'owner_exists',EXISTS(SELECT 1 FROM pg_roles WHERE rolname=" .. lit(owner) .. '));'})
    local state = out and json.decode(out)
    if not state then return rpc.failure('database_unavailable','The database catalog could not be checked. Retry when PostgreSQL is ready.') end
    if state.exists then return rpc.failure('database_exists','A database with this name already exists. It was not changed.') end
    if not state.owner_exists then return rpc.failure('owner_not_found','The owner role does not exist.',{owner='Create this user first or choose an existing role.'}) end
    rpc.progress('Creating database')
    local code = utility('CREATE DATABASE ' .. ident(v.database) .. ' OWNER ' .. ident(owner) .. ';')
    if code == '00000' then return rpc.success('Database created.') end
    if not code then return rpc.failure('execution_unknown','Database creation could not be confirmed. Refresh the database list before retrying.') end
    if code == '42P04' then return rpc.failure('database_exists','A database with this name already exists. It was not changed.') end
    if code == '42704' then return rpc.failure('owner_not_found','The owner role changed or no longer exists. Refresh and retry.') end
    return rpc.failure('database_create_failed','PostgreSQL could not create this database. Check the owner, available storage and database state.')
end
M.invoke['database.delete'] = function(v, _, c)
    if v.confirm ~= true then return rpc.failure('confirmation_required','Confirm that this database and all its data will be permanently deleted.',{confirm='Select the confirmation checkbox before deleting the database.'}) end
    if not valid_name(v.database) or protected(v.database) then return failure('protected_database') end
    -- DROP DATABASE cannot run in the guarded transaction. First move the exact
    -- OID/name/revision target to a fresh reserved name while its catalog row is
    -- locked. A same-named replacement can then never become the DROP target.
    local random = assert(io.open('/dev/urandom','rb')); local bytes = random:read(16); random:close(); assert(bytes and #bytes==16)
    local staged = prefix .. bytes:gsub('.', function(ch) return string.format('%02x',ch:byte()) end)
    rpc.progress('Deleting database')
    local result = guarded_rename(c, v.database, staged, true)
    if result ~= 'renamed' then
        if not result then return rpc.failure('execution_unknown','Database deletion could not start reliably. Inspect database names before retrying.') end
        return failure(result)
    end
    local code = utility('DROP DATABASE ' .. ident(staged) .. ';')
    if code == '00000' then return rpc.success('Database deleted. The owner role was retained.') end
    -- Only restore the same captured OID under the reserved name. Never rename
    -- or drop a replacement that another administrator created under the old name.
    local restored = guarded_rename(c, staged, v.database, false)
    if restored ~= 'renamed' or not code then
        return rpc.failure('execution_unknown','Deletion could not be confirmed or the original name could not be restored. Inspect databases with the angelbase_drop_ prefix before retrying; do not initialize over existing data.')
    end
    return failure(code == '55006' and 'active_connections' or 'database_delete_failed')
end
return M
