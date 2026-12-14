@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo ================================================
echo   NoteDrop AI - Windows 一键部署脚本
echo ================================================

where python >nul 2>&1
if %errorlevel% neq 0 (
    echo [错误] 未检测到 Python，请先安装 Python 3.10+ 并勾选 Add to PATH。
    pause
    exit /b 1
)

python -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>&1
if %errorlevel% neq 0 (
    echo [错误] 检测到 Python 版本低于 3.10（或为微软商店空占位），请安装 Python 3.10+。
    pause
    exit /b 1
)

if not exist "%~dp0.venv\Scripts\python.exe" (
    echo [1/3] 正在创建独立虚拟环境 .venv ...
    python -m venv "%~dp0.venv"
    if %errorlevel% neq 0 (
        echo [错误] 创建虚拟环境失败。
        pause
        exit /b 1
    )
)

echo [2/3] 正在安装依赖包（PyQt6 / PyMuPDF / python-docx 等）...
"%~dp0.venv\Scripts\python.exe" -m pip install -r "%~dp0requirements.txt"
if %errorlevel% neq 0 (
    echo [提示] 官方源安装失败，正在尝试使用国内镜像源安装...
    "%~dp0.venv\Scripts\python.exe" -m pip install -i https://pypi.tuna.tsinghua.edu.cn/simple -r "%~dp0requirements.txt"
    if %errorlevel% neq 0 (
        echo [错误] 依赖安装失败，请检查网络连接或代理设置后重试。
        pause
        exit /b 1
    )
)

echo [3/3] 正在执行环境自检 (--doctor) ...
"%~dp0.venv\Scripts\python.exe" "%~dp0app.py" --doctor

echo.
echo ================================================
echo   部署完成！
echo   - 双击 start_silent.vbs 即可无黑框启动桌面小组件
echo   - 如需桌面快捷方式，请运行 create_desktop_shortcut.ps1
echo   - 如需开机自启，请运行 install_startup.ps1
echo ================================================
pause
