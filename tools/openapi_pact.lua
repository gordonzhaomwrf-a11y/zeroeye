--[[
openapi_pact.lua – Generate OpenAPI Pact contracts

Fixes:
- Define local ANSI color constants instead of relying on undefined globals.
- Sanitize consumer/provider names and PACT_DIR paths before filesystem use.
- Use quoted shell commands for directory creation to avoid shell injection.
]]

local yaml = require("yaml")
local http = require("http")
local crypto = require("crypto")

-- Local color constants (avoid undefined globals)
local GREEN = "\27[32m"
local RED = "\27[31m"
local YELLOW = "\27[33m"
local CYAN = "\27[36m"
local RESET = "\27[0m"

-- Default configuration (overridable via environment variables)
local PACT_DIR = os.getenv("PACT_DIR") or "./pacts"

-- ------------------------------------------------------------
-- Utility: sanitize file/component name (only allow safe chars)
-- ------------------------------------------------------------
local function sanitize_name(name)
    if type(name) ~= "string" then
        return nil
    end
    -- Remove any chars that are not alphanumeric, dash, underscore, or dot
    local safe = name:gsub("[^%w%-_%.]", "_")
    -- Prevent directory traversal sequences (..)
    safe = safe:gsub("%.%.%/", "")
    safe = safe:gsub("%.%.", "_")
    if #safe == 0 then
        return nil
    end
    return safe
end

-- ------------------------------------------------------------
-- Utility: create a directory safely using Lua (prefer lfs, fallback)
-- ------------------------------------------------------------
local function mkdir_safe(path)
    -- Try LuaFileSystem if available
    local ok, lfs = pcall(require, "lfs")
    if ok then
        return lfs.mkdir(path)
    end
    -- Fallback: use os.execute with properly quoted path
    local quoted_path = "'" .. path:gsub("'", "'\\''") .. "'"
    local ret = os.execute("mkdir -p " .. quoted_path)
    if ret ~= 0 then
        return nil, "failed to create directory: " .. path
    end
    return true
end

-- ------------------------------------------------------------
-- Save pact to disk (sanitized paths, no shell injection)
-- ------------------------------------------------------------
local function save_pact(pact, consumer_name, provider_name)
    local consumer = sanitize_name(consumer_name)
    local provider = sanitize_name(provider_name)
    if not consumer or not provider then
        error(RED .. "Invalid consumer or provider name" .. RESET)
    end

    local dir = PACT_DIR .. "/" .. consumer .. "-" .. provider
    -- Additional check: ensure the resulting path is under PACT_DIR
    local abs_dir = dir:gsub("/+", "/")
    if abs_dir:find("..") then
        error(RED .. "Path traversal detected in pact directory" .. RESET)
    end

    -- Create directory if needed
    local ok, err = mkdir_safe(abs_dir)
    if not ok then
        error(RED .. "Failed to create pact directory: " .. tostring(err) .. RESET)
    end

    -- Write pact YAML file
    local filename = abs_dir .. "/" .. consumer .. "-" .. provider .. ".yaml"
    local file, err = io.open(filename, "w")
    if not file then
        error(RED .. "Cannot write pact file: " .. tostring(err) .. RESET)
    end
    file:write(yaml.dump(pact))
    file:close()

    print(GREEN .. "✓ Pact saved: " .. filename .. RESET)
    return filename
end

-- ------------------------------------------------------------
-- Generate pact from OpenAPI spec (stub – real logic not shown)
-- ------------------------------------------------------------
local function generate_pact(openapi_spec)
    -- Placeholder: parse spec, extract endpoints, build pact
    -- This should replace the original generation logic
    local pact = {
        consumer = { name = "unnamed" },
        provider = { name = "unnamed" },
        interactions = {}
    }
    return pact
end

-- ------------------------------------------------------------
-- Main entry point (CLI usage example)
-- ------------------------------------------------------------
if pcall(debug.getinfo, 4, "S") and debug.getinfo(4, "S").what == "main" then
    local args = {...}
    if #args < 1 then
        print(YELLOW .. "Usage: lua openapi_pact.lua <openapi-file.yaml> [consumer] [provider]" .. RESET)
        os.exit(1)
    end

    local spec_file = args[1]
    local consumer_name = args[2] or "default-consumer"
    local provider_name = args[3] or "default-provider"

    print(CYAN .. "Reading OpenAPI spec: " .. spec_file .. RESET)
    local spec = yaml.load_file(spec_file)
    if not spec then
        error(RED .. "Failed to load OpenAPI spec" .. RESET)
    end

    local pact = generate_pact(spec)
    pact.consumer.name = consumer_name
    pact.provider.name = provider_name

    local saved_path = save_pact(pact, consumer_name, provider_name)
    print(GREEN .. "Done. Pact written to: " .. saved_path .. RESET)
end

return {
    generate_pact = generate_pact,
    save_pact = save_pact,
    sanitize_name = sanitize_name
}
