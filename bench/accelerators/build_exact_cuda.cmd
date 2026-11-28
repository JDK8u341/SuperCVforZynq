@echo off
setlocal
if "%~1"=="" exit /b 2
set "binary=%~f1"
set "src=%~dp0exact_matched.cu"
pushd "%ProgramFiles(x86)%\Microsoft Visual Studio\Installer"
for /f "usebackq delims=" %%V in (`vswhere.exe -latest -products * -version "[17.0,18.0)" -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath`) do set "vsroot=%%V"
popd
if not defined vsroot exit /b 2
call "%vsroot%\VC\Auxiliary\Build\vcvars64.bat" >nul
if errorlevel 1 exit /b 2
pushd "%TEMP%"
"%CUDA_PATH%\bin\nvcc.exe" -O3 -std=c++17 -arch=sm_89 "%src%" -o "%binary%"
set "rc=%errorlevel%"
popd
exit /b %rc%
