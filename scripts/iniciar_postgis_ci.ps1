# Inicia Docker Desktop (si hace falta) y levanta PostGIS para el CI en Windows.
# Lo usan ci-api.yml y ci-db.yml. Falla con un mensaje claro si el motor Linux no
# está disponible; no intenta usar contenedores Windows.
$ErrorActionPreference = "Stop"

function Test-Docker {
    docker info *> $null
    return $LASTEXITCODE -eq 0
}

function Test-DockerLinux {
    $tipo = (docker info --format "{{.OSType}}" 2>$null)
    return $LASTEXITCODE -eq 0 -and $tipo.Trim() -eq "linux"
}

if (-not (Test-Docker)) {
    $dockerDesktop = if ($env:DOCKER_DESKTOP_PATH) {
        $env:DOCKER_DESKTOP_PATH
    } else {
        "C:\Program Files\Docker\Docker\Docker Desktop.exe"
    }
    if (Test-Path $dockerDesktop) {
        Write-Host "Docker Desktop no está en ejecución; iniciándolo..."
        Start-Process -FilePath $dockerDesktop
        for ($i = 0; $i -lt 90; $i++) {
            Start-Sleep -Seconds 2
            if (Test-Docker) { break }
        }
    }
}

if (-not (Test-Docker)) {
    throw "Docker Desktop no está disponible. Inícialo en el runner o define DOCKER_DESKTOP_PATH."
}
if (-not (Test-DockerLinux)) {
    throw "Docker Desktop debe usar contenedores Linux (WSL2) para el PostGIS del CI."
}

docker rm -f traza-postgis-ci 2>$null | Out-Null
docker run -d --name traza-postgis-ci -p 55432:5432 `
    -e POSTGRES_USER=postgres -e POSTGRES_PASSWORD=postgres_ci -e POSTGRES_DB=postgres `
    postgis/postgis:18-3.7
if ($LASTEXITCODE -ne 0) {
    throw "No se pudo iniciar el contenedor PostGIS."
}

# La imagen inicia un servidor temporal para inicializar, lo apaga y arranca el
# definitivo. Hay que esperar a que termine esa inicialización; si se conecta al
# servidor temporal, la conexión se corta con AdminShutdown.
$listo = $false
for ($i = 0; $i -lt 60; $i++) {
    $logs = (docker logs traza-postgis-ci 2>&1 | Out-String)
    if ($logs -match 'PostgreSQL init process complete' -and $logs -match 'database system is ready to accept connections') {
        $listo = $true
        break
    }
    Start-Sleep -Seconds 1
}
if (-not $listo) {
    throw "PostGIS no terminó su inicialización en 60 s."
}
docker exec traza-postgis-ci pg_isready -U postgres -d postgres *> $null
if ($LASTEXITCODE -ne 0) {
    throw "PostGIS no acepta conexiones después de inicializarse."
}

Write-Host "PostGIS iniciado en 127.0.0.1:55432"
