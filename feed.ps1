[CmdletBinding()]
param(
    [string]$Root = 'D:\ai-queue',
    [switch]$SyncOnly,
    [string]$OnlyFile = '',
    [string]$Agent = 'queue-readonly',
    [string]$Model = 'opencode/deepseek-v4.1-flash-free',
    [int]$LockWaitSeconds = 30
)

$ErrorActionPreference = 'Stop'
$utf8NoBom = New-Object System.Text.UTF8Encoding($false)
try { [Console]::OutputEncoding = $utf8NoBom } catch { }
$OutputEncoding = $utf8NoBom

$Columns = @('sha256', 'status', 'updated_at', 'file', 'verdict_short', 'verdict_file', 'google_prompt_file', 'log')
$Dirs = @('inbox', 'done', 'failed', 'verdicts', 'prompts', 'logs')

function Write-Utf8File {
    param([string]$Path, [string]$Text)
    [System.IO.File]::WriteAllText($Path, $Text, $utf8NoBom)
}

function ConvertTo-Cell {
    param([AllowNull()][string]$Value)
    if ($null -eq $Value) { return '' }
    return (($Value -replace "[\t\r\n]+", ' ').Trim())
}

function Get-Timestamp {
    return (Get-Date).ToString('yyyy-MM-ddTHH:mm:ss')
}

function Get-Sha256 {
    param([string]$Path)
    return (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash.ToLowerInvariant()
}

function Enter-QueueLock {
    param([string]$LockPath, [int]$WaitSeconds)
    $deadline = (Get-Date).AddSeconds([Math]::Max(0, $WaitSeconds))
    while ($true) {
        try {
            return [System.IO.File]::Open(
                $LockPath,
                [System.IO.FileMode]::OpenOrCreate,
                [System.IO.FileAccess]::ReadWrite,
                [System.IO.FileShare]::None
            )
        } catch [System.IO.IOException] {
            if ((Get-Date) -ge $deadline) { return $null }
            Start-Sleep -Milliseconds 250
        }
    }
}

function Read-State {
    param([string]$Path)
    $list = New-Object System.Collections.ArrayList
    if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) { return ,$list }
    $lines = [System.IO.File]::ReadAllLines($Path, [System.Text.Encoding]::UTF8)
    $header = ($Columns -join "`t")
    foreach ($line in $lines) {
        if ([string]::IsNullOrWhiteSpace($line)) { continue }
        if ($line -eq $header) { continue }
        $parts = $line -split "`t"
        $vals = @()
        for ($i = 0; $i -lt 8; $i++) {
            if ($i -lt $parts.Count) { $vals += [string]$parts[$i] } else { $vals += '' }
        }
        if ($parts.Count -gt 8) { $vals[7] = (($parts[7..($parts.Count - 1)]) -join ' ') }
        $obj = [pscustomobject]@{
            sha256             = $vals[0]
            status             = $vals[1]
            updated_at         = $vals[2]
            file               = $vals[3]
            verdict_short      = $vals[4]
            verdict_file       = $vals[5]
            google_prompt_file = $vals[6]
            log                = $vals[7]
        }
        [void]$list.Add($obj)
    }
    return ,$list
}

function Write-State {
    param([string]$Path, $Rows)
    $lines = New-Object System.Collections.Generic.List[string]
    $lines.Add(($Columns -join "`t"))
    foreach ($r in $Rows) {
        $cells = @(
            $r.sha256, $r.status, $r.updated_at, $r.file,
            $r.verdict_short, $r.verdict_file, $r.google_prompt_file, $r.log
        ) | ForEach-Object { ConvertTo-Cell $_ }
        $lines.Add(($cells -join "`t"))
    }
    $tmp = "$Path.$PID.tmp"
    try {
        [System.IO.File]::WriteAllLines($tmp, $lines.ToArray(), $utf8NoBom)
        Move-Item -LiteralPath $tmp -Destination $Path -Force
    } finally {
        if (Test-Path -LiteralPath $tmp) {
            Remove-Item -LiteralPath $tmp -Force -ErrorAction SilentlyContinue
        }
    }
}

function New-StateRow {
    param([string]$Sha256, [string]$FileName)
    return [pscustomobject]@{
        sha256             = $Sha256
        status             = 'не скормил'
        updated_at         = (Get-Timestamp)
        file               = $FileName
        verdict_short      = ''
        verdict_file       = ''
        google_prompt_file = ''
        log                = ''
    }
}

function Move-ToDir {
    param([string]$Source, [string]$Dir)
    $base = [System.IO.Path]::GetFileNameWithoutExtension($Source)
    $ext = [System.IO.Path]::GetExtension($Source)
    $dest = Join-Path $Dir ($base + $ext)
    $i = 2
    while (Test-Path -LiteralPath $dest) {
        $dest = Join-Path $Dir ("{0}_{1}{2}" -f $base, $i, $ext)
        $i++
    }
    Move-Item -LiteralPath $Source -Destination $dest
    return $dest
}

function Get-UniqueFilePath {
    param([string]$Dir, [string]$BaseName, [string]$SuffixAndExt)
    $candidate = Join-Path $Dir ($BaseName + $SuffixAndExt)
    $i = 2
    while (Test-Path -LiteralPath $candidate) {
        $candidate = Join-Path $Dir ("{0}_{1}{2}" -f $BaseName, $i, $SuffixAndExt)
        $i++
    }
    return $candidate
}

function Get-RelativeToRoot {
    param([string]$RootAbs, [string]$FullPath)
    $prefix = $RootAbs.TrimEnd('\') + '\'
    if ($FullPath.StartsWith($prefix, [System.StringComparison]::OrdinalIgnoreCase)) {
        return $FullPath.Substring($prefix.Length)
    }
    return $FullPath
}

function Remove-FenceLines {
    param([string]$Text)
    $lines = $Text -split "`r?`n"
    $kept = New-Object System.Collections.Generic.List[string]
    foreach ($line in $lines) {
        if ($line -match '^\s*```[A-Za-z0-9_+.-]*\s*$') { continue }
        $kept.Add($line)
    }
    return (($kept -join "`n").Trim())
}

function Resolve-Opencode {
    $c = Get-Command -Name 'opencode' -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($c) { return $c.Source }
    $candidate = Join-Path $env:LOCALAPPDATA 'Programs\ai.opencode.desktop\opencode-cli.exe'
    if (Test-Path -LiteralPath $candidate -PathType Leaf) { return $candidate }
    return $null
}

# --- Подготовка каталогов и state.tsv ---

if (-not (Test-Path -LiteralPath $Root -PathType Container)) {
    New-Item -ItemType Directory -Path $Root -Force | Out-Null
}
$rootFull = (Resolve-Path -LiteralPath $Root).Path
$lockPath = Join-Path $rootFull 'feed.lock'
$lockStream = Enter-QueueLock -LockPath $lockPath -WaitSeconds $LockWaitSeconds
if ($null -eq $lockStream) {
    [Console]::Error.WriteLine("Очередь занята другим процессом feed.ps1 ($lockPath).")
    exit 75
}

try {
foreach ($name in $Dirs) {
    $dirPath = Join-Path $rootFull $name
    if (-not (Test-Path -LiteralPath $dirPath -PathType Container)) {
        New-Item -ItemType Directory -Path $dirPath -Force | Out-Null
    }
}

$inboxDir = Join-Path $rootFull 'inbox'
$doneDir = Join-Path $rootFull 'done'
$failedDir = Join-Path $rootFull 'failed'
$verdictsDir = Join-Path $rootFull 'verdicts'
$promptsDir = Join-Path $rootFull 'prompts'
$logsDir = Join-Path $rootFull 'logs'
$statePath = Join-Path $rootFull 'state.tsv'
$promptPath = Join-Path $rootFull 'agent-prompt.txt'

$rows = Read-State $statePath
if (-not (Test-Path -LiteralPath $statePath -PathType Leaf) -or (Get-Item -LiteralPath $statePath).Length -eq 0) {
    Write-State $statePath $rows
}

$inboxFiles = @(Get-ChildItem -LiteralPath $inboxDir -File -Filter '*.txt' -ErrorAction SilentlyContinue | Sort-Object Name)
if ($OnlyFile -ne '') {
    $onlyName = [System.IO.Path]::GetFileName($OnlyFile)
    $inboxFiles = @($inboxFiles | Where-Object { $_.Name -eq $onlyName })
}

if ($SyncOnly) {
    foreach ($f in $inboxFiles) {
        $sha = Get-Sha256 $f.FullName
        $doneRow = $rows | Where-Object { $_.sha256 -eq $sha -and $_.status -eq 'скормил' } | Select-Object -First 1
        if ($doneRow) {
            $dupRow = New-StateRow $sha $f.Name
            $dupRow.status = 'скормил'
            $dupRow.updated_at = Get-Timestamp
            $dupRow.verdict_short = $doneRow.verdict_short
            $dupRow.verdict_file = $doneRow.verdict_file
            $dupRow.google_prompt_file = $doneRow.google_prompt_file
            $dupRow.log = $doneRow.log
            [void]$rows.Add($dupRow)
            [void](Move-ToDir $f.FullName $doneDir)
            continue
        }
        $known = $rows | Where-Object { $_.sha256 -eq $sha } | Select-Object -First 1
        if (-not $known) {
            $row = New-StateRow $sha $f.Name
            [void]$rows.Add($row)
        } else {
            $known.file = $f.Name
            $known.updated_at = Get-Timestamp
        }
    }
    Write-State $statePath $rows
    return
}

$promptText = $null
if (Test-Path -LiteralPath $promptPath -PathType Leaf) {
    $promptText = [System.IO.File]::ReadAllText($promptPath, [System.Text.Encoding]::UTF8)
}

foreach ($f in $inboxFiles) {
    $sha = Get-Sha256 $f.FullName

    # Дедупликация: уже успешно разобранный файл переносим в done\ и
    # добавляем строку-ссылку на существующие вердикт/промт/лог (без нового вызова).
    $doneRow = $rows | Where-Object { $_.sha256 -eq $sha -and $_.status -eq 'скормил' } | Select-Object -First 1
    if ($doneRow) {
        $dupRow = New-StateRow $sha $f.Name
        $dupRow.status = 'скормил'
        $dupRow.updated_at = Get-Timestamp
        $dupRow.verdict_short = $doneRow.verdict_short
        $dupRow.verdict_file = $doneRow.verdict_file
        $dupRow.google_prompt_file = $doneRow.google_prompt_file
        $dupRow.log = $doneRow.log
        [void]$rows.Add($dupRow)
        [void](Move-ToDir $f.FullName $doneDir)
        Write-State $statePath $rows
        continue
    }

    $row = $rows | Where-Object { $_.sha256 -eq $sha } | Select-Object -First 1
    if (-not $row) {
        $row = New-StateRow $sha $f.Name
        [void]$rows.Add($row)
    } else {
        $row.file = $f.Name
        $row.updated_at = Get-Timestamp
    }
    Write-State $statePath $rows

    $base = [System.IO.Path]::GetFileNameWithoutExtension($f.Name)
    $stamp = Get-Date -Format 'yyyy-MM-dd_HH-mm-ss'
    $logPath = Get-UniqueFilePath $logsDir ($stamp + '__' + $base) '.log'

    if ($null -eq $promptText) {
        $raw = "Не найден системный промт: $promptPath"
        Write-Utf8File $logPath ("file: $($f.Name)`r`nstarted: $(Get-Timestamp)`r`n--- error ---`r`n$raw`r`n")
        $row.status = 'ошибка(2)'
        $row.updated_at = Get-Timestamp
        $row.verdict_short = ''
        $row.verdict_file = ''
        $row.google_prompt_file = ''
        $row.log = Get-RelativeToRoot $rootFull $logPath
        [void](Move-ToDir $f.FullName $failedDir)
        Write-State $statePath $rows
        continue
    }

    $exe = Resolve-Opencode
    if (-not $exe) {
        $raw = "Не найден CLI opencode (ни в PATH, ни в $env:LOCALAPPDATA\Programs\ai.opencode.desktop\opencode-cli.exe)"
        Write-Utf8File $logPath ("file: $($f.Name)`r`nstarted: $(Get-Timestamp)`r`n--- error ---`r`n$raw`r`n")
        $row.status = 'ошибка(127)'
        $row.updated_at = Get-Timestamp
        $row.verdict_short = ''
        $row.verdict_file = ''
        $row.google_prompt_file = ''
        $row.log = Get-RelativeToRoot $rootFull $logPath
        [void](Move-ToDir $f.FullName $failedDir)
        Write-State $statePath $rows
        continue
    }

    $content = [System.IO.File]::ReadAllText($f.FullName, [System.Text.Encoding]::UTF8)
    $fileHeader = $promptText.TrimEnd() + "`n`n=== ВХОДНОЙ ФАЙЛ: " + $f.Name + " ==="
    $combined = $fileHeader + "`n" + $content

    # --auto не передаём: агент queue-readonly из D:\ai-queue\opencode.jsonc
    # запрещает edit/shell/write, поэтому подтверждения не требуются.
    $runArgs = @('run', '--agent', $Agent, '--model', $Model)
    if ($combined.Length -gt 28000) {
        # Обход лимита командной строки Windows: по `run --help` --file
        # прикрепляет файл к сообщению, а не заменяет его, поэтому
        # agent-prompt.txt остаётся текстом сообщения (маркеры сохраняются).
        $runArgs += @('--file', $f.FullName, $fileHeader)
        $inputMode = 'file'
    } else {
        $runArgs += $combined
        $inputMode = 'inline'
    }

    $started = Get-Timestamp
    $oldEap = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    Push-Location -LiteralPath $rootFull
    try {
        $rawLines = & $exe @runArgs 2>&1 | ForEach-Object {
            if ($_ -is [System.Management.Automation.ErrorRecord]) { $_.ToString() } else { [string]$_ }
        }
        $code = $LASTEXITCODE
        $raw = ($rawLines -join "`r`n")
    } catch {
        $raw = 'Ошибка запуска opencode: ' + $_.Exception.Message
        $code = 1
    } finally {
        Pop-Location
        $ErrorActionPreference = $oldEap
    }

    Write-Utf8File $logPath ("file: $($f.Name)`r`nstarted: $started`r`nagent: $Agent`r`nmodel: $Model`r`ninput_mode: $inputMode`r`nexit_code: $code`r`n--- output ---`r`n$raw`r`n")

    $row.log = Get-RelativeToRoot $rootFull $logPath
    $row.updated_at = Get-Timestamp
    $row.verdict_short = ''
    $row.verdict_file = ''
    $row.google_prompt_file = ''

    if ($code -ne 0) {
        $row.status = "ошибка($code)"
        [void](Move-ToDir $f.FullName $failedDir)
        Write-State $statePath $rows
        continue
    }

    $clean = Remove-FenceLines $raw
    $pattern = '(?s)===VERDICT===\s*(.*?)\s*===GOOGLE_PROMPT===\s*(.*?)\s*===END==='
    $match = [regex]::Match($clean, $pattern)
    if (-not $match.Success) {
        $row.status = 'НЕТ_МАРКЕРОВ'
        [void](Move-ToDir $f.FullName $failedDir)
        Write-State $statePath $rows
        continue
    }

    $verdictBlock = $match.Groups[1].Value.Trim()
    $googleBlock = $match.Groups[2].Value.Trim()

    $shortLine = $verdictBlock -split "`r?`n" | Where-Object { $_.Trim() -ne '' } | Select-Object -First 1
    if ($null -eq $shortLine) { $shortLine = '' }
    $row.verdict_short = ConvertTo-Cell $shortLine

    $verdictPath = Get-UniqueFilePath $verdictsDir $base '.verdict.txt'
    $verdictText = $verdictBlock + "`r`n"
    Write-Utf8File $verdictPath $verdictText
    $row.verdict_file = Get-RelativeToRoot $rootFull $verdictPath

    if ($googleBlock -ne '' -and $googleBlock -ne '-' -and $googleBlock -ne '->') {
        $promptOut = Get-UniqueFilePath $promptsDir $base '.google.txt'
        $promptOutText = $googleBlock + "`r`n"
        Write-Utf8File $promptOut $promptOutText
        $row.google_prompt_file = Get-RelativeToRoot $rootFull $promptOut
    } else {
        $row.google_prompt_file = ''
    }

    $row.status = 'скормил'
    $row.updated_at = Get-Timestamp
    [void](Move-ToDir $f.FullName $doneDir)
    Write-State $statePath $rows
}
} finally {
    if ($null -ne $lockStream) {
        $lockStream.Dispose()
    }
}
