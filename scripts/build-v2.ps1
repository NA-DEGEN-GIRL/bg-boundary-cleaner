$ErrorActionPreference = "Stop"

Push-Location (Split-Path -Parent $PSScriptRoot)
try {
    npm install
    npm run tauri:build
}
finally {
    Pop-Location
}
