# -*- coding: utf-8 -*-
"""成本核算：人工费率 / BOM 物料价 / 工单与产品成本 / 落库 / 权限。"""
from conftest import get_csrf, login

from app import db
from app.models.cost import CostConfig, CostRecord
from app.models.material import Material
from app.models.production import BomItem, Process, Product, WorkOrder, WorkOrderStep
from app.models.purchase import (
    PurchaseOrder, PurchaseOrderItem, PurchaseReceipt, PurchaseReceiptItem,
)
from app.models.warehouse import Warehouse
from app.services.cost_service import calculate_work_order_cost, calculate_product_cost


def test_cost_pages(client):
    login(client, 'admin', 'admin123')
    assert client.get('/cost/config').status_code == 200
    assert client.get('/cost/records').status_code == 200
    assert client.get('/cost/calculate').status_code == 200


def test_work_order_cost_calculation(app_ctx, client):
    with app_ctx.app_context():
        cfg = CostConfig.get_or_create(); cfg.labor_rate = 100; db.session.flush()
        m = Material(code='CM001', name='成本物料', unit='个', is_active=True)
        p = Product(code='CPRD001', name='成本产品', unit='个')
        db.session.add_all([m, p]); db.session.flush()
        bom = BomItem(product_id=p.id, material_id=m.id, quantity=2, unit='个')
        proc = Process(code='COP01', name='成本工序', standard_hours=3, is_active=True)
        db.session.add_all([bom, proc]); db.session.flush()
        order = WorkOrder(order_no='WO-COST-001', product_id=p.id, product_name=p.name,
                          quantity=5, status='in_progress', created_by=1)
        db.session.add(order); db.session.flush()
        # 工单步骤实际工时 10 小时
        step = WorkOrderStep(work_order_id=order.id, process_id=proc.id, name=proc.name,
                             seq=1, labor_hours=10)
        db.session.add(step)
        # 采购价 4 元 → 物料成本 = 2 × 4 × 5 = 40；人工 = 10 × 100 = 1000；总 = 1040；单位 = 208
        w = Warehouse(name='成本仓')
        db.session.add(w); db.session.flush()
        po = PurchaseOrder(order_no='PO-COST-001', supplier_name='S', status='received',
                           total_amount=0, created_by=1)
        poi = PurchaseOrderItem(order=po, material_id=m.id, material_name=m.name,
                                quantity=100, unit_price=4, amount=400)
        db.session.add_all([po, poi]); db.session.flush()
        rn = PurchaseReceipt(receipt_no='RN-COST-001', warehouse_id=w.id, status='confirmed', created_by=1)
        ri = PurchaseReceiptItem(receipt=rn, purchase_order_item_id=poi.id,
                                 material_id=m.id, material_name=m.name, quantity=100)
        db.session.add_all([rn, ri]); db.session.commit()

        result = calculate_work_order_cost(order)
        assert abs(result['material_cost'] - 40.0) < 0.01
        assert abs(result['labor_cost'] - 1000.0) < 0.01
        assert abs(result['total_cost'] - 1040.0) < 0.01
        assert abs(result['unit_cost'] - 208.0) < 0.01
        assert result['missing_price'] is False

        login(client, 'admin', 'admin123')
        token = get_csrf(client, '/cost/calculate')
        resp = client.post('/cost/calculate', data={
            'csrf_token': token, 'target': 'work_order',
            'work_order_id': str(order.id), 'product_id': '0', 'quantity': '1', 'save': '1',
        }, follow_redirects=True)
        assert resp.status_code == 200
        rec = CostRecord.query.filter_by(scope='work_order', target_id=order.id).first()
        assert rec is not None
        assert abs(float(rec.total_cost) - 1040.0) < 0.01


def test_product_cost_and_missing_price(app_ctx, client):
    with app_ctx.app_context():
        cfg = CostConfig.get_or_create(); cfg.labor_rate = 50; db.session.flush()
        m = Material(code='CM002', name='无价物料', unit='个', is_active=True)
        p = Product(code='CPRD002', name='无价产品', unit='个')
        db.session.add_all([m, p]); db.session.flush()
        db.session.add(BomItem(product_id=p.id, material_id=m.id, quantity=1, unit='个'))
        db.session.commit()
        result = calculate_product_cost(p, 2)
        assert result['material_cost'] == 0.0
        assert result['missing_price'] is True
        assert 'CPRD002' in result['target_name']


def test_cost_permission_denied_for_staff(client):
    login(client, 'staff1', '123456')
    assert client.get('/cost/records').status_code == 403


def test_preview_then_save_flow_keeps_record_and_log(app_ctx, client):
    """回归：先「重新核算」预览、再点「保存本次核算结果」两步流程必须落库并显示。"""
    with app_ctx.app_context():
        cfg = CostConfig.get_or_create(); cfg.labor_rate = 10; db.session.flush()
        p = Product(code='CPRD-STEP', name='两步流程产品', unit='个')
        db.session.add(p); db.session.flush()
        proc = Process(code='CP-STEP', name='流程工序', standard_hours=1, is_active=True)
        db.session.add(proc); db.session.flush()
        order = WorkOrder(order_no='WO-STEP-001', product_id=p.id, product_name=p.name,
                          quantity=3, status='in_progress', created_by=1)
        db.session.add(order); db.session.flush()
        db.session.add(WorkOrderStep(work_order_id=order.id, process_id=proc.id,
                                     name=proc.name, seq=1, labor_hours=3))
        db.session.commit()
        oid = order.id

        login(client, 'admin', 'admin123')
        token = get_csrf(client, '/cost/calculate')
        # 第一步：重新核算（预览）
        r1 = client.post('/cost/calculate', data={
            'csrf_token': token, 'target': 'work_order',
            'work_order_id': str(oid), 'product_id': '0', 'quantity': '3', 'calc': '1',
        })
        assert r1.status_code == 200 and '核算结果' in r1.get_data(as_text=True)
        # 第二步：保存预览结果（金额一律服务端重算，前端不传金额）
        r2 = client.post('/cost/calculate', data={
            'csrf_token': token, 'target': 'work_order',
            'work_order_id': str(oid), 'product_id': '0', 'quantity': '3', 'save': '1',
        }, follow_redirects=True)
        assert r2.status_code == 200
        body = r2.get_data(as_text=True)
        assert '成本核算结果已保存' in body
        assert '暂无成本记录' not in body
        assert 'WO-STEP-001' in body
        rec = CostRecord.query.filter_by(scope='work_order', target_id=oid).first()
        assert rec is not None and abs(float(rec.total_cost) - 30.0) < 0.01


def test_save_succeeds_when_target_outside_dropdown(app_ctx, client):
    """回归：目标工单在下拉 200 条之外时，保存仍须通过表单校验并落库。"""
    with app_ctx.app_context():
        cfg = CostConfig.get_or_create(); cfg.labor_rate = 2; db.session.flush()
        p = Product(code='CPRD-FAR', name='老工单产品', unit='个')
        db.session.add(p); db.session.flush()
        # 造 205 张工单，让目标（最早的 id）落在下拉 200 条之外
        orders = [WorkOrder(order_no='WO-FAR-%03d' % i, product_id=p.id,
                            product_name=p.name, quantity=1,
                            status='in_progress', created_by=1) for i in range(205)]
        db.session.add_all(orders); db.session.commit()
        old_id = orders[0].id
        assert old_id < orders[-1].id - 200

        login(client, 'admin', 'admin123')
        token = get_csrf(client, '/cost/calculate')
        resp = client.post('/cost/calculate', data={
            'csrf_token': token, 'target': 'work_order',
            'work_order_id': str(old_id), 'product_id': '0', 'quantity': '1', 'save': '1',
        }, follow_redirects=True)
        assert resp.status_code == 200
        assert '成本核算结果已保存' in resp.get_data(as_text=True)
        assert CostRecord.query.filter_by(scope='work_order', target_id=old_id).count() == 1
