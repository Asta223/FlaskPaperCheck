# -*- coding: utf-8 -*-
"""个人头像上传与聊天头像展示回归测试。"""
import base64
import io
import os
import re

import pytest

from app import db
from app.models.chat import ChatMessage
from app.models.user import User
from app.utils.avatar import default_avatar_url, is_avatar_filename
from conftest import PROJECT_ROOT, get_csrf, login

PNG_1X1 = base64.b64decode(
    'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAusB9Wl2VpwAAAAASUVORK5CYII='
)


@pytest.fixture()
def avatar_dir(app, tmp_path, monkeypatch):
    """每个用例使用临时头像目录，不污染项目 data/avatars。"""
    folder = tmp_path / 'avatars'
    folder.mkdir()
    monkeypatch.setitem(app.config, 'AVATAR_FOLDER', str(folder))
    return folder


def _upload(client, token, filename='photo.png', content=PNG_1X1):
    return client.post('/auth/profile', data={
        'form_type': 'avatar',
        'csrf_token': token,
        'avatar': (io.BytesIO(content), filename),
    }, content_type='multipart/form-data', follow_redirects=True)


def _current_user():
    return User.query.filter_by(username='admin').first()


def test_profile_has_avatar_upload_form(client, avatar_dir):
    """个人资料页提供默认头像预览与图片上传控件。"""
    login(client, 'admin', 'admin123')
    resp = client.get('/auth/profile')
    assert resp.status_code == 200
    html = resp.data.decode('utf-8')
    assert 'enctype="multipart/form-data"' in html
    assert 'name="avatar"' in html
    assert 'image/png' in html
    assert 'value="avatar"' in html  # form_type 区分两张表单
    assert '/static/avatar-default.svg' in html


def test_upload_avatar_success_and_served(client, avatar_dir):
    """上传后落库、落盘，资料页与头像读取路由都能访问。"""
    login(client, 'admin', 'admin123')
    token = get_csrf(client, '/auth/profile')
    resp = _upload(client, token)
    assert resp.status_code == 200
    assert '头像上传成功'.encode() in resp.data

    user = _current_user()
    assert is_avatar_filename(user.avatar)
    stored = avatar_dir / user.avatar
    assert stored.is_file()
    assert stored.read_bytes() == PNG_1X1

    html = client.get('/auth/profile').data.decode('utf-8')
    assert '/auth/avatar/' + user.avatar in html

    image_resp = client.get('/auth/avatar/' + user.avatar)
    assert image_resp.status_code == 200
    assert image_resp.data == PNG_1X1


def test_upload_avatar_replaces_old_file(client, avatar_dir):
    """再次上传应替换旧头像文件，不留下孤儿文件。"""
    login(client, 'admin', 'admin123')
    token = get_csrf(client, '/auth/profile')
    _upload(client, token)
    old_name = _current_user().avatar
    assert (avatar_dir / old_name).is_file()

    _upload(client, get_csrf(client, '/auth/profile'), filename='new.jpg')
    new_name = _current_user().avatar
    assert new_name != old_name
    assert new_name.endswith('.jpg')
    assert not (avatar_dir / old_name).exists()
    assert (avatar_dir / new_name).is_file()


@pytest.mark.parametrize('filename, expected', [
    ('note.txt', '头像仅支持 PNG / JPG / GIF / WebP 格式'),
    ('evil.png.exe', '头像仅支持 PNG / JPG / GIF / WebP 格式'),
])
def test_upload_avatar_rejects_bad_extension(client, avatar_dir, filename, expected):
    """非图片扩展名拒绝上传且不落库。"""
    login(client, 'admin', 'admin123')
    token = get_csrf(client, '/auth/profile')
    resp = _upload(client, token, filename=filename)
    assert expected.encode() in resp.data
    assert _current_user().avatar is None
    assert list(avatar_dir.iterdir()) == []


def test_upload_avatar_rejects_empty_and_oversize(client, avatar_dir):
    """空文件与超过 2MB 的图片拒绝，目录不产生文件。"""
    login(client, 'admin', 'admin123')
    token = get_csrf(client, '/auth/profile')
    resp = _upload(client, token, content=b'')
    assert '头像文件为空'.encode() in resp.data

    token = get_csrf(client, '/auth/profile')
    resp = _upload(client, token, content=b'x' * (2 * 1024 * 1024 + 1))
    assert '不能超过 2MB'.encode() in resp.data
    assert _current_user().avatar is None
    assert list(avatar_dir.iterdir()) == []


def test_avatar_route_requires_login(client, avatar_dir):
    """头像读取接口仅登录后可访问。"""
    resp = client.get('/auth/avatar/' + 'a' * 32 + '.png')
    assert resp.status_code == 302
    assert '/auth/login' in resp.headers['Location']


def test_avatar_route_blocks_path_traversal(client, avatar_dir):
    """编码穿越与非白名单文件名一律 404。"""
    login(client, 'admin', 'admin123')
    for path in ['/auth/avatar/..%2f..%2fconfig.py',
                 '/auth/avatar/' + 'a' * 32 + '.php',
                 '/auth/avatar/not-a-uuid.png']:
        assert client.get(path).status_code == 404


def test_avatar_url_falls_back_for_legacy_user(app_ctx):
    """历史用户无头像或脏数据都回退默认头像，不抛异常。"""
    admin = _current_user()
    assert admin.avatar is None
    assert default_avatar_url().endswith('/static/avatar-default.svg')
    admin.avatar = '../../config.py'
    assert admin.avatar and not is_avatar_filename(admin.avatar)


def _topbar_html(html):
    """截取顶栏区域，避免页面其他位置的同名图标干扰断言。"""
    match = re.search(r'<nav class="navbar navbar-light factory-topbar.*?</nav>', html, re.S)
    assert match, '页面未渲染顶栏'
    return match.group(0)


def test_topbar_menu_avatar_css_specificity():
    """菜单头像选择器与顶栏头像同特异性且后置，确保 40px 与粗边框生效。"""
    css_path = os.path.join(PROJECT_ROOT, 'app', 'static', 'app.css')
    with open(css_path, encoding='utf-8') as handle:
        css = handle.read()
    selectors = [s.strip() for s in re.findall(
        r'^([^{}]*\.topbar-avatar--menu[^{}]*)\{', css, re.M)]
    assert selectors == ['.navbar.factory-topbar .topbar-avatar--menu']
    small = css.index('.navbar.factory-topbar .topbar-avatar {')
    large = css.index('.navbar.factory-topbar .topbar-avatar--menu {')
    assert small < large


def test_topbar_shows_default_avatar_without_upload(client, avatar_dir):
    """无头像用户的顶栏按钮与下拉菜单都回退默认头像，不再显示通用图标。"""
    login(client, 'admin', 'admin123')
    html = client.get('/').data.decode('utf-8')
    topbar = _topbar_html(html)
    assert topbar.count('/static/avatar-default.svg') == 2
    assert 'bi-person-circle' not in topbar
    assert 'class="topbar-avatar"' in topbar
    assert 'class="topbar-avatar topbar-avatar--menu"' in topbar
    assert 'topbar-user-menu-name' in topbar
    assert '个人信息' in topbar and '退出登录' in topbar


def test_topbar_shows_uploaded_avatar(client, avatar_dir):
    """已上传头像的用户在顶栏按钮与下拉菜单中展示自己的头像。"""
    login(client, 'admin', 'admin123')
    _upload(client, get_csrf(client, '/auth/profile'))
    avatar = _current_user().avatar
    topbar = _topbar_html(client.get('/').data.decode('utf-8'))
    assert topbar.count('/auth/avatar/' + avatar) == 2
    assert '/static/avatar-default.svg' not in topbar
    assert 'bi-person-circle' not in topbar


def test_chat_shows_avatars_and_api_carries_sender_avatar(client, avatar_dir):
    """聊天会话、同事列表、消息气泡展示头像；增量 API 带 sender_avatar。"""
    login(client, 'admin', 'admin123')
    token = get_csrf(client, '/auth/profile')
    _upload(client, token)
    admin_avatar = _current_user().avatar
    leader = User.query.filter_by(username='leader1').first()
    leader.avatar = 'b' * 32 + '.png'
    db.session.commit()

    token = get_csrf(client, '/chat/?peer_id=%d' % leader.id)
    resp = client.post('/chat/send', data={
        'csrf_token': token, 'receiver_id': str(leader.id), 'content': '头像测试消息'})
    assert resp.status_code == 302

    html = client.get('/chat/?peer_id=%d' % leader.id).data.decode('utf-8')
    assert html.count('class="chat-avatar') >= 4
    assert '/auth/avatar/' + leader.avatar in html
    assert '/auth/avatar/' + admin_avatar in html
    assert 'class="msg-row' in html

    api = client.get('/chat/api/messages?peer_id=%d' % leader.id).get_json()
    assert api['code'] == 0
    msg = api['data']['messages'][-1]
    assert msg['content'] == '头像测试消息'
    assert msg['sender_avatar'].endswith('/auth/avatar/' + admin_avatar)


def test_chat_message_to_dict_default_avatar(app_ctx):
    """无头像发送人的消息 JSON 使用默认头像。"""
    admin = _current_user()
    leader = User.query.filter_by(username='leader1').first()
    msg = ChatMessage(sender_id=leader.id, receiver_id=admin.id, content='默认头像')
    db.session.add(msg)
    db.session.commit()
    assert msg.to_dict()['sender_avatar'].endswith('/static/avatar-default.svg')
