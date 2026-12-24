$ErrorActionPreference = 'Stop'
$source = 'https://d2ufls9ug2ki79.cloudfront.net/uploaded/1797832421911-twiggy_genie_v1.zip'
$destination = Join-Path $PSScriptRoot 'data/twiggy_genie_v1'
$manifest = Get-Content (Join-Path $PSScriptRoot 'dataset-sha256.json') -Raw | ConvertFrom-Json
$response = Invoke-WebRequest -Uri $source -UseBasicParsing -TimeoutSec 60
$archive = [System.IO.Compression.ZipArchive]::new([IO.MemoryStream]::new($response.Content))
try {
    foreach ($file in $manifest.PSObject.Properties) {
        $entry = $archive.GetEntry("twiggy_genie_v1/$($file.Name)")
        if (!$entry) { throw "Dataset is missing $($file.Name)" }
        $stream = $entry.Open()
        try {
            $hash = (Get-FileHash -InputStream $stream -Algorithm SHA256).Hash
            if ($hash -ne $file.Value) { throw "Unexpected data for $($file.Name)" }
        } finally {
            $stream.Dispose()
        }
        $path = Join-Path $destination $file.Name
        if ((Test-Path -LiteralPath $path) -and (Get-FileHash -LiteralPath $path).Hash -ne $hash) {
            throw "Local changes in $path. Back up the file before restoring."
        }
    }
    [IO.Directory]::CreateDirectory($destination) | Out-Null
    foreach ($file in $manifest.PSObject.Properties) {
        $path = Join-Path $destination $file.Name
        if (!(Test-Path -LiteralPath $path)) {
            $entry = $archive.GetEntry("twiggy_genie_v1/$($file.Name)")
            [IO.Compression.ZipFileExtensions]::ExtractToFile($entry, $path, $false)
        }
    }
    Write-Output "Verified dataset at $destination"
} finally {
    $archive.Dispose()
}
