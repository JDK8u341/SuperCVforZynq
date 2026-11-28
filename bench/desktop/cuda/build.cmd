@echo off
setlocal
if "%~1"=="" (
    echo Usage: build.cmd OUTPUT.exe
    exit /b 2
)
set "output=%~f1"
set "source=%~dp0search.cu"
pushd "%ProgramFiles(x86)%\Microsoft Visual Studio\Installer"
for /f "usebackq delims=" %%I in (`vswhere.exe -latest -products * -version "[17.0,18.0)" -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath`) do set "vsroot=%%I"
popd
if not defined vsroot exit /b 2
call "%vsroot%\VC\Auxiliary\Build\vcvars64.bat" >nul
if errorlevel 1 exit /b %errorlevel%
if not exist "%CUDA_PATH%\bin\nvcc.exe" exit /b 2
pushd "%TEMP%"
"%CUDA_PATH%\bin\nvcc.exe" -O3 -std=c++17 -arch=sm_89 -o "%output%" "%source%"
set "status=%errorlevel%"
popd
exit /b %status%
