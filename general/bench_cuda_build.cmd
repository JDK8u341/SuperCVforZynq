@echo off
setlocal
if "%~1"=="" exit /b 2
set "output=%~f1"
set "service_output=%~f2"
set "import_lib=%~dpn1.lib"
set "source=%~dp0bench_cuda.cu"
set "service_source=%~dp0local_service.cpp"
pushd "%ProgramFiles(x86)%\Microsoft Visual Studio\Installer"
for /f "usebackq delims=" %%I in (`vswhere.exe -latest -products * -version "[17.0,18.0)" -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath`) do set "vsroot=%%I"
popd
if not defined vsroot exit /b 2
call "%vsroot%\VC\Auxiliary\Build\vcvars64.bat" >nul
if errorlevel 1 exit /b %errorlevel%
pushd "%TEMP%"
"%CUDA_PATH%\bin\nvcc.exe" -shared -O3 -std=c++17 -arch=sm_89 -o "%output%" "%source%"
set "status=%errorlevel%"
if not "%status%"=="0" goto done
if not defined service_output goto done
clang++ -O3 -march=native -std=c++17 -DSERVICE_CUDA "%service_source%" "%import_lib%" -o "%service_output%"
set "status=%errorlevel%"
:done
popd
exit /b %status%
