$ErrorActionPreference = "Stop"
$env:VULKAN_VERSION = "1.4.357.0"

$url = "https://sdk.lunarg.com/sdk/download/$env:VULKAN_VERSION/windows/vulkansdk-windows-X64-$env:VULKAN_VERSION.exe"
$file = "$env:RUNNER_TEMP\VulkanSDK.exe"
curl.exe --fail --location --retry 3 $url -o $file
if ((Get-FileHash $file).Hash -ne '81f474711e9042f4cd22b31b2f7a8870db2e428b21586fb43dd80150be97310d') {
  throw 'Vulkan SDK checksum mismatch'
}
$install = Start-Process $file -ArgumentList '--accept-licenses --default-answer --confirm-command install' -Wait -PassThru
if ($install.ExitCode -ne 0) { throw "Vulkan SDK installation failed ($($install.ExitCode))" }
"VULKAN_SDK=C:\VulkanSDK\$env:VULKAN_VERSION" >> $env:GITHUB_ENV
"C:\VulkanSDK\$env:VULKAN_VERSION\Bin" >> $env:GITHUB_PATH
