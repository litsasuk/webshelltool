@echo off
chcp 65001 > nul
setlocal

echo === 进入项目目录 ===
cd /d "%~dp0"
if errorlevel 1 (
    echo [错误] 无法进入项目目录
    pause
    exit /b 1
)

if not exist "env\Scripts\python.exe" (
    echo [错误] 未找到虚拟环境 env\Scripts\python.exe
    echo        请先执行：python -m venv env 并安装 requirements.txt
    pause
    exit /b 1
)

"env\Scripts\python.exe" -m PyInstaller --version >nul 2>&1
if errorlevel 1 (
    echo [提示] 正在安装 PyInstaller...
    "env\Scripts\python.exe" -m pip install pyinstaller
    if errorlevel 1 (
        echo [错误] PyInstaller 安装失败
        pause
        exit /b 1
    )
)

echo === 清理构建缓存 ===
if exist "build" rmdir /s /q "build"

echo === 打包 WebShellManager.exe ===
"env\Scripts\python.exe" -m PyInstaller ^
    --noconfirm --clean --onefile --windowed ^
    --name WebShellManager ^
    --icon "%CD%\resources\app.ico" ^
    --distpath "%CD%\release" ^
    --workpath "%CD%\build\pyinstaller" ^
    --specpath "%CD%\build" ^
    --add-data "%CD%\resources\templates;resources\templates" ^
    "%CD%\main.py"
if errorlevel 1 (
    echo [错误] 打包失败
    pause
    exit /b 1
)

echo === 复制 Payload / 加密模板 ===
if exist "release\resources\templates" rmdir /s /q "release\resources\templates"
xcopy "resources\templates" "release\resources\templates" /E /I /Y >nul
if errorlevel 1 (
    echo [错误] 复制模板失败
    pause
    exit /b 1
)

echo.
echo ===== 打包完成 =====
echo 可执行文件：%CD%\release\WebShellManager.exe
echo 模板目录：  %CD%\release\resources\templates
echo 首次运行会在 exe 同目录创建 var 与 resources\templates。
endlocal
