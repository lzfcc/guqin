param([string]$Archive = "$PSScriptRoot\..\guqin-24437901-jianzipu13k_v1.0.zip")
$ErrorActionPreference = 'Stop'
if ((Get-FileHash -LiteralPath $Archive -Algorithm MD5).Hash -ne '7e5493fdbd3bb322465f4e67d1d49f58') { throw 'Unexpected Jianzipu-13k archive' }
$zip = [IO.Compression.ZipFile]::OpenRead($Archive)
function Read-Table($name) {
    $reader = [IO.StreamReader]::new($zip.GetEntry("jianzipu13k/$name.csv").Open())
    try { $reader.ReadToEnd() | ConvertFrom-Csv } finally { $reader.Dispose() }
}
try {
    $skip = @{}
    Read-Table 'splits/holdout_S10' | ForEach-Object { $skip[$_.index] = $true }
    $hashes = @{}
    Read-Table 'MANIFEST' | ForEach-Object { $hashes[$_.filename] = $_.sha256 }
    $rows = Read-Table 'metadata' | Where-Object { !$skip[$_.index] }
    $samples = foreach ($piece in 10..13) {
        $pool = $rows | Where-Object piece -eq $piece | Sort-Object { [int]$_.label_chars }, { [int]$_.index }
        $used = @{}
        foreach ($fraction in 0.05,0.25,0.50,0.75,0.95) {
            $offset = [int](($pool.Count - 1) * $fraction)
            while ($used[$pool[$offset].label]) { $offset = ($offset + 1) % $pool.Count }
            $row = $pool[$offset]
            $used[$row.label] = $true
            if ($row.filename -ne "twg-$($row.index).jpg") { throw 'Index mismatch' }
            $stream = $zip.GetEntry("jianzipu13k/glyphs/$($row.filename)").Open()
            $buffer = [IO.MemoryStream]::new()
            try { $stream.CopyTo($buffer)
                $bytes = $buffer.ToArray()
                $buffer.Position = 0
                if ((Get-FileHash -InputStream $buffer -Algorithm SHA256).Hash -ne $hashes[$row.filename]) { throw $row.filename }
                [ordered]@{ id=[int]$row.index; piece=$piece; page=$row.page; label=$row.label; jpeg=[Convert]::ToBase64String($bytes) }
            } finally { $stream.Dispose(); $buffer.Dispose() }
        }
    }
    if ($samples.Count -ne 20) { throw 'Missing samples' }
    $json = ConvertTo-Json -InputObject $samples -Compress -EscapeHandling EscapeHtml
    [IO.File]::WriteAllText((Join-Path $PSScriptRoot '../data/samples/samples.js'), "const samples = $json;`n")
    $samples | ForEach-Object { "S$($_.piece) #$($_.id) $($_.label)" }
} finally { $zip.Dispose() }