@echo off
setlocal
if "%~2"=="" (
  echo Usage: build_winx64.cmd LIFEALG_CHECKOUT OUTPUT_EXE 1>&2
  exit /b 2
)
set "source_dir=%~f1"
set "output_exe=%~f2"
set "expected_commit=4ab7a8a154a81c6eeaee586a543aef8c8eefb20a"
set "commit="
for /f "delims=" %%G in ('git -C "%source_dir%" rev-parse HEAD') do set "commit=%%G"
if not "%commit%"=="%expected_commit%" (
  echo Expected lifealg commit %expected_commit% 1>&2
  exit /b 2
)
git -C "%source_dir%" diff --quiet HEAD -- avx23.cpp lifealgo.h util.h
if errorlevel 1 exit /b 2
if not defined CXX set "CXX=clang++.exe"
if not "%VSCMD_ARG_TGT_ARCH%"=="x64" (
  set "vs_root="
  for /f "usebackq delims=" %%V in (`"%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe" -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath`) do (
    call "%%V\VC\Auxiliary\Build\vcvars64.bat" >nul
    if errorlevel 1 exit /b 2
    set "vs_root=%%V"
  )
  if not defined vs_root exit /b 2
)
"%CXX%" --target=x86_64-pc-windows-msvc -std=c++17 -O3 -march=native -fno-strict-aliasing -I"%source_dir%" "%~dp0scan.cpp" -o "%output_exe%"
exit /b %errorlevel%
