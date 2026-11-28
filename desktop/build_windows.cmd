@echo off
setlocal
if /i "%~1"=="ryzen" goto mode_ok
if /i "%~1"=="cuda" goto mode_ok
echo Usage: %~nx0 ryzen^|cuda 1>&2
exit /b 2
:mode_ok
set "mode=%~1"
for %%I in ("%~dp0..") do set "root=%%~fI"
set "bin=%~dp0bin"
if not exist "%bin%" mkdir "%bin%"
if /i "%mode%"=="cuda" goto cuda
clang -O3 -march=native -std=c11 "%root%\exact\life_exact.c" -o "%bin%\life-exact.exe" || exit /b 1
clang++ -D_CRT_SECURE_NO_WARNINGS -O3 -march=native -std=c++17 -x c++ "%root%\bench\accelerators\exact_matched.cu" -o "%bin%\exact-ryzen.exe" || exit /b 1
clang -O3 -march=native -std=c11 -shared "%root%\cpu\life_cpu.c" -Wl,/export:life_cpu_scan,/export:life_cpu_scan_statorless,/export:life_cpu_engine -o "%bin%\life-cpu.dll" || exit /b 1
call "%root%\general\build_windows.cmd" || exit /b 1
if not defined LIFE_PYTHON set "LIFE_PYTHON=python.exe"
where python.exe >nul 2>&1
if errorlevel 1 if "%LIFE_PYTHON%"=="python.exe" if exist "%USERPROFILE%\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe" set "LIFE_PYTHON=%USERPROFILE%\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"
where clang.exe >nul || exit /b 1
for %%I in (clang.exe) do set "clang_dir=%%~dp$PATH:I"
if not exist "%clang_dir%libomp.dll" (
    echo LLVM with libomp is required to build the multicore precursor search. 1>&2
    exit /b 1
)
copy /y "%clang_dir%libomp.dll" "%bin%\libomp.dll" >nul || exit /b 1
"%LIFE_PYTHON%" "%root%\long_symmetric\d4\generate.py" "%bin%\orbit" || exit /b 1
:cuda
if /i "%mode%"=="ryzen" goto orbit
if not exist "%CUDA_PATH%\bin\nvcc.exe" (
    echo Set CUDA_PATH to the NVIDIA CUDA Toolkit directory. 1>&2
    exit /b 1
)
set "arch=%LIFE_CUDA_ARCH%"
if not defined arch set "arch=sm_89"
pushd "%ProgramFiles(x86)%\Microsoft Visual Studio\Installer"
for /f "usebackq delims=" %%I in (`vswhere.exe -latest -products * -version "[17.0,18.0)" -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath`) do set "vsroot=%%I"
popd
if not defined vsroot (
    echo Visual Studio 2022 C++ Build Tools were not found. 1>&2
    exit /b 1
)
call "%vsroot%\VC\Auxiliary\Build\vcvars64.bat" >nul || exit /b 1
pushd "%bin%"
"%CUDA_PATH%\bin\nvcc.exe" -O3 -std=c++17 -arch=%arch% "%root%\bench\accelerators\exact_matched.cu" -o exact-cuda.exe || goto failure
"%CUDA_PATH%\bin\nvcc.exe" -shared -O3 -std=c++17 -arch=%arch% "%root%\general\bench_cuda.cu" -o general-cuda.dll || goto failure
"%CUDA_PATH%\bin\nvcc.exe" -shared -O3 -std=c++17 -arch=%arch% "%root%\fpga_optimized\cuda_binding.cu" -o seed-cuda.dll || goto failure
popd
exit /b 0
:failure
popd
exit /b 1
:orbit
clang -O3 -march=native -std=c99 -fopenmp -I"%bin%\orbit" "%root%\long_symmetric\d4\model.c" -o "%bin%\precursor-ryzen.exe"
exit /b %errorlevel%
