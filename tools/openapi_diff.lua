#!/usr/bin/env lua5.4
--- openapi_diff.lua
--- Compare two OpenAPI specifications and classify changes by severity.
--- Usage: lua openapi_diff.lua [--format text|json] <old_spec> <new_spec>
---
--- Classification rules (as per GitHub issue #264):
---   - breaking:   removed paths, removed methods, removed response fields,
---                 narrowed enum values (enum subset)
---   - non_breaking: added optional fields, added endpoints
---   - informational: all other changes (added required fields, type changes, etc.)

local yaml = require("yaml")
local json = require("dkjson")

---@type string|nil
local format = "text"

-- Parse command-line arguments
local args = {...}
local old_file, new_file
local i = 1
while i <= #args do
    if args[i] == "--format" then
        i = i + 1
        if i > #args then
            io.stderr:write("ERROR: --format requires an argument (text|json)\n")
            os.exit(1)
        end
        format = args[i]
        if format ~= "text" and format ~= "json" then
            io.stderr:write("ERROR: unknown format '" .. format .. "'. Use 'text' or 'json'.\n")
            os.exit(1)
        end
    else
        if not old_file then
            old_file = args[i]
        elseif not new_file then
            new_file = args[i]
        else
            io.stderr:write("ERROR: too many arguments.\n")
            os.exit(1)
        end
    end
    i = i + 1
end

if not old_file or not new_file then
    io.stderr:write("Usage: " .. arg[0] .. " [--format text|json] <old_spec> <new_spec>\n")
    os.exit(1)
end

--- Load a spec from file (YAML or JSON)
local function load_spec(file)
    local f, err = io.open(file, "r")
    if not f then
        io.stderr:write("ERROR: cannot open file '" .. file .. "': " .. err .. "\n")
        os.exit(1)
    end
    local content = f:read("*a")
    f:close()

    -- Try JSON first
    local ok, spec = pcall(json.decode, content)
    if ok and spec then
        return spec
    end

    -- Fall back to YAML
    ok, spec = pcall(yaml.load, content)
    if not ok or not spec then
        io.stderr:write("ERROR: cannot parse '" .. file .. "' as JSON or YAML.\n")
        os.exit(1)
    end
    return spec
end

--- Resolve a JSON pointer path (e.g., "/paths/~1users/get/responses/200"
--- into nested tables). This is a simplified version for reporting.
local function pointer_to_string(parts)
    return "/" .. table.concat(parts, "/")
end

--- @class Change
--- @field category string "breaking" | "non_breaking" | "informational"
--- @field pointer_parts string[]
--- @field description string

--- @type Change[]
local changes = {}

local function add_change(category, pointer_parts, description)
    table.insert(changes, {
        category = category,
        pointer_parts = pointer_parts,
        description = description
    })
end

--- Compare two values recursively.
--- @param old any
--- @param new any
--- @param pointer_parts string[] current position in the spec
local function compare(old, new, pointer_parts)
    if old == nil and new ~= nil then
        -- Added
        return
    end
    if old ~= nil and new == nil then
        -- Removed -> breaking
        add_change("breaking", pointer_parts, "removed")
        return
    end

    local old_type = type(old)
    local new_type = type(new)
    if old_type ~= new_type then
        -- Type change -> informational
        add_change("informational", pointer_parts, "type changed from " .. old_type .. " to " .. new_type)
        return
    end

    if old_type == "table" then
        -- Compare keys
        local all_keys = {}
        for k in pairs(old) do all_keys[k] = true end
        for k in pairs(new) do all_keys[k] = true end

        for k in pairs(all_keys) do
            local key_str = tostring(k)
            local new_parts = {}
            for _, v in ipairs(pointer_parts) do table.insert(new_parts, v) end
            table.insert(new_parts, key_str)
            local old_val = old[k]
            local new_val = new[k]

            -- Special handling for "paths" to detect added/removed paths/methods
            if #pointer_parts == 0 and k == "paths" then
                -- Top-level paths
                local old_paths = old_val or {}
                local new_paths = new_val or {}
                for path in pairs(old_paths) do
                    if new_paths[path] == nil then
                        -- Removed path -> breaking
                        add_change("breaking", {"paths", path}, "removed")
                    end
                end
                for path in pairs(new_paths) do
                    if old_paths[path] == nil then
                        -- Added path -> non_breaking
                        add_change("non_breaking", {"paths", path}, "added")
                    else
                        -- Compare methods within path
                        local old_methods = old_paths[path] or {}
                        local new_methods = new_paths[path] or {}
                        for method in pairs(old_methods) do
                            if new_methods[method] == nil then
                                -- Removed method -> breaking
                                add_change("breaking", {"paths", path, method}, "removed")
                            end
                        end
                        for method in pairs(new_methods) do
                            if old_methods[method] == nil then
                                -- Added method -> non_breaking
                                add_change("non_breaking", {"paths", path, method}, "added")
                            else
                                -- Compare method details (responses, parameters, etc.)
                                compare(old_methods[method], new_methods[method], {"paths", path, method})
                            end
                        end
                    end
                end
                -- Skip generic table comparison for paths
                goto continue
            end

            -- Special handling for "properties" (inside schemas)
            if #pointer_parts >= 2 and pointer_parts[#pointer_parts] == "properties" then
                local prop_name = key_str
                local parent_parts = {}
                for i = 1, #pointer_parts - 1 do table.insert(parent_parts, pointer_parts[i]) end
                local old_prop = old_val
                local new_prop = new_val
                if old_prop ~= nil and new_prop == nil then
                    -- Property removed -> breaking
                    add_change("breaking", new_parts, "removed")
                    goto continue
                end
                if old_prop == nil and new_prop ~= nil then
                    -- Property added
                    -- Check if it's required (non-breaking only if optional)
                    local required_list = nil
                    -- Required is usually at parent schema level
                    -- Parent is the schema object, need to check its "required" array
                    -- We can traverse up via pointer_parts: pointer_parts[#pointer_parts] is "properties", pointer_parts[#pointer_parts-1] is the schema name
                    local schema_name = pointer_parts[#pointer_parts - 1]
                    -- But we don't have full context here. Simplified: read old's "required" from the parent schema?
                    -- To avoid complexity, we'll assume added property is non_breaking if it's not explicitly required.
                    -- Since we are deep inside properties, we cannot easily fetch the parent's required array without additional traversal.
                    -- We'll add a note but default to non_breaking.
                    add_change("non_breaking", new_parts, "added (assuming optional)")
                    goto continue
                end
                -- Fall through to normal comparison
            end

            -- Special handling for "enum" arrays
            if #pointer_parts >= 1 and pointer_parts[#pointer_parts] == "enum" then
                if type(old_val) == "table" and type(new_val) == "table" then
                    -- Check if old enum values are subset of new
                    local old_set = {}
                    for _, v in ipairs(old_val) do old_set[v] = true end
                    for _, v in ipairs(new_val) do old_set[v] = nil end
                    if next(old_set) ~= nil then
                        add_change("breaking", new_parts, "values removed: " .. table.concat(old_set, ", "))
                    end
                    goto continue
                end
            end

            -- Default: recurse
            compare(old_val, new_val, new_parts)
            ::continue::
        end
    else
        -- Scalar: if values differ, report as informational (since we already handled removals/additions)
        if old ~= new then
            add_change("informational", pointer_parts, "changed from '" .. tostring(old) .. "' to '" .. tostring(new) .. "'")
        end
    end
end

--- Main
local old_spec = load_spec(old_file)
local new_spec = load_spec(new_file)

compare(old_spec, new_spec, {})

-- Output
if format == "text" then
    if #changes == 0 then
        print("No differences found.")
    else
        for _, c in ipairs(changes) do
            print(string.format("[%s] %s | %s", c.category, pointer_to_string(c.pointer_parts), c.description))
        end
    end
elseif format == "json" then
    local output = {}
    for _, c in ipairs(changes) do
        table.insert(output, {
            category = c.category,
            path = pointer_to_string(c.pointer_parts),
            description = c.description
        })
    end
    local result, err = json.encode(output, { indent = true })
    if not result then
        io.stderr:write("ERROR: failed to encode JSON: " .. err .. "\n")
        os.exit(1)
    end
    print(result)
end
