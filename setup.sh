#!/usr/bin/env bash
set -euo pipefail

APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$APP_DIR"

echo "================================================"
echo "  NoteDrop AI - macOS / Linux 一键部署脚本"
echo "================================================"

PYTHON_BIN="${PYTHON_BIN:-python3}"
if ! command -v "$PYTHON_BIN" >/dev/null 2>&1; then
  echo "[错误] 未找到 python3，请先安装 Python 3.10+。"
  exit 1
fi

if [ ! -d ".venv" ]; then
  echo "[1/3] 创建虚拟环境 .venv ..."
  "$PYTHON_BIN" -m venv .venv
fi

echo "[2/3] 安装依赖包..."
.venv/bin/python -m pip install -r requirements.txt

echo "[3/3] 执行环境自检..."
.venv/bin/python app.py --doctor

echo ""
echo "部署完成！运行以下命令启动桌面小组件："
echo "  ./.venv/bin/python app.py"
