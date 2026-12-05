# -*- coding: utf-8 -*-
"""Linux x86_64 一键绿色包的构建、结构与部署助手测试。

构建测试使用 --skip-runtime（tmp_path、完全离线），验证 tar.gz 结构、
shell 脚本换行与执行位、业务源码零泄漏、默认 SQLite 与中文提示；
若开发机已构建正式包，再额外校验包内自带 Linux ELF 运行时。
"""
import importlib.util
import os
import re
import subprocess
import sys
import tarfile

import pytest

from scripts import build_linux_portable, deploy_menu

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DELIVERED = os.path.join(
    PROJECT_ROOT, 'dist', 'factory-mgmt-linux-portable-v1.1.0.tar.gz')


@pytest.fixture(scope='module')
def linux_tarball(tmp_path_factory):
    """整个模块只构建一次（调试模式，不下载运行时与依赖）。"""
    output = tmp_path_factory.mktemp('linux-portable') / 'factory-linux-test.tar.gz'
    stats = build_linux_portable.build(output=str(output), skip_runtime=True)
    assert stats['wheels'] == 0
    assert stats['runtime'] is False
    return output, stats


def _members(archive):
    """返回 tar 包内文件名集合。"""
    return {member.name for member in archive.getmembers() if member.isfile()}


def test_debug_build_creates_tarball(linux_tarball):
    """--skip-runtime 能在完全离线的情况下产出非空 tar.gz。"""
    output, stats = linux_tarball
    assert output.is_file()
    assert stats['size'] == output.stat().st_size
    assert stats['compiled'] > 0
    assert stats['one_click'] is True
    assert stats['python'].startswith('3.10.')


def test_tarball_contains_delivery_entries(linux_tarball):
    """包内结构自洽：中文脚本、字节码、模板、静态资源与迁移齐全。"""
    output, _stats = linux_tarball
    with tarfile.open(output, 'r:gz') as archive:
        names = _members(archive)
    for entry in ('一键启动.sh', '部署助手.sh', '停止服务.sh',
                  '使用说明-Linux.txt', '构建信息.txt', 'deploy_menu.pyc',
                  'config.pyc', 'start_server.pyc', 'requirements.txt',
                  '.env.example', 'app/__init__.pyc',
                  'app/templates/base.html', 'app/static/app.css',
                  'migrations/env.py', 'data/目录说明.txt'):
        assert entry in names, '交付包缺少：%s' % entry


def test_tarball_has_no_business_python_source(linux_tarball):
    """业务源码零泄漏：app/ 与 scripts/ 下不得出现任何 .py。"""
    output, _stats = linux_tarball
    with tarfile.open(output, 'r:gz') as archive:
        names = _members(archive)
    leaked = [name for name in names if name.endswith('.py') and (
        name.startswith('app/') or name.startswith('scripts/')
        or name in ('config.py', 'start_server.py', 'deploy_menu.py'))]
    assert leaked == [], '交付包包含业务源码：%s' % leaked
    assert any(name.startswith('migrations/') and name.endswith('.py') for name in names)


def test_shell_scripts_use_bundled_runtime_and_lf(linux_tarball):
    """三个 shell 脚本必须 LF 换行、调用包内运行时、提示全中文。"""
    output, _stats = linux_tarball
    with tarfile.open(output, 'r:gz') as archive:
        contents = {}
        for name in ('一键启动.sh', '部署助手.sh', '停止服务.sh'):
            handle = archive.extractfile(name)
            assert handle is not None
            contents[name] = handle.read().decode('utf-8')
    for name, content in contents.items():
        assert content.startswith('#!/usr/bin/env bash'), name
        assert '\r\n' not in content, name
        assert 'runtime/bin/python3.10' in content, name
        assert 'python3 ' not in content.replace('python3.10', ''), name
    assert 'deploy_menu.pyc --ensure-env' in contents['一键启动.sh']
    assert 'deploy_menu.pyc --init' in contents['一键启动.sh']
    assert 'exec "$PY" start_server.pyc' in contents['一键启动.sh']
    assert 'deploy_menu.pyc --stop' in contents['停止服务.sh']


def test_shell_scripts_keep_executable_bit(linux_tarball):
    """tar 包内 .sh 保留 755 权限，解压后可直接执行。"""
    output, _stats = linux_tarball
    with tarfile.open(output, 'r:gz') as archive:
        modes = {member.name: member.mode for member in archive.getmembers()
                 if member.name.endswith('.sh')}
    assert modes == {'一键启动.sh': 0o755, '部署助手.sh': 0o755,
                     '停止服务.sh': 0o755}


def test_pyc_magic_matches_3_10(linux_tarball):
    """字节码须为 Python 3.10 格式，才能被包内 3.10.11 运行时加载。"""
    output, _stats = linux_tarball
    with tarfile.open(output, 'r:gz') as archive:
        handle = archive.extractfile('app/__init__.pyc')
        assert handle is not None
        assert handle.read(4) == importlib.util.MAGIC_NUMBER


def test_default_env_on_server_disables_browser(tmp_path, monkeypatch):
    """Linux 服务器的默认配置不开浏览器，且保持 SQLite 零配置。"""
    path = tmp_path / '.env'
    monkeypatch.setattr(deploy_menu, 'ENV_PATH', str(path))
    monkeypatch.setattr(deploy_menu, 'default_open_browser', lambda: '0')
    deploy_menu.ensure_default_env()
    config = deploy_menu.read_env(path=str(path))
    assert config['OPEN_BROWSER'] == '0'
    assert len(config['SECRET_KEY']) >= 16
    assert not any(key.startswith('DB_') for key in config)
    assert 'DATABASE_URL' not in config


def test_prefers_bundled_linux_runtime(tmp_path, monkeypatch):
    """部署助手优先找 runtime/bin/python3.10，而不是系统 Python。"""
    runtime = tmp_path / 'runtime' / 'bin'
    runtime.mkdir(parents=True)
    bundled = runtime / 'python3.10'
    bundled.write_bytes(b'')
    monkeypatch.setattr(deploy_menu, 'PROJECT_ROOT', str(tmp_path))
    assert deploy_menu._python_executable() == str(bundled)


def test_build_guide_covers_linux_operations(linux_tarball):
    """中文说明覆盖启动、许可、备份与 systemd 自启。"""
    output, _stats = linux_tarball
    with tarfile.open(output, 'r:gz') as archive:
        guide = archive.extractfile('使用说明-Linux.txt').read().decode('utf-8')
    for keyword in ('bash 一键启动.sh', '机器码', 'factory_mgmt.db',
                    'systemd', 'Ctrl+C'):
        assert keyword in guide


def test_cli_skip_runtime_prints_chinese_summary(tmp_path):
    """命令行 --skip-runtime 输出中文构建结果，不触发下载。"""
    output = tmp_path / 'cli.tar.gz'
    result = subprocess.run(
        [sys.executable, os.path.join(PROJECT_ROOT, 'scripts',
                                      'build_linux_portable.py'),
         '--output', str(output), '--skip-runtime'],
        cwd=PROJECT_ROOT, capture_output=True, text=True,
        encoding='utf-8', errors='replace', timeout=300)
    assert result.returncode == 0, result.stdout + result.stderr
    assert 'Linux 一键绿色包已生成' in result.stdout
    assert '调试模式' in result.stdout
    assert output.is_file()


def test_machine_code_is_stable_across_calls():
    """Linux 机器码必须稳定：WSL 的 uuid.getnode() 每次启动都会变。"""
    from app.services.license_service import machine_fingerprint, stable_machine_id

    assert stable_machine_id() == stable_machine_id()
    assert machine_fingerprint() == machine_fingerprint()
    assert re.fullmatch(r'[0-9A-F]{16}', machine_fingerprint()) is not None


@pytest.mark.skipif(not os.path.isfile(DELIVERED),
                    reason='正式包未构建（仅调试模式）')
def test_delivered_tarball_is_self_contained():
    """正式包必须自带 Linux ELF 运行时与全部离线依赖。"""
    with tarfile.open(DELIVERED, 'r:gz') as archive:
        names = _members(archive)
        handle = archive.extractfile('runtime/bin/python3.10')
        assert handle is not None
        assert handle.read(4) == b'\x7fELF'
    assert sum(1 for name in names if name.startswith('wheels/')) > 10
    assert not any(name.endswith('.py') and (
        name.startswith('app/') or name.startswith('scripts/')) for name in names)
