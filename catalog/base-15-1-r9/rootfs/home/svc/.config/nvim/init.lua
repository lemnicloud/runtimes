vim.g.mapleader = ' '

-- Disable persistent state
vim.opt.shadafile = 'NONE'
vim.opt.swapfile = false
vim.opt.undofile = false
vim.opt.backup = false

-- Appearance
vim.opt.number = true
vim.opt.cursorline = true
vim.opt.termguicolors = true
vim.opt.scrolloff = 5
vim.opt.wrap = false
vim.opt.signcolumn = 'yes'
vim.opt.showmode = false
vim.opt.statusline = ' %f %m%r %= %y  %l:%c '
vim.cmd.colorscheme('habamax')

-- Indentation
vim.opt.tabstop = 4
vim.opt.shiftwidth = 4
vim.opt.expandtab = true
vim.opt.smartindent = true

-- Search
vim.opt.ignorecase = true
vim.opt.smartcase = true
vim.opt.incsearch = true

-- Editing
vim.opt.mouse = 'a'
vim.opt.splitbelow = true
vim.opt.splitright = true
vim.opt.clipboard = ''

-- Filetype indentation
vim.api.nvim_create_autocmd('FileType', {
  pattern = { 'json', 'yaml', 'lua', 'sh', 'python' },
  callback = function()
    vim.opt_local.shiftwidth = 2
    vim.opt_local.tabstop = 2
  end,
})

-- Keymaps
local map = vim.keymap.set
map('n', '<leader>w', '<cmd>write<cr>')
map('n', '<leader>q', '<cmd>quit<cr>')
map('n', '<leader>e', '<cmd>Explore<cr>')
map('n', '<Esc>', '<cmd>nohlsearch<cr>')
map('n', '<C-h>', '<C-w>h')
map('n', '<C-j>', '<C-w>j')
map('n', '<C-k>', '<C-w>k')
map('n', '<C-l>', '<C-w>l')
