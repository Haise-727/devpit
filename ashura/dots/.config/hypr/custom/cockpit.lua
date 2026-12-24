-- Ashura cockpit: a space of its own, workspaces 101-110, apart from user space
-- (workspaces 1-10). The base config already groups workspaces in tens, so inside the
-- cockpit Super+1..0, Super+Shift+N, the bar and the overview all work on
-- 101-110 with no extra binds; in user space they work on 1-10 as before.
--
-- There is ONE cockpit and one repo in it at a time. Every window on 101-110
-- belongs to the repo on stage: open it there, or move it there, and it is part
-- of that repo's environment. Switching repo parks the current repo's windows in
-- a hidden special workspace of their own (`special:cp-<id>`, never shown), each
-- remembering its slot with a tag (`cpslot<n>`), and brings the next repo's
-- windows back to the same slots. Nothing is closed by switching or leaving.
--
-- Super+D goes in (to the cockpit workspace you were last on) and back out (to
-- the user workspace you came from). Super+Space picks a repo.
--
-- A window belongs to a repo because of the program that owns it, never because
-- of its title or class: `devpit run` starts each repo's apps in the repo's own
-- systemd slice, with browser and editor folders of their own. So a repo's window
-- is moved to it whenever it opens, however late, and your own browser and editor
-- are never taken along.
--
-- devpit owns the list of cockpits and what each launches; the shell asks it,
-- then calls `ashura_cockpit.open(id, name, { cmds })`. Nothing here runs a
-- blocking command (a slow call inside the compositor freezes the desktop); the
-- small files under /proc are safe to read.

local M = {}
ashura_cockpit = M

local BASE = 100                               -- cockpit workspaces are BASE+1..BASE+10
local SLOTS = 10
-- Programs every repo gets its own copy of: a window of one that no repo owns is
-- yours, and does not travel with a repo.
local OWN_COPY = { firefox = true, code = true, ["code-oss"] = true, codium = true }
local STATE_FILE = os.getenv("HOME") .. "/.local/state/ashura/cockpit.json"
-- Where each app of each repo sits (class -> slot), kept up to date while you
-- work, so a repo opened again (after closing it, or after a reboot) brings its
-- apps back to the same workspaces. New repos: Firefox 1, VS Code 2, terminal 3.
local LAYOUT_FILE = os.getenv("HOME") .. "/.local/state/ashura/cockpit-layouts.json"
local DEFAULT_SLOT = { firefox = 1, code = 2, ["kitty-cockpit"] = 3 }
local PLACE_SECONDS = 30
local DEVPIT = os.getenv("HOME") .. "/.local/bin/devpit"

-- Created once at load; write_state() runs on every window event and must not fork.
os.execute('mkdir -p "' .. STATE_FILE:match("(.*)/") .. '"')

M.current = nil       -- id of the repo on stage
M.names = {}          -- id -> display name
M.ids = {}            -- devpit key (the hex end of an id) -> id
M.lastUser = 1        -- user workspace to return to
M.lastCockpit = BASE + 1
M.layouts = {}        -- id -> { class -> slot }
M.placing = nil       -- { id, deadline, done = { class = true }, desks = { class = { n } } }
M.closing = {}        -- id -> true: close asked for, leftovers to be swept

------------------------------------------------------------------ helpers
local function park(id) return "special:cp-" .. id end
local function addr(w) return "address:" .. w.address end
local function cls(w) return (w.class or ""):lower() end
local function wsid(w) return (w.workspace and w.workspace.id) or 0 end
local function wsname(w) return (w.workspace and w.workspace.name) or "" end
local function is_cockpit_ws(id) return id > BASE and id <= BASE + SLOTS end
local function in_cockpit(w) return is_cockpit_ws(wsid(w)) end

local function active_id()
    local ws = hl.get_active_workspace()
    return ws and ws.id or 1
end

local function tag_value(w, prefix)
    for _, t in ipairs(w.tags or {}) do
        local v = t:match("^" .. prefix .. "(.-)%*?$")
        if v then return v end
    end
    return nil
end
local function tag_of(w) return tag_value(w, "cockpit:") end
local function slot_of(w) return tonumber(tag_value(w, "cpslot") or "") end

local function tag(w, t) hl.dispatch(hl.dsp.window.tag({ tag = t, window = addr(w) })) end

local function settag(w, id)
    local old = tag_of(w)
    if old == id then return end
    if old then tag(w, "-cockpit:" .. old) end
    tag(w, "+cockpit:" .. id)
end

local function setslot(w, n)
    local old = slot_of(w)
    if old == n then return end
    if old then tag(w, "-cpslot" .. old) end
    tag(w, "+cpslot" .. n)
end

local function proc(pid, name)
    local f = io.open("/proc/" .. pid .. "/" .. name, "rb")
    if not f then return "" end
    local text = f:read("*a") or ""
    f:close()
    return text
end

-- The devpit key of the repo whose program this window is, or nil. The same three
-- tests devpit uses: its slice, its private folder, its environment.
local function key_of_window(w)
    local pid = w.pid
    if not pid or pid <= 0 then return nil end
    local key = proc(pid, "cgroup"):match("/devpit%-(%x+)%.slice")
    if key then return key end
    local args = proc(pid, "cmdline")
    local dir = "/repos/(%x%x%x%x%x%x%x%x%x%x)/"
    return args:match(dir .. "vscode") or args:match(dir .. "firefox")
        or proc(pid, "environ"):match("DEVPIT_REPO=(%x+)")
end

local function know(id, name)
    local key = id:match("%-(%x+)$")
    if key then M.ids[key] = id end
    M.names[id] = name or M.names[id] or id
end

local function owner_of(w)
    local key = key_of_window(w)
    return key and M.ids[key] or nil
end

local function move(w, ws)
    hl.dispatch(hl.dsp.window.move({ workspace = ws, follow = false, window = addr(w) }))
end

local function focus(ws) hl.dispatch(hl.dsp.focus({ workspace = ws })) end

-- The repo's windows: on stage they are whatever sits on 101-110; parked ones
-- carry its tag.
local function cockpit_windows(skip)
    local out = {}
    for _, w in ipairs(hl.get_windows()) do
        if in_cockpit(w) and (not skip or w.address ~= skip.address) then table.insert(out, w) end
    end
    return out
end

local function parked_windows(id, skip)
    local out = {}
    for _, w in ipairs(hl.get_windows()) do
        if wsname(w) == park(id) and (not skip or w.address ~= skip.address) then table.insert(out, w) end
    end
    return out
end

local function json_str(s)
    return '"' .. tostring(s):gsub('[%c"\\]', function(c) return string.format("\\u%04x", c:byte()) end) .. '"'
end

-- The shell reads this (bar, dashboard, picker). `skip` is a window that is still
-- listed but about to go (window.close fires before Hyprland drops it).
local remember         -- defined below; write_state calls it
function M.write_state(skip)
    remember()
    local counts = {}
    for _, w in ipairs(hl.get_windows()) do
        if not skip or w.address ~= skip.address then
            local id = nil
            if in_cockpit(w) then id = M.current
            else id = wsname(w):match("^special:cp%-(.+)$") end
            if id then counts[id] = (counts[id] or 0) + 1 end
        end
    end
    local parts = {}
    for id, n in pairs(counts) do
        table.insert(parts, json_str(id) .. ': {"name": ' .. json_str(M.names[id] or id) .. ', "windows": ' .. n .. '}')
    end
    local body = '{"current": ' .. (M.current and json_str(M.current) or "null")
        .. ', "currentName": ' .. (M.current and json_str(M.names[M.current] or M.current) or "null")
        .. ', "visible": ' .. tostring(is_cockpit_ws(active_id()))
        .. ', "lastUser": ' .. M.lastUser .. ', "lastCockpit": ' .. M.lastCockpit
        .. ', "repos": {' .. table.concat(parts, ", ") .. '}}\n'
    local tmp = STATE_FILE .. ".tmp"
    local f = io.open(tmp, "w")
    if not f then return end
    f:write(body)
    f:close()
    os.rename(tmp, STATE_FILE)
end

local function slot_for(id, class)
    return (M.layouts[id] or {})[class] or DEFAULT_SLOT[class] or 1
end

local function save_layouts()
    local repos = {}
    for id, l in pairs(M.layouts) do
        local parts = {}
        for c, n in pairs(l) do table.insert(parts, json_str(c) .. ": " .. n) end
        table.insert(repos, json_str(id) .. ": {" .. table.concat(parts, ", ") .. "}")
    end
    local tmp = LAYOUT_FILE .. ".tmp"
    local f = io.open(tmp, "w")
    if not f then return end
    f:write("{" .. table.concat(repos, ", ") .. "}\n")
    f:close()
    os.rename(tmp, LAYOUT_FILE)
end

-- Record where the repo on stage has its apps (only changes are written).
remember = function()
    local id = M.current
    if not id then return end
    local l = M.layouts[id] or {}
    local changed = false
    for _, w in ipairs(cockpit_windows()) do
        local c, n = cls(w), wsid(w) - BASE
        if c ~= "" and l[c] ~= n then l[c] = n; changed = true end
    end
    M.layouts[id] = l
    if changed then save_layouts() end
end

-- Put a repo's window where it belongs: parked if the repo is not on stage, in
-- the cockpit if it opened elsewhere, and on its usual slot during a first
-- launch. A window you open inside the cockpit later stays where you opened it.
local function settle(w)
    local id = owner_of(w)
    if not id then return false end
    local c = cls(w)
    settag(w, id)
    if id ~= M.current then
        if wsname(w) ~= park(id) then
            setslot(w, slot_for(id, c))
            move(w, park(id))
        end
        return true
    end
    local launching = M.placing and M.placing.id == id and M.placing.deadline >= os.time()
    -- A repo coming back from devpit's deep cache brings the desk of each window.
    local desk = launching and M.placing.desks[c] and table.remove(M.placing.desks[c], 1)
    local first = launching and not M.placing.done[c]
    if first then M.placing.done[c] = true end
    if desk or first or not in_cockpit(w) then
        local target = BASE + (desk or slot_for(id, c))
        if wsid(w) ~= target then move(w, tostring(target)) end
    end
    return true
end

-- Park everything on 101-110 under `id`, remembering each window's slot.
local function park_all(id)
    for _, w in ipairs(cockpit_windows()) do
        local own = owner_of(w)
        if not own and OWN_COPY[cls(w)] then
            move(w, tostring(M.lastUser))        -- yours, not the repo's
        else
            own = own or id
            settag(w, own)
            setslot(w, wsid(w) - BASE)
            move(w, park(own))
        end
    end
end

-- Bring `id`'s parked windows back to their slots.
local function unpark(id)
    for _, w in ipairs(parked_windows(id)) do
        move(w, tostring(BASE + (slot_of(w) or 1)))
    end
end

------------------------------------------------------------------ actions
function M.enter()
    if not M.current then
        hl.dispatch(hl.dsp.global("quickshell:cockpitPicker"))
        return
    end
    local a = active_id()
    if not is_cockpit_ws(a) and a > 0 then M.lastUser = a end
    focus(tostring(M.lastCockpit))
    M.write_state()
end

function M.leave()
    focus(tostring(M.lastUser))
    M.write_state()
end

function M.toggle()
    if is_cockpit_ws(active_id()) then M.leave() else M.enter() end
end
-- Older name kept for the shell's callers.
M.show = M.enter
M.hide = M.leave

-- Put repo `id` on stage and go into the cockpit. `cmds` (shell strings) run
-- when none of the repo's programs are running (`fresh`, from devpit), or when
-- it has no window at all. `desks` is a list of { class, desk } being restored.
function M.open(id, name, cmds, desks, fresh)
    know(id, name)
    local a = active_id()
    if not is_cockpit_ws(a) and a > 0 then M.lastUser = a end

    if M.current ~= id then
        if M.current then
            park_all(M.current)
        else
            -- Windows that sat in the cockpit with no repo on stage belong to
            -- nobody: send them back to user space rather than adopt them.
            for _, w in ipairs(cockpit_windows()) do
                if not owner_of(w) then move(w, tostring(M.lastUser)) end
            end
        end
        M.current = id
        unpark(id)
        M.lastCockpit = BASE + 1
    end
    M.closing[id] = nil
    focus(tostring(M.lastCockpit))

    -- Windows of this repo that are still elsewhere (opened from a terminal with
    -- `devpit open`) come in.
    for _, w in ipairs(hl.get_windows()) do
        if owner_of(w) == id and not in_cockpit(w) then settle(w) end
    end

    local starting = M.placing and M.placing.id == id and M.placing.deadline >= os.time()
    if (fresh or #cockpit_windows() == 0) and not starting then
        M.placing = { id = id, deadline = os.time() + PLACE_SECONDS, done = {}, desks = {} }
        for _, d in ipairs(desks or {}) do
            local c = d[1]:lower()
            M.placing.desks[c] = M.placing.desks[c] or {}
            table.insert(M.placing.desks[c], d[2])
        end
        for _, cmd in ipairs(cmds or {}) do hl.exec_cmd(cmd) end
    end
    M.write_state()
end

-- Put repo `id` out of sight without closing it (devpit's session cache). Its
-- windows wait in its parking, and picking the repo again brings them back.
function M.park(id)
    if M.current == id then
        if is_cockpit_ws(active_id()) then focus(tostring(M.lastUser)) end
        park_all(id)
        M.current = nil
    end
    M.write_state()
end

-- Send the focused window to the same slot in the other space: user ws 3 <->
-- cockpit ws 103. Into the cockpit it joins the repo on stage; out of it, it
-- stops belonging to the repo (window.move_to_workspace drops the tags).
function M.send_other()
    local id = active_id()
    local slot = ((id - 1) % SLOTS) + 1
    local target = is_cockpit_ws(id) and slot or (BASE + slot)
    hl.dispatch(hl.dsp.window.move({ workspace = tostring(target), follow = false }))
    M.write_state()
end

-- Close every window of a repo, on stage or parked. The repo stays current until
-- its windows are really gone: one that refuses (unsaved changes) keeps it, and
-- window.destroy clears it once the last one goes. `quiet`: devpit has already
-- done its part (deep cache, removal), so it is not asked to close again.
function M.close(id, quiet)
    M.closing[id] = (not quiet) or nil
    local list = parked_windows(id)
    if M.current == id then
        for _, w in ipairs(cockpit_windows()) do table.insert(list, w) end
    end
    for _, w in ipairs(list) do
        hl.dispatch(hl.dsp.window.close({ window = addr(w) }))
    end
    if #list == 0 then M.sweep(id) end
    M.write_state()
end

-- Once a closed repo's windows are gone, devpit stops whatever it left running
-- without a window (servers, watchers).
function M.sweep(id, skip)
    if not M.closing[id] or #parked_windows(id, skip) > 0 then return end
    if M.current == id and #cockpit_windows(skip) > 0 then return end
    M.closing[id] = nil
    hl.exec_cmd(string.format("'%s' close '%s'", DEVPIT, id:gsub("'", "")))
end

------------------------------------------------------------------ events
hl.on("window.open", function(w)
    if not w then return end
    settle(w)
    M.write_state()
end)

hl.on("window.close", function(w) M.write_state(w) end)

hl.on("window.destroy", function(w)
    -- The repo on stage is done once its last window is gone and nothing it
    -- launched is still on its way. Then Super+D asks for a repo again.
    for id in pairs(M.closing) do M.sweep(id, w) end
    local starting = M.placing and M.placing.id == M.current and M.placing.deadline >= os.time()
    if M.current and #cockpit_windows(w) == 0 and #parked_windows(M.current, w) == 0
        and not starting then
        M.current = nil
    end
    M.write_state(w)
end)

-- A window moved out of the cockpit by hand stops belonging to the repo.
hl.on("window.move_to_workspace", function(w)
    if not w then return end
    local id = tag_of(w)
    if id and not in_cockpit(w) and wsname(w) ~= park(id) then
        tag(w, "-cockpit:" .. id)
        local s = slot_of(w)
        if s then tag(w, "-cpslot" .. s) end
    end
    M.write_state()
end)

-- Remember where you were on each side, for Super+D.
-- The 3-finger swipe walks plain ids (hyprland/general.lua), so one step past
-- the end of a group of ten lands in the next group. Nothing else moves by a
-- single id across a group edge (binds are clamped to the group), so such a
-- step is a swipe overshoot: go back, and do not record the passing workspace.
-- The jump back MUST NOT be dispatched from inside this handler: Hyprland fires
-- workspace.active in the middle of finishing the swipe and keeps using the
-- swipe's state afterwards, so changing workspace here crashed Hyprland
-- (2026-11-11). It goes out as a separate hyprctl call a moment later instead.
local lastSeen = nil
hl.on("workspace.active", function(ws)
    local id = ws and ws.id or active_id()
    local prev = lastSeen
    lastSeen = id
    if prev and id and prev > 0 and id > 0 and math.abs(id - prev) == 1
        and math.floor((id - 1) / workspaceGroupSize) ~= math.floor((prev - 1) / workspaceGroupSize) then
        lastSeen = prev
        hl.exec_cmd(string.format("sleep 0.15; hyprctl dispatch 'hl.dsp.focus({ workspace = %d })'", prev))
        return
    end
    if is_cockpit_ws(id) then M.lastCockpit = id
    elseif id and id > 0 then M.lastUser = id end
    M.write_state()
end)

-- After a config reload the Lua state is fresh: the repo on stage, names and
-- positions come back from the last state file (its format is ours, written
-- above, so a pattern read is safe).
do
    local f = io.open(STATE_FILE, "r")
    if f then
        local prev = f:read("*a")
        f:close()
        for id, name in prev:gmatch('"([^"]+)": {"name": "([^"]*)"') do know(id, name) end
        local cur = prev:match('"current": "([^"]*)"')
        if cur and #cur > 0 then M.current = cur; know(cur) end
        M.lastUser = tonumber(prev:match('"lastUser": (%d+)') or "") or M.lastUser
        M.lastCockpit = tonumber(prev:match('"lastCockpit": (%d+)') or "") or M.lastCockpit
    end
end
do
    local f = io.open(LAYOUT_FILE, "r")
    if f then
        local txt = f:read("*a")
        f:close()
        for id, body in txt:gmatch('"([^"]+)": {([^}]*)}') do
            local l = {}
            for c, n in body:gmatch('"([^"]+)": (%d+)') do l[c] = tonumber(n) end
            M.layouts[id] = l
        end
    end
end

-- A repo with no windows left (a new login, a deep cache) is not on stage, so
-- Super+D asks for one instead of showing an empty desk.
if M.current and #cockpit_windows() == 0 and #parked_windows(M.current) == 0 then M.current = nil end

-- From the first design (one special workspace as the stage): anything still
-- sitting there moves into the cockpit space.
for _, w in ipairs(hl.get_windows()) do
    if wsname(w) == "special:cockpit" then move(w, tostring(BASE + 1)) end
end
M.write_state()

return M
