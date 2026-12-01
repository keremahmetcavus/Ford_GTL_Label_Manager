# Ford GTL Label Manager – taşınabilir derleme: dist\Ford_GTL_Label_Manager\ klasörü ve dist\Ford_GTL_Label_Manager_portable.zip
# Klasördeki data\ (kullanıcı verisi) derleme sırasında korunur; zip'e veri konmaz (temiz kurulum).
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$out = "dist\Ford_GTL_Label_Manager"
$keep = Join-Path $env:TEMP ("gtl_data_keep_" + [guid]::NewGuid().ToString("N"))
if (Test-Path "$out\data") { Move-Item "$out\data" $keep }
try {
    python -m PyInstaller --noconfirm --clean --log-level WARN gtl_label_manager.spec
    if ($LASTEXITCODE -ne 0) { throw "PyInstaller başarısız" }
    $zip = "dist\Ford_GTL_Label_Manager_portable.zip"
    if (Test-Path $zip) { Remove-Item $zip }
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    [IO.Compression.ZipFile]::CreateFromDirectory((Resolve-Path $out).Path, (Join-Path (Resolve-Path "dist").Path "Ford_GTL_Label_Manager_portable.zip"),
        [IO.Compression.CompressionLevel]::Optimal, $true)
} finally {
    if (Test-Path $keep) {
        if (Test-Path "$out\data") { Remove-Item -Recurse -Force "$out\data" }
        New-Item -ItemType Directory -Force $out | Out-Null
        Move-Item $keep "$out\data"
    }
}
Write-Host "Hazır: $out\Ford_GTL_Label_Manager.exe  ve  $zip"
