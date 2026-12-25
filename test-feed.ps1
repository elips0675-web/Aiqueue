$ErrorActionPreference = 'Stop'

$feedPath = Join-Path $PSScriptRoot 'feed.ps1'
if (-not (Test-Path -LiteralPath $feedPath -PathType Leaf)) {
    throw "Не найден feed.ps1: $feedPath"
}

$tokens = $null
$parseErrors = $null
[void][System.Management.Automation.Language.Parser]::ParseFile($feedPath, [ref]$tokens, [ref]$parseErrors)
if ($parseErrors -and $parseErrors.Count -gt 0) {
    throw ("Синтаксические ошибки в feed.ps1: " + $parseErrors[0].Message)
}

$utf8NoBom = New-Object System.Text.UTF8Encoding($false)
$tmpRoot = Join-Path ([System.IO.Path]::GetTempPath()) ("ai-queue-test-" + [guid]::NewGuid().ToString('N'))
$fakeBin = Join-Path $tmpRoot 'bin'
$oldPath = $env:PATH
$oldMode = $env:FAKE_OPENCODE_MODE
$script:lockStream = $null

function Invoke-Feed {
    param([string[]]$FeedArgs = @())
    $all = @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', $feedPath, '-Root', $tmpRoot) + $FeedArgs
    $oldEap = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
        $output = & powershell @all 2>&1 | Out-String
        $code = $LASTEXITCODE
    } finally {
        $ErrorActionPreference = $oldEap
    }
    return [pscustomobject]@{ Code = $code; Output = $output }
}

function Get-StateRows {
    $statePath = Join-Path $tmpRoot 'state.tsv'
    if (-not (Test-Path -LiteralPath $statePath -PathType Leaf)) { return ,@() }
    return ,@(Import-Csv -LiteralPath $statePath -Delimiter "`t" -Encoding UTF8)
}

function Assert-True {
    param([bool]$Condition, [string]$Message)
    if (-not $Condition) { throw $Message }
}

$fakeCmd = @'
@echo off
if "%FAKE_OPENCODE_MODE%"=="fail" (
  echo fake opencode failure 1>&2
  exit /b 1
)
if "%FAKE_OPENCODE_MODE%"=="prompt" (
  echo ```text
  echo ===VERDICT===
  echo CLARIFY - test verdict
  echo ===GOOGLE_PROMPT===
  echo Ask google prompt text
  echo ===END===
  echo ```
  exit /b 0
)
echo ```text
echo ===VERDICT===
echo ACCEPT - test verdict
echo ===GOOGLE_PROMPT===
echo -
echo ===END===
echo ```
exit /b 0
'@

try {
    New-Item -ItemType Directory -Path (Join-Path $tmpRoot 'inbox') -Force | Out-Null
    New-Item -ItemType Directory -Path $fakeBin -Force | Out-Null
    $env:PATH = "$fakeBin;$oldPath"
    $env:FAKE_OPENCODE_MODE = ''
    [System.IO.File]::WriteAllText((Join-Path $tmpRoot 'agent-prompt.txt'), "Тестовый системный промт`n", $utf8NoBom)
    [System.IO.File]::WriteAllText((Join-Path $fakeBin 'opencode.cmd'), $fakeCmd, [System.Text.Encoding]::ASCII)

    # 1. -SyncOnly регистрирует строку и не двигает файл
    $sampleText = "Тестовый входной текст`n"
    [System.IO.File]::WriteAllText((Join-Path $tmpRoot 'inbox\sample.txt'), $sampleText, $utf8NoBom)
    $r = Invoke-Feed -FeedArgs @('-SyncOnly')
    Assert-True ($r.Code -eq 0) ("-SyncOnly: exit=" + $r.Code + " " + $r.Output)
    $state = Get-StateRows
    Assert-True ($state.Count -eq 1 -and $state[0].status -eq 'не скормил') "-SyncOnly: ожидался статус 'не скормил'."
    Assert-True (Test-Path -LiteralPath (Join-Path $tmpRoot 'inbox\sample.txt')) "-SyncOnly: файл не должен уходить из inbox."

    # 2. Полный прогон: markdown-обёртка, маркеры, вердикт, '-' вместо промта
    $r = Invoke-Feed
    Assert-True ($r.Code -eq 0) ("полный прогон: exit=" + $r.Code + " " + $r.Output)
    $state = Get-StateRows
    Assert-True ($state.Count -eq 1 -and $state[0].status -eq 'скормил') "ожидался статус 'скормил'."
    Assert-True ($state[0].verdict_short -eq 'ACCEPT - test verdict') ("verdict_short: " + $state[0].verdict_short)
    Assert-True (Test-Path -LiteralPath (Join-Path $tmpRoot 'done\sample.txt')) "sample.txt не перенесён в done\."
    $verdictPath = Join-Path $tmpRoot 'verdicts\sample.verdict.txt'
    Assert-True (Test-Path -LiteralPath $verdictPath) "не создан verdicts\sample.verdict.txt."
    $verdictText = [System.IO.File]::ReadAllText($verdictPath, $utf8NoBom)
    Assert-True ($verdictText -match 'ACCEPT - test verdict') "в вердикте нет ожидаемой строки."
    Assert-True (-not (Test-Path -LiteralPath (Join-Path $tmpRoot 'prompts\sample.google.txt'))) "при '-' промт создавать нельзя."
    $logFile = Get-ChildItem -LiteralPath (Join-Path $tmpRoot 'logs') -Filter '*.log' | Select-Object -First 1
    Assert-True ($null -ne $logFile) "лог не создан."
    $logText = [System.IO.File]::ReadAllText($logFile.FullName, $utf8NoBom)
    Assert-True ($logText -match 'input_mode: inline') "ожидался input_mode: inline."

    # 3. Дубликат по SHA-256: ссылка на существующие файлы без вызова LLM
    $env:FAKE_OPENCODE_MODE = 'fail'
    [System.IO.File]::WriteAllText((Join-Path $tmpRoot 'inbox\dup.txt'), $sampleText, $utf8NoBom)
    $r = Invoke-Feed
    Assert-True ($r.Code -eq 0) ("прогон дубликата: exit=" + $r.Code + " " + $r.Output)
    Assert-True (Test-Path -LiteralPath (Join-Path $tmpRoot 'done\dup.txt')) "дубликат не перенесён в done\."
    Assert-True (-not (Test-Path -LiteralPath (Join-Path $tmpRoot 'failed\dup.txt'))) "дубликат не должен уходить в failed\."
    $state = Get-StateRows
    Assert-True ($state.Count -eq 2) "дубликат должен добавлять строку-ссылку в state.tsv."
    $dupRow = $state | Where-Object { $_.file -eq 'dup.txt' } | Select-Object -First 1
    Assert-True ($null -ne $dupRow -and $dupRow.status -eq 'скормил') "строка dup.txt должна быть скормил."
    Assert-True ($dupRow.verdict_file -eq 'verdicts\sample.verdict.txt') ("дубль не ссылается на вердикт: " + $dupRow.verdict_file)
    Assert-True ($dupRow.verdict_short -eq 'ACCEPT - test verdict') "дубль не сохранил verdict_short."
    Assert-True ($dupRow.google_prompt_file -eq '') "у sample.txt не должно быть промта."
    Assert-True ($dupRow.log -match '^logs\\') ("дубль не сохранил ссылку на лог: " + $dupRow.log)
    $env:FAKE_OPENCODE_MODE = ''

    # 4. Непустой промт сохраняется в prompts\
    $env:FAKE_OPENCODE_MODE = 'prompt'
    [System.IO.File]::WriteAllText((Join-Path $tmpRoot 'inbox\prompted.txt'), "Другой текст для промта`n", $utf8NoBom)
    $r = Invoke-Feed
    Assert-True ($r.Code -eq 0) ("прогон с промтом: exit=" + $r.Code)
    $promptPath = Join-Path $tmpRoot 'prompts\prompted.google.txt'
    Assert-True (Test-Path -LiteralPath $promptPath) "не создан prompts\prompted.google.txt."
    $promptText = [System.IO.File]::ReadAllText($promptPath, $utf8NoBom)
    Assert-True ($promptText -match 'Ask google prompt text') "в промте нет ожидаемого текста."
    $state = Get-StateRows
    $promptRow = $state | Where-Object { $_.file -eq 'prompted.txt' } | Select-Object -First 1
    Assert-True ($null -ne $promptRow -and $promptRow.status -eq 'скормил' -and $promptRow.verdict_short -eq 'CLARIFY - test verdict') "строка prompted.txt неверна."

    # 5. Ветка --file для длинного входа
    $env:FAKE_OPENCODE_MODE = ''
    $big = ('x' * 30000) + "`n"
    [System.IO.File]::WriteAllText((Join-Path $tmpRoot 'inbox\large.txt'), $big, $utf8NoBom)
    $r = Invoke-Feed
    Assert-True ($r.Code -eq 0) ("прогон --file: exit=" + $r.Code + " " + $r.Output)
    $state = Get-StateRows
    $largeRow = $state | Where-Object { $_.file -eq 'large.txt' } | Select-Object -First 1
    Assert-True ($null -ne $largeRow -and $largeRow.status -eq 'скормил') "large.txt не обработан."
    $largeLogText = [System.IO.File]::ReadAllText((Join-Path $tmpRoot $largeRow.log), $utf8NoBom)
    Assert-True ($largeLogText -match 'input_mode: file') "для длинного входа ожидался input_mode: file."

    # 5б. -OnlyFile и дубль в другом раунде: чужой файл не трогается, вердикт и промт наследуются
    $stateBefore = Get-StateRows
    $env:FAKE_OPENCODE_MODE = 'fail'
    $roundDupText = "Другой текст для промта`n"
    [System.IO.File]::WriteAllText((Join-Path $tmpRoot 'inbox\round2__2.txt'), $roundDupText, $utf8NoBom)
    $foreignText = "Чужой файл не для этого запуска`n"
    [System.IO.File]::WriteAllText((Join-Path $tmpRoot 'inbox\foreign.txt'), $foreignText, $utf8NoBom)
    $r = Invoke-Feed -FeedArgs @('-OnlyFile', 'round2__2.txt')
    Assert-True ($r.Code -eq 0) ("дубль другого раунда: exit=" + $r.Code + " " + $r.Output)
    Assert-True (Test-Path -LiteralPath (Join-Path $tmpRoot 'done\round2__2.txt')) "round2__2.txt не перенесён в done\."
    Assert-True (Test-Path -LiteralPath (Join-Path $tmpRoot 'inbox\foreign.txt')) "-OnlyFile обработал чужой файл inbox\."
    $state = Get-StateRows
    Assert-True ($state.Count -eq ($stateBefore.Count + 1)) ("ожидалась одна новая строка state.tsv, было " + $stateBefore.Count + ", стало " + $state.Count)
    $foreignRow = $state | Where-Object { $_.file -eq 'foreign.txt' } | Select-Object -First 1
    Assert-True ($null -eq $foreignRow) "чужой файл попал в state.tsv."
    $roundRow = $state | Where-Object { $_.file -eq 'round2__2.txt' } | Select-Object -First 1
    Assert-True ($null -ne $roundRow -and $roundRow.status -eq 'скормил') "round2__2.txt не скормил."
    Assert-True ($roundRow.verdict_file -eq $promptRow.verdict_file) "дубль раунда не унаследовал вердикт."
    Assert-True ($roundRow.google_prompt_file -eq 'prompts\prompted.google.txt') ("дубль раунда не унаследовал промт: " + $roundRow.google_prompt_file)
    Assert-True ($roundRow.log -eq $promptRow.log) "дубль раунда не унаследовал лог."
    Assert-True (-not (Test-Path -LiteralPath (Join-Path $tmpRoot 'verdicts\round2__2.verdict.txt'))) "дубль не должен вызывать LLM и плодить вердикт."
    Remove-Item -LiteralPath (Join-Path $tmpRoot 'inbox\foreign.txt') -Force
    $env:FAKE_OPENCODE_MODE = ''

    # 6. Повтор после ошибки: тот же хеш, статус ошибка -> row.file и updated_at обновляются
    $env:FAKE_OPENCODE_MODE = 'fail'
    $retryText = "Текст для повтора после ошибки`n"
    [System.IO.File]::WriteAllText((Join-Path $tmpRoot 'inbox\retry.txt'), $retryText, $utf8NoBom)
    $r = Invoke-Feed
    $state = Get-StateRows
    $retryRow = $state | Where-Object { $_.file -eq 'retry.txt' } | Select-Object -First 1
    Assert-True ($null -ne $retryRow -and $retryRow.status -eq 'ошибка(1)') "ожидался статус ошибка(1)."
    Assert-True (Test-Path -LiteralPath (Join-Path $tmpRoot 'failed\retry.txt')) "retry.txt не перенесён в failed\."
    Start-Sleep -Milliseconds 1100
    $env:FAKE_OPENCODE_MODE = ''
    [System.IO.File]::WriteAllText((Join-Path $tmpRoot 'inbox\retry2.txt'), $retryText, $utf8NoBom)
    $r = Invoke-Feed
    Assert-True ($r.Code -eq 0) ("повтор после ошибки: exit=" + $r.Code)
    $state = Get-StateRows
    $retryRow2 = $state | Where-Object { $_.sha256 -eq $retryRow.sha256 } | Select-Object -First 1
    Assert-True ($null -ne $retryRow2 -and $retryRow2.status -eq 'скормил') "повтор после ошибки не стал скормил."
    Assert-True ($retryRow2.file -eq 'retry2.txt') ("row.file не обновился: " + $retryRow2.file)
    Assert-True ($retryRow2.updated_at -ne $retryRow.updated_at) "row.updated_at не обновился."
    Assert-True (Test-Path -LiteralPath (Join-Path $tmpRoot 'done\retry2.txt')) "retry2.txt не перенесён в done\."

    # 7. Занятый lock: exit 75 и код возврата не ломается на Write-Error
    $lockPath = Join-Path $tmpRoot 'feed.lock'
    $script:lockStream = [System.IO.File]::Open(
        $lockPath,
        [System.IO.FileMode]::OpenOrCreate,
        [System.IO.FileAccess]::ReadWrite,
        [System.IO.FileShare]::None
    )
    try {
        $r = Invoke-Feed -FeedArgs @('-SyncOnly', '-LockWaitSeconds', '0')
        Assert-True ($r.Code -eq 75) ("при занятом lock ожидался exit 75, получено " + $r.Code)
    } finally {
        $script:lockStream.Dispose()
        $script:lockStream = $null
    }

    # 8. Временные файлы state.tsv.<PID>.tmp не остаются
    $tmpStateFiles = @(Get-ChildItem -LiteralPath $tmpRoot -Filter 'state.tsv.*.tmp' -ErrorAction SilentlyContinue)
    Assert-True ($tmpStateFiles.Count -eq 0) ("остались временные файлы state: " + ($tmpStateFiles.Name -join ', '))

    Write-Output "OK: test-feed.ps1 прошёл все проверки."
} finally {
    if ($null -ne $script:lockStream) {
        $script:lockStream.Dispose()
    }
    $env:PATH = $oldPath
    if ($null -eq $oldMode) {
        Remove-Item Env:FAKE_OPENCODE_MODE -ErrorAction SilentlyContinue
    } else {
        $env:FAKE_OPENCODE_MODE = $oldMode
    }
    if (Test-Path -LiteralPath $tmpRoot) {
        Remove-Item -LiteralPath $tmpRoot -Recurse -Force -ErrorAction SilentlyContinue
    }
}
