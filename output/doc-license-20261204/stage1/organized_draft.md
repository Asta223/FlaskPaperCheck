# 许可文件签发说明

授权管理页【导入许可文件】上传的 `.json` 文件**不是系统自动生成的**，而是由实施方根据合同在用 Python 离线工具签发后交给客户的。系统只负责校验文件签名、机器码和有效期，不联网、不向任何外部服务请求授权。

## 1. 文件从哪来

1. 客户在部署服务器上打开【系统管理 → 授权管理】，点【下载机器码】，得到当前服务器的机器码（也可在服务器执行 `python scripts/license_tool.py machine-code`）。
2. 客户把机器码、客户名称、合同类型（一次性结清 / 分期付款）、合同金额与授权期限发给实施方。
3. 实施方在自己的机器上用 `scripts/license_tool.py` 执行 `issue` 命令，生成带 HMAC-SHA256 签名的 JSON 许可文件。
4. 实施方把该文件发给客户，客户在【导入许可文件】里选择并上传，系统校验通过后立即生效。

> 机器码绑定部署服务器；换服务器、虚拟机迁移或重装导致机器码变化时，需要实施方回收旧码并重签。

## 2. 签发命令

以下工具部署在**实施方**环境，不访问客户数据库。

```bash
# 一次性结清：永久买断
python scripts/license_tool.py issue \
  --type perpetual --customer "某某工厂" \
  --fingerprint <客户机器码> \
  --payment-mode one_time --total-amount 28000 \
  -o perpetual.json

# 分期付款：先签发 30 天按月授权
python scripts/license_tool.py issue \
  --type monthly --customer "某某工厂" \
  --fingerprint <客户机器码> --days 30 \
  --payment-mode installment --total-amount 28000 \
  -o monthly.json

# 按月授权续期（同一许可，只延长到期日）
python scripts/license_tool.py renew --file monthly.json --days 30 -o renewed.json

# 签发后先自校验
python scripts/license_tool.py verify --file renewed.json
```

常用参数：

| 参数 | 含义 |
|---|---|
| `--type perpetual` / `--type monthly` | 永久授权 / 按月授权 |
| `--fingerprint` | 客户服务器机器码，必须与导入服务器的机器码一致 |
| `--days` | 按月授权天数；永久授权忽略 |
| `--payment-mode one_time\|installment` | 一次性结清 / 分期付款 |
| `--total-amount` | 合同总金额，分期结清换永久时使用 |
| `--license-no` | 合同或许可编号，便于审计 |
| `--modules` | 授权模块清单，逗号分隔，留空表示全部 |
| `--max-users` | 最大并发用户数，默认 200 |

## 3. 文件格式

许可文件是 UTF-8 JSON，结构如下（示例值，签名不可手工伪造）：

```json
{
  "payload": {
    "license_no": "FY-2026-001",
    "customer_name": "某某工厂",
    "license_type": "monthly",
    "fingerprint": "A1B2C3D4E5F6...",
    "issue_date": "2026-12-03",
    "expire_date": "2027-01-02",
    "modules": "",
    "max_users": 200,
    "payment_mode": "installment",
    "total_amount": 28000.0,
    "paid_amount": 0.0
  },
  "signature": "HMAC-SHA256 签名"
}
```

签名密钥来自环境变量 `LICENSE_SIGNING_KEY`。**签发方与客户方必须使用相同密钥**；该密钥应与 `SECRET_KEY` 分开保管，只交给实施方，不随发布包交付。

## 4. 结清换永久

分期付款授权在客户系统里登记每期付款后，若 `paid_amount >= total_amount`，授权管理页会出现【结清，换发永久授权】按钮。点击后系统把当前许可转为永久类型，之后不再受到期日限制。该操作只改授权记录，不改业务数据。

## 5. 到期与只读

- 按月授权到期后，若 `LICENSE_ENFORCE=1`，系统进入只读模式：可查询、导出、打印，禁止新增、编辑、删除等写操作。
- 到期只限制写入，**不会删除或隐藏业务数据**；导入续期许可后自动恢复。
- 系统记录已见过的最大日期，防止修改服务器时钟续命。

## 6. 常见问题

| 问题 | 处理 |
|---|---|
| 导入提示机器码不匹配 | 客户机器码与许可文件里的 `fingerprint` 不一致，联系实施方重签 |
| 导入提示签名校验失败 | 文件被改动或签发密钥不一致，联系实施方重新签发 |
| 到期后能不能继续查数据 | 可以，只读模式下查询/导出/打印均可用 |
| 分期付款可以跳到永久吗 | 必须先在授权管理页登记付款，结清后才能换发永久授权 |
