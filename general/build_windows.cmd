@echo off
setlocal
pushd "%~dp0"
clang -O3 -march=native -std=c11 -shared bitboard.c -o bitboard.dll
if errorlevel 1 exit /b %errorlevel%
clang++ -O3 -march=native -std=c++17 local_service.cpp -o life-local.exe
set "status=%errorlevel%"
popd
exit /b %status%
