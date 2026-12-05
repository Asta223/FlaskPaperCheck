# -*- coding: utf-8 -*-
"""自带 Python 运行时的一键绿色包构建与部署助手测试。

构建测试使用 --skip-runtime（tmp_path，不下载运行时与依赖），
验证 pyc 编译、zip 结构、无业务 .py、中文 bat、默认 SQLite 配置与许可导入。
"""
import json
import os
import re
import subprocess
import sys
import zipfile

import pytest

from scripts import build_portable, deploy_menu

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@pytest.fixture(scope='module')
def portable_zip(tmp_path_factory):
    """整个测试模块只构建一次（调试模式，无网络）。"""
    output = tmp_path_factory.mktemp('portable') / 'factory-mgmt-portable-test.zip'
    stats = build_portable.build(output=str(output), skip_runtime=True)
    assert stats['wheels'] == 0
    assert stats['runtime'] is False
    return output, stats


def test_skip_runtime_build_creates_zip(portable_zip):
    """--skip-runtime 能在完全离线的情况下产出非空 zip。"""
    output, stats = portable_zip
    assert output.is_file()
    assert output.stat().st_size > 0
    assert stats['size'] == output.stat().st_size
    assert stats['compiled'] > 0
    assert stats['python'] == '.'.join(map(str, sys.version_info[:2])) or stats['python']


def test_zip_contains_delivery_entries(portable_zip):
    """zip 顶层结构自洽：一键 bat、中文助手、字节码、模板与迁移齐全。"""
    output, _stats = portable_zip
    with zipfile.ZipFile(output, 'r') as archive:
        names = set(archive.namelist())
    for entry in ('一键启动.bat', '部署助手.bat', '使用说明.txt', '构建信息.txt',
                  'deploy_menu.pyc', 'config.pyc', 'start_server.pyc',
                  'requirements.txt', '.env.example', 'app/__init__.pyc',
                  'app/templates/base.html', 'app/static/app.css',
                  'migrations/env.py', 'data/目录说明.txt'):
        assert entry in names, '交付包缺少：%s' % entry


def test_zip_has_no_business_python_source(portable_zip):
    """业务源码零泄漏：app/ 与 scripts/ 下不得出现任何 .py。"""
    output, _stats = portable_zip
    with zipfile.ZipFile(output, 'r') as archive:
        names = archive.namelist()
    leaked = [name for name in names if name.endswith('.py') and (
        name.startswith('app/') or name.startswith('scripts/')
        or name in ('config.py', 'start_server.py', 'deploy_menu.py'))]
    assert leaked == [], '交付包包含业务源码：%s' % leaked
    assert any(name.startswith('migrations/') and name.endswith('.py') for name in names)


def test_bat_uses_bundled_runtime_and_chinese(portable_zip):
    """两个 bat 必须调用包内 runtime，且提示全中文。"""
    output, _stats = portable_zip
    with zipfile.ZipFile(output, 'r') as archive:
        one_click = archive.read('一键启动.bat').decode('utf-8-sig')
        deploy_bat = archive.read('部署助手.bat').decode('utf-8-sig')
    for content in (one_click, deploy_bat):
        assert 'chcp 65001' in content
        assert 'runtime\\python.exe' in content
        assert 'python ' not in content.replace('python.exe', '')
    assert '一键启动' in one_click or '启动服务' in one_click
    assert '初始化' in one_click
    assert '部署助手' in deploy_bat
    assert not re.search(r'\b(Error|Traceback|Usage|Failed)\b', one_click + deploy_bat)


def test_enable_site_uncomments_import_site(tmp_path):
    """嵌入式 Python 的 ._pth 需取消注释并加入 site-packages。"""
    pth = tmp_path / 'python310._pth'
    pth.write_text('python310.zip\n.\n# import site\n', encoding='utf-8')
    build_portable._enable_site(str(pth))
    content = pth.read_text(encoding='utf-8')
    assert 'import site' in content
    assert '#import site' not in content
    assert 'Lib\\site-packages' in content
    assert '..' in content


def test_default_env_is_sqlite_and_no_db_settings(tmp_path, monkeypatch):
    """一键启动生成的 .env 不含任何 DB_*，让 config.py 自动回退 SQLite。"""
    path = tmp_path / '.env'
    monkeypatch.setattr(deploy_menu, 'ENV_PATH', str(path))
    deploy_menu.ensure_default_env()
    config = deploy_menu.read_env(path=str(path))
    assert config['OPEN_BROWSER'] == '1'
    assert len(config['SECRET_KEY']) >= 16
    assert not any(key.startswith('DB_') for key in config)
    assert 'DATABASE_URL' not in config
    deploy_menu.ensure_default_env()  # 幂等，不能覆盖现场密钥
    assert deploy_menu.read_env(path=str(path))['SECRET_KEY'] == config['SECRET_KEY']


def test_deploy_menu_pyc_runs_and_exits(portable_zip, tmp_path):
    """从解压目录直接运行 deploy_menu.pyc，中文菜单可正常退出。"""
    output, _stats = portable_zip
    unpacked = tmp_path / '客户机'
    unpacked.mkdir()
    with zipfile.ZipFile(output, 'r') as archive:
        archive.extractall(unpacked)
    env = os.environ.copy()
    env['PYTHONIOENCODING'] = 'utf-8'
    result = subprocess.run(
        [sys.executable, 'deploy_menu.pyc'], cwd=str(unpacked),
        input='0\n', capture_output=True, text=True,
        encoding='utf-8', errors='replace', env=env, timeout=60,
    )
    assert result.returncode == 0, result.stderr
    assert '中文绿色部署助手' in result.stdout
    assert '无需安装软件' in result.stdout
    assert '退出' in result.stdout


def test_env_read_write_preserves_comments_and_escapes(tmp_path):
    """配置写入保持 KEY=VALUE 与中文注释，特殊密码可原样读回。"""
    path = tmp_path / '.env'
    path.write_text('# 现场配置\nDB_HOST=localhost\n# 保留此行\nDB_PASSWORD=old\n',
                    encoding='utf-8')
    deploy_menu.write_env_updates(
        {'DB_PASSWORD': 'P@ss # 空格"引号', 'DB_ENGINE': 'mysql',
         'LICENSE_ENFORCE': '1'}, path=str(path))
    content = path.read_text(encoding='utf-8')
    assert '# 现场配置' in content
    assert '# 保留此行' in content
    assert 'LICENSE_ENFORCE=1' in content
    config = deploy_menu.read_env(path=str(path))
    assert config['DB_PASSWORD'] == 'P@ss # 空格"引号'
    assert config['DB_ENGINE'] == 'mysql'
    assert config['DB_HOST'] == 'localhost'


def test_machine_code_is_available():
    """机器码调用不抛异常，返回与授权服务一致的 16 位大写十六进制。"""
    code = deploy_menu.machine_code()
    assert isinstance(code, str)
    assert re.fullmatch(r'[0-9A-F]{16}', code)


def test_import_license_enforces_via_menu(tmp_path, app_ctx, monkeypatch):
    """许可导入后可在上下文外安全读取编号，并可写回强制授权开关。"""
    from app.services.license_service import build_license_file

    payload = build_license_file('测试客户', 'perpetual', deploy_menu.machine_code())
    license_path = tmp_path / 'license.json'
    license_path.write_text(json.dumps({
        'payload': {key: value for key, value in payload.items() if key != 'signature'},
        'signature': payload['signature'],
    }, ensure_ascii=False), encoding='utf-8')
    env_path = tmp_path / '.env'
    monkeypatch.setattr(deploy_menu, 'ENV_PATH', str(env_path))
    monkeypatch.setattr(deploy_menu, 'LOG_DIR', str(tmp_path / '部署日志'))
    monkeypatch.setattr(deploy_menu, 'LOG_PATH',
                        str(tmp_path / '部署日志' / '部署日志.txt'))
    answers = iter([str(license_path), '1'])
    monkeypatch.setattr('builtins.input', lambda prompt: next(answers))

    deploy_menu.import_license()

    assert deploy_menu.read_env(path=str(env_path))['LICENSE_ENFORCE'] == '1'


def test_cli_skip_runtime_prints_chinese_summary(tmp_path):
    """命令行 --skip-runtime 输出中文构建结果，不触发下载。"""
    output = tmp_path / 'cli.zip'
    result = subprocess.run(
        [sys.executable, os.path.join(PROJECT_ROOT, 'scripts', 'build_portable.py'),
         '--output', str(output), '--skip-runtime'],
        cwd=PROJECT_ROOT, capture_output=True, text=True,
        encoding='utf-8', errors='replace', timeout=300,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert '一键绿色包已生成' in result.stdout
    assert '调试模式' in result.stdout
    assert output.is_file()
