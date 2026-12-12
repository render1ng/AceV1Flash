# Generate one song on native Windows with the vLLM language model and the
# PyTorch DiT and audio decoder.
#
#   .\src\tools\generate.ps1 -Weights D:\weights -Caption "Instrumental piano trio" -Duration 30 -Seed 19
#   .\src\tools\generate.ps1 -Weights D:\weights -Target D:\weights\lm-int8 -LowVram -Caption "..." -Lyrics "..."
#
# -Weights is the release weight directory with lm\, dit\ and decoder\.
# -Target  is the language model checkpoint (default: <Weights>\lm). Point it at the
#          output of tools\quantize_lm.py to run INT4 or INT8.
# -Drafter is an optional DSpark drafter checkpoint for the vLLM worker. It needs a KV cache
#          of at least 0.74 GiB, so the default becomes 1 GiB when a drafter is given.
# -Python  is the interpreter with vLLM, PyTorch, NumPy and SciPy (default: python on PATH).
# -LowVram sets ACEMUSIC_LOW_VRAM=1 for GPUs where the three models do not fit together.
# -Staged  stops the language model after the last music token and only then starts the
#          audio models, for GPUs that cannot hold both workers at once.
# -HalfDecoder sets ACEMUSIC_DECODER_HALF=1: the audio decoder runs in float16, about
#          2.5 times faster and not sample-identical to float32.
# -SplitVocab sets ACEMUSIC_SPLIT_VOCAB=1: the text rows of the language model's
#          embedding leave the GPU while music tokens are generated (about 1 GiB).
#
# Each run writes <Out>\<session>\music.wav, audio.f32, events.jsonl and logs\.
param(
    [Parameter(Mandatory = $true)][string]$Weights,
    [string]$Target = "",
    [string]$Drafter = "",
    [string]$Python = "python",
    [string]$Caption = "Instrumental piano trio",
    [string]$Lyrics = "",
    [double]$Duration = 0,
    [int]$Seed = -1,
    [switch]$Abc,
    [switch]$WholeSong,
    [switch]$LowVram,
    [switch]$Staged,
    [switch]$HalfDecoder,
    [switch]$SplitVocab,
    [long]$KvCacheBytes = 512MB,
    [double]$GpuMemoryUtilization = 0.3,
    [string]$Out = "runs"
)
$ErrorActionPreference = "Stop"
$repository = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)

# The generator runs from the repository root, so make every path absolute first.
$Weights = (Resolve-Path $Weights).Path
$Target = if ($Target) { (Resolve-Path $Target).Path } else { Join-Path $Weights "lm" }
if (-not (Test-Path (Join-Path $Target "model.safetensors"))) { throw "Language model not found: $Target" }
if ($Drafter) {
    $Drafter = (Resolve-Path $Drafter).Path
    if (-not $PSBoundParameters.ContainsKey("KvCacheBytes")) { $KvCacheBytes = 1GB }
}
if (Test-Path $Python) { $Python = (Resolve-Path $Python).Path }
$Out = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Out)

# UTF-8 JSON pipes between the coordinator and its workers; Windows builds of vLLM have no FlashInfer.
# The settings below apply to this run only; the caller's environment is restored afterwards,
# so a later run in the same terminal does not inherit -LowVram, -HalfDecoder or -SplitVocab.
$settings = @{ PYTHONUTF8 = "1"; VLLM_USE_FLASHINFER_SAMPLER = "0" }
if ($LowVram) { $settings.ACEMUSIC_LOW_VRAM = "1" }
if ($HalfDecoder) { $settings.ACEMUSIC_DECODER_HALF = "1" }
if ($SplitVocab) { $settings.ACEMUSIC_SPLIT_VOCAB = "1" }
$previous = @{}
foreach ($name in $settings.Keys) {
    $previous[$name] = [Environment]::GetEnvironmentVariable($name)
    [Environment]::SetEnvironmentVariable($name, $settings[$name])
}

$arguments = @(
    "-m", "acemusic.generate", "--backend", "pytorch", "--lm-backend", "vllm",
    "--target", $Target, "--dit", (Join-Path $Weights "dit"),
    "--decoder", (Join-Path $Weights "decoder"),
    "--ar-python", $Python, "--audio-python", $Python,
    "--kv-cache-memory-bytes", $KvCacheBytes, "--gpu-memory-utilization", $GpuMemoryUtilization,
    "--caption", $Caption, "--out", $Out
)
# Windows PowerShell 5 drops empty-string arguments, so pass lyrics only when there are some.
if ($Lyrics) { $arguments += @("--lyrics", $Lyrics) }
if ($Drafter) { $arguments += @("--drafter", $Drafter) }
if ($Duration -gt 0) { $arguments += @("--duration", $Duration) }
if ($Seed -ge 0) { $arguments += @("--seed", $Seed) }
if ($Abc) { $arguments += "--abc" }
if ($WholeSong) { $arguments += "--whole-song" }
if ($Staged) { $arguments += "--staged" }

Push-Location $repository
try { & $Python @arguments } finally {
    Pop-Location
    foreach ($name in $previous.Keys) { [Environment]::SetEnvironmentVariable($name, $previous[$name]) }
}
exit $LASTEXITCODE
