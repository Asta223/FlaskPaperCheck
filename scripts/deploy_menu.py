# -*- coding: utf-8 -*-
"""免 Docker 绿色部署包的全中文交互式部署助手。

构建后以 ``deploy_menu.pyc`` 放在部署包根目录，由「部署助手.bat」启动。
所有面向客户的提示与错误信息均为中文；命令原始输出只写入「部署日志」，
不在客户屏幕上打印英文堆栈。菜单项与既有授权机制保持一致：
LICENSE_ENFORCE=0 为演示模式，=1 为强制授权（无效/到期许可只读）。
"""
import getpass
import hashlib
import json
import os
import platform
import re
import socket
import subprocess
import sys
import time
import uuid
from datetime import datetime

_ENV_KEY_RE = re.compile(r'^[A-Za-z_][A-Za-z0-9_]*$')
_DB_NAME_RE = re.compile(r'^[A-Za-z0-9_]+$')


class OperationCancelled(Exception):
    """用户主动取消当前操作。"""


def _detect_project_root() -> str:
    """兼容源码位置（scripts/ 下）与交付位置（包根目录下）。"""
    here = os.path.dirname(os.path.abspath(__file__))
    for candidate in (here, os.path.dirname(here)):
        has_app = os.path.isdir(os.path.join(candidate, 'app'))
        has_config = (os.path.isfile(os.path.join(candidate, 'config.py'))
                      or os.path.isfile(os.path.join(candidate, 'config.pyc')))
        if has_app and has_config:
            return candidate
    return here


PROJECT_ROOT = _detect_project_root()
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)
ENV_PATH = os.path.join(PROJECT_ROOT, '.env')
LOG_DIR = os.path.join(PROJECT_ROOT, '部署日志')
LOG_PATH = os.path.join(LOG_DIR, '部署日志.txt')
PID_PATH = os.path.join(LOG_DIR, '服务.pid')


def say(message: str = '') -> None:
    """向客户输出一行中文提示。"""
    print(message, flush=True)


def _ask(prompt: str) -> str:
    """读取客户输入；Ctrl+C 或输入流结束视为取消。"""
    try:
        return input(prompt)
    except (EOFError, KeyboardInterrupt):
        raise OperationCancelled('已取消操作')


def _pause() -> None:
    """等待客户确认后返回主菜单。"""
    try:
        input('按回车键返回主菜单……')
    except (EOFError, KeyboardInterrupt):
        say('')


def _append_log(text: str) -> None:
    """把命令原始输出/异常细节写入中文命名的日志文件。"""
    try:
        os.makedirs(LOG_DIR, exist_ok=True)
        with open(LOG_PATH, 'a', encoding='utf-8') as handle:
            handle.write('\n===== %s =====\n' % datetime.now().strftime('%Y-%m-%d %H:%M:%S'))
            handle.write(text)
            if not text.endswith('\n'):
                handle.write('\n')
    except OSError:
        pass  # 日志写入失败不应中断部署操作


def _friendly_reason(exc: BaseException) -> str:
    """把异常转换为中文原因，避免把英文堆栈直接呈现给客户。"""
    if isinstance(exc, OperationCancelled):
        return '已取消操作'
    if isinstance(exc, (ConnectionError, OSError)):
        return '网络连接失败或目标服务未启动'
    if isinstance(exc, (ValueError, KeyError, TypeError)):
        return '配置值或文件内容格式不正确'
    if isinstance(exc, (FileNotFoundError, PermissionError)):
        return '文件不存在或没有访问权限'
    return '发生未知错误，详细原因已写入部署日志'


def _strip_inline_comment(value: str) -> str:
    """去掉未被引号包裹的行尾注释（与 config.py 的解析口径一致）。"""
    quote = None
    escaped = False
    for index, char in enumerate(value):
        if escaped:
            escaped = False
            continue
        if quote == '"' and char == '\\':
            escaped = True
            continue
        if quote:
            if char == quote:
                quote = None
            continue
        if char in ('"', "'"):
            quote = char
            continue
        if char == '#' and (index == 0 or value[index - 1].isspace()):
            return value[:index]
    return value


def _unquote(value: str) -> str:
    """还原 .env 中单/双引号包裹的值。"""
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in ('"', "'"):
        body = value[1:-1]
        if value[0] == '"':
            body = (body.replace('\\n', '\n').replace('\\t', '\t')
                    .replace('\\"', '"').replace('\\\\', '\\'))
        return body
    return value


def read_env(path: str = None) -> dict:
    """读取 .env 的 KEY=VALUE 为字典；文件不存在时返回空字典。"""
    env_path = path or ENV_PATH
    result = {}
    try:
        with open(env_path, 'r', encoding='utf-8-sig') as handle:
            lines = handle.readlines()
    except OSError:
        return result
    for raw in lines:
        line = raw.strip()
        if not line or line.startswith('#') or '=' not in line:
            continue
        key, value = line.split('=', 1)
        key = key.strip()
        if _ENV_KEY_RE.match(key):
            result[key] = _unquote(_strip_inline_comment(value))
    return result


def _quote_env_value(value: str) -> str:
    """按 config.py 可解析的口径转义 .env 值。"""
    text = str(value)
    if not text or re.fullmatch(r'[A-Za-z0-9_./:@+-]+', text):
        return text
    escaped = (text.replace('\\', '\\\\').replace('"', '\\"')
               .replace('\n', '\\n').replace('\r', '\\r').replace('\t', '\\t'))
    return '"%s"' % escaped


def write_env_updates(updates: dict, path: str = None) -> None:
    """幂等更新 .env：保留原有注释与其他键，新键追加中文说明。"""
    env_path = path or ENV_PATH
    try:
        with open(env_path, 'r', encoding='utf-8-sig') as handle:
            lines = handle.read().splitlines()
    except OSError:
        lines = ['# 工厂管理系统现场配置（由部署助手生成）', '']
    remaining = dict(updates)
    output = []
    for line in lines:
        stripped = line.strip()
        matched = None
        if stripped and not stripped.startswith('#') and '=' in stripped:
            key = stripped.split('=', 1)[0].strip()
            if key in remaining:
                matched = key
        if matched is None:
            output.append(line)
            continue
        output.append('%s=%s' % (matched, _quote_env_value(remaining.pop(matched))))
    if remaining:
        if output and output[-1].strip():
            output.append('')
        output.append('# 以下配置由部署助手写入')
        for key, value in remaining.items():
            output.append('%s=%s' % (key, _quote_env_value(value)))
    temp_path = env_path + '.tmp'
    with open(temp_path, 'w', encoding='utf-8') as handle:
        handle.write('\n'.join(output) + '\n')
    os.replace(temp_path, env_path)


def _python_executable() -> str:
    """优先使用交付包内置的 Python 运行时；开发环境回退当前解释器。"""
    candidates = (
        os.path.join(PROJECT_ROOT, 'runtime', 'python.exe'),
        os.path.join(PROJECT_ROOT, 'runtime', 'bin', 'python3.10'),
        os.path.join(PROJECT_ROOT, 'runtime', 'bin', 'python3'),
        os.path.join(PROJECT_ROOT, 'runtime', 'python'),
    )
    for candidate in candidates:
        if os.path.isfile(candidate):
            return candidate
    return sys.executable


def default_open_browser() -> str:
    """桌面系统默认开浏览器；Linux 服务器默认不开（无图形界面）。"""
    return '1' if os.name == 'nt' else '0'


def ensure_default_env(path: str = None) -> None:
    """一键启动时生成最小 .env：随机密钥 + 自动开浏览器，不写任何 DB_*。"""
    env_path = path or ENV_PATH
    if os.path.isfile(env_path):
        say('配置文件已存在，保持原有设置不变。')
        return
    lines = [
        '# 工厂管理系统现场配置（由一键启动自动生成）',
        '# 未配置任何 DB_*，系统自动使用根目录 SQLite 数据库 factory_mgmt.db',
        'SECRET_KEY=%s' % uuid.uuid4().hex,
        'OPEN_BROWSER=%s' % default_open_browser(),
        '',
    ]
    with open(env_path, 'w', encoding='utf-8') as handle:
        handle.write('\n'.join(lines))
    say('已生成默认配置：SQLite 零配置，无需安装数据库。')


def _run_command(argv: list, description: str, env: dict = None,
                 timeout: int = 600) -> bool:
    """执行命令；原始输出仅写日志，屏幕只显示中文进度与结果。"""
    say('正在%s，请稍候……' % description)
    command_text = '命令：%s' % ' '.join(str(part) for part in argv)
    try:
        result = subprocess.run(
            argv, cwd=PROJECT_ROOT, env=env or os.environ.copy(),
            capture_output=True, text=True, encoding='utf-8', errors='replace',
            timeout=timeout,
        )
    except FileNotFoundError as exc:
        _append_log('%s\n未找到可执行文件：%s' % (command_text, exc))
        say('%s失败：未找到可执行文件，请确认 Python 环境正常。详细原因见部署日志。'
            % description)
        return False
    except subprocess.TimeoutExpired:
        _append_log('%s\n执行超时（%d 秒）' % (command_text, timeout))
        say('%s失败：执行超时（%d 秒）。详细原因见部署日志。' % (description, timeout))
        return False
    _append_log('%s\n返回码：%s\n%s\n%s' % (
        command_text, result.returncode, result.stdout or '', result.stderr or ''))
    if result.returncode == 0:
        say('%s完成。' % description)
        return True
    say('%s失败：命令未成功执行（返回码 %d）。详细原因见部署日志：%s'
        % (description, result.returncode, LOG_PATH))
    return False


def check_runtime() -> bool:
    """只读检查包内运行时的 Python 版本与核心依赖，不需要联网。"""
    python_exe = _python_executable()
    say('内置运行时：%s' % python_exe)
    code = (
        'import platform, flask, waitress, sqlalchemy, alembic\n'
        "print('Python 版本：' + platform.python_version())\n"
        "print('Flask 版本：' + flask.__version__)\n"
        "print('核心依赖：已就绪')\n"
    )
    return _run_command([python_exe, '-c', code], '检查内置运行时与依赖')


def check_environment() -> None:
    """菜单 1：只读检查包内运行时、数据库连通性与当前配置。"""
    say('当前 Python 版本：%s' % platform.python_version())
    info_path = os.path.join(PROJECT_ROOT, '构建信息.txt')
    try:
        with open(info_path, 'r', encoding='utf-8') as handle:
            for line in handle:
                if line.startswith('内置 Python 版本：'):
                    say('交付包内置版本：%s' % line.split('：', 1)[1].strip())
                    break
    except OSError:
        pass
    say('客户机无需安装 Python：本包自带运行时与全部依赖，请勿换成系统 Python。')
    check_runtime()

    config = read_env()
    engine = (config.get('DB_ENGINE') or '').strip().lower()
    if engine == 'sqlite' or not any(config.get(key) for key in
                                     ('DB_HOST', 'DB_PORT', 'DB_USER', 'DB_PASSWORD', 'DB_NAME')):
        say('数据库模式：SQLite 零配置，无需安装或连接 MySQL。')
        return
    host = (config.get('DB_HOST') or 'localhost').strip()
    port_text = (config.get('DB_PORT') or '3306').strip()
    try:
        port = int(port_text)
    except ValueError:
        say('数据库端口配置不是有效数字，请重新执行第 3 步配置数据库。')
        return
    say('数据库模式：MySQL；正在进行只读连通性检查（不校验账号密码，不显示敏感信息）……')
    try:
        with socket.create_connection((host, port), timeout=3):
            say('数据库端口可连接。若后续初始化失败，请核对账号、密码与库名。')
    except OSError:
        say('无法连接数据库端口，请确认 MySQL 已启动、地址与端口正确、防火墙已放行。')


def check_dependencies() -> None:
    """菜单 2：依赖已随包内置，这里只做自检，客户无需安装或联网。"""
    say('全部依赖已在构建时装入包内运行时，客户机无需安装、无需联网。')
    if check_runtime():
        say('依赖自检通过。若需修复运行环境，请联系实施方重新打包。')
    else:
        say('依赖自检失败，请勿改动 runtime 目录，联系实施方重新打包。')


def configure_database() -> None:
    """菜单 3：引导选择 SQLite 零配置或 MySQL 连接参数。"""
    say('请选择数据库模式：')
    say('  1. SQLite 零配置（数据保存在部署目录的 factory_mgmt.db）')
    say('  2. MySQL（生产推荐；需提前安装并启动 MySQL 服务）')
    choice = (_ask('请输入选项 1 或 2（默认 1）：') or '1').strip()
    if choice == '1':
        write_env_updates({'DB_ENGINE': 'sqlite'})
        say('已设置为 SQLite 零配置。')
        return
    if choice != '2':
        say('无效选项，未修改数据库配置。')
        return
    current = read_env()
    host = (_ask('数据库地址（默认 %s）：'
                 % (current.get('DB_HOST') or 'localhost')) or 'localhost').strip()
    port = (_ask('数据库端口（默认 %s）：'
                 % (current.get('DB_PORT') or '3306')) or '3306').strip()
    user = (_ask('数据库用户名（默认 %s）：'
                 % (current.get('DB_USER') or 'root')) or 'root').strip()
    try:
        password = getpass.getpass('数据库密码（输入不回显，可直接回车留空）：')
    except (EOFError, KeyboardInterrupt):
        raise OperationCancelled('已取消操作')
    name = (_ask('数据库名称（默认 %s）：'
                 % (current.get('DB_NAME') or 'FactoryManagementSystem'))
            or 'FactoryManagementSystem').strip()
    if not port.isdigit() or not (1 <= int(port) <= 65535):
        say('端口必须是 1 到 65535 之间的数字，未修改数据库配置。')
        return
    if not _DB_NAME_RE.match(name):
        say('数据库名称只能包含字母、数字与下划线，未修改数据库配置。')
        return
    write_env_updates({
        'DB_ENGINE': 'mysql',
        'DB_HOST': host,
        'DB_PORT': port,
        'DB_USER': user,
        'DB_PASSWORD': password,
        'DB_NAME': name,
    })
    say('数据库配置已写入 .env（密码不会显示在屏幕上）。可执行第 4 步初始化。')


def _ensure_mysql_database(config: dict) -> bool:
    """MySQL 模式下自动创建空库（已有库不改动）。"""
    try:
        import pymysql
    except ImportError:
        say('缺少 MySQL 数据库驱动，请先执行第 2 步安装依赖。')
        return False
    name = (config.get('DB_NAME') or 'FactoryManagementSystem').strip()
    if not _DB_NAME_RE.match(name):
        say('数据库名称只能包含字母、数字与下划线，请重新执行第 3 步。')
        return False
    try:
        port = int((config.get('DB_PORT') or '3306').strip())
        connection = pymysql.connect(
            host=(config.get('DB_HOST') or 'localhost').strip(),
            port=port,
            user=(config.get('DB_USER') or 'root').strip(),
            password=config.get('DB_PASSWORD') or '',
            charset='utf8mb4', autocommit=True,
        )
        with connection.cursor() as cursor:
            cursor.execute('CREATE DATABASE IF NOT EXISTS `%s` '
                           'DEFAULT CHARACTER SET utf8mb4' % name)
        connection.close()
    except Exception as exc:
        _append_log('自动创建数据库失败：%r' % exc)
        say('自动创建数据库失败：%s。请确认账号具备建库权限，或由数据库管理员预先创建空库。'
            % _friendly_reason(exc))
        return False
    say('数据库已就绪（已有库不会被覆盖）。')
    return True


_SQLITE_INIT_CODE = (
    'from app import create_app, db\n'
    'from flask_migrate import stamp\n'
    'application = create_app()\n'
    'with application.app_context():\n'
    '    db.create_all()\n'
    '    stamp()\n'
    "print('SQLite 空库已建立并标记为最新迁移版本')\n"
)


def _initialize_empty_sqlite(python_exe: str, env: dict) -> bool:
    """SQLite 不支持历史迁移中的约束变更：空库改为直接建表并标记迁移版本。"""
    say('SQLite 历史迁移包含部分不被 SQLite 支持的约束变更，'
        '采用幂等的直接建表方式并标记为最新迁移版本（已有数据不会被覆盖）。')
    return _run_command([python_exe, '-c', _SQLITE_INIT_CODE],
                        '初始化 SQLite 空库结构', env=env)


def initialize_database() -> bool:
    """菜单 4 / 一键启动：自动建库（MySQL）+ 升级结构 + 初始化系统数据。"""
    python_exe = _python_executable()
    config = read_env()
    engine = (config.get('DB_ENGINE') or '').strip().lower()
    has_mysql_fields = any(config.get(key) for key in
                           ('DB_HOST', 'DB_PORT', 'DB_USER', 'DB_PASSWORD', 'DB_NAME'))
    # 与 config.py 的回退口径一致：没有 DB_ENGINE、没有 DB_*、没有 DATABASE_URL
    # 时默认使用根目录 SQLite。
    uses_sqlite = (engine == 'sqlite' or
                   (not engine and not has_mysql_fields and not config.get('DATABASE_URL')))
    env = os.environ.copy()
    env['FLASK_APP'] = 'app'
    if uses_sqlite:
        # 建表+标记版本是幂等的；历史迁移含 SQLite 不支持的约束变更，故不走 upgrade。
        if not _initialize_empty_sqlite(python_exe, env):
            say('SQLite 初始化失败。详细原因见部署日志。')
            return False
    else:
        if engine == 'mysql' or has_mysql_fields:
            if not _ensure_mysql_database(config):
                return False
        if not _run_command([python_exe, '-m', 'flask', 'db', 'upgrade'],
                            '升级数据库结构', env=env):
            say('数据库结构升级失败。请检查数据库配置后重试；详细原因见部署日志。')
            return False
    script = os.path.join(PROJECT_ROOT, 'scripts', 'seed_system.pyc')
    if not os.path.isfile(script):
        script = os.path.join(PROJECT_ROOT, 'scripts', 'seed_system.py')
    if not os.path.isfile(script):
        say('未找到系统数据初始化脚本，请联系实施方确认交付包是否完整。')
        return False
    if not _run_command([python_exe, script], '初始化系统管理数据', env=env):
        say('系统数据初始化失败。详细原因见部署日志。')
        return False
    say('初始化完成。默认管理员账号 admin，初始密码 admin123，首次登录后请立即修改。')
    return True


def _fallback_machine_id() -> str:
    """与 license_service.stable_machine_id 一致的只读兜底实现。"""
    if os.name != 'nt':
        for path in ('/etc/machine-id', '/var/lib/dbus/machine-id'):
            try:
                with open(path, 'r', encoding='ascii') as handle:
                    value = handle.read().strip()
                if value:
                    return value
            except OSError:
                continue
        try:
            for interface in sorted(os.listdir('/sys/class/net')):
                if interface == 'lo':
                    continue
                with open('/sys/class/net/%s/address' % interface,
                          'r', encoding='ascii') as handle:
                    mac = handle.read().strip()
                if mac and mac != '00:00:00:00:00:00':
                    return mac
        except OSError:
            pass
    return '%016x' % uuid.getnode()


def _fallback_machine_fingerprint() -> str:
    """依赖未就绪时的只读兜底：与 license_service 的机器码算法保持一致。"""
    node = _fallback_machine_id()
    platform_tag = (platform.platform() if os.name == 'nt'
                    else '%s-%s' % (platform.system(), platform.machine()))
    raw = '%s|%s|%s|%s' % (node, socket.gethostname(),
                           platform_tag, platform.node())
    return hashlib.sha256(raw.encode('utf-8')).hexdigest()[:16].upper()


def machine_code() -> str:
    """返回本机机器码：优先调用既有授权服务，异常时回退同算法实现。"""
    try:
        from app.services.license_service import machine_fingerprint
        return machine_fingerprint()
    except Exception as exc:
        _append_log('调用授权服务机器码失败，使用兜底实现：%r' % exc)
        return _fallback_machine_fingerprint()


def show_machine_code() -> None:
    """菜单 5：展示机器码，供客户发给实施方申请许可。"""
    say('本机机器码：%s' % machine_code())
    say('请把此码发给实施方申请许可文件（许可与本机绑定，换服务器需重新签发）。')


def import_license() -> None:
    """菜单 6：校验并导入离线许可文件，可选启用强制授权。"""
    raw_path = (_ask('请输入许可文件（json）的完整路径：') or '').strip()
    path = raw_path.strip('"').strip("'")
    if not path or not os.path.isfile(path):
        say('未找到该许可文件，请核对路径后重试。')
        return
    try:
        with open(path, 'r', encoding='utf-8-sig') as handle:
            data = json.load(handle)
    except Exception as exc:
        _append_log('读取许可文件失败：%r' % exc)
        say('许可文件读取失败：%s。请确认文件为实施方签发的 json 文件。'
            % _friendly_reason(exc))
        return
    try:
        from app.services.license_service import LicenseError, verify_license_file
        verify_license_file(data)
    except LicenseError as exc:
        say('许可文件校验失败：%s' % exc)
        return
    except Exception as exc:
        _append_log('许可校验调用失败：%r' % exc)
        say('许可校验失败：%s。依赖已内置，请先完成第 4 步初始化。'
            % _friendly_reason(exc))
        return
    try:
        from flask import current_app, has_app_context

        from app import create_app
        from app.services.license_service import import_license as do_import
        # 已有应用上下文（例如测试夹具）时复用，避免另建内存库导致找不到表。
        application = current_app._get_current_object() if has_app_context() else create_app()
        with application.app_context():
            record = do_import(data)
            # 必须在应用上下文内取值：离开上下文后 ORM 对象会被分离。
            license_no = record.license_no
    except Exception as exc:
        _append_log('许可导入失败：%r' % exc)
        say('许可导入失败：%s。请确认数据库已初始化，详细原因见部署日志。'
            % _friendly_reason(exc))
        return
    say('许可导入成功，许可编号：%s。' % license_no)
    answer = (_ask('是否启用强制授权？输入 1 启用，直接回车保持演示模式：')
              or '').strip()
    if answer == '1':
        write_env_updates({'LICENSE_ENFORCE': '1'})
        say('已启用强制授权。请重启服务后生效；许可无效或到期时系统将只读但不丢数据。')
    else:
        say('保持演示模式（LICENSE_ENFORCE=0）。')


def _server_port() -> str:
    """读取服务端口配置（环境变量优先），非法值回退 5000。"""
    value = (os.environ.get('SERVER_PORT') or read_env().get('SERVER_PORT')
             or '5000').strip()
    return value if value.isdigit() and 1 <= int(value) <= 65535 else '5000'


def start_service() -> None:
    """菜单 7：在新窗口/后台启动 Waitress 服务并打印中文访问地址。"""
    python_exe = _python_executable()
    script = os.path.join(PROJECT_ROOT, 'start_server.pyc')
    if not os.path.isfile(script):
        script = os.path.join(PROJECT_ROOT, 'start_server.py')
    if not os.path.isfile(script):
        say('未找到服务入口，请联系实施方确认交付包是否完整。')
        return
    try:
        if os.name == 'nt':
            process = subprocess.Popen(
                [python_exe, script], cwd=PROJECT_ROOT,
                creationflags=subprocess.CREATE_NEW_CONSOLE)
        else:
            os.makedirs(LOG_DIR, exist_ok=True)
            log_handle = open(LOG_PATH, 'a', encoding='utf-8')
            process = subprocess.Popen(
                [python_exe, script], cwd=PROJECT_ROOT,
                stdout=log_handle, stderr=subprocess.STDOUT, start_new_session=True)
            try:
                with open(PID_PATH, 'w', encoding='utf-8') as handle:
                    handle.write(str(process.pid))
            except OSError:
                pass  # 进程号文件仅用于停止服务，写入失败不影响启动
        say('服务已启动，进程号：%d。' % process.pid)
    except Exception as exc:
        _append_log('启动服务失败：%r' % exc)
        say('服务启动失败：%s。详细原因见部署日志。' % _friendly_reason(exc))
        return
    port = _server_port()
    ready = False
    for _attempt in range(6):
        try:
            with socket.create_connection(('127.0.0.1', int(port)), timeout=1):
                ready = True
                break
        except (OSError, ValueError):
            time.sleep(0.5)
    if ready:
        say('服务已就绪。')
    else:
        say('服务进程已启动，但端口尚未就绪；请稍候重试，或查看服务窗口/部署日志。')
    say('本机访问地址：http://127.0.0.1:%s' % port)
    say('局域网访问地址：http://<本机局域网IP>:%s' % port)
    say('默认管理员账号 admin，初始密码 admin123，请登录后立即修改。')


def stop_service(auto_confirm: bool = False) -> None:
    """菜单 8 / --stop：终止占用服务端口的 python 进程。"""
    port = _server_port()
    if not auto_confirm:
        say('注意：这会停止占用端口 %s 的服务进程，未保存的操作将中断。' % port)
        answer = _ask('确认停止服务吗？输入“是”继续，其他输入取消：')
        if answer.strip() not in ('是', '1', 'y', 'Y'):
            say('已取消，服务未停止。')
            return
    pids = set()
    try:
        if os.name == 'nt':
            result = subprocess.run(['netstat', '-ano', '-p', 'tcp'],
                                    capture_output=True, text=True,
                                    encoding='utf-8', errors='replace', timeout=30)
            _append_log(result.stdout or '')
            for line in (result.stdout or '').splitlines():
                parts = line.split()
                if (len(parts) >= 5 and parts[1].endswith(':%s' % port)
                        and parts[3].upper() == 'LISTENING' and parts[4].isdigit()):
                    pids.add(int(parts[4]))
            for pid in pids:
                if pid == os.getpid():
                    continue
                subprocess.run(['taskkill', '/PID', str(pid), '/T', '/F'],
                               capture_output=True, text=True, timeout=30,
                               encoding='utf-8', errors='replace')
        else:
            # 优先使用部署助手写入的进程号，并核对命令行避免误杀复用进程号的进程。
            try:
                with open(PID_PATH, 'r', encoding='utf-8') as handle:
                    recorded = int(handle.read().strip())
                with open('/proc/%d/cmdline' % recorded, 'rb') as handle:
                    command = handle.read().decode('utf-8', 'replace')
                if 'start_server' in command and recorded != os.getpid():
                    pids.add(recorded)
            except (OSError, ValueError):
                pass
            if not pids:
                commands = (
                    (['lsof', '-ti', 'tcp:%s' % port], r'\d+'),
                    (['fuser', '-n', 'tcp', str(port)], r'\d+'),
                    (['ss', '-ltnp', 'sport = :%s' % port], r'pid=(\d+)'),
                )
                for argv, pattern in commands:
                    try:
                        result = subprocess.run(
                            argv, capture_output=True, text=True,
                            encoding='utf-8', errors='replace', timeout=30)
                    except (OSError, subprocess.TimeoutExpired):
                        continue
                    if result.returncode == 0:
                        for token in re.findall(pattern, result.stdout or ''):
                            if int(token) != os.getpid():
                                pids.add(int(token))
                        if pids:
                            break
            for pid in pids:
                subprocess.run(['kill', '-TERM', str(pid)], timeout=30)
            try:
                os.remove(PID_PATH)
            except OSError:
                pass
    except Exception as exc:
        _append_log('停止服务失败：%r' % exc)
        say('停止服务失败：%s。可手动关闭服务窗口后重试。' % _friendly_reason(exc))
        return
    stopped = [pid for pid in pids if pid != os.getpid()]
    if stopped:
        say('已停止 %d 个服务进程。' % len(stopped))
    else:
        say('未找到占用端口 %s 的服务进程；若服务在前台窗口运行，请在该窗口按 Ctrl+C 停止。'
            % port)


def main() -> None:
    """部署助手：支持 --ensure-env / --init 供一键 bat 调用，其余进入菜单。"""
    arguments = sys.argv[1:]
    if '--ensure-env' in arguments:
        try:
            ensure_default_env()
        except Exception as exc:
            _append_log('生成默认配置失败：%r' % exc)
            say('生成默认配置失败：%s。详细原因见部署日志。' % _friendly_reason(exc))
            raise SystemExit(1)
        return
    if '--init' in arguments:
        try:
            if not initialize_database():
                raise SystemExit(1)
        except SystemExit:
            raise
        except Exception as exc:
            _append_log('一键初始化失败：%r' % exc)
            say('一键初始化失败：%s。详细原因见部署日志。' % _friendly_reason(exc))
            raise SystemExit(1)
        return
    if '--stop' in arguments:
        try:
            stop_service(auto_confirm=True)
        except Exception as exc:
            _append_log('停止服务失败：%r' % exc)
            say('停止服务失败：%s。详细原因见部署日志。' % _friendly_reason(exc))
            raise SystemExit(1)
        return

    say('=' * 56)
    say(' 工厂管理系统 · 中文绿色部署助手（无需 Docker、无需安装软件）')
    say('=' * 56)
    actions = {
        '1': check_environment,
        '2': check_dependencies,
        '3': configure_database,
        '4': initialize_database,
        '5': show_machine_code,
        '6': import_license,
        '7': start_service,
        '8': stop_service,
    }
    while True:
        say('')
        say('请选择要执行的操作：')
        say('  1. 查看运行环境（内置 Python / 依赖 / 数据库连通性）')
        say('  2. 依赖自检（已内置，通常无需操作）')
        say('  3. 配置数据库连接（默认 SQLite，可选外部 MySQL）')
        say('  4. 初始化数据库与系统数据')
        say('  5. 查看本机机器码（申请许可用）')
        say('  6. 导入许可文件（可启用强制授权）')
        say('  7. 启动服务')
        say('  8. 停止服务')
        say('  0. 退出')
        try:
            choice = (_ask('请输入选项 0 至 8：') or '').strip()
        except OperationCancelled:
            say('已退出部署助手。')
            break
        if choice == '0':
            say('已退出部署助手。')
            break
        action = actions.get(choice)
        if action is None:
            say('无效选项，请输入 0 至 8 之间的数字。')
            continue
        try:
            action()
        except OperationCancelled as exc:
            say(str(exc) or '已取消当前操作。')
        except Exception as exc:
            _append_log('菜单操作异常：%r' % exc)
            say('操作失败：%s。详细原因见部署日志：%s'
                % (_friendly_reason(exc), LOG_PATH))
        _pause()


if __name__ == '__main__':
    main()
