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
    local ok, err = pcall(function()
        local offset = 1
        while offset <= #input do
            local n = assert(u.write(writefd, input:sub(offset)))
            assert(n > 0); offset = offset + n
        end
    end)
    u.close(writefd)
    local _, reason, status = wait.wait(pid)
    return ok and reason == 'exited' and status == 0, err
end
return M
