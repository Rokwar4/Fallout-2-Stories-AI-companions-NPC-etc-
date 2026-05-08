@echo off
REM === Sfall SSL Compiler Script ===
REM Usage: compile_ssl.bat [script.ssl]
REM If no script specified, compiles gl_highlighting.ssl and gl_highlighting_ed.ssl

set SCRIPT_DIR=%~dp0
cd /d "%SCRIPT_DIR%"

REM Look for compile.exe in common locations
set COMPILER=
if exist "ScriptEditor\resources\compile.exe" set COMPILER=ScriptEditor\resources\compile.exe
if exist "Build\compile.exe" set COMPILER=Build\compile.exe
if exist "sslc_src\Release\compile.exe" set COMPILER=sslc_src\Release\compile.exe
if exist "sslc_src\Debug\sslc.exe" set COMPILER=sslc_src\Debug\sslc.exe
if exist "compile.exe" set COMPILER=compile.exe

if "%COMPILER%"=="" (
    echo ERROR: compile.exe not found!
    echo.
    echo To get compile.exe:
    echo 1. Download modderspack from: https://sourceforge.net/projects/sfall/files/Modders%%20pack/
    echo 2. Extract modderspack_4.4.9.7z and copy compile.exe to this folder
    echo    OR to Build\ folder next to this repo
    echo.
    echo Alternatively, build from source: open sslc_src\sslc.vcxproj in Visual Studio
    pause
    exit /b 1
)

echo Using compiler: %COMPILER%
echo.

REM -s = short-circuit evaluation (required for gl_highlighting)
REM -p = run preprocessor (required for #include and macros like BLOCKING_TYPE_SHOOT)
REM -I = include path for headers
set SSLCOPTS=-s -q -p -I"%SCRIPT_DIR%scripting_docs\headers" -I"%SCRIPT_DIR%mods"

if "%~1"=="" (
    cd /d "%SCRIPT_DIR%mods"
    echo Compiling gl_highlighting.ssl...
    "%SCRIPT_DIR%%COMPILER%" %SSLCOPTS% gl_highlighting.ssl -o gl_highlighting.int
    if errorlevel 1 goto :error
    
    if exist "gl_highlighting_ed.ssl" (
        echo Compiling gl_highlighting_ed.ssl...
        "%SCRIPT_DIR%%COMPILER%" %SSLCOPTS% gl_highlighting_ed.ssl -o gl_highlighting_ed.int
        if errorlevel 1 goto :error
    )
    echo.
    echo Done! Output: mods\*.int
) else (
    pushd "%~dp1"
    echo Compiling %~nx1...
    "%SCRIPT_DIR%%COMPILER%" %SSLCOPTS% "%~nx1" -o "%~n1.int"
    if errorlevel 1 (popd & goto :error)
    REM Copy compiled .int next to the game: Fallout 2\mods.
    REM %~dp0 is expanded before the block is parsed.
    REM Expected layout: <Fallout 2>/Fallout 2 AI git/ next to <Fallout 2>/mods
    powershell -NoProfile -Command "Copy-Item '%~dp1%~n1.int' '%~dp0..\mods\%~n1.int' -Force"
    popd
    echo Done! Output: mods\%~n1.int and ..\mods\%~n1.int
)
goto :eof

:error
echo.
echo Compilation failed!
pause
exit /b 1
