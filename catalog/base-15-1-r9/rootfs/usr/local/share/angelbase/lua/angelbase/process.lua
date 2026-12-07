-- Safe argv-based process execution. No shell evaluation and no secrets in argv.
local M = {}
function M.run(argv, input)
    local u = require('posix.unistd')
    local wait = require('posix.sys.wait')
    assert(type(argv) == 'table' and type(argv[1]) == 'string' and argv[1]:sub(1,1) == '/', 'absolute executable required')
    assert(type(input)=='string', 'stdin must be a string')
    for _, value in ipairs(argv) do assert(type(value)=='string' and not value:find('%z'), 'invalid argument') end
    local readfd, writefd = assert(u.pipe())
    local pid = u.fork()
    if not pid then u.close(readfd); u.close(writefd); return false end
    if pid == 0 then
        pcall(function()
        u.close(writefd)
        assert(u.dup2(readfd, 0)); u.close(readfd)
        -- Suppress arbitrary application output; the handler emits safe RPC messages.
        local f = require('posix.fcntl')
        local null = assert(f.open('/dev/null', f.O_WRONLY))
        assert(u.dup2(null, 1)); assert(u.dup2(null, 2)); u.close(null)
        local args = {}; for i=2,#argv do args[#args+1]=argv[i] end
        u.exec(argv[1], args)
        end)
        u._exit(127)
    end
    u.close(readfd)
    -- A child can exit before reading stdin (for example lockf -t 0). Ignore
    -- SIGPIPE while writing so EPIPE becomes an error instead of killing us.
    local sig = require('posix.signal')
    local previous = sig.signal(sig.SIGPIPE, sig.SIG_IGN)
    local ok, err = pcall(function()
        local offset = 1
        while offset <= #input do
            local n = assert(u.write(writefd, input:sub(offset)))
            assert(n > 0); offset = offset + n
        end
    end)
    u.close(writefd)
    sig.signal(sig.SIGPIPE, previous or sig.SIG_DFL)
    local _, reason, status = wait.wait(pid)
    return ok and reason == 'exited' and status == 0, err
end
-- Capture bounded read-only output while feeding stdin concurrently.
function M.capture(argv,input,max)
    local u=require('posix.unistd'); local w=require('posix.sys.wait'); local sig=require('posix.signal')
    assert(type(input)=='string' and #input<=262144)
    max=max or 262144; assert(max>0 and max<=262144)
    assert(type(argv)=='table' and type(argv[1])=='string' and argv[1]:sub(1,1)=='/')
    for _,v in ipairs(argv) do assert(type(v)=='string' and not v:find('%z')) end
    local ir,iw=assert(u.pipe());local or_,ow=assert(u.pipe())
    local pid=u.fork()
    if not pid then u.close(ir);u.close(iw);u.close(or_);u.close(ow);return nil end
    if pid==0 then
        pcall(function()
            u.close(iw);u.close(or_);assert(u.dup2(ir,0));u.close(ir);assert(u.dup2(ow,1));u.close(ow)
            local f=require('posix.fcntl');local null=assert(f.open('/dev/null',f.O_WRONLY));assert(u.dup2(null,2));u.close(null)
            local args={};for i=2,#argv do args[#args+1]=argv[i] end;u.exec(argv[1],args)
        end);u._exit(127)
    end
    u.close(ir);u.close(ow)
    local writer=u.fork()
    if writer==0 then
        u.close(or_)
        local ok=pcall(function()local offset=1;while offset<=#input do local n=assert(u.write(iw,input:sub(offset)));assert(n>0);offset=offset+n end end)
        u.close(iw);u._exit(ok and 0 or 1)
    end
    u.close(iw)
    if not writer then u.close(or_);sig.kill(pid,sig.SIGKILL);w.wait(pid);return nil end
    local chunks={};local size=0;local valid=true
    while true do local chunk=u.read(or_,4096);if chunk=='' then break end
        if not chunk then valid=false;break end
        size=size+#chunk;if size>max then valid=false;break end;chunks[#chunks+1]=chunk
    end
    u.close(or_)
    if not valid then sig.kill(pid,sig.SIGKILL);sig.kill(writer,sig.SIGKILL) end
    local _,wr,ws=w.wait(writer);local _,reason,status=w.wait(pid)
    if valid and wr=='exited' and ws==0 and reason=='exited' and status==0 then return table.concat(chunks) end
    return nil
end
return M
