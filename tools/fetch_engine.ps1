# ينزّل محرّك Real-ESRGAN ونماذجه من الإصدار الرسمي إلى vendor\realesrgan.
# البصمة مثبّتة هنا: إن تغيّر الملف على الخادم يفشل السكربت بدل تشغيل ملف مجهول.
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'

$Url = 'https://github.com/xinntao/Real-ESRGAN/releases/download/v0.2.5.0/realesrgan-ncnn-vulkan-20220424-windows.zip'
$Sha256 = 'ABC02804E17982A3BE33675E4D471E91EA374E65B70167ABC09E31ACB412802D'

$Root = Split-Path -Parent $PSScriptRoot
$Dest = Join-Path $Root 'vendor\realesrgan'
$Exe = Join-Path $Dest 'realesrgan-ncnn-vulkan.exe'

if (Test-Path -LiteralPath $Exe) {
    Write-Host "المحرّك موجود: $Exe"
    exit 0
}

$Tmp = Join-Path ([IO.Path]::GetTempPath()) ("refine_image_engine_" + [Guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $Tmp | Out-Null
try {
    $Zip = Join-Path $Tmp 'engine.zip'
    Invoke-WebRequest -Uri $Url -OutFile $Zip -UserAgent 'refine_image-build'
    $Actual = (Get-FileHash -LiteralPath $Zip -Algorithm SHA256).Hash
    if ($Actual -ne $Sha256) {
        throw "بصمة الملف المنزَّل لا تطابق المثبّتة. المتوقّع $Sha256 والفعلي $Actual"
    }
    Expand-Archive -LiteralPath $Zip -DestinationPath (Join-Path $Tmp 'x') -Force
    New-Item -ItemType Directory -Force -Path (Join-Path $Dest 'models') | Out-Null
    # نأخذ ما يلزم التشغيل فقط: الملف التنفيذي ومكتبته والنماذج، لا ملفات العرض.
    Copy-Item -LiteralPath (Join-Path $Tmp 'x\realesrgan-ncnn-vulkan.exe') -Destination $Dest
    Copy-Item -LiteralPath (Join-Path $Tmp 'x\vcomp140.dll') -Destination $Dest
    Copy-Item -Path (Join-Path $Tmp 'x\models\*') -Destination (Join-Path $Dest 'models')
    Write-Host "نُزّل المحرّك إلى $Dest"
}
finally {
    Remove-Item -LiteralPath $Tmp -Recurse -Force -ErrorAction SilentlyContinue
}
