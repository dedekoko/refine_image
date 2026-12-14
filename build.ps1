<#
.SYNOPSIS
  بناء refine_image وختم الإصدار.
.DESCRIPTION
  بناء عادي:     .\build.ps1               (يرفع المقطع الثالث PATCH: كل بناء برقمه)
  بالرقم نفسه:   .\build.ps1 -KeepVersion  (يعيد البناء دون رفع الرقم)
  قدرة جديدة:    .\build.ps1 -Bump minor   (أو major؛ يصفّر ما بعده)
  الرقم من version.json (MAJOR.MINOR.PATCH فقط)، وهو وحده في اسم الناتج والواجهة والسجلّ
  وخصائص الملف: لا حروف ولا بصمة commit ولا dirty في أي مكان. version.json ملف متتبَّع،
  فيُودَع بعد البناء مع ما بُني.
#>
param(
    [ValidateSet('minor', 'major')][string]$Bump,
    [switch]$KeepVersion,   # يعيد البناء بالرقم الحالي
    [switch]$StampOnly      # يولّد الختم ويطبع الاسم دون رفع الرقم ولا PyInstaller (للتحقق)
)
$ErrorActionPreference = 'Stop'
$Root = $PSScriptRoot
$VersionFile = Join-Path $Root 'version.json'
$StampFile = Join-Path $Root 'src\refine_image\_build_stamp.py'
$AppName = 'refine_image'
$Utf8 = New-Object Text.UTF8Encoding $false

function Read-Version {
    <# يقرأ version.json ويعيد كائنًا بحقول major وminor وpatch. #>
    Get-Content $VersionFile -Raw -Encoding UTF8 | ConvertFrom-Json
}

function Step-Version([string]$Part) {
    <# يرفع المقطع المطلوب ويصفّر ما بعده ويحفظ version.json. #>
    $v = Read-Version
    switch ($Part) {
        'major' { $v.major++; $v.minor = 0; $v.patch = 0 }
        'minor' { $v.minor++; $v.patch = 0 }
        'patch' { $v.patch++ }
    }
    $json = '{{ "major": {0}, "minor": {1}, "patch": {2} }}' -f $v.major, $v.minor, $v.patch
    [IO.File]::WriteAllText($VersionFile, $json + "`n", $Utf8)
}

function Write-Stamp($Number) {
    <# يولّد ملف الختم الذي تقرؤه version_info.py في النسخة المبنيّة: الرقم وتاريخ البناء فقط. #>
    $built = (Get-Date).ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ssZ')
    $body = "# مولَّد بـ build.ps1، لا يُعدَّل ولا يُودَع.`nVERSION = `"$Number`"`nBUILT_AT = `"$built`"`n"
    [IO.File]::WriteAllText($StampFile, $body, $Utf8)
}

# --- رفع الرقم: كل بناء يرفع PATCH، إلا مع -KeepVersion أو -StampOnly ---
if ($Bump -and $KeepVersion) { throw 'لا يجتمع -Bump و-KeepVersion.' }
if ($Bump) { Step-Version $Bump }
elseif (-not $KeepVersion -and -not $StampOnly) { Step-Version 'patch' }

# --- الختم ---
$v = Read-Version
$Number = '{0}.{1}.{2}' -f $v.major, $v.minor, $v.patch
Write-Stamp $Number

# اسم الناتج: الرقم وحده (الناتج برنامج محمول يعمل مباشرة لا مثبّت، فلا «Setup» في اسمه)
$OutName = "$AppName-$Number"
Write-Host "الإصدار $Number -> $OutName"

# خصائص الـ exe: أربعة أجزاء داخليًّا فقط (الرابع صفر دائمًا)
$VerTuple = '{0}, {1}, {2}, 0' -f $v.major, $v.minor, $v.patch
$VersionRc = Join-Path $Root 'build\version_file.txt'
New-Item -ItemType Directory -Force (Split-Path $VersionRc) | Out-Null
$rc = @"
VSVersionInfo(
  ffi=FixedFileInfo(filevers=($VerTuple), prodvers=($VerTuple), mask=0x3f, flags=0x0, OS=0x40004, fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[
    StringFileInfo([StringTable('040904B0', [
      StringStruct('FileVersion', '$Number.0'),
      StringStruct('ProductVersion', '$Number'),
      StringStruct('ProductName', '$AppName')])]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
"@
[IO.File]::WriteAllText($VersionRc, $rc, $Utf8)

if ($StampOnly) { return }

# --- افتراضيات الحزمة = اختيارات المطوّر المحفوظة (عدا ما يخصّ جهازه) ---
# defaults.json المتتبَّع لا يُمسّ؛ تُكتب نسخة مدمجة في build\ تُضمَّن في الحزمة مكانه.
$PackagedDefaults = Join-Path $Root 'build\defaults.json'
$Py = Join-Path $Root '.venv\Scripts\python.exe'
$env:PYTHONPATH = Join-Path $Root 'src'
& $Py -m refine_image.settings export-defaults $PackagedDefaults
if ($LASTEXITCODE -ne 0) { throw 'تعذّر توليد افتراضيات الحزمة من إعدادات المستخدم.' }

# --- المحرّك: يُنزَّل من الإصدار الرسمي إن لم يكن موجودًا ---
& (Join-Path $Root 'tools\fetch_engine.ps1')
if ($LASTEXITCODE -ne 0) { throw 'تعذّر تجهيز محرّك التكبير.' }
$Engine = Join-Path $Root 'vendor\realesrgan'

# --- PyInstaller: ملف تنفيذي واحد بلا طرفية ---
# المسارات كلها مطلقة: PyInstaller يفسّر مسارات --add-data نسبةً إلى مجلد ملف spec لا إلى الجذر.
# ملفات البيانات لا تدخل الحزمة إلا بـ --add-data، فالافتراضيات المضمَّنة هي المدمجة وحدها
# ولا تتعارض مع src\refine_image\defaults.json المتتبَّع.
$Pkg = Join-Path $Root 'src\refine_image'
$Dist = Join-Path $Root 'dist'
$PyiArgs = @(
    '-m', 'PyInstaller',
    '--noconfirm', '--clean', '--onefile', '--windowed',
    '--name', $OutName,
    '--paths', (Join-Path $Root 'src'),
    '--distpath', $Dist,
    '--workpath', (Join-Path $Root 'build\pyi'),
    '--specpath', (Join-Path $Root 'build'),
    '--icon', (Join-Path $Pkg 'icons\app.ico'),
    '--version-file', $VersionRc,
    '--add-data', "$PackagedDefaults;refine_image",
    '--add-data', "$(Join-Path $Pkg 'locales');refine_image\locales",
    '--add-data', "$(Join-Path $Pkg 'icons\icons.json');refine_image\icons",
    '--add-data', "$Engine;engine",
    '--hidden-import', 'refine_image._build_stamp',
    '--collect-all', 'pypdfium2',
    '--collect-all', 'pypdfium2_raw',
    (Join-Path $Pkg '__main__.py')
)
& $Py @PyiArgs
if ($LASTEXITCODE -ne 0) { throw 'فشل بناء الملف التنفيذي.' }

$Exe = Join-Path $Dist "$OutName.exe"
if (-not (Test-Path -LiteralPath $Exe)) { throw "لم يُكتب الناتج المتوقّع: $Exe" }
$Hash = (Get-FileHash -LiteralPath $Exe -Algorithm SHA256).Hash
$SizeMb = [math]::Round((Get-Item -LiteralPath $Exe).Length / 1MB, 1)
Write-Host "الناتج: $Exe"
Write-Host "الحجم: $SizeMb MB"
Write-Host "SHA-256: $Hash"
