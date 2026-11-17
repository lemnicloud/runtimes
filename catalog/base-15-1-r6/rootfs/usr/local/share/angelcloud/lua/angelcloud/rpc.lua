local json = require('vendor.dkjson')
local M = { json = json }
local function emit(value)
    io.write(assert(json.encode(value)), '\n'); io.flush()
end
function M.progress(message) emit({type='progress', message=message}) end
function M.success(message) return {type='result', success=true, message=message} end
function M.failure(code, message, fields) return {type='error', code=code, message=message, fields=fields} end
-- dkjson handles syntax; this bounded structural pass also rejects duplicate
-- object keys (including different JSON escape spellings of the same key).
local function decode(body)
    local value,pos,err=json.decode(body,1,json.null)
    assert(not err and not body:sub(pos):find('%S'),'invalid JSON')
    local i=1
    local function space() local _,last=body:find('^%s*',i);i=(last or i-1)+1 end
    local walk
    walk=function(depth)
        assert(depth<=64,'JSON nesting too deep');space()
        local ch=body:sub(i,i)
        if ch=='{' then
            i=i+1;space();local seen={}
            if body:sub(i,i)=='}' then i=i+1;return end
            while true do
                local key,nextpos=json.decode(body,i,json.null)
                assert(type(key)=='string' and not seen[key],'duplicate JSON key');seen[key]=true;i=nextpos;space();assert(body:sub(i,i)==':');i=i+1;walk(depth+1);space()
                ch=body:sub(i,i);i=i+1;if ch=='}' then return end;assert(ch==',');space()
            end
        elseif ch=='[' then
            i=i+1;space();if body:sub(i,i)==']' then i=i+1;return end
            while true do walk(depth+1);space();ch=body:sub(i,i);i=i+1;if ch==']' then return end;assert(ch==',') end
        else
            local _,nextpos=json.decode(body,i,json.null);assert(nextpos and nextpos>i);i=nextpos
        end
    end
    walk(0);return value
end
M.decode=decode
function M.load(path)
    local f=assert(io.open(path,'rb')); local body=f:read('*a'); f:close()
    return decode(body)
end
local types={text=true,textarea=true,password=true,password_random=true,email=true,url=true,integer=true,number=true,boolean=true,select=true,multiselect=true,service=true}
local function service_endpoint(v)
    local host,port=v:match('^([^:]+):([1-9][0-9]*)$')
    if v:sub(1,1)=='[' then
        host,port=v:match('^%[([%x:%.]+)%]:([1-9][0-9]*)$')
        if not host then return false end
        -- Convert an IPv4 tail to two hextets before counting IPv6 groups.
        if host:find('%.') then
            local prefix,tail=host:match('^(.*:)([^:]+)$')
            if not tail then return false end
            local count=0
            for part in tail:gmatch('[^.]+') do
                if not part:match('^%d+$') or #part>3 or tonumber(part)>255 or (#part>1 and part:sub(1,1)=='0') then return false end
                count=count+1
            end
            if count~=4 or tail:find('%.%.') or tail:sub(-1)=='.' then return false end
            host=prefix..'0:0'
        end
        local _, compressed=host:gsub('::','')
        if compressed>1 or host:find(':::') or (host:sub(1,1)==':' and host:sub(1,2)~='::') or (host:sub(-1)==':' and host:sub(-2)~='::') then return false end
        local count=0
        for group in host:gmatch('[^:]+') do
            if #group>4 or not group:match('^%x+$') then return false end
            count=count+1
        end
        if compressed==1 then
            if count>=8 then return false end
        elseif count~=8 or host:sub(1,1)==':' or host:sub(-1)==':' then return false end
    else
        if not host or #host>253 then return false end
        host=host:gsub('%.$','')
        if host=='' or host:find('%.%.') or host:sub(1,1)=='.' then return false end
        for label in host:gmatch('[^.]+') do
            if #label>63 or not label:match('^[a-zA-Z0-9]') or not label:match('[a-zA-Z0-9]$') or label:find('[^a-zA-Z0-9%-]') then return false end
        end
    end
    return port and #port<=5 and tonumber(port)<=65535
end
local function validate(fields,values)
    if type(values)~='table' then return false end
    for k in pairs(values) do if not fields[k] then return false end end
    for k,f in pairs(fields) do
        local v=values[k]
        if v==json.null then v=nil end
        if v==nil then
            if f.required then return false end
        elseif f.type=='boolean' then
            if type(v)~='boolean' then return false end
        elseif f.type=='integer' or f.type=='number' then
            if type(v)~='number' or v~=v or v==math.huge or v==-math.huge then return false end
            if f.type=='integer' and v%1~=0 then return false end
            if f.minimum and v<f.minimum or f.maximum and v>f.maximum then return false end
        elseif f.type=='multiselect' then
            if type(v)~='table' then return false end
            local seen={};for _,choice in ipairs(v) do
                if type(choice)~='string' or not f.options[choice] or seen[choice] then return false end
                seen[choice]=true
            end
        else
            if not types[f.type] or type(v)~='string' or #v>65536 or f.required and v=='' then return false end
            local length=utf8.len(v);if not length then return false end
            if f.min_length and length<f.min_length or f.max_length and length>f.max_length then return false end
            if f.type=='select' and not f.options[v] then return false end
            if f.type=='service' and v~='' and not service_endpoint(v) then return false end
            if v~='' and f.type=='email' and not v:match('^[^%s@]+@[^%s@]+$') then return false end
            if v~='' and f.type=='url' and not v:match('^https?://[^/%s]+') then return false end
        end
    end
    return true
end
M.validate=validate
local function query_valid(q)
    if type(q)~='table' then return false end
    for k in pairs(q) do if k~='limit' and k~='cursor' and k~='row_key' then return false end end
    if q.limit~=nil and (type(q.limit)~='number' or q.limit%1~=0 or q.limit<0 or q.limit>100) then return false end
    if q.cursor~=nil and (type(q.cursor)~='string' or #q.cursor>512) then return false end
    if q.row_key~=nil and (type(q.row_key)~='string' or #q.row_key>160) then return false end
    return not (q.row_key and q.row_key~='' and ((q.cursor and q.cursor~='') or (q.limit and q.limit~=0)))
end
local function read_table(options,descriptor,key,q)
    assert(descriptor.tables and descriptor.tables[key] and options.tables and options.tables[key] and query_valid(q),'invalid table request')
    local result=options.tables[key](q)
    assert(type(result)=='table' and result.protocol==1 and type(result.rows)=='table','invalid table result')
    local limit=q.row_key and q.row_key~='' and 1 or ((q.limit and q.limit>0) and q.limit or 50)
    assert(#result.rows<=limit and (not result.next_cursor or result.next_cursor==json.null or type(result.next_cursor)=='string' and #result.next_cursor<=512),'invalid table result')
    local seen={};local t=descriptor.tables[key]
    for _,row in ipairs(result.rows) do
        assert(type(row.id)=='string' and #row.id>0 and #row.id<=160 and not seen[row.id] and type(row.revision)=='string' and #row.revision>0 and #row.revision<=128 and type(row.values)=='table','invalid row');seen[row.id]=true
        if q.row_key and q.row_key~='' then assert(row.id==q.row_key and (not result.next_cursor or result.next_cursor=='' or result.next_cursor==json.null),'invalid row') end
        for col in pairs(row.values) do assert(t.columns[col],'unknown column') end
        for col,c in pairs(t.columns) do assert(row.values[col]~=nil and (type(row.values[col])~='string' or #row.values[col]<=4096) and validate({cell={type=c.type}},{cell=row.values[col]}),'invalid cell') end
        for action,a in pairs(row.actions or {}) do assert(t.row_actions and t.row_actions[action] and type(a.available)=='boolean' and (not a.reason or type(a.reason)=='string' and #a.reason<=2000),'invalid row action') end
    end
    setmetatable(result.rows,{__jsontype='array'});return result
end
local function resolve(options,descriptor,key,values,context)
    local op=descriptor.operations[key]
    assert(type(values)=='table','invalid values')
    local merged={};for k,v in pairs(values) do merged[k]=v end
    if context==nil or context==json.null then
        if op.hidden then return nil,'invalid_context' end
    else
        if type(context)~='table' then return nil,'invalid_context' end
        for k in pairs(context) do if k~='table' and k~='action' and k~='row_key' and k~='row_revision' then return nil,'invalid_context' end end
        local t=descriptor.tables and descriptor.tables[context.table]
        if not t or context.action~=key then return nil,'invalid_context' end
        local row_key=context.row_key
        if row_key~=nil and row_key~='' then
            if type(row_key)~='string' or #row_key>160 or type(context.row_revision)~='string' or #context.row_revision>128 then return nil,'invalid_context' end
            local a=t.row_actions and t.row_actions[key];if not a then return nil,'invalid_context' end
            local result=read_table(options,descriptor,context.table,{row_key=row_key})
            local row=result.rows[1]
            if not row or row.revision~=context.row_revision then return nil,'stale_row' end
            if not row.actions or not row.actions[key] or not row.actions[key].available then return nil,'operation_unavailable' end
            for field,col in pairs(a.bind or {}) do if values[field]~=nil then return nil,'invalid_context' end;merged[field]=row.values[col] end
        else
            if context.row_revision~=nil and context.row_revision~='' or not (t.actions and t.actions[key]) then return nil,'invalid_context' end
        end
    end
    if not validate(op.fields,merged) then return nil,'validation_failed' end
    return merged
end
function M.main(options)
    local u=require('posix.unistd')
    if u.geteuid()~=1000 then emit(M.failure('wrong_uid','Management operations must run as UID 1000.'));os.exit(1) end
    local ok,result=pcall(function()
        local descriptor=M.load(options.descriptor);local method=arg[1]
        if method=='describe' then return descriptor end
        if method=='inspect' then
            if options.inspect then return options.inspect() end
            local operations={};for key in pairs(descriptor.operations) do operations[key]={available=true} end
            local tables={};for key in pairs(descriptor.tables or {}) do tables[key]={available=true} end
            return {protocol=1,status='ready',operations=operations,tables=next(tables) and tables or nil}
        end
        local body=io.read(262145);assert(body and #body<=262144,'invalid request')
        local request=decode(body)
        assert(type(request)=='table' and request.protocol==1,'invalid request')
        for key in pairs(request) do assert(key=='protocol' or key=='operation' or key=='request_id' or key=='values' or key=='table' or key=='query' or key=='context','unknown request field') end
        if method=='read' and request.table then
            assert(not request.operation and not request.values and not request.context,'ambiguous read')
            return read_table(options,descriptor,request.table,request.query or {})
        end
        assert(not request.table and not request.query,'ambiguous operation')
        local key=request.operation;local operation=assert(descriptor.operations[key],'unknown operation')
        if method=='read' then assert(not operation.hidden and operation.read and options.read and options.read[key],'read unsupported');return options.read[key]() end
        assert(method=='invoke' and options.invoke and options.invoke[key],'invoke unsupported')
        local values,code=resolve(options,descriptor,key,request.values,request.context)
        if not values then return M.failure(code,code=='stale_row' and 'The selected row changed. Refresh the table.' or 'Check the operation fields and table context.') end
        return options.invoke[key](values,request.request_id,request.context)
    end)
    if not ok then result=M.failure('operation_failed','The application operation failed. Check application state before retrying.') end
    emit(result);if result.type=='error' then os.exit(1) end
end
M.read_table=read_table
return M
