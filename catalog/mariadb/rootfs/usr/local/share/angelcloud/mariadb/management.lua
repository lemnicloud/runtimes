local rpc = require('angelcloud.rpc')
local process = require('angelcloud.process')
local json = rpc.json
local M = {invoke = {}}
local role_prefix = 'ac_rpc_'
local function lit(s) return "'" .. s:gsub("'", "''") .. "'" end
local function ident(s) return '`' .. s:gsub('`', '``') .. '`' end
local function account(user, host) return lit(user) .. '@' .. lit(host) end
local function token()
    local f = assert(io.open('/dev/urandom','rb')); local bytes=f:read(16);f:close();assert(bytes and #bytes==16)
    return bytes:gsub('.',function(c) return string.format('%02x',c:byte()) end)
end
local function text(s,max)
    if type(s)~='string' or s=='' or s:find('[%z\r\n]') then return false end
    local n=utf8.len(s);if not n or n>max then return false end
    for _,c in utf8.codes(s) do if c>65535 then return false end end
    return true
end
local function username(s) return text(s,128) and s~='root' and s~='mysql' and s~='mariadb.sys' and s:sub(1,#role_prefix)~=role_prefix end
local function database(s)
    return text(s,64) and not s:find('[/\\%.]') and not s:find(' $') and s:sub(1,#role_prefix)~=role_prefix and not ({mysql=true,sys=true,information_schema=true,performance_schema=true})[s:lower()]
end
local function client(sql)
    local a={'/usr/bin/env','-i','PATH=/usr/local/bin:/usr/bin:/bin','/usr/local/bin/mariadb','--no-defaults','--protocol=socket','--socket=/tmp/mariadb/mariadb.sock','--user=root','--skip-password','--connect-timeout=5','--default-character-set=utf8mb4','--batch','--raw','--skip-column-names','--binary-mode'}
    return process.capture(a,"SET SESSION sql_mode='NO_BACKSLASH_ESCAPES,NO_AUTO_CREATE_USER'; SET SESSION group_concat_max_len=262144; SET SESSION lock_wait_timeout=5;\n"..sql,262144)
end
local errors={
    [60001]='stale_row',[60002]='protected_target',[60003]='active_connections',[60004]='database_exists',[60005]='account_exists',[60006]='account_not_found',[60007]='busy',[60008]='confirmation_required',[60009]='unsupported_account',
    [1007]='database_exists',[1396]='account_changed',[1205]='busy',[1213]='busy',[1044]='permission_denied',[1045]='permission_denied',[1142]='permission_denied',
}
local messages={
    stale_row='The selected row changed. Refresh the table and reopen the action.',
    protected_target='System, administrator and unmanaged rows are read-only here. Use the root password action for the administrator.',
    active_connections='Active connections prevent deletion. Close them before retrying; no connections were terminated.',
    database_exists='A database with this name already exists. It was not changed.',
    account_exists='This wildcard-host username already exists. The account was not changed.',
    account_not_found='The selected wildcard-host username does not exist.',
    account_changed='The account changed or already exists. Refresh the table before retrying.',
    busy='MariaDB is busy or another management operation is running. Retry later.',
    confirmation_required='Confirm permanent deletion of the database and all its data.',
    unsupported_account='This account uses authentication that this action cannot manage.',
    permission_denied='Local administrator access is unavailable. Check the runtime and database state.',
    operation_failed='MariaDB could not complete the operation. Check database state before retrying.',
}
local function signal(n) return "SIGNAL SQLSTATE '45000' SET MYSQL_ERRNO="..n.."; " end
-- DDL implicitly commits in MariaDB. The advisory lock coordinates this adapter;
-- native generation markers prevent a recreated same-name object passing a stale
-- context. Independent superuser DDL must not race management operations.
local function mutate(body, cleanup)
    local sql="DELIMITER //\nBEGIN NOT ATOMIC\nDECLARE e INT DEFAULT 0; DECLARE lock_held INT DEFAULT 0; DECLARE made_user INT DEFAULT 0; DECLARE made_db INT DEFAULT 0; DECLARE made_role INT DEFAULT 0; DECLARE linked INT DEFAULT 0; DECLARE cleanup_ok INT DEFAULT 1;\nDECLARE EXIT HANDLER FOR SQLEXCEPTION BEGIN GET DIAGNOSTICS CONDITION 1 e=MYSQL_ERRNO; "
    if cleanup then sql=sql..cleanup end
    sql=sql.."IF lock_held=1 THEN DO RELEASE_LOCK('angelcloud.rpc'); END IF; SELECT JSON_OBJECT('ok',FALSE,'errno',e,'partial',IF(made_db=1 OR cleanup_ok=0,1,0)); END;\nSET lock_held=GET_LOCK('angelcloud.rpc',5); IF COALESCE(lock_held,0)<>1 THEN "..signal(60007).."END IF; "..body.." DO RELEASE_LOCK('angelcloud.rpc'); SET lock_held=0; SELECT JSON_OBJECT('ok',TRUE); END//\n"
    local out=client(sql);local value=out and json.decode(out)
    if type(value)~='table' then return rpc.failure('execution_unknown','The operation outcome could not be confirmed. Inspect application state before retrying.') end
    if value.ok==true or value.ok==1 then return nil end
    if value.partial==1 then return rpc.failure('execution_unknown','The operation only partially completed. Inspect the new account/database before retrying; existing data was not replaced.') end
    local code=errors[tonumber(value.errno)] or 'operation_failed'
    return rpc.failure(code,messages[code])
end
-- Hash locally so plaintext never enters SQL or process arguments.
local function password_hash(password)
    if type(password)~='string' or password:find('[%z\r\n]') then return nil end
    local a={'/usr/local/bin/openssl','dgst','-sha1','-binary'}
    local binary=process.capture(a,password,20);if not binary or #binary~=20 then return nil end
    local out=process.capture({'/usr/local/bin/openssl','dgst','-sha1','-r'},binary,1024)
    local hex=out and out:match('^([0-9a-fA-F]+)%s')
    if not hex or #hex~=40 then return nil end
    return '*'..hex:upper()
end
-- MariaDB has no stable account OID. An unprivileged private role identifies
-- accounts created by this adapter; existing unmarked accounts stay read-only.
-- Host is always the MariaDB wildcard %, never a client-supplied value.
local users_sql=[[SELECT g.User AS username,g.Host AS host,COALESCE(JSON_VALUE(g.Priv,'$.access'),0) AS access,COALESCE(JSON_VALUE(g.Priv,'$.plugin'),'') AS plugin,COALESCE(JSON_VALUE(g.Priv,'$.account_locked'),0) AS locked,COALESCE((SELECT MIN(m.Role) FROM mysql.roles_mapping m WHERE BINARY m.User=BINARY g.User AND BINARY m.Host=BINARY g.Host AND BINARY m.Role REGEXP '^ac_rpc_[0-9a-f]{32}$'),'') AS marker FROM mysql.global_priv g WHERE COALESCE(JSON_VALUE(g.Priv,'$.is_role'),0)=0 AND g.Host='%']]
local user_id="IF(marker='',MD5(CONCAT(LENGTH(username),':',username,':',host)),SUBSTRING(marker,8))"
local user_rev="MD5(CONCAT("..user_id..",':',username,':',host,':',access,':',plugin,':',locked))"
local protected_user="marker='' OR username IN ('root','mysql','mariadb.sys','') OR access<>0 OR plugin<>'mysql_native_password'"
-- Schema comments carry a native generation marker without creating app tables.
local db_sql=[[SELECT SCHEMA_NAME AS database_name,DEFAULT_CHARACTER_SET_NAME AS charset,DEFAULT_COLLATION_NAME AS collation_name,SCHEMA_COMMENT AS comment,IF(BINARY SCHEMA_COMMENT REGEXP '^ac_rpc=[0-9a-f]{32}$',SUBSTRING(SCHEMA_COMMENT,8),'') AS marker FROM information_schema.SCHEMATA]]
local db_id="IF(marker='',MD5(CONCAT('schema:',database_name)),marker)"
local db_rev="MD5(CONCAT("..db_id..",':',database_name,':',charset,':',collation_name))"
local protected_db="marker='' OR LOWER(database_name) IN ('mysql','sys','information_schema','performance_schema') OR LEFT(database_name,7)='ac_rpc_'"
local function rows(q,kind)
    local limit=q.limit and q.limit>0 and q.limit or 50
    local uid=kind=='users' and user_id or db_id
    local base=kind=='users' and users_sql or db_sql
    local rev=kind=='users' and user_rev or db_rev
    local where='';local order=kind=='users' and 'BINARY username,BINARY host' or 'BINARY database_name'
    if q.row_key and q.row_key~='' then
        assert(q.row_key:match('^[0-9a-f]+$') and #q.row_key==32,'invalid row key')
        where=' WHERE '..uid..'='..lit(q.row_key);limit=1
    elseif q.cursor and q.cursor~='' then
        local c=json.decode(q.cursor);assert(type(c)=='table','invalid cursor')
        if kind=='users' then
            assert(text(c.username,128),'invalid cursor');c.host='%'
            where=' WHERE (BINARY username,BINARY host)>(BINARY '..lit(c.username)..',BINARY '..lit(c.host)..')'
        else
            assert(text(c.database,64),'invalid cursor')
            where=' WHERE BINARY database_name>BINARY '..lit(c.database)
        end
    end
    local available=kind=='users' and 'NOT ('..protected_user..')' or 'NOT ('..protected_db..')'
    local reason="'System, administrator and pre-existing unmanaged rows are read-only.'"
    local a="JSON_OBJECT('available',JSON_EXTRACT(IF("..available..",'true','false'),'$'),'reason',IF("..available..",'',"..reason.."))"
    local values=kind=='users' and "JSON_OBJECT('username',username)" or "JSON_OBJECT('database',database_name)"
    local actions=kind=='users' and "JSON_OBJECT('password.change',"..a..",'user.delete',"..a..')' or "JSON_OBJECT('database.delete',"..a..')'
    local extra=q.row_key and q.row_key~='' and 0 or 1
    local sql="SELECT JSON_OBJECT('protocol',1,'rows',COALESCE(JSON_ARRAYAGG(JSON_QUERY(row_json,'$') ORDER BY "..order.."),JSON_ARRAY())) FROM (SELECT *,JSON_OBJECT('id',"..uid..",'revision',"..rev..",'values',"..values..",'actions',"..actions..") AS row_json FROM ("..base..') source'..where..' ORDER BY '..order..' LIMIT '..(limit+extra)..') page;'
    local out=assert(client(sql),'table unavailable');local data=assert(json.decode(out));assert(type(data.rows)=='table')
    if #data.rows>limit then
        data.rows[#data.rows]=nil
        data.next_cursor=assert(json.encode(data.rows[#data.rows].values))
    end
    setmetatable(data.rows,{__jsontype='array'});return data
end
function M.users(q) return rows(q,'users') end
function M.databases(q) return rows(q,'databases') end
local function user_guard(v,c)
    assert(c and type(c.row_key)=='string' and c.row_key:match('^[0-9a-f]+$') and #c.row_key==32 and type(c.row_revision)=='string' and #c.row_revision<=128)
    return 'IF NOT EXISTS(SELECT 1 FROM ('..users_sql..') source WHERE BINARY username=BINARY '..lit(v.username)..' AND BINARY host=BINARY '..lit(v.host)..' AND '..user_id..'='..lit(c.row_key)..' AND '..user_rev..'='..lit(c.row_revision)..') THEN '..signal(60001)..'END IF; IF EXISTS(SELECT 1 FROM ('..users_sql..') source WHERE BINARY username=BINARY '..lit(v.username)..' AND BINARY host=BINARY '..lit(v.host)..' AND ('..protected_user..')) THEN '..signal(60002)..'END IF; '
end
local function grant_database(db,user,h)
    -- Database-level GRANT patterns interpret %/_ even in quoted identifiers.
    local pattern=db:gsub('%%','\\%%'):gsub('_','\\_')
    return 'GRANT ALL PRIVILEGES ON '..ident(pattern)..'.* TO '..account(user,h)..'; '
end
M.invoke['password.change']=function(v,_,c)
    v.host='%'
    if not username(v.username) then return rpc.failure('validation_failed','Choose a valid account.') end
    local hash=password_hash(v.password);if not hash then return rpc.failure('password_hash_failed','The password could not be prepared securely.') end
    rpc.progress('Changing user password')
    local err=mutate(user_guard(v,c)..'SET PASSWORD FOR '..account(v.username,v.host)..'='..lit(hash)..'; ')
    return err or rpc.success('User password changed.')
end
M.invoke['user.delete']=function(v,_,c)
    v.host='%'
    if not username(v.username) then return rpc.failure('validation_failed','Choose a valid account.') end
    rpc.progress('Deleting user')
    local body=user_guard(v,c)..'IF EXISTS(SELECT 1 FROM information_schema.PROCESSLIST WHERE BINARY USER=BINARY '..lit(v.username)..') THEN '..signal(60003)..'END IF; DROP USER '..account(v.username,v.host)..'; SET cleanup_ok=0; DROP ROLE '..ident(role_prefix..c.row_key)..'; SET cleanup_ok=1; '
    local err=mutate(body);return err or rpc.success('User deleted. Databases and their data were retained.')
end
M.invoke['database.create']=function(v)
    if not database(v.database) then return rpc.failure('validation_failed','Choose a valid non-system database name.',{database='Use up to 64 BMP characters without dots, slashes, backslashes or trailing spaces.'}) end
    local user=v.username;local h='%'
    if user==json.null then user=nil end
    if user and user~='' and not username(user) then return rpc.failure('validation_failed','Choose an existing wildcard-host username.') end
    local id=token();local body='IF EXISTS(SELECT 1 FROM information_schema.SCHEMATA WHERE BINARY SCHEMA_NAME=BINARY '..lit(v.database)..') THEN '..signal(60004)..'END IF; '
    if user and user~='' then body=body..'IF NOT EXISTS(SELECT 1 FROM mysql.global_priv WHERE BINARY User=BINARY '..lit(user)..' AND BINARY Host=BINARY '..lit(h)..') THEN '..signal(60006)..'END IF; ' end
    body=body..'CREATE DATABASE '..ident(v.database)..' COMMENT '..lit('ac_rpc='..id)..'; SET made_db=1; '
    if user and user~='' then body=body..grant_database(v.database,user,h) end
    rpc.progress('Creating database');local err=mutate(body)
    return err or rpc.success('Database created.')
end
M.invoke['database.delete']=function(v,_,c)
    if v.confirm~=true then return rpc.failure('confirmation_required',messages.confirmation_required,{confirm='Select the confirmation checkbox.'}) end
    if not database(v.database) then return rpc.failure('protected_target',messages.protected_target) end
    assert(c and type(c.row_key)=='string' and c.row_key:match('^[0-9a-f]+$') and #c.row_key==32 and type(c.row_revision)=='string' and #c.row_revision<=128)
    local body='IF NOT EXISTS(SELECT 1 FROM ('..db_sql..') source WHERE BINARY database_name=BINARY '..lit(v.database)..' AND '..db_id..'='..lit(c.row_key)..' AND '..db_rev..'='..lit(c.row_revision)..') THEN '..signal(60001)..'END IF; IF EXISTS(SELECT 1 FROM ('..db_sql..') source WHERE BINARY database_name=BINARY '..lit(v.database)..' AND ('..protected_db..')) THEN '..signal(60002)..'END IF; IF EXISTS(SELECT 1 FROM information_schema.PROCESSLIST WHERE BINARY DB=BINARY '..lit(v.database)..') THEN '..signal(60003)..'END IF; DROP DATABASE '..ident(v.database)..'; '
    rpc.progress('Deleting database');local err=mutate(body)
    return err or rpc.success('Database deleted. User accounts were retained.')
end
M.invoke['user.create']=function(v)
    local h='%'
    if not username(v.username) then return rpc.failure('validation_failed','Choose a valid username.') end
    -- Keep a new account locked until all requested grants are ready. DDL is not
    -- transactional; compensate only a known new account before any DB is made.
    local with_db=v.create_database==nil or v.create_database==true
    if with_db and not database(v.username) then return rpc.failure('validation_failed','The username must also be a valid database name when creating a matching database.') end
    local hash=password_hash(v.password);if not hash then return rpc.failure('password_hash_failed','The password could not be prepared securely.') end
    local id=token();local marker=role_prefix..id;local target=account(v.username,h)
    local body='IF EXISTS(SELECT 1 FROM mysql.global_priv WHERE BINARY User=BINARY '..lit(v.username)..' AND BINARY Host=BINARY '..lit(h)..') THEN '..signal(60005)..'END IF; '
    if with_db then body=body..'IF EXISTS(SELECT 1 FROM information_schema.SCHEMATA WHERE BINARY SCHEMA_NAME=BINARY '..lit(v.username)..') THEN '..signal(60004)..'END IF; ' end
    body=body..'CREATE ROLE '..ident(marker)..'; SET made_role=1; CREATE USER '..target..' IDENTIFIED VIA mysql_native_password USING '..lit(hash)..' ACCOUNT LOCK; SET made_user=1; GRANT '..ident(marker)..' TO '..target..'; SET linked=1; '
    if with_db then body=body..'CREATE DATABASE '..ident(v.username)..' COMMENT '..lit('ac_rpc='..token())..'; SET made_db=1; '..grant_database(v.username,v.username,h) end
    body=body..'ALTER USER '..target..' ACCOUNT UNLOCK; '
    local cleanup="BEGIN DECLARE CONTINUE HANDLER FOR SQLEXCEPTION SET cleanup_ok=0; IF made_db=0 THEN IF made_user=1 THEN IF linked=1 AND EXISTS(SELECT 1 FROM mysql.roles_mapping WHERE BINARY User=BINARY "..lit(v.username)..' AND BINARY Host=BINARY '..lit(h)..' AND BINARY Role=BINARY '..lit(marker)..") THEN DROP USER "..target.."; ELSE SET cleanup_ok=0; END IF; END IF; IF made_role=1 AND cleanup_ok=1 THEN DROP ROLE "..ident(marker).."; END IF; END IF; END; "
    rpc.progress('Creating user');local err=mutate(body,cleanup)
    return err or rpc.success(with_db and 'User and matching database created.' or 'User created.')
end
return M
