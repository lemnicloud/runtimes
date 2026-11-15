local json = require('vendor.dkjson')
local M = { json = json }
local function emit(value)
    io.write(assert(json.encode(value)), '\n'); io.flush()
end
function M.progress(message) emit({type='progress', message=message}) end
function M.success(message) return {type='result', success=true, message=message} end
function M.failure(code, message, fields) return {type='error', code=code, message=message, fields=fields} end
function M.load(path)
    local f=assert(io.open(path,'rb')); local body=f:read('*a'); f:close()
    local value, pos, err=json.decode(body,1,json.null)
    assert(not err and not body:sub(pos):find('%S'), 'invalid JSON')
    return value
end
local types={text=true,textarea=true,password=true,password_random=true,email=true,url=true,integer=true,number=true,boolean=true,select=true,multiselect=true}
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
            if v~='' and f.type=='email' and not v:match('^[^%s@]+@[^%s@]+$') then return false end
            if v~='' and f.type=='url' and not v:match('^https?://[^/%s]+') then return false end
        end
    end
    return true
end
M.validate=validate
function M.main(options)
    local u=require('posix.unistd')
    if u.geteuid()~=1000 then
        emit(M.failure('wrong_uid','Management operations must run as UID 1000.')); os.exit(1)
    end
    local ok,result=pcall(function()
        local descriptor=M.load(options.descriptor)
        local method=arg[1]
        if method=='describe' then return descriptor end
        if method=='inspect' then
            if options.inspect then return options.inspect() end
            local operations={};for key in pairs(descriptor.operations) do operations[key]={available=true} end
            return {protocol=1,status='ready',operations=operations}
        end
        local body=io.read(262145)
        assert(body and #body<=262144,'invalid request')
        local request,pos,err=json.decode(body,1,json.null)
        assert(not err and not body:sub(pos):find('%S') and type(request)=='table' and request.protocol==1,'invalid request')
        for key in pairs(request) do assert(key=='protocol' or key=='operation' or key=='request_id' or key=='values','unknown request field') end
        local key=request.operation; local operation=descriptor.operations[key]
        assert(operation,'unknown operation')
        if method=='read' then
            assert(operation.read and options.read and options.read[key],'read unsupported')
            return options.read[key]()
        end
        assert(method=='invoke' and options.invoke and options.invoke[key],'invoke unsupported')
        if not validate(operation.fields,request.values) then return M.failure('validation_failed','Check the submitted fields.') end
        return options.invoke[key](request.values,request.request_id)
    end)
    if not ok then result=M.failure('operation_failed','The application operation failed. Check application state before retrying.') end
    emit(result)
    if result.type=='error' then os.exit(1) end
end
return M
