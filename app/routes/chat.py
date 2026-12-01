"""站内聊天路由：会话页、发送、JSON API（unread/messages/read，轮询 13s）。"""
from flask import Blueprint, abort, flash, jsonify, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy import or_

from app import csrf, db
from app.forms.chat import ChatSendForm
from app.models.chat import ChatMessage
from app.models.user import User
from app.services import chat_service
from app.services.bulk_delete_service import register_bulk_delete
from app.services.soft_delete_service import mark_deleted
from app.utils.pagination import get_per_page, paginate_items, paginate_latest

bp = Blueprint('chat', __name__, url_prefix='/chat')


@bp.route('/')
@login_required
def index():
    """会话列表 + 聊天窗口（?peer_id= 指定对方）。"""
    peer_id = request.args.get('peer_id', type=int)
    conversations = chat_service.conversation_list(current_user.id)
    conv_pagination = paginate_items(conversations, page_param='conv_page',
                                     per_page_param='conv_per_page')
    peer = db.session.get(User, peer_id) if peer_id else None
    if peer is not None and peer.id == current_user.id:
        peer = None
    if peer is not None:
        chat_service.unhide_conversation(current_user.id, peer.id)

    messages = []
    earliest_id = 0
    has_more = False
    msg_per_page = get_per_page('msg_per_page')
    if peer is not None:
        # 首屏只取最近 msg_per_page 条：倒序多取 1 条判断更早消息，再反转回升序
        max_id = db.session.query(db.func.max(ChatMessage.id)).scalar() or 0
        window = chat_service.pair_messages(current_user.id, peer.id,
                                            before_id=max_id + 1,
                                            limit=msg_per_page + 1)
        has_more = len(window) > msg_per_page
        messages = window[-msg_per_page:]
        earliest_id = messages[0].id if messages else 0
        chat_service.mark_read(current_user.id, peer.id)  # 打开即已读

    q = request.args.get('q', '').strip()
    query = User.query.filter(User.id != current_user.id, User.is_active.is_(True))
    if q:
        like = '%%%s%%' % q
        query = query.filter(or_(User.name.like(like), User.employee_no.like(like),
                                 User.username.like(like)))
    colleague_pagination = paginate_latest(query, User, page_param='colleague_page',
                                           per_page_param='colleague_per_page')
    form = ChatSendForm()
    if peer is not None:
        form.receiver_id.data = peer.id
    last_id = messages[-1].id if messages else 0
    return render_template('chat/index.html', conv_pagination=conv_pagination, peer=peer,
                           messages=messages, colleague_pagination=colleague_pagination,
                           form=form, last_id=last_id, earliest_id=earliest_id,
                           has_more=has_more, q=q, msg_per_page=msg_per_page)


@bp.route('/send', methods=['POST'])
@login_required
def send():
    """发送消息（常规表单 POST，服务端渲染回聊天页）。"""
    form = ChatSendForm()
    if form.validate_on_submit():
        try:
            receiver_id = int(form.receiver_id.data)
        except (TypeError, ValueError):
            receiver_id = 0
        receiver = db.session.get(User, receiver_id)
        if receiver is None or not receiver.is_active or receiver.id == current_user.id:
            flash('接收人不存在或已停用', 'danger')
        else:
            db.session.add(ChatMessage(sender_id=current_user.id, receiver_id=receiver.id,
                                       content=form.content.data.strip()))
            db.session.commit()
            return redirect(url_for('chat.index', peer_id=receiver.id))
    else:
        flash('消息不能为空', 'danger')
    return redirect(url_for('chat.index'))


@register_bulk_delete('chat_conversation', label='最近会话')
def _delete_conversation(peer_id):
    """会话移除统一 handler：仅隐藏本端入口，消息保留且不写日志。"""
    if peer_id == current_user.id:
        return False, '不能移除与自己的会话'
    chat_service.hide_conversation(current_user.id, peer_id)
    return True, '已从最近会话移除，聊天记录仍保留；对方再发消息会重新显示'


@bp.route('/conversations/<int:peer_id>/delete', methods=['POST'])
@login_required
def conversation_delete(peer_id):
    """从最近会话移除：单条入口，与批量删除共用 _delete_conversation。"""
    if peer_id == current_user.id:
        abort(400)
    ok, message = _delete_conversation(peer_id)
    flash(message, 'success' if ok else 'danger')
    return redirect(url_for('chat.index', q=request.args.get('q', '')))


@register_bulk_delete('chat_message', label='聊天消息')
def _delete_message(msg_id):
    """撤回消息统一 handler：仅发送人本人可撤回（软删除+日志）。"""
    msg = db.get_or_404(ChatMessage, msg_id)
    if msg.sender_id != current_user.id:
        return False, '只有发送人本人可以撤回该消息'
    mark_deleted(msg, module='chat', target_type='chat_message',
                 summary='撤回消息#%s（软删除，可在回收站恢复）' % msg_id)
    return True, 'ok'


@bp.route('/messages/<int:msg_id>/delete', methods=['POST'])
@login_required
def message_delete(msg_id):
    """撤回消息：单条入口仍按原 JSON 返回（前端 fetch），失败沿用 abort(403)。"""
    msg = db.get_or_404(ChatMessage, msg_id)
    if msg.sender_id != current_user.id:
        abort(403)
    receiver_id = msg.receiver_id
    ok, _message = _delete_message(msg_id)
    if not ok:
        abort(403)
    return jsonify({'code': 0, 'data': {'id': msg_id, 'peer_id': receiver_id},
                    'message': 'ok'})


@bp.route('/api/unread')
@login_required
def api_unread():
    """JSON：未读总数 + 每会话未读（base.html 13s 轮询）。"""
    return {'code': 0, 'data': chat_service.unread_summary(current_user.id), 'message': 'ok'}


@bp.route('/api/messages')
@login_required
def api_messages():
    """JSON：增量新消息（after_id）或更早历史页（before_id），二者互斥。"""
    peer_id = request.args.get('peer_id', type=int)
    after_id = request.args.get('after_id', 0, type=int)
    before_id = request.args.get('before_id', type=int)
    limit = request.args.get('limit', 20, type=int)
    limit = max(1, min(limit or 20, 100))
    if not peer_id:
        return {'code': 1, 'data': None, 'message': '缺少 peer_id'}, 400

    if before_id is not None and before_id > 0:
        # 历史页：用 before_id+1 作边界再多取 1 条判断 has_more
        window = chat_service.pair_messages(current_user.id, peer_id,
                                            before_id=before_id, limit=limit + 1)
        has_more = len(window) > limit
        # window 为 id 升序：紧邻 before_id 的是末尾 limit 条（取最靠前的更早页）
        msgs = window[-limit:]
        earliest_id = msgs[0].id if msgs else before_id
        return {'code': 0,
                'data': {'messages': [m.to_dict() for m in msgs],
                         'earliest_id': earliest_id, 'has_more': has_more},
                'message': 'ok'}

    # P0 默认分支：after_id 增量，保持原行为（limit 200 默认）
    msgs = chat_service.pair_messages(current_user.id, peer_id, after_id=after_id)
    last_id = msgs[-1].id if msgs else after_id
    return {'code': 0,
            'data': {'messages': [m.to_dict() for m in msgs], 'last_id': last_id},
            'message': 'ok'}


@bp.route('/api/read', methods=['POST'])
@login_required
@csrf.exempt
def api_read():
    """JSON：标记对方→我 的消息为已读。"""
    payload = request.get_json(silent=True) or request.form
    try:
        peer_id = int(payload.get('peer_id', 0))
    except (TypeError, ValueError):
        peer_id = 0
    if not peer_id:
        return {'code': 1, 'data': None, 'message': '缺少 peer_id'}, 400
    chat_service.mark_read(current_user.id, peer_id)
    return {'code': 0, 'data': {'peer_id': peer_id}, 'message': 'ok'}
