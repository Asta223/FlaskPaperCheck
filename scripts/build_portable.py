# -*- coding: utf-8 -*-
"""构建「免 Docker、自带 Python 运行时、开箱即用」的全中文绿色部署包。

在开发机执行：

    venv\\Scripts\\python.exe scripts\\build_portable.py
    venv\\Scripts\\python.exe scripts\\build_portable.py --output D:\\交付\\factory.zip
    venv\\Scripts\\python.exe scripts\\build_portable.py --skip-runtime   # 调试用，不下载运行时

产物 dist/factory-mgmt-portable-v1.1.0.zip，解压到任意 Windows 电脑后：
双击「一键启动.bat」即可（客户无需安装 Python、pip、MySQL 或任何软件）。

构建机需要联网下载：
- python-3.10.11-embed-amd64.zip（官方嵌入式绿色版，约 8.2 MB）
- get-pip.py，以及 requirements.txt 的全部 wheel
所有依赖在构建机预装进 runtime/Lib/site-packages，客户机全程离线。
"""
import argparse
import os
import py_compile
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIST_DIR = os.path.join(PROJECT_ROOT, 'dist')
LOG_DIR = os.path.join(DIST_DIR, 'logs')
DEFAULT_VERSION = 'v1.1.0'
RUNTIME_VERSION = '3.10.11'
RUNTIME_PYTHON = 'runtime/python.exe'
PYTHON_EMBED_URLS = (
    'https://www.python.org/ftp/python/3.10.11/python-3.10.11-embed-amd64.zip',
    'https://mirrors.huaweicloud.com/python/3.10.11/python-3.10.11-embed-amd64.zip',
    'https://mirrors.tuna.tsinghua.edu.cn/python/3.10.11/python-3.10.11-embed-amd64.zip',
)
GET_PIP_URLS = (
    'https://bootstrap.pypa.io/get-pip.py',
    'https://bootstrap.pypa.io/pip/get-pip.py',
)
EMBED_REQUIRED_FILES = ('python.exe', 'python310.dll', 'python310.zip')
SKIP_DIR_NAMES = {'__pycache__', '.pytest_cache', '.git', '.idea', 'node_modules'}

ONE_CLICK_BAT = """@echo off
chcp 65001 >nul
cd /d "%~dp0"
set "PY=%~dp0runtime\\python.exe"
if not exist "%PY%" (
    echo 错误：包内 Python 运行时缺失，请重新解压完整交付包。
    pause
    exit /b 1
)
if not exist ".env" (
    echo 首次运行：正在生成默认配置（SQLite 零配置）……
    "%PY%" deploy_menu.pyc --ensure-env
    if errorlevel 1 goto :fail
)
if not exist ".initialized" (
    echo 首次运行：正在初始化数据库与系统数据，请稍候……
    "%PY%" deploy_menu.pyc --init
    if errorlevel 1 goto :fail
    echo 初始化完成。> .initialized
)
echo 正在启动服务，浏览器将自动打开，请稍候……
"%PY%" start_server.pyc
if errorlevel 1 goto :fail
exit /b 0
:fail
echo 启动失败，请查看「部署日志\\部署日志.txt」中的详细原因。
pause
exit /b 1
"""

DEPLOY_BAT = """@echo off
chcp 65001 >nul
cd /d "%~dp0"
set "PY=%~dp0runtime\\python.exe"
if not exist "%PY%" (
    echo 错误：包内 Python 运行时缺失，请重新解压完整交付包。
    pause
    exit /b 1
)
echo 正在打开中文部署助手……
"%PY%" deploy_menu.pyc
pause
"""

_COMPILE_SNIPPET = (
    'import py_compile, sys\n'
    'py_compile.compile(sys.argv[1], cfile=sys.argv[2], dfile=sys.argv[3], doraise=True)\n'
)


def _cleanup_quietly(path: str) -> None:
    """清理构建临时目录；环境安全钩子可能拒绝批量删除，忽略即可。"""
    try:
        shutil.rmtree(path, ignore_errors=True)
    except SystemExit:
        pass


def _log_build(message: str) -> None:
    """把构建原始输出写入中文命名日志，同时打印中文进度。"""
    os.makedirs(LOG_DIR, exist_ok=True)
    with open(os.path.join(LOG_DIR, '构建日志.txt'), 'a', encoding='utf-8') as handle:
        handle.write(message)
        if not message.endswith('\n'):
            handle.write('\n')
    print(message, flush=True)


def _download(urls: tuple, destination: str, description: str) -> str:
    """依次尝试多个下载地址，全部失败时给出中文报错。"""
    os.makedirs(os.path.dirname(destination), exist_ok=True)
    errors = []
    for url in urls:
        try:
            request = urllib.request.Request(
                url, headers={'User-Agent': 'Mozilla/5.0 FactoryPortableBuilder/1.0'})
            with urllib.request.urlopen(request, timeout=180) as response:
                with open(destination, 'wb') as handle:
                    shutil.copyfileobj(response, handle)
            if os.path.getsize(destination) > 1024:
                return destination
            errors.append('%s：文件过小' % url)
        except Exception as exc:
            errors.append('%s：%s' % (url, exc))
    raise RuntimeError('下载%s失败。已尝试：%s。请检查构建机网络后重试。'
                       % (description, '；'.join(errors)))


def _run_tool(argv: list, description: str, cwd: str) -> None:
    """执行构建工具命令，失败时把原始输出写入构建日志并抛中文异常。"""
    print('正在%s，请稍候……' % description, flush=True)
    result = subprocess.run(
        argv, cwd=cwd, capture_output=True, text=True,
        encoding='utf-8', errors='replace', timeout=900,
    )
    _log_build('===== %s =====\n命令：%s\n返回码：%s\n%s\n%s' % (
        description, ' '.join(str(part) for part in argv), result.returncode,
        result.stdout or '', result.stderr or ''))
    if result.returncode != 0:
        raise RuntimeError('%s失败，详细输出见 %s。'
                           % (description, os.path.join(LOG_DIR, '构建日志.txt')))


def _enable_site(pth_path: str) -> None:
    """修改嵌入式 Python 的 ._pth，启用 site-packages。"""
    with open(pth_path, 'r', encoding='utf-8', errors='replace') as handle:
        lines = handle.read().splitlines()
    output = []
    for line in lines:
        if line.strip() == '#import site':
            output.append('import site')
        else:
            output.append(line)
    if 'import site' not in [line.strip() for line in output]:
        output.append('import site')
    if 'Lib\\site-packages' not in output:
        output.append('Lib\\site-packages')
    # 嵌入式运行时的 sys.path 完全由 ._pth 决定（PYTHONPATH/cwd 不生效），
    # 加入 .. 让部署包根目录的 app/ 与 pyc 入口始终可导入。
    if '..' not in output:
        output.append('..')
    with open(pth_path, 'w', encoding='utf-8') as handle:
        handle.write('\n'.join(output) + '\n')


def _prepare_runtime(staging: str) -> str:
    """下载并配置内置 Python 运行时，离线预装全部依赖，返回其 python.exe 路径。"""
    runtime_dir = os.path.join(staging, 'runtime')
    os.makedirs(runtime_dir, exist_ok=True)
    temp_dir = tempfile.mkdtemp(prefix='factory-runtime-', dir=DIST_DIR)
    try:
        embed_zip = os.path.join(temp_dir, 'python-embed.zip')
        _download(PYTHON_EMBED_URLS, embed_zip, '内置 Python 运行时')
        with zipfile.ZipFile(embed_zip, 'r') as archive:
            archive.extractall(runtime_dir)
        missing = [name for name in EMBED_REQUIRED_FILES
                   if not os.path.isfile(os.path.join(runtime_dir, name))]
        if missing:
            raise RuntimeError('内置 Python 运行时不完整，缺少：%s' % ', '.join(missing))
        pth_path = os.path.join(runtime_dir, 'python310._pth')
        if not os.path.isfile(pth_path):
            raise RuntimeError('内置 Python 运行时缺少 python310._pth 配置文件')
        _enable_site(pth_path)
        os.makedirs(os.path.join(runtime_dir, 'Lib', 'site-packages'), exist_ok=True)

        python_exe = os.path.join(runtime_dir, 'python.exe')
        get_pip = os.path.join(temp_dir, 'get-pip.py')
        _download(GET_PIP_URLS, get_pip, 'pip 引导程序')
        _run_tool([python_exe, get_pip, '--no-warn-script-location'],
                  '把 pip 安装进内置运行时', runtime_dir)

        wheels_dir = os.path.join(staging, 'wheels')
        _run_tool([python_exe, '-m', 'pip', 'download', '-r',
                   os.path.join(PROJECT_ROOT, 'requirements.txt'), '-d', wheels_dir],
                  '下载与内置运行时匹配的离线依赖', staging)
        # python-docx 0.8.11 只有源码包，离线构建需要 setuptools/wheel。
        _run_tool([python_exe, '-m', 'pip', 'download', 'setuptools', 'wheel',
                   '-d', wheels_dir],
                  '下载离线构建依赖（setuptools 与 wheel）', staging)
        _run_tool([python_exe, '-m', 'pip', 'install', '--no-index',
                   '--find-links=wheels', '-r',
                   os.path.join(PROJECT_ROOT, 'requirements.txt')],
                  '把全部依赖预装进内置运行时', staging)
        _run_tool([python_exe, '-c',
                   'import flask, waitress, sqlalchemy, alembic; print("运行时自检通过")'],
                  '校验内置运行时依赖', staging)
        return python_exe
    finally:
        _cleanup_quietly(temp_dir)


def _relative(path: str) -> str:
    """返回相对项目根目录的正斜杠路径，用于 pyc 内的友好文件名。"""
    return os.path.relpath(path, PROJECT_ROOT).replace(os.sep, '/')


def _compile_one(src: str, dst: str, python_exe: str) -> None:
    """把单个 .py 编译为 dst 指定的 .pyc。"""
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    dfile = _relative(src)
    if os.path.normcase(os.path.abspath(python_exe)) == os.path.normcase(
            os.path.abspath(sys.executable)):
        py_compile.compile(src, cfile=dst, dfile=dfile, doraise=True)
        return
    result = subprocess.run(
        [python_exe, '-c', _COMPILE_SNIPPET, src, dst, dfile],
        cwd=PROJECT_ROOT, capture_output=True, text=True,
        encoding='utf-8', errors='replace', timeout=120,
    )
    if result.returncode != 0:
        raise RuntimeError('编译 %s 失败，请确认解释器可用。' % dfile)


def _compile_tree(src_dir: str, dst_dir: str, python_exe: str,
                  compile_py: bool = True, copy_non_py: bool = True) -> int:
    """递归处理目录：默认把 .py 编译为同结构 .pyc 并复制其余资源。"""
    count = 0
    for root, dirs, files in os.walk(src_dir):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIR_NAMES)
        rel = os.path.relpath(root, src_dir)
        target_dir = dst_dir if rel == '.' else os.path.join(dst_dir, rel)
        for name in sorted(files):
            src = os.path.join(root, name)
            if name.endswith('.py') and compile_py:
                _compile_one(src, os.path.join(target_dir, name + 'c'), python_exe)
                count += 1
            elif copy_non_py and not name.endswith('.pyc'):
                os.makedirs(target_dir, exist_ok=True)
                shutil.copy2(src, os.path.join(target_dir, name))
    return count


def _copy_file(name: str, dst_dir: str) -> None:
    """复制项目根目录的单个资源文件。"""
    src = os.path.join(PROJECT_ROOT, name)
    if not os.path.isfile(src):
        raise FileNotFoundError('缺少交付文件：%s' % name)
    shutil.copy2(src, os.path.join(dst_dir, name))


def _python_version(python_exe: str) -> str:
    """读取指定解释器的版本号。"""
    result = subprocess.run(
        [python_exe, '-c', 'import platform; print(platform.python_version())'],
        cwd=PROJECT_ROOT, capture_output=True, text=True,
        encoding='utf-8', errors='replace', timeout=60,
    )
    if result.returncode != 0:
        raise RuntimeError('无法读取所选 Python 的版本号，请检查解释器路径')
    return (result.stdout.strip().splitlines() or ['未知'])[0]


def build(output: str = None, skip_runtime: bool = False,
          python_exe: str = None, no_wheels: bool = False) -> dict:
    """构建绿色部署包；skip_runtime 为调试模式，不下载内置运行时与依赖。"""
    os.makedirs(DIST_DIR, exist_ok=True)
    output = str(output or os.path.join(
        DIST_DIR, 'factory-mgmt-portable-%s.zip' % DEFAULT_VERSION))
    output = os.path.abspath(output)
    staging = tempfile.mkdtemp(prefix='factory-portable-', dir=DIST_DIR)
    try:
        compiled = 0
        if skip_runtime or no_wheels:
            python_exe = python_exe or sys.executable
            if not os.path.isfile(python_exe):
                raise FileNotFoundError('找不到 Python 解释器：%s' % python_exe)
            wheel_count = 0
            print('调试模式：跳过内置运行时与依赖下载；客户机需自行解决运行环境。',
                  flush=True)
        else:
            python_exe = _prepare_runtime(staging)
            wheels_dir = os.path.join(staging, 'wheels')
            wheel_count = sum(1 for name in os.listdir(wheels_dir)
                              if name.lower().endswith(('.whl', '.tar.gz', '.zip')))

        version = _python_version(python_exe)
        compiled += _compile_tree(os.path.join(PROJECT_ROOT, 'app'),
                                  os.path.join(staging, 'app'), python_exe)
        compiled += _compile_tree(os.path.join(PROJECT_ROOT, 'scripts'),
                                  os.path.join(staging, 'scripts'), python_exe)
        for name in ('config.py', 'start_server.py'):
            _compile_one(os.path.join(PROJECT_ROOT, name),
                         os.path.join(staging, name + 'c'), python_exe)
            compiled += 1
        _compile_one(os.path.join(PROJECT_ROOT, 'scripts', 'deploy_menu.py'),
                     os.path.join(staging, 'deploy_menu.pyc'), python_exe)
        compiled += 1
        # Alembic 迁移必须是源码：迁移引擎直接执行 .py 脚本。
        _compile_tree(os.path.join(PROJECT_ROOT, 'migrations'),
                      os.path.join(staging, 'migrations'), python_exe,
                      compile_py=False, copy_non_py=True)

        for name in ('requirements.txt', '.env.example'):
            _copy_file(name, staging)
        shutil.copy2(os.path.join(PROJECT_ROOT, 'scripts', '使用说明.txt'),
                     os.path.join(staging, '使用说明.txt'))
        for filename, content in (('一键启动.bat', ONE_CLICK_BAT),
                                  ('部署助手.bat', DEPLOY_BAT)):
            with open(os.path.join(staging, filename), 'w', encoding='utf-8') as handle:
                handle.write(content)
        with open(os.path.join(staging, '构建信息.txt'), 'w', encoding='utf-8') as handle:
            handle.write(
                '工厂管理系统 · 免 Docker 一键绿色包（开箱即用）\n'
                '内置 Python 版本：%s（Windows 64 位嵌入式版）\n'
                '客户机无需安装任何软件：双击「一键启动.bat」即可。\n'
                '重要：必须使用包内 runtime，不要换成系统 Python；'
                '业务字节码与内置 Python 版本强绑定。\n'
                '默认 SQLite 零配置；如需 MySQL 可用部署助手第 3 步配置。\n'
                % version)
        os.makedirs(os.path.join(staging, 'data'), exist_ok=True)
        with open(os.path.join(staging, 'data', '目录说明.txt'), 'w',
                  encoding='utf-8') as handle:
            handle.write('本目录存放上传附件（uploads/）与用户头像（avatars/），'
                         '首次写入时自动创建子目录。\n'
                         '默认 SQLite 数据库 factory_mgmt.db 位于部署包根目录。\n')

        parent = os.path.dirname(output)
        if parent:
            os.makedirs(parent, exist_ok=True)
        if os.path.exists(output):
            os.remove(output)
        with zipfile.ZipFile(output, 'w', zipfile.ZIP_DEFLATED,
                             compresslevel=9) as archive:
            for root, dirs, files in os.walk(staging):
                dirs[:] = sorted(d for d in dirs if d not in SKIP_DIR_NAMES)
                for name in sorted(files):
                    full = os.path.join(root, name)
                    archive.write(full, os.path.relpath(full, staging).replace(os.sep, '/'))

        with zipfile.ZipFile(output, 'r') as archive:
            names = archive.namelist()
        leaked = [name for name in names if name.endswith('.py') and (
            name.startswith('app/') or name.startswith('scripts/')
            or name in ('config.py', 'start_server.py', 'deploy_menu.py'))]
        if leaked:
            raise RuntimeError('交付包意外包含业务源码：%s' % ', '.join(leaked[:10]))

        stats = {
            'zip': output,
            'size': os.path.getsize(output),
            'compiled': compiled,
            'files': len(names),
            'wheels': wheel_count,
            'python': version,
            'runtime': 'runtime/python.exe' in names,
            'one_click': '一键启动.bat' in names,
        }
        print('一键绿色包已生成：%s' % output, flush=True)
        print('文件数 %d，编译字节码 %d 个，内置依赖 %d 个，大小 %d 字节。'
              % (stats['files'], compiled, wheel_count, stats['size']), flush=True)
        print('客户操作：解压 → 双击「一键启动.bat」，无需安装任何软件。', flush=True)
        return stats
    finally:
        _cleanup_quietly(staging)


def main() -> None:
    """命令行入口。"""
    parser = argparse.ArgumentParser(description='构建自带 Python 运行时的全中文一键绿色包')
    parser.add_argument('--output', default=None,
                        help='输出 zip 路径，默认 dist/factory-mgmt-portable-v1.1.0.zip')
    parser.add_argument('--skip-runtime', action='store_true',
                        help='调试用：跳过下载内置运行时与依赖，产物不可交付客户')
    parser.add_argument('--python', default=None,
                        help='调试模式下用于编译 .pyc 的解释器，默认当前解释器')
    args = parser.parse_args()
    try:
        build(output=args.output, skip_runtime=args.skip_runtime,
              python_exe=args.python)
    except Exception as exc:
        print('构建失败：%s' % exc, flush=True)
        raise SystemExit(1)


if __name__ == '__main__':
    main()
