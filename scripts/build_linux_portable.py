# -*- coding: utf-8 -*-
"""构建「Linux x86_64 免安装绿色包」：自带 Python 运行时、离线依赖、全中文一键脚本。

在开发机执行（开发机需联网，客户机全程离线、无需 Python/MySQL/Docker）：

    venv\\Scripts\\python.exe scripts\\build_linux_portable.py
    venv\\Scripts\\python.exe scripts\\build_linux_portable.py --output D:\\交付\\factory-linux.tar.gz
    venv\\Scripts\\python.exe scripts\\build_linux_portable.py --skip-runtime   # 调试用

产物 dist/factory-mgmt-linux-portable-v1.1.0.tar.gz，在目标 Linux 服务器：

    mkdir factory && cd factory
    tar -xzf ../factory-mgmt-linux-portable-v1.1.0.tar.gz
    bash 一键启动.sh

运行时采用 python-build-standalone 的 CPython 3.10.11（glibc 2.17+，x86_64），
依赖 wheel 在构建机下载为 manylinux2014/cp310 版本后离线装入包内 site-packages。
业务代码编译为 .pyc（与 Windows 绿色包同一版本口径），包内不含业务源码。
"""
import argparse
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request

try:
    from . import build_portable
except ImportError:  # 直接执行脚本时 scripts/ 在 sys.path[0]
    import build_portable

PROJECT_ROOT = build_portable.PROJECT_ROOT
DIST_DIR = build_portable.DIST_DIR
LOG_DIR = build_portable.LOG_DIR
DEFAULT_VERSION = 'v1.1.0'
RUNTIME_VERSION = '3.10.11'
RUNTIME_ARCHIVE = 'cpython-3.10.11+20230507-x86_64-unknown-linux-gnu-install_only.tar.gz'
RUNTIME_URLS = (
    'https://github.com/indygreg/python-build-standalone/releases/download/20230507/'
    + RUNTIME_ARCHIVE,
    'https://github.com/astral-sh/python-build-standalone/releases/download/20230507/'
    + RUNTIME_ARCHIVE,
    'https://ghproxy.net/https://github.com/astral-sh/python-build-standalone/releases/'
    'download/20230507/' + RUNTIME_ARCHIVE,
)
CACHE_DIR = os.path.join(DIST_DIR, 'cache')
PLATFORM_ARGS = ('--platform', 'manylinux2014_x86_64', '--python-version', '310',
                 '--implementation', 'cp', '--abi', 'cp310', '--only-binary=:all:')
SKIP_DIR_NAMES = build_portable.SKIP_DIR_NAMES

ONE_CLICK_SH = """#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
PY="./runtime/bin/python3.10"
if [ ! -x "$PY" ]; then PY="./runtime/bin/python3"; fi
if [ ! -x "$PY" ]; then
  echo "错误：包内 Python 运行时缺失，请重新解压完整交付包。"
  exit 1
fi
if [ ! -f ".env" ]; then
  echo "首次运行：正在生成默认配置（SQLite 零配置）……"
  "$PY" deploy_menu.pyc --ensure-env
fi
if [ ! -f ".initialized" ]; then
  echo "首次运行：正在初始化数据库与系统数据，请稍候……"
  "$PY" deploy_menu.pyc --init
  echo "初始化完成。" > .initialized
fi
echo "服务即将启动；访问地址见下方提示，按 Ctrl+C 或 bash 停止服务.sh 停止服务。"
mkdir -p "部署日志"
echo $$ > "部署日志/服务.pid"
exec "$PY" start_server.pyc
"""

DEPLOY_SH = """#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
PY="./runtime/bin/python3.10"
if [ ! -x "$PY" ]; then PY="./runtime/bin/python3"; fi
exec "$PY" deploy_menu.pyc
"""

STOP_SH = """#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
PY="./runtime/bin/python3.10"
if [ ! -x "$PY" ]; then PY="./runtime/bin/python3"; fi
exec "$PY" deploy_menu.pyc --stop
"""

LINUX_GUIDE = """工厂管理系统 · Linux 服务器一键绿色包 使用说明
================================================

一、适用环境
1. Linux x86_64（CentOS 7+/Ubuntu 18.04+/银河麒麟 V10 等同架构发行版）。
2. glibc 2.17 及以上；不需要安装 Python、pip、MySQL、Docker，也不需要联网。
3. 包内自带 CPython 3.10.11、全部依赖、SQLite 数据库引擎与全中文部署助手。

二、启动（一条命令）
1. 上传 tar.gz 到服务器任意目录，例如 /opt/factory。
2. 执行：
     mkdir -p /opt/factory && cd /opt/factory
     tar -xzf factory-mgmt-linux-portable-v1.1.0.tar.gz
     bash 一键启动.sh
3. 首次启动自动生成 .env（随机密钥、不自动开浏览器、不写任何 DB_*），
   自动建立 SQLite 数据库 factory_mgmt.db 并初始化系统管理数据。
4. 终端会打印访问地址：本机 http://127.0.0.1:5000，
   局域网 http://<服务器IP>:5000。默认管理员 admin / admin123，首登请改密。
5. 停止服务：在当前终端按 Ctrl+C；若用部署助手后台启动，执行 bash 停止服务.sh。

三、部署助手（高级操作）
执行 bash 部署助手.sh 打开全中文菜单：
  1 查看运行环境   2 依赖自检      3 配置数据库（SQLite/外部 MySQL）
  4 初始化数据     5 查看机器码    6 导入许可文件
  7 启动服务       8 停止服务      0 退出
许可流程：菜单 5 获取 16 位机器码 → 发给实施方签发许可 → 菜单 6 导入。
默认 LICENSE_ENFORCE=0 演示模式；设为 1 后许可无效/到期时系统只读，不丢数据。

四、常用配置（.env）
  SERVER_PORT=5000          修改监听端口
  SERVER_HOST=0.0.0.0       0.0.0.0 允许局域网访问，127.0.0.1 仅本机
  SERVER_THREADS=32         Waitress 工作线程数
  OPEN_BROWSER=0            服务器建议保持 0
  DB_ENGINE=sqlite          默认零配置；改 mysql 需填写 DB_HOST/DB_PORT/DB_USER/DB_PASSWORD/DB_NAME
修改配置后需重启服务。数据文件 factory_mgmt.db 位于部署目录，备份时直接复制该文件即可。

五、升级与回滚
1. 升级前先停止服务，备份 factory_mgmt.db 与 data/ 目录。
2. 解压新版 tar.gz 覆盖旧目录（保留 .env、factory_mgmt.db、data/）。
3. 再次执行 bash 一键启动.sh；若数据库结构需变更，菜单 4 会按迁移链升级。
4. 回滚时恢复备份的 .env 与 factory_mgmt.db，再用旧版包启动。

六、常见问题
1. 提示「Permission denied」：先执行 chmod +x *.sh，再用 bash 一键启动.sh 启动。
2. 端口被占用：编辑 .env 修改 SERVER_PORT，或执行 bash 停止服务.sh。
3. 需要开机自启：可创建 systemd 服务，ExecStart 填
   /opt/factory/runtime/bin/python3.10 /opt/factory/start_server.pyc，
   WorkingDirectory=/opt/factory。
4. 业务字节码只匹配包内 Python 3.10，请勿换成系统 Python 执行。
5. 异常原始输出写入「部署日志/部署日志.txt」，屏幕只显示中文原因。
"""


def _log(message: str) -> None:
    """同步写入构建日志并打印中文进度。"""
    build_portable._log_build(message)


def _download_runtime(destination: str, refresh: bool) -> str:
    """下载（或复用缓存）Linux 独立 Python 运行时压缩包，支持断点续传。"""
    os.makedirs(CACHE_DIR, exist_ok=True)
    cache = os.path.join(CACHE_DIR, RUNTIME_ARCHIVE)
    if (not refresh and os.path.isfile(cache)
            and os.path.getsize(cache) > 10 * 1024 * 1024):
        _log('复用已缓存的 Linux Python 运行时：%s' % cache)
        return cache
    part = cache + '.part'
    if refresh and os.path.exists(part):
        os.remove(part)
    errors = []
    for url in RUNTIME_URLS:
        try:
            resume_from = os.path.getsize(part) if os.path.isfile(part) else 0
            headers = {'User-Agent': 'Mozilla/5.0 FactoryLinuxBuilder/1.0'}
            if resume_from:
                headers['Range'] = 'bytes=%d-' % resume_from
            request = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(request, timeout=300) as response:
                append = response.status == 206 and resume_from > 0
                mode = 'ab' if append else 'wb'
                _log('正在下载 Linux Python 运行时（%s，断点 %d 字节）……'
                     % ('续传' if append else '完整下载', resume_from if append else 0))
                with open(part, mode) as handle:
                    while True:
                        chunk = response.read(1024 * 1024)
                        if not chunk:
                            break
                        handle.write(chunk)
            with tarfile.open(part, 'r:gz') as bundle:
                bundle.getmembers()  # 确认压缩包完整可解
            os.replace(part, cache)
            _log('Linux Python 运行时下载完成，大小 %d 字节。' % os.path.getsize(cache))
            return cache
        except Exception as exc:
            errors.append('%s：%s' % (url, exc))
            continue
    raise RuntimeError('下载 Linux Python 运行时失败。已尝试：%s'
                       % '；'.join(errors))


def _prepare_runtime(staging: str, refresh: bool) -> int:
    """解压运行时、离线安装依赖，返回 wheel 数量。"""
    archive = _download_runtime(staging, refresh)
    temp_dir = tempfile.mkdtemp(prefix='factory-linux-runtime-', dir=DIST_DIR)
    try:
        with tarfile.open(archive, 'r:gz') as bundle:
            bundle.extractall(temp_dir)
        candidates = [os.path.join(temp_dir, name)
                      for name in os.listdir(temp_dir)
                      if os.path.isdir(os.path.join(temp_dir, name))]
        source = None
        for candidate in candidates:
            if (os.path.isfile(os.path.join(candidate, 'bin', 'python3.10'))
                    or os.path.isfile(os.path.join(candidate, 'bin', 'python3'))):
                source = candidate
                break
        if source is None:
            raise RuntimeError('下载的 Linux Python 运行时结构不符合预期，请重新构建。')
        runtime_dir = os.path.join(staging, 'runtime')
        shutil.move(source, runtime_dir)
        python_name = ('python3.10' if os.path.isfile(
            os.path.join(runtime_dir, 'bin', 'python3.10')) else 'python3')
        executable = os.path.join(runtime_dir, 'bin', python_name)
        if not os.access(executable, os.X_OK):
            os.chmod(executable, 0o755)

        wheels_dir = os.path.join(staging, 'wheels')
        os.makedirs(wheels_dir, exist_ok=True)
        requirements = os.path.join(PROJECT_ROOT, 'requirements.txt')
        # python-docx 0.8.11 只有源码包；先在构建机编成通用 wheel，再参与离线下载。
        _run_tool([sys.executable, '-m', 'pip', 'wheel', 'python-docx==0.8.11',
                   '--no-deps', '--wheel-dir', wheels_dir],
                  '编译 python-docx 离线 wheel', staging)
        _run_tool([sys.executable, '-m', 'pip', 'download', '-r', requirements,
                   '-d', wheels_dir, *PLATFORM_ARGS, '--find-links', wheels_dir],
                  '下载 manylinux2014/cp310 离线依赖', staging)
        site_packages = os.path.join(runtime_dir, 'lib', 'python3.10',
                                     'site-packages')
        os.makedirs(site_packages, exist_ok=True)
        _run_tool([sys.executable, '-m', 'pip', 'install', '--no-index',
                   '--find-links', wheels_dir, '--target', site_packages,
                   '-r', requirements, *PLATFORM_ARGS],
                  '把依赖离线装入包内运行时', staging)
        required = ('flask', 'waitress', 'sqlalchemy', 'alembic', 'docx',
                    'openpyxl', 'xlrd', 'segno', 'barcode', 'pymysql')
        missing = [name for name in required
                   if not os.path.exists(os.path.join(site_packages, name))]
        if missing:
            raise RuntimeError('包内依赖不完整，缺少：%s' % ', '.join(missing))
        return sum(1 for name in os.listdir(wheels_dir)
                   if name.lower().endswith(('.whl', '.tar.gz', '.zip')))
    finally:
        build_portable._cleanup_quietly(temp_dir)


def _run_tool(argv: list, description: str, cwd: str) -> None:
    """执行构建命令；原始输出只写日志，失败给中文提示。"""
    print('正在%s，请稍候……' % description, flush=True)
    result = subprocess.run(
        argv, cwd=cwd, capture_output=True, text=True,
        encoding='utf-8', errors='replace', timeout=900)
    _log('===== %s =====\n命令：%s\n返回码：%s\n%s\n%s' % (
        description, ' '.join(str(part) for part in argv), result.returncode,
        result.stdout or '', result.stderr or ''))
    if result.returncode != 0:
        raise RuntimeError('%s失败，详细输出见 %s。'
                           % (description, os.path.join(LOG_DIR, '构建日志.txt')))


def _compile_python(explicit: str = None) -> str:
    """选用 3.10 解释器编译字节码（3.10 各补丁版本字节码兼容）。"""
    if explicit:
        candidate = explicit
    elif os.name == 'nt':
        candidate = os.path.join(PROJECT_ROOT, 'venv', 'Scripts', 'python.exe')
    else:
        candidate = os.path.join(PROJECT_ROOT, 'venv', 'bin', 'python')
    if not os.path.isfile(candidate):
        candidate = sys.executable
    version = build_portable._python_version(candidate)
    if not version.startswith('3.10.'):
        raise RuntimeError('编译 pyc 需要 Python 3.10，当前为 %s；可用 --python 指定。'
                           % version)
    return candidate


def _write_text(path: str, content: str, executable: bool = False) -> None:
    """以 UTF-8/LF 写入脚本，避免 Windows 换行导致 Linux 无法执行。"""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8', newline='\n') as handle:
        handle.write(content)
    if executable:
        os.chmod(path, 0o755)


def _make_archive(staging: str, output: str) -> list:
    """生成 tar.gz（保留 .sh 可执行位），返回包内文件清单。"""
    parent = os.path.dirname(output)
    if parent:
        os.makedirs(parent, exist_ok=True)
    if os.path.exists(output):
        os.remove(output)
    names = []
    with tarfile.open(output, 'w:gz', compresslevel=9) as archive:
        for root, dirs, files in os.walk(staging):
            dirs[:] = sorted(d for d in dirs if d not in SKIP_DIR_NAMES)
            for name in sorted(files):
                full = os.path.join(root, name)
                arcname = os.path.relpath(full, staging).replace(os.sep, '/')
                info = archive.gettarinfo(full, arcname)
                # Windows 文件系统没有可执行位：手工补齐 shell 脚本与运行时命令。
                if name.endswith('.sh') or arcname.startswith('runtime/bin/'):
                    info.mode = 0o755
                with open(full, 'rb') as handle:
                    archive.addfile(info, handle)
                names.append(arcname)
    return names


def build(output: str = None, skip_runtime: bool = False,
          python_exe: str = None, refresh_runtime: bool = False) -> dict:
    """构建 Linux 绿色包；skip_runtime 为离线调试模式，产物不可交付客户。"""
    os.makedirs(DIST_DIR, exist_ok=True)
    output = str(output or os.path.join(
        DIST_DIR, 'factory-mgmt-linux-portable-%s.tar.gz' % DEFAULT_VERSION))
    output = os.path.abspath(output)
    staging = tempfile.mkdtemp(prefix='factory-linux-portable-', dir=DIST_DIR)
    try:
        compiled = 0
        if skip_runtime:
            compile_py = _compile_python(python_exe)
            wheel_count = 0
            print('调试模式：跳过内置运行时与依赖下载；产物不可交付客户。', flush=True)
        else:
            wheel_count = _prepare_runtime(staging, refresh_runtime)
            compile_py = _compile_python(python_exe)

        version = build_portable._python_version(compile_py)
        compiled += build_portable._compile_tree(
            os.path.join(PROJECT_ROOT, 'app'), os.path.join(staging, 'app'), compile_py)
        compiled += build_portable._compile_tree(
            os.path.join(PROJECT_ROOT, 'scripts'), os.path.join(staging, 'scripts'),
            compile_py)
        for name in ('config.py', 'start_server.py'):
            build_portable._compile_one(
                os.path.join(PROJECT_ROOT, name),
                os.path.join(staging, name + 'c'), compile_py)
            compiled += 1
        build_portable._compile_one(
            os.path.join(PROJECT_ROOT, 'scripts', 'deploy_menu.py'),
            os.path.join(staging, 'deploy_menu.pyc'), compile_py)
        compiled += 1
        # Alembic 直接执行迁移源码，不能编译为 pyc。
        build_portable._compile_tree(
            os.path.join(PROJECT_ROOT, 'migrations'),
            os.path.join(staging, 'migrations'), compile_py,
            compile_py=False, copy_non_py=True)

        for name in ('requirements.txt', '.env.example'):
            build_portable._copy_file(name, staging)
        _write_text(os.path.join(staging, '使用说明-Linux.txt'), LINUX_GUIDE)
        _write_text(os.path.join(staging, '一键启动.sh'), ONE_CLICK_SH, True)
        _write_text(os.path.join(staging, '部署助手.sh'), DEPLOY_SH, True)
        _write_text(os.path.join(staging, '停止服务.sh'), STOP_SH, True)
        runtime_version = '3.10.0' if skip_runtime else '3.10.11'
        runtime_note = (
            'Linux x86_64 免 Docker 一键绿色包\n'
            '内置 Python 版本：%s（python-build-standalone，glibc 2.17+）\n'
            '目标服务器无需安装 Python、pip、MySQL、Docker，全程离线。\n'
            '启动：tar -xzf 本包后执行 bash 一键启动.sh。\n'
            '重要：业务字节码只匹配包内 Python 3.10，请勿换成系统 Python。\n'
            '默认 SQLite 零配置；如需 MySQL 可用部署助手第 3 步配置。\n'
            % runtime_version)
        if skip_runtime:
            runtime_note += '警告：本包为调试产物（--skip-runtime），不含运行时与依赖。\n'
        _write_text(os.path.join(staging, '构建信息.txt'), runtime_note)
        os.makedirs(os.path.join(staging, 'data'), exist_ok=True)
        _write_text(os.path.join(staging, 'data', '目录说明.txt'),
                    '本目录存放上传附件（uploads/）与用户头像（avatars/），'
                    '首次写入时自动创建子目录。\n'
                    '默认 SQLite 数据库 factory_mgmt.db 位于部署包根目录。\n')

        names = _make_archive(staging, output)
        leaked = [name for name in names if name.endswith('.py') and (
            name.startswith('app/') or name.startswith('scripts/')
            or name in ('config.py', 'start_server.py', 'deploy_menu.py'))]
        if leaked:
            raise RuntimeError('交付包意外包含业务源码：%s' % ', '.join(leaked[:10]))
        stats = {
            'archive': output,
            'size': os.path.getsize(output),
            'compiled': compiled,
            'files': len(names),
            'wheels': wheel_count,
            'python': version,
            'runtime': any(name.startswith('runtime/bin/python3') for name in names),
            'one_click': '一键启动.sh' in names,
            'names': names,
        }
        _log('Linux 一键绿色包已生成：%s' % output)
        _log('文件数 %d，编译字节码 %d 个，内置依赖 %d 个，大小 %d 字节。'
             % (stats['files'], compiled, wheel_count, stats['size']))
        _log('客户操作：解压 → bash 一键启动.sh，无需安装任何软件。')
        return stats
    finally:
        build_portable._cleanup_quietly(staging)


def main() -> None:
    """命令行入口。"""
    parser = argparse.ArgumentParser(description='构建 Linux x86_64 免安装一键绿色包')
    parser.add_argument('--output', default=None,
                        help='输出 tar.gz 路径，默认 dist/factory-mgmt-linux-portable-v1.1.0.tar.gz')
    parser.add_argument('--skip-runtime', action='store_true',
                        help='调试用：跳过下载内置运行时与依赖，产物不可交付客户')
    parser.add_argument('--python', default=None,
                        help='调试模式下用于编译 pyc 的 Python 3.10 解释器')
    parser.add_argument('--refresh-runtime', action='store_true',
                        help='忽略缓存，重新下载 Linux Python 运行时')
    args = parser.parse_args()
    try:
        build(output=args.output, skip_runtime=args.skip_runtime,
              python_exe=args.python, refresh_runtime=args.refresh_runtime)
    except Exception as exc:
        print('构建失败：%s' % exc, flush=True)
        raise SystemExit(1)


if __name__ == '__main__':
    main()
