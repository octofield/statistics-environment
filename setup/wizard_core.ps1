# 初始化精靈的核心邏輯（不含 UI），由 Setup-Wizard.ps1 載入，也可以單獨測試。

$script:IdPattern = '^[A-Za-z]\d{8}$'
# 舊版留下、現在已經不用的檔案（相對於 STAT_EXAM\），跟 build.ps1 的 $LegacyFiles 一樣
$script:LegacyFiles = @("5_新增考卷.bat", "workspace\tools\new_exam.py", "workspace\tools\templates")

# 各步驟大約佔整體時間的比例（用來算進度條；build.ps1 結尾會印各步驟耗時，可以照著調整）
$script:StepWeights = @{ 1 = 12; 2 = 22; 3 = 22; 4 = 5; 5 = 16; 6 = 3; 7 = 20 }

function Get-WizardDefaults {
    param([string]$RepoRoot)
    $desktop = [Environment]::GetFolderPath("Desktop")
    $sources = Get-Content -Raw -Encoding utf8 (Join-Path $RepoRoot "config\sources.json") | ConvertFrom-Json
    [pscustomobject]@{
        RepoRoot        = $RepoRoot
        Version         = (Get-Content -Raw (Join-Path $RepoRoot "VERSION")).Trim()
        ReleasesApi     = $sources.releases_api
        ReleasesPage    = $sources.releases_page
        ReadmePage      = $sources.readme_page
        Out             = Join-Path $desktop "STAT_EXAM"
        HandoutsDir     = $(if (Test-Path (Join-Path $RepoRoot "handouts")) { Join-Path $RepoRoot "handouts" } else { "" })
        HomeworkDir     = $(if (Test-Path (Join-Path $RepoRoot "homework")) { Join-Path $RepoRoot "homework" } else { "" })
        HasLocalVSCode  = Test-Path (Join-Path $env:APPDATA "Code\User\settings.json")
        LogDir          = Join-Path $env:LOCALAPPDATA "STAT_EXAM_Setup\logs"
    }
}

function Get-EnvVersion([string]$Out) {
    # 已經建立好的環境的版本：workspace\tools\VERSION；舊版沒有這個檔（回傳 $null）
    $f = Join-Path $Out "workspace\tools\VERSION"
    if (Test-Path -LiteralPath $f) { return (Get-Content -LiteralPath $f -Raw).Trim() }
    return $null
}

function Test-NewerVersion([string]$Remote, [string]$Local) {
    # "v1.2.0" 比 "1.1.0" 新嗎？任何一邊不是 X.Y.Z（例如 dev）就當作不是
    $r = $null; $l = $null
    if (-not [version]::TryParse($Remote.TrimStart('v', 'V'), [ref]$r)) { return $false }
    if (-not [version]::TryParse($Local.TrimStart('v', 'V'), [ref]$l)) { return $false }
    return $r -gt $l
}

function Get-LatestRelease([string]$ApiUrl, [int]$TimeoutSec = 5) {
    # GitHub 上最新的 release：@{ Tag; Url }；沒網路、被擋或格式不對都回傳 $null（不要影響精靈）
    try {
        [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
        $r = Invoke-RestMethod $ApiUrl -TimeoutSec $TimeoutSec -UseBasicParsing -Headers @{ "User-Agent" = "STAT_EXAM-Setup" }
        if ($r.tag_name) { return [pscustomobject]@{ Tag = [string]$r.tag_name; Url = [string]$r.html_url } }
    } catch { }
    return $null
}

function Test-StudentId([string]$Id) {
    return [bool]($Id -match $script:IdPattern)
}

function ConvertTo-ArgString([string[]]$Items) {
    # 組成 Start-Process 用的參數字串（Windows 命令列規則）：值加引號；引號前的反斜線要加倍、
    # 引號本身跳脫；結尾的反斜線也要加倍，否則 "D:\講義\" 的 \" 會被當成跳脫的引號
    ($Items | ForEach-Object {
        if ($_ -match '^-[A-Za-z]') { return $_ }
        $v = $_ -replace '(\\*)"', '$1$1\"'
        $v = $v -replace '(\\+)$', '$1$1'
        '"' + $v + '"'
    }) -join ' '
}

function Get-BuildArguments {
    <# 依精靈的選項組出 build.ps1 的參數（string[]）。$Options 欄位：
       Out, StudentId, StudentName, HandoutsDir, HomeworkDir, VSCode, VSCodeExtras, JupyterLab, Docs, SyncVSCode, CleanDownloads
       （VSCode / VSCodeExtras / JupyterLab 沒給就當作要裝） #>
    param($Options)
    $a = @("-Out", $Options.Out)
    if ($Options.StudentId -and $Options.StudentName) { $a += @("-StudentId", $Options.StudentId, "-StudentName", $Options.StudentName) }
    # 沒選資料夾就傳空字串，build.ps1 會略過（不要用 repo 預設的資料夾）
    $a += @("-HandoutsDir", [string]$Options.HandoutsDir, "-HomeworkDir", [string]$Options.HomeworkDir)
    if ($Options.VSCode -eq $false) { $a += "-SkipVSCode" }
    elseif ($Options.VSCodeExtras -eq $false) { $a += "-SkipExtraExtensions" }
    if ($Options.JupyterLab -eq $false) { $a += "-SkipJupyterLab" }
    if (-not $Options.Docs) { $a += "-SkipDocs" }
    if (-not $Options.SyncVSCode) { $a += "-NoLocalSettings" }
    if ($Options.CleanDownloads) { $a += "-CleanDownloads" }
    return , $a
}

function Test-PathOverlap([string]$A, [string]$B) {
    # 兩個資料夾是同一個、或一個在另一個裡面？（不分大小寫；D:\stat 和 D:\stat2 不算）
    # 跟 build.ps1 的 Test-PathOverlap 一樣，改這裡要一起改
    if (-not $A -or -not $B) { return $false }
    $a = [IO.Path]::GetFullPath($A).TrimEnd('\') + '\'
    $b = [IO.Path]::GetFullPath($B).TrimEnd('\') + '\'
    return $a.StartsWith($b, [StringComparison]::OrdinalIgnoreCase) -or $b.StartsWith($a, [StringComparison]::OrdinalIgnoreCase)
}

function Get-FolderConflict {
    <# 講義 / 作業資料夾、隨身碟和建立位置重疊時回傳說明（沒問題回傳 $null）。
       作業資料夾包含建立位置時，複製作業會把環境也複製進去，一層一層直到硬碟滿。
       $Options 欄位：Out、HandoutsDir、HomeworkDir、UsbDrive（不複製到隨身碟就留空） #>
    param($Options)
    $out = [string]$Options.Out
    foreach ($pair in @(@("講義", $Options.HandoutsDir), @("作業", $Options.HomeworkDir))) {
        $what, $dir = $pair
        if (-not $dir -or -not (Test-PathOverlap $dir $out)) { continue }
        $full = [IO.Path]::GetFullPath($dir).TrimEnd('\'); $o = [IO.Path]::GetFullPath($out).TrimEnd('\')
        if ($o.StartsWith($full + '\', [StringComparison]::OrdinalIgnoreCase)) {
            return "${what}資料夾「$full」包含建立位置「$o」，複製${what}時會把環境也複製進去，一層一層直到硬碟空間用完。`n`n" +
                   "請選一個只放${what}的資料夾，或把建立位置換到這個資料夾以外的地方。"
        }
        return "${what}資料夾「$full」在建立位置「$o」裡面（或就是同一個資料夾）。`n`n請選建立位置以外的${what}資料夾。"
    }
    if ($Options.UsbDrive) {
        $dst = [IO.Path]::Combine($Options.UsbDrive.TrimEnd('\') + '\', [IO.Path]::GetFileName($out.TrimEnd('\')))
        if (Test-PathOverlap $dst $out) {
            return "建立位置「$out」就在隨身碟上，不用再複製到隨身碟。`n`n請取消勾選「完成後複製到隨身碟」，或把建立位置換到電腦的硬碟。"
        }
    }
    return $null
}

function Get-RemovableDrives {
    # 卸除式磁碟（隨身碟）：DriveType = 2
    Get-CimInstance Win32_LogicalDisk -Filter "DriveType=2" -ErrorAction SilentlyContinue |
        Where-Object { $_.Size } |
        ForEach-Object {
            [pscustomobject]@{
                Drive  = $_.DeviceID
                Label  = $_.VolumeName
                FreeGB = [math]::Round($_.FreeSpace / 1GB, 1)
                SizeGB = [math]::Round($_.Size / 1GB, 1)
                FS     = $_.FileSystem
                Text   = "{0} {1}（剩 {2:N1} GB / 共 {3:N1} GB，{4}）" -f $_.DeviceID, $_.VolumeName, ($_.FreeSpace / 1GB), ($_.Size / 1GB), $_.FileSystem
            }
        }
}

function Get-FreeSpaceGB([string]$Path) {
    $root = [IO.Path]::GetPathRoot([IO.Path]::GetFullPath($Path))
    $d = Get-CimInstance Win32_LogicalDisk -Filter "DeviceID='$($root.TrimEnd('\'))'" -ErrorAction SilentlyContinue
    if ($d) { return [math]::Round($d.FreeSpace / 1GB, 1) }
    return $null
}

# 各元件建立後的大約大小（GB），精靈的「選擇元件」頁也顯示這些數字
$script:ComponentGB = @{ Base = 0.55; VSCode = 1.2; VSCodeExtras = 0.03; JupyterLab = 0.1; Docs = 0.65 }

function Get-RequiredGB {
    <# 打包後的大小（不含下載快取）。$Options 欄位：VSCode、VSCodeExtras、JupyterLab、Docs（沒給的元件當作要裝，Docs 除外） #>
    param($Options)
    $gb = $script:ComponentGB.Base
    if ($Options.VSCode -ne $false) {
        $gb += $script:ComponentGB.VSCode
        if ($Options.VSCodeExtras -ne $false) { $gb += $script:ComponentGB.VSCodeExtras }
    }
    if ($Options.JupyterLab -ne $false) { $gb += $script:ComponentGB.JupyterLab }
    if ($Options.Docs) { $gb += $script:ComponentGB.Docs }
    return [math]::Round($gb, 1)
}

function Get-BuildProgress {
    <# 從 build.ps1 的輸出解析進度：回傳 Step（目前第幾步）、Title、Percent（0–100）、Done #>
    param([string]$LogText, [int]$MaxPercent = 100)
    $steps = [regex]::Matches($LogText, '(?m)^=== (\d+)\. (.+?) ===')
    $done = $LogText -match '(?m)^完成：'
    if ($steps.Count -eq 0) { return [pscustomobject]@{ Step = 0; Title = "準備中"; Percent = 0; Done = $done } }
    $last = $steps[$steps.Count - 1]
    $n = [int]$last.Groups[1].Value
    $before = 0
    foreach ($k in $script:StepWeights.Keys) { if ($k -lt $n) { $before += $script:StepWeights[$k] } }
    $pct = if ($done) { 100 } else { $before }
    [pscustomobject]@{
        Step    = $n
        Title   = $last.Groups[2].Value
        Percent = [math]::Min($MaxPercent, [math]::Round($pct * $MaxPercent / 100))
        Done    = $done
    }
}

function Get-CheckResult {
    <# 從輸出解析環境檢查結果：Passed（$true / $false / $null = 沒跑檢查）、FailCount、Failures #>
    param([string]$LogText)
    $fails = [regex]::Matches($LogText, '(?m)^\[FAIL\] (.+)$') | ForEach-Object { $_.Groups[1].Value.Trim() }
    if ($LogText -match '全部通過') { $passed = $true }
    elseif ($LogText -match '有 (\d+) 項沒通過') { $passed = $false }
    else { $passed = $null }
    [pscustomobject]@{ Passed = $passed; FailCount = @($fails).Count; Failures = @($fails) }
}

function Get-BuiltFileCount {
    # build.ps1 最後一行「完成：…（2.10 GB，48123 個檔案）」裡的檔案數；找不到回傳 0
    param([string]$LogText)
    if ($LogText -match '(?m)^完成：.*，(\d+) 個檔案）') { return [int]$Matches[1] }
    return 0
}

function Read-NewText {
    <# 讀檔案從 $State.Pos 之後新增的內容（檔案正在被寫入也能讀）。$State 是 @{ Pos = 0 }。
       用同一個 Decoder 解碼，中文字的 UTF-8 位元組被切在兩次讀取之間也不會變亂碼。 #>
    param([string]$Path, [hashtable]$State)
    if (-not (Test-Path -LiteralPath $Path)) { return "" }
    if (-not $State.Decoder) { $State.Decoder = (New-Object Text.UTF8Encoding $false).GetDecoder() }
    $fs = [IO.File]::Open($Path, 'Open', 'Read', 'ReadWrite')
    try {
        if ($fs.Length -le $State.Pos) { return "" }
        [void]$fs.Seek($State.Pos, 'Begin')
        $buf = New-Object byte[] ($fs.Length - $State.Pos)
        $read = $fs.Read($buf, 0, $buf.Length)
        $State.Pos += $read
        $chars = New-Object char[] ($State.Decoder.GetCharCount($buf, 0, $read))
        $n = $State.Decoder.GetChars($buf, 0, $read, $chars, 0)
        return (New-Object string($chars, 0, $n)).TrimStart([char]0xFEFF)
    } finally { $fs.Dispose() }
}

function Start-BuildProcess {
    <# 在背景執行 build.ps1，輸出寫到 log 檔。回傳 Process、LogPath、ErrPath #>
    param([string]$RepoRoot, [string[]]$BuildArgs, [string]$LogDir)
    New-Item -ItemType Directory -Force $LogDir | Out-Null
    $stamp = Get-Date -Format "yyyyMMdd-HHmmss"
    $log = Join-Path $LogDir "build_$stamp.log"
    $err = Join-Path $LogDir "build_$stamp.err.log"
    $argString = "-NoProfile -ExecutionPolicy Bypass -File " + (ConvertTo-ArgString @((Join-Path $RepoRoot "build.ps1"))) +
                 " " + (ConvertTo-ArgString $BuildArgs)
    $p = Start-Process -FilePath "powershell.exe" -ArgumentList $argString -WindowStyle Hidden -PassThru `
        -RedirectStandardOutput $log -RedirectStandardError $err
    [pscustomobject]@{ Process = $p; LogPath = $log; ErrPath = $err; Command = "powershell.exe $argString" }
}

function Stop-ProcessTree([int]$ProcessId) {
    # 連同底下的 python / pip / VS Code 安裝程序一起結束
    & "$env:SystemRoot\System32\taskkill.exe" /PID $ProcessId /T /F 2>&1 | Out-Null
}

function Start-UsbCopy {
    <# 用 robocopy 把 STAT_EXAM 複製到隨身碟（只新增 / 更新，不會刪掉隨身碟上 exam\ 裡的考卷）。
       $Total 是檔案數（從 build.ps1 的輸出拿，數 5 萬個檔案很慢）；沒給才自己數 #>
    param([string]$Source, [string]$Drive, [string]$LogDir, [int]$Total = 0)
    New-Item -ItemType Directory -Force $LogDir | Out-Null
    $dst = Join-Path ($Drive.TrimEnd('\') + '\') (Split-Path $Source -Leaf)
    $isUpdate = Test-Path (Join-Path $dst "WPy64-*")
    # robocopy /E 不會刪掉隨身碟上多出來的檔案：先刪掉舊版留下、現在已經不用的檔案（清單跟 build.ps1 的 $LegacyFiles 一樣）
    foreach ($old in $script:LegacyFiles) { Remove-Item -LiteralPath (Join-Path $dst $old) -Recurse -Force -ErrorAction SilentlyContinue }
    $log = Join-Path $LogDir ("copy_{0}.log" -f (Get-Date -Format "yyyyMMdd-HHmmss"))
    $total = if ($Total -gt 0) { $Total } else { (Get-ChildItem -LiteralPath $Source -Recurse -File -Force | Measure-Object).Count }
    # 不能排除 __pycache__：WinPython 裡預先編譯好的 .pyc 是讓隨身碟啟動變快的關鍵
    # /FFT：FAT32 / exFAT 的檔案時間精度是 2 秒，用 2 秒的誤差比較時間，沒變動的檔案才不會被當成不同而重新複製
    $argString = (ConvertTo-ArgString @($Source, $dst)) + " /E /FFT /MT:8 /R:1 /W:1 /NP /NDL /NJH /NJS " +
                 (ConvertTo-ArgString @("/UNILOG:$log"))
    $p = Start-Process -FilePath "$env:SystemRoot\System32\robocopy.exe" -ArgumentList $argString -WindowStyle Hidden -PassThru
    # IsUpdate：隨身碟上已經有環境 → 只會複製有變動的檔案，不能用「全部檔案數」算百分比
    [pscustomobject]@{ Process = $p; LogPath = $log; Destination = $dst; Total = $total; IsUpdate = $isUpdate
                       State = @{ Pos = 0; Lines = 0 } }
}

function Get-CopyProgress {
    <# /UNILOG 是 UTF-16 的 log，每複製一個檔案一行。$State 是 @{ Pos = 0; Lines = 0 }，
       只讀上次之後新增的部分（每次從頭讀，log 到後面有幾萬行時介面會卡） #>
    param([string]$LogPath, [int]$Total, [hashtable]$State)
    if (-not (Test-Path -LiteralPath $LogPath) -or $Total -le 0) { return 0 }
    $fs = [IO.File]::Open($LogPath, 'Open', 'Read', 'ReadWrite')
    try {
        $len = ($fs.Length - $State.Pos) -band -2      # UTF-16 一個字 2 bytes，只讀到偶數位置
        if ($len -gt 0) {
            [void]$fs.Seek($State.Pos, 'Begin')
            $buf = New-Object byte[] $len
            $read = $fs.Read($buf, 0, $len) -band -2
            $State.Lines += [Text.Encoding]::Unicode.GetString($buf, 0, $read).Split("`n").Count - 1
            $State.Pos += $read
        }
    } finally { $fs.Dispose() }
    return [math]::Min(100, [math]::Round($State.Lines * 100 / $Total))
}
