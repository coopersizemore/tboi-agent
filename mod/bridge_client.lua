-- Socket connection to the Python bridge: newline-delimited JSON over TCP (SPEC §6).
-- Needs --luadebug for `socket`. Lua 5.3/5.4 common subset.

local json = require("json")

local M = {}

local socket_ok, socket = pcall(require, "socket")
M.available = socket_ok
M.load_error = (not socket_ok) and tostring(socket) or nil

local HOST, PORT = "127.0.0.1", 8123
-- One port per game, so several can run at once (scripts/launch_game.ps1 sets it).
-- `os` needs --luadebug, like `socket`.
local env_ok, env = pcall(function() return os.getenv("ISAAC_AGENT_PORT") end)
local port_error = nil
if env_ok and env and env ~= "" then
  local n = env:match("^%d+$") and math.tointeger(tonumber(env))
  if n and n >= 1024 and n <= 65535 then
    M.custom_port = n ~= PORT
    PORT = n
  else
    -- Never fall back to the default port: that's another game's bridge.
    port_error = "bad ISAAC_AGENT_PORT: " .. env
  end
end
M.port = PORT
local SEND_TIMEOUT = 1.0

local client = nil
local partial = ""      -- partial line kept across receive timeouts
M.status = socket_ok and "starting" or "socket unavailable"

function M.connected()
  return client ~= nil
end

function M.now_ms()
  if socket_ok then return socket.gettime() * 1000 end
  return Isaac.GetTime()
end

function M.disconnect(why)
  if client then pcall(function() client:close() end) end
  client = nil
  partial = ""
  M.status = "disconnected: " .. tostring(why)
end

function M.connect()
  if not socket_ok then return false end
  if port_error then M.status = port_error; return false end
  local c = socket.tcp()
  c:settimeout(0.05)
  local ok, err = c:connect(HOST, PORT)
  if not ok then
    c:close()
    M.status = "no bridge (" .. tostring(err) .. ")"
    return false
  end
  c:setoption("tcp-nodelay", true)
  client = c
  partial = ""
  M.status = "connected"
  return true
end

-- Send a table as one JSON line. `schema_version` is stamped as `v`.
function M.send(msg, schema_version)
  if not client then return false end
  msg.v = schema_version
  client:settimeout(SEND_TIMEOUT)
  local ok, err = client:send(json.encode(msg) .. "\n")
  if not ok then M.disconnect(err); return false end
  return true
end

-- Receive one message. Returns the table, or nil plus "timeout" / "closed" / "bad json".
function M.receive(timeout)
  if not client then return nil, "closed" end
  client:settimeout(timeout)
  local line, err, part = client:receive("*l", partial)
  if line then
    partial = ""
    local ok, msg = pcall(json.decode, line)
    if ok and type(msg) == "table" then return msg end
    return nil, "bad json"
  end
  partial = part or ""
  if err ~= "timeout" then M.disconnect(err); return nil, "closed" end
  return nil, "timeout"
end

return M
