local rpc=require('angelbase.rpc')
local process=require('angelbase.process')
local json=rpc.json
local M={invoke={}}
local function lit(s) return "'"..s:gsub("'","''").."'" end
local function ident(s) return '"'..s:gsub('"','""')..'"' end
local function args(commands,transaction)
    local a={'/usr/local/bin/psql','-X','-w','-q','-A','-t','-h','/tmp','-p',os.getenv('PORT') or '5432','-U','postgres','-d','postgres','-v','ON_ERROR_STOP=1'}
    if transaction then a[#a+1]='-1' end
    a[#a+1]='-c';a[#a+1]="SET standard_conforming_strings=on; SET password_encryption='scram-sha-256';"
    for _,c in ipairs(commands) do a[#a+1]='-c';a[#a+1]=c end
    return a
end
local function execute(commands,input,transaction) return process.capture(args(commands,transaction),input or '',262144) end
local revision="md5(oid::text || E'\\n' || rolname || E'\\n' || rolsuper::text || E'\\n' || rolconnlimit::text)"
local function protected(name) return name=='postgres' or name:sub(1,3)=='pg_' end
local function valid_name(name) return type(name)=='string' and #name>0 and #name<=63 and not name:find('[%z\r\n]') and not protected(name) end
local function rows_query(where,limit)
    return "SELECT json_build_object('protocol',1,'rows',COALESCE(json_agg(row ORDER BY username COLLATE \"C\",role_oid),'[]'::json)) FROM (SELECT oid AS role_oid,rolname AS username,json_build_object('id',oid::text,'revision',"..revision..",'values',json_build_object('username',rolname,'superuser',rolsuper),'actions',json_build_object('password.change',json_build_object('available',rolname!='postgres' AND left(rolname,3)!='pg_','reason',CASE WHEN rolname='postgres' OR left(rolname,3)='pg_' THEN 'Use Set admin password for the protected administrator.' ELSE '' END),'user.delete',json_build_object('available',rolname!='postgres' AND left(rolname,3)!='pg_','reason',CASE WHEN rolname='postgres' OR left(rolname,3)='pg_' THEN 'This role is protected.' ELSE '' END))) AS row FROM pg_roles WHERE rolcanlogin "..where.." ORDER BY rolname COLLATE \"C\",oid LIMIT "..limit..") listed;"
end
function M.read(q)
    local where='';local limit=(q.limit and q.limit>0) and q.limit or 50
    if q.row_key and q.row_key~='' then
        assert(q.row_key:match('^%d+$') and #q.row_key<=10,'invalid row key');where=' AND oid='..q.row_key..'::oid';limit=1
    elseif q.cursor and q.cursor~='' then
        local c=json.decode(q.cursor)
        assert(type(c)=='table' and type(c.name)=='string' and #c.name<=63 and not c.name:find('[%z\r\n]') and type(c.id)=='string' and c.id:match('^%d+$') and #c.id<=10,'invalid cursor')
        where=' AND (rolname COLLATE "C",oid)>('..lit(c.name)..' COLLATE "C",'..c.id..'::oid)'
    end
    local out=assert(execute({rows_query(where,limit+((q.row_key and q.row_key~='') and 0 or 1))}),'table unavailable')
    local data=assert(json.decode(out));assert(type(data.rows)=='table','invalid rows')
    if #data.rows>limit then data.rows[#data.rows]=nil;local last=data.rows[#data.rows];data.next_cursor=assert(json.encode({name=last.values.username,id=last.id})) end
    setmetatable(data.rows,{__jsontype='array'});return data
end
local function target_body(v,c,deleting)
    assert(c and c.row_key and c.row_key:match('^%d+$') and #c.row_key<=10 and type(c.row_revision)=='string' and #c.row_revision<=128)
    local body="DECLARE r record; BEGIN SELECT oid,rolname,rolsuper,rolconnlimit,rolcanlogin INTO r FROM pg_authid WHERE oid="..c.row_key.."::oid FOR UPDATE; IF NOT FOUND OR r.rolname<>"..lit(v.username).." OR NOT r.rolcanlogin OR md5(r.oid::text || E'\\n' || r.rolname || E'\\n' || r.rolsuper::text || E'\\n' || r.rolconnlimit::text)<>"..lit(c.row_revision).." THEN RAISE EXCEPTION 'stale_row' USING ERRCODE='AC001'; END IF; IF r.rolname='postgres' OR left(r.rolname,3)='pg_' OR r.rolname=session_user THEN RAISE EXCEPTION 'protected_role' USING ERRCODE='AC002'; END IF; "
    if deleting then body=body.."IF EXISTS(SELECT 1 FROM pg_stat_activity WHERE usesysid=r.oid) THEN RAISE EXCEPTION 'active_sessions' USING ERRCODE='AC003'; END IF; IF EXISTS(SELECT 1 FROM pg_database WHERE datdba=r.oid) THEN RAISE EXCEPTION 'owns_database' USING ERRCODE='AC004'; END IF; " end
    return body..'END;'
end
local function check_target(v,c,deleting) return 'DO '..lit(target_body(v,c,deleting))..';' end
local function failure() return rpc.failure('user_operation_failed','The user operation did not complete. Refresh the table; the role may have changed, already exist, have active sessions, or own database objects.') end
local function password_commands(name) return {'SET ROLE '..ident(name)..';','\\password','RESET ROLE;'} end
M.invoke['password.change']=function(v,_,c)
    if not valid_name(v.username) or v.password:find('[%z\r\n]') then return failure() end
    local cmds={check_target(v,c,false)};for _,s in ipairs(password_commands(v.username)) do cmds[#cmds+1]=s end
    rpc.progress('Changing user password')
    if not execute(cmds,v.password..'\n'..v.password..'\n',true) then return failure() end
    return rpc.success('User password changed.')
end
M.invoke['user.delete']=function(v,_,c)
    if not valid_name(v.username) then return failure() end
    rpc.progress('Deleting user')
    -- Return only fixed status codes from the same guarded transaction. Never
    -- expose PostgreSQL stderr (which can contain SQL or application data).
    local outcomes={
        AC001='stale_row',AC002='protected_role',AC003='active_sessions',AC004='role_owns_database',
        ['2BP01']='role_dependencies',
    }
    local body='BEGIN '..target_body(v,c,true)..' EXECUTE '..lit('DROP ROLE '..ident(v.username)).."; PERFORM set_config('angelbase.delete_result','deleted',true); EXCEPTION "
    for state,code in pairs(outcomes) do
        body=body..'WHEN SQLSTATE '..lit(state).." THEN PERFORM set_config('angelbase.delete_result',"..lit(code)..',true); '
    end
    body=body.."WHEN OTHERS THEN PERFORM set_config('angelbase.delete_result','delete_failed',true); END;"
    local result=execute({'DO '..lit(body)..';',"SELECT current_setting('angelbase.delete_result',true);"},'',true)
    if not result then return rpc.failure('execution_unknown','User deletion could not be confirmed. Refresh the table and check database state before retrying.') end
    local code=result:match('^%s*([a-z_]+)%s*$')
    if code=='deleted' then return rpc.success('User deleted.') end
    local messages={
        stale_row='This user changed. Refresh the table and reopen the action.',
        protected_role='This administrator role is protected and cannot be deleted.',
        active_sessions='This user has active database connections. Disconnect them before deleting the user.',
        role_owns_database='This user owns a database. Transfer ownership or explicitly delete the owned database from Databases before deleting the user. User deletion does not remove databases or data.',
        role_dependencies='This user still owns database objects or has dependent grants. Reassign ownership and remove dependent grants before deleting the user. No objects or data were removed.',
        delete_failed='PostgreSQL could not delete this user. Check database state and permissions before retrying.',
    }
    return rpc.failure(messages[code] and code or 'delete_failed',messages[code] or messages.delete_failed)
end
M.invoke['user.create']=function(v)
    if not valid_name(v.username) or v.password:find('[%z\r\n]') or (v.superuser~=nil and type(v.superuser)~='boolean') then return failure() end
    local name=ident(v.username)
    local create_database=v.create_database==true or v.create_database==nil
    -- For an application that manages its own databases on a PostgreSQL service of its own,
    -- such as Odoo, which refuses to run as postgres.
    local superuser=v.superuser==true
    if create_database then
        local existing=execute({'SELECT 1 FROM pg_database WHERE datname='..lit(v.username)..';'})
        if not existing or existing:find('1') then return rpc.failure('database_exists','A database with this name already exists or cannot be checked. Existing data was not changed.') end
    end
    local cmds={'CREATE ROLE '..name..' NOLOGIN '..(superuser and 'SUPERUSER' or 'NOSUPERUSER')..' NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;'}
    for _,s in ipairs(password_commands(v.username)) do cmds[#cmds+1]=s end
    if not create_database then cmds[#cmds+1]='ALTER ROLE '..name..' LOGIN;' end
    rpc.progress('Creating user')
    if not execute(cmds,v.password..'\n'..v.password..'\n',true) then return failure() end
    if not create_database then return rpc.success(superuser and 'Superuser created.' or 'User created.') end
    local oid=execute({'SELECT oid::text FROM pg_roles WHERE rolname='..lit(v.username)..';'})
    oid=oid and oid:match('^%s*(%d+)%s*$')
    if not oid then return rpc.failure('execution_unknown','Check the new role before retrying.') end
    local function clean()
        local guard='DO '..lit("BEGIN PERFORM 1 FROM pg_authid WHERE oid="..oid.."::oid AND rolname="..lit(v.username).." AND NOT rolcanlogin FOR UPDATE; IF NOT FOUND THEN RAISE EXCEPTION 'stale_row'; END IF; END;")..';'
        return execute({guard,'DROP ROLE '..name..';'},'',true)~=nil
    end
    if create_database then
        rpc.progress('Creating matching database')
        if not execute({'CREATE DATABASE '..name..' OWNER '..name..';'}) then
            if not clean() then return rpc.failure('execution_unknown','Database creation did not finish. Check the new user and database before retrying.') end
            return rpc.failure('database_create_failed','The database could not be created. The new role was removed; existing databases were preserved.')
        end

    end
    local guard='DO '..lit("BEGIN PERFORM 1 FROM pg_authid WHERE oid="..oid.."::oid AND rolname="..lit(v.username).." AND NOT rolcanlogin FOR UPDATE; IF NOT FOUND THEN RAISE EXCEPTION 'stale_row'; END IF; END;")..';'
    if not execute({guard,'ALTER ROLE '..name..' LOGIN;'},'',true) then
        -- DROP DATABASE cannot share the guarded role transaction. Never drop
        -- by name after an unlocked identity check: a concurrent administrator
        -- could replace it. Preserve data and report the partial state instead.
        return rpc.failure('execution_unknown','The database was created, but login could not be enabled. Check the new database and NOLOGIN role before retrying.')
    end
    return rpc.success(superuser and 'Superuser and matching database created.' or 'User and matching database created.')
end
return M
