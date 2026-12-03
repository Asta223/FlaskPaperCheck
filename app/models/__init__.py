"""数据模型包：统一 re-export 全部模型，供迁移与业务代码导入。"""
from app.models.user import User, user_roles
from app.models.rbac import Permission, Role, role_permissions
from app.models.org import Department
from app.models.attendance import AttendanceRecord
from app.models.attendance_config import AttendanceConfig
from app.models.shift import Shift
from app.models.production import (BomItem, DefectReason, Process, Product, ProcessRoute,
                                   ProcessRouteItem, WorkOrder, WorkOrderStep)
from app.models.material import Material, MaterialCategory
from app.models.unit import Unit, UnitConversion
from app.models.partner import Customer, Supplier
from app.models.warehouse import Inventory, StockDocument, Warehouse
from app.models.file import FactoryFile, FileCategory, file_role_visibility, \
    file_department_visibility
from app.models.chat import ChatMessage, ConversationRead
from app.models.help import FaqItem
from app.models.i18n import TranslationEntry, LANGUAGES, LANGUAGE_LABELS
from app.models.system import OperationLog, Notification, StockWarningState
from app.models.leave import LeaveRequest
from app.models.overtime import OvertimeRequest
from app.models.ledger import StockLedger
from app.models.sales import SalesOrder, SalesOrderItem, DeliveryNote, DeliveryNoteItem
from app.models.purchase import (PurchaseOrder, PurchaseOrderItem, PurchaseReceipt,
                                 PurchaseReceiptItem)
from app.models.cost import CostConfig, CostRecord
from app.models.payroll import SalaryProfile, SalaryRecord
from app.models.quality import InspectionItem, InspectionOrder
from app.models.stockops import Stocktaking, StocktakingItem, StockTransfer
from app.models.license import LicenseRecord, LicensePayment
from app.models.report import CustomReport
from app.models.label import LabelTemplate

__all__ = [
    'User', 'user_roles',
    'Role', 'Permission', 'role_permissions',
    'Department',
    'AttendanceRecord', 'AttendanceConfig', 'Shift',
    'BomItem', 'DefectReason', 'Process', 'Product', 'ProcessRoute', 'ProcessRouteItem',
    'WorkOrder', 'WorkOrderStep',
    'MaterialCategory', 'Material',
    'Unit', 'UnitConversion',
    'Customer', 'Supplier',
    'Warehouse', 'Inventory', 'StockDocument',
    'FileCategory', 'FactoryFile', 'file_role_visibility', 'file_department_visibility',
    'ChatMessage', 'ConversationRead',
    'FaqItem',
    'TranslationEntry', 'LANGUAGES', 'LANGUAGE_LABELS',
    'OperationLog', 'Notification', 'StockWarningState',
    'LeaveRequest', 'OvertimeRequest', 'StockLedger',
    'SalesOrder', 'SalesOrderItem', 'DeliveryNote', 'DeliveryNoteItem',
    'PurchaseOrder', 'PurchaseOrderItem', 'PurchaseReceipt', 'PurchaseReceiptItem',
    'CostConfig', 'CostRecord',
    'SalaryProfile', 'SalaryRecord',
    'InspectionOrder', 'InspectionItem',
    'Stocktaking', 'StocktakingItem', 'StockTransfer',
    'LicenseRecord', 'LicensePayment',
    'CustomReport',
    'LabelTemplate',
]
