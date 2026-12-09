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

where git >nul 2>&1
if errorlevel 1 (
    echo [错误] 未找到 git，请先安装 Git 并加入 PATH
    pause
    exit /b 1
)

echo === 初始化 Git ===
if not exist ".git" (
    git init -b main >nul 2>&1
    if errorlevel 1 (
        git init
        if errorlevel 1 (
            echo [错误] Git 初始化失败
            pause
            exit /b 1
        )
    )
)

echo === 配置远程仓库 ===
git remote get-url origin >nul 2>&1
if not errorlevel 1 goto remote_ready

set "REPO="
set /p "REPO=请输入 GitHub 仓库地址（例如 https://github.com/user/repo.git）: "
if not defined REPO (
    echo [错误] 仓库地址不能为空
    pause
    exit /b 1
)
git remote add origin "%REPO%"
if errorlevel 1 (
    echo [错误] 添加远程仓库失败
    pause
    exit /b 1
)
goto remote_ready

:remote_ready
for /f "delims=" %%u in ('git remote get-url origin') do echo 远程仓库：%%u

echo === 添加文件 ===
git add -A
if errorlevel 1 (
    echo [错误] git add 失败
    pause
    exit /b 1
)

echo === 提交 ===
git commit -m "update"
if errorlevel 1 (
    echo [提示] 提交失败或无文件变更，继续推送...
    echo        若提示缺少用户信息，请先执行：
    echo        git config --global user.name "你的名字"
    echo        git config --global user.email "你的邮箱"
)

set "FORCE="
if /i "%~1"=="force" set "FORCE=--force"

echo === 推送到 GitHub ===
git push %FORCE% -u origin HEAD:main
if errorlevel 1 (
    echo [错误] 推送到 GitHub 失败
    echo [提示] 若远端已有不同历史，可运行 update.bat force 强制覆盖，
    echo        或先执行 git pull --rebase 合并远端提交
    pause
    exit /b 1
)

echo.
echo ===== 推送完成 =====
endlocal
