# Run with Windows PowerShell 5.1 (Windows.Data.Pdf).
param(
    [Parameter(Mandatory)][string]$Pdf,
    [Parameter(Mandatory)][string]$OutputDir,
    [int]$First = 1,
    [int]$Last = 0
)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
[Windows.Storage.StorageFile,Windows.Storage,ContentType=WindowsRuntime] > $null
[Windows.Data.Pdf.PdfDocument,Windows.Data.Pdf,ContentType=WindowsRuntime] > $null
[Windows.Graphics.Imaging.BitmapEncoder,Windows.Graphics.Imaging,ContentType=WindowsRuntime] > $null
$methods = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1
}
$operation = $methods | Where-Object { $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' }
$action = $methods | Where-Object { $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncAction' }
function Await-Result($op, $type) {
    $operation.MakeGenericMethod($type).Invoke($null, @($op)).GetAwaiter().GetResult()
}
$file = Await-Result ([Windows.Storage.StorageFile]::GetFileFromPathAsync((Get-Item -LiteralPath $Pdf).FullName)) ([Windows.Storage.StorageFile])
$document = Await-Result ([Windows.Data.Pdf.PdfDocument]::LoadFromFileAsync($file)) ([Windows.Data.Pdf.PdfDocument])
if (!$Last) { $Last = $document.PageCount }
if ($First -lt 1 -or $Last -gt $document.PageCount -or $First -gt $Last) { throw 'Invalid PDF page range' }
$dir = New-Item -ItemType Directory -Force -Path $OutputDir
$options = New-Object Windows.Data.Pdf.PdfPageRenderOptions
$options.BitmapEncoderId = [Windows.Graphics.Imaging.BitmapEncoder]::JpegEncoderId
$options.DestinationWidth = 2200
foreach ($n in $First..$Last) {
    $path = Join-Path $dir.FullName ('p{0:000}.jpg' -f $n)
    $page = $document.GetPage($n - 1)
    $stream = [IO.File]::Open($path, 'CreateNew', 'Write')
    try {
        $render = $page.RenderToStreamAsync([IO.WindowsRuntimeStreamExtensions]::AsRandomAccessStream($stream), $options)
        $action.Invoke($null, @($render)).Wait()
    } finally {
        $stream.Dispose()
        $page.Dispose()
    }
}
