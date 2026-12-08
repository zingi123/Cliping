param(
    [string]$InstallDir = (Join-Path $env:LOCALAPPDATA 'DigiRGCloud'),                  # ទីតាំងដំឡើងកម្មវិធីលំនាំដើម
    [string]$ZipUrl = 'https://github.com/zingi123/cliping/archive/refs/heads/main.zip', # តំណទាញយកកូដបើដំឡើងតាមអ៊ីនធឺណិត
    [string]$SourceDir = '',                                                            # ទីតាំងឯកសារក្នុងម៉ាស៊ីន (សម្រាប់ Setup.exe)
    [switch]$NoStart,                                                                   # មិនបាច់បើកកម្មវិធីភ្លាមក្រោយដំឡើង
    [switch]$NoShortcut                                                                 # មិនបាច់បង្កើត Shortcut លើ Desktop
)

$ErrorActionPreference = 'Stop'                                                         # បញ្ឈប់ភ្លាមបើមានកំហុសធ្ងន់ធ្ងរ
$ProgressPreference = 'SilentlyContinue'                                                # បង្កើនល្បឿនទាញយកក្នុង PowerShell
try { [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12 } catch {}  # បើក TLS 1.2

function Step($m) { Write-Host "==> $m" -ForegroundColor Cyan }                         # បង្ហាញជំហានដំឡើង
function Ok($m)   { Write-Host "  OK  $m" -ForegroundColor Green }                      # បង្ហាញសារជោគជ័យ
function Refresh-Path { $env:Path = [Environment]::GetEnvironmentVariable('Path','Machine') + ';' + [Environment]::GetEnvironmentVariable('Path','User') }  # ធ្វើបច្ចុប្បន្នភាព PATH

function Real-Python {                                                                  # ស្វែងរក Python 3.10+ ពិតប្រាកដ
    $cands = @()                                                                        # បញ្ជីទីតាំង Python ដែលអាចប្រើបាន
    foreach ($n in @('python', 'python3')) {                                            # ពិនិត្យពាក្យបញ្ជា python
        $c = Get-Command $n -ErrorAction SilentlyContinue                               # រកទីតាំងក្នុង PATH
        if ($c -and $c.Source -notmatch 'WindowsApps') { $cands += $c.Source }          # មិនយក Microsoft Store stub
    }
    $cands += @(Get-ChildItem "$env:LOCALAPPDATA\Programs\Python\Python3*\python.exe" -ErrorAction SilentlyContinue | Sort-Object FullName -Descending | ForEach-Object FullName)  # Python អ្នកប្រើ
    $cands += @(Get-ChildItem "$env:ProgramFiles\Python3*\python.exe" -ErrorAction SilentlyContinue | Sort-Object FullName -Descending | ForEach-Object FullName)  # Python ប្រព័ន្ធ
    foreach ($p in $cands) {                                                            # ផ្ទៀងផ្ទាត់កំណែ Python នីមួយៗ
        try {
            $v = & $p -c "import sys;print('%d.%d' % sys.version_info[:2])" 2>$null     # ទាញយកលេខកំណែ
            if ($LASTEXITCODE -eq 0 -and [version]$v -ge [version]'3.10') { return $p } # យកកំណែ 3.10 ឡើងទៅ
        } catch {}
    }
    return $null                                                                        # ត្រឡប់ទទេបើរកមិនឃើញ
}

New-Item -ItemType Directory -Force -Path $InstallDir | Out-Null                        # បង្កើតថតដំឡើងមេ
$app = Join-Path $InstallDir 'app'                                                      # ទីតាំងថតកម្មវិធី
New-Item -ItemType Directory -Force -Path $app | Out-Null                               # បង្កើតថត app

Step "1/4 - រៀបចំឯកសារកម្មវិធី"                                                          # ជំហានទី ១
if ($SourceDir -and (Test-Path $SourceDir)) {                                           # បើដំឡើងចេញពី Setup.exe ក្នុងម៉ាស៊ីន
    Get-ChildItem $SourceDir -Force | Where-Object { $_.Name -notin @('data', '__pycache__', '.git', 'build', 'dist') } | ForEach-Object { Copy-Item $_.FullName $app -Recurse -Force }  # ចម្លងឯកសារទាំងអស់
} else {                                                                                # បើទាញយកពី GitHub
    $zip = Join-Path $env:TEMP 'digirg-cloud-main.zip'                                  # ទីតាំងឯកសារ zip បណ្តោះអាសន្ន
    Invoke-WebRequest -UseBasicParsing -Uri $ZipUrl -OutFile $zip                       # ទាញយកកូដពី GitHub
    $tmp = Join-Path $env:TEMP 'digirg-cloud-unpack'                                    # ថតពន្លា zip
    if (Test-Path $tmp) { Remove-Item $tmp -Recurse -Force }                            # លុបថតចាស់បើមាន
    Expand-Archive -Path $zip -DestinationPath $tmp -Force                              # ពន្លាឯកសារ zip
    $root = Get-ChildItem $tmp -Directory | Select-Object -First 1                      # យកថតខាងក្នុង
    Get-ChildItem $root.FullName -Force | ForEach-Object { Copy-Item $_.FullName $app -Recurse -Force }  # ចម្លងចូល app
    Remove-Item $zip, $tmp -Recurse -Force -ErrorAction SilentlyContinue                # សម្អាតឯកសារបណ្តោះអាសន្ន
}
if (-not (Test-Path (Join-Path $app 'app.py'))) { throw "រកមិនឃើញ app.py ទេ។" }           # ផ្ទៀងផ្ទាត់ឯកសារ app.py
Ok "ឯកសារកម្មវិធីរួចរាល់នៅ $app"                                                        # បញ្ជាក់ជោគជ័យ

Step "2/4 - ពិនិត្យ FFmpeg"                                                              # ជំហានទី ២
$ownFf = Join-Path $app 'ffmpeg\bin'                                                    # ទីតាំង FFmpeg ក្នុងថត app
$rootFf = Join-Path $InstallDir 'ffmpeg\bin'                                            # ទីតាំង FFmpeg ក្នុងថតមេ
if ((Test-Path (Join-Path $ownFf 'ffmpeg.exe')) -or (Test-Path (Join-Path $rootFf 'ffmpeg.exe')) -or (Get-Command ffmpeg -ErrorAction SilentlyContinue)) {  # បើមាន FFmpeg រួចហើយ
    Ok "FFmpeg រួចរាល់ (Offline-ready)។"                                                 # មិនបាច់ទាញយកពីអ៊ីនធឺណិតទេ
} else {                                                                                # បើមិនទាន់មាន FFmpeg
    $zip = Join-Path $env:TEMP 'ffmpeg-essentials.zip'                                  # ទីតាំងទាញយក FFmpeg
    Invoke-WebRequest -UseBasicParsing -Uri 'https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip' -OutFile $zip  # ទាញយក FFmpeg
    $tmp = Join-Path $env:TEMP 'ffmpeg-unpack'                                          # ថតពន្លា FFmpeg
    if (Test-Path $tmp) { Remove-Item $tmp -Recurse -Force }                            # សម្អាតថតចាស់
    Expand-Archive -Path $zip -DestinationPath $tmp -Force                              # ពន្លា FFmpeg
    $root = Get-ChildItem $tmp -Directory | Select-Object -First 1                      # យកថតមេ
    New-Item -ItemType Directory -Force -Path (Join-Path $app 'ffmpeg') | Out-Null      # បង្កើតថត ffmpeg
    Copy-Item (Join-Path $root.FullName 'bin') (Join-Path $app 'ffmpeg') -Recurse -Force  # ចម្លង bin ចូល
    Remove-Item $zip, $tmp -Recurse -Force -ErrorAction SilentlyContinue                # លុបឯកសារបណ្តោះអាសន្ន
    Ok "បានដំឡើង FFmpeg រួចរាល់។"                                                       # បញ្ជាក់ជោគជ័យ
}

Step "3/4 - ពិនិត្យបរិស្ថាន Python (.venv)"                                                # ជំហានទី ៣
$venvPy = Join-Path $app '.venv\Scripts\python.exe'                                     # ផ្លូវ Python ក្នុង .venv
if (Test-Path $venvPy) {                                                                # បើ .venv ត្រូវបានខ្ចប់មកជាមួយ Setup.exe ស្រាប់
    Ok "ប្រើបរិស្ថាន .venv ដែលបានខ្ចប់មកស្រាប់ (Offline-ready)។"                           # ដើរដោយគ្មានអ៊ីនធឺណិត
} else {                                                                                # បើមិនទាន់មាន .venv
    $py = Real-Python                                                                   # ស្វែងរក Python ក្នុងម៉ាស៊ីន
    if (-not $py) {                                                                     # បើគ្មាន Python ក្នុងម៉ាស៊ីន
        $installer = Join-Path $env:TEMP 'python-3.11.9-amd64.exe'                      # ឯកសារដំឡើង Python 3.11.9
        Invoke-WebRequest -UseBasicParsing -Uri 'https://www.python.org/ftp/python/3.11.9/python-3.11.9-amd64.exe' -OutFile $installer  # ទាញយក Python
        Start-Process -FilePath $installer -ArgumentList '/quiet','InstallAllUsers=0','PrependPath=1','Include_test=0' -Wait  # ដំឡើងស្ងាត់ៗ
        Refresh-Path                                                                    # ធ្វើបច្ចុប្បន្នភាព PATH
        $py = Real-Python                                                               # រក Python ម្តងទៀត
    }
    if (-not $py) { throw "មិនអាចដំឡើង Python 3.11 បានទេ។" }                             # បញ្ឈប់បើនៅតែគ្មាន Python
    & $py -m venv (Join-Path $app '.venv')                                              # បង្កើត .venv
    & $venvPy -m pip install --upgrade pip --quiet                                      # អាប់ដេត pip
    & $venvPy -m pip install -r (Join-Path $app 'requirements.txt') --quiet             # ដំឡើងបណ្ណាល័យទាំងអស់
    Ok "បានដំឡើងបរិស្ថាន Python រួចរាល់។"                                                 # បញ្ជាក់ជោគជ័យ
}

Step "4/4 - បង្កើត Shortcut កម្មវិធី Desktop"                                             # ជំហានទី ៤
$exe = Join-Path $app 'DigiRGCloud.exe'                                                 # ផ្លូវទៅកាន់ DigiRGCloud.exe
if (-not (Test-Path $exe)) {                                                            # បើមិនទាន់មាន DigiRGCloud.exe
    $eap = $ErrorActionPreference; $ErrorActionPreference = 'Continue'                  # ការពារកុំឱ្យ stderr របស់ PyInstaller បញ្ឈប់ស្គ្រីប
    & $venvPy -m pip install pyinstaller pywebview --quiet 2>&1 | Out-Null              # ដំឡើងឧបករណ៍ខ្ចប់ exe
    & $venvPy -m PyInstaller --noconfirm --clean --distpath $app (Join-Path $app 'DigiRGCloud.spec') 2>&1 | Out-Null  # បង្កើត exe
    $ErrorActionPreference = $eap                                                       # ស្តារការកំណត់កំហុស
}
if (-not $NoShortcut -and (Test-Path $exe)) {                                           # បង្កើត Shortcut លើ Desktop
    $desk = [Environment]::GetFolderPath('Desktop')                                     # ទីតាំង Desktop របស់អ្នកប្រើ
    $sh = (New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path $desk 'DigiRGCloud.lnk'))  # បង្កើត Shortcut មេ
    $sh.TargetPath = $exe                                                               # ចង្អុលទៅ DigiRGCloud.exe ផ្ទាល់
    $sh.WorkingDirectory = $app                                                         # កំណត់ថតការងារ
    $sh.IconLocation = "$exe,0"                                                         # កំណត់រូបតំណាង
    $sh.Description = 'DigiRGCloud Desktop Studio'                                      # ការពិពណ៌នាកម្មវិធី
    $sh.Save()                                                                          # រក្សាទុក Shortcut
    Ok "បានបង្កើត Shortcut លើ Desktop រួចរាល់។"                                         # បញ្ជាក់ជោគជ័យ
}
if (-not $NoStart -and (Test-Path $exe)) {                                              # បើកកម្មវិធីភ្លាមក្រោយដំឡើងរួច
    Start-Process -FilePath $exe -WorkingDirectory $app                                 # ដំណើរការ DigiRGCloud.exe
}
