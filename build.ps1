<#
.SYNOPSIS
  بناء refine_image وختم الإصدار.
.DESCRIPTION
  بناء عادي:   .\build.ps1                (لا يغيّر version.json ولا أي ملف متتبَّع؛ الناتج باسم يحمل البصمة)
  بناء إصدار:  .\build.ps1 -Bump patch    (أو minor أو major؛ من شجرة نظيفة؛ الناتج باسم بلا بصمة)
  الرقم من version.json (MAJOR.MINOR.PATCH فقط)، وكل بناء يختم البصمة في src\refine_image\_build_stamp.py.
#>
param(
    [ValidateSet('patch', 'minor', 'major')][string]$Bump,
    [switch]$StampOnly   # يولّد الختم ويطبع الاسم دون PyInstaller (للتحقق)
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

function Get-GitState {
    <# يعيد البصمة القصيرة وهل الشجرة معدَّلة؛ بلا git تكون البصمة nogit ولا يفشل البناء. #>
    $commit = 'nogit'; $dirty = $false
    if (Get-Command git -ErrorAction SilentlyContinue) {
        $c = (git -C $Root rev-parse --short HEAD 2>$null)
        if ($LASTEXITCODE -eq 0 -and $c) {
            $commit = $c.Trim()
            $dirty = [bool](git -C $Root status --porcelain 2>$null)
        }
    }
    [pscustomobject]@{ Commit = $commit; Dirty = $dirty }
}

function Write-Stamp($Number, $Commit, $Dirty) {
    <# يولّد ملف الختم الذي تقرؤه version_info.py في النسخة المبنيّة، ويعيد البصمة المختومة. #>
    $fp = if ($Dirty) { "$Commit-dirty" } else { $Commit }
    $built = (Get-Date).ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ssZ')
    $body = "# مولَّد بـ build.ps1، لا يُعدَّل ولا يُودَع.`nVERSION = `"$Number`"`nCOMMIT = `"$fp`"`nBUILT_AT = `"$built`"`n"
    [IO.File]::WriteAllText($StampFile, $body, $Utf8)
    $fp
}

# --- رفع الرقم (عند الإصدار فقط) ---
if ($Bump) {
    $git = Get-GitState
    $others = $null
    if ($git.Commit -ne 'nogit') {
        $others = git -C $Root status --porcelain | Where-Object { $_ -notmatch 'version\.json$' }
    }
    if ($others) { throw 'الشجرة غير نظيفة: أودِع تعديلاتك قبل بناء إصدار.' }
    Step-Version $Bump
}

# --- الختم ---
$v = Read-Version
$Number = '{0}.{1}.{2}' -f $v.major, $v.minor, $v.patch
$git = Get-GitState
$Fingerprint = Write-Stamp $Number $git.Commit $git.Dirty

# اسم الناتج: الإصدار بلا بصمة، والاختبار بالبصمة
$OutName = if ($Bump) { "$AppName-Setup-$Number" } else { "$AppName-Setup-$Number-$Fingerprint" }
Write-Host "الإصدار $Number · $Fingerprint -> $OutName"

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
      StringStruct('ProductVersion', '$Number+$Fingerprint'),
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

# ===== موضع أمر PyInstaller (يُكمَل لاحقًا) =====
# استعمل: --version-file $VersionRc ، واسم الناتج $OutName
# وضمّن الافتراضيات المدمجة بدل المتتبَّعة: --add-data "$PackagedDefaults;refine_image"
# (واستبعد src\refine_image\defaults.json من البيانات كي لا يتعارض الهدفان)
# ================================================
