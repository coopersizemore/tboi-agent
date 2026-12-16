-- Socket connection to the Python bridge: newline-delimited JSON over TCP (SPEC §6).
-- Needs --luadebug for `socket`. Lua 5.3/5.4 common subset.

local json = require("json")

local M = {}

local socket_ok, socket = pcall(require, "socket")
M.available = socket_ok
M.load_error = (not socket_ok) and tostring(socket) or nil

local HOST, PORT = "127.0.0.1", 8123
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
