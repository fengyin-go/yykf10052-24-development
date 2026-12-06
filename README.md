# 签名网关

接收签名请求并按证书类型分配签名通道，核验签名结果、记录操作审计和证书轮换。

界面使用 Vue 3 + Vite + TypeScript，服务使用 FastAPI（Python）。
两边各自独立启动，前端 dev server 已关掉自动打开页面，启动后按终端打印的地址手工打开。

## 目录结构

```text
.
├── frontend/                 Vue 3 + Vite + TypeScript 前端
│   ├── src/views/WorkbenchView.vue|tsx  全部模块共享工作台
│   ├── src/data/modules.ts              18个业务模块配置
│   ├── src/api/              统一请求封装
│   └── vite.config.ts        dev server 配置（open: false）
├── backend/                  FastAPI（Python） 后端
│   ├── app/routers/resource.py  通用查询/导出/登记/动作接口
│   ├── app/services/<key>.py    每个模块独立领域逻辑
│   ├── app/services/base.py     共享服务骨架
│   └── app/store.py          内存数据仓库与示例数据
├── .gitignore
└── docker-compose.yml
```

## 启动

### 后端

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
./run.sh
```

健康检查：`curl http://127.0.0.1:8000/api/health`

### 前端

```bash
cd frontend
npm ci
npm run dev
```

前端默认监听 `http://127.0.0.1:5173/`，dev server 不会自动打开浏览器，
需要自己访问。`/api` 由 vite 代理到后端 `http://127.0.0.1:8000`。

## 业务模块

| 模块 | 目录 | 业务对象 | 主要字段 |
| --- | --- | --- | --- |
| 证书管理 | `certificate` | 证书 | 证书编号、证书类型、颁发机构 |
| 签名通道 | `channel` | 通道 | 通道编号、通道类型、当前负载 |
| 签名请求 | `request` | 签名请求 | 请求编号、请求摘要、请求时间 |
| 签名结果 | `result` | 签名结果 | 结果编号、签名值、签名时间 |
| 轮换策略 | `rotate` | 轮换 | 轮换编号、旧证书号、新证书号 |
| 审计记录 | `audit` | 审计 | 审计编号、操作时间、操作类型 |
| 证书吊销 | `revoke` | 吊销 | 吊销编号、证书编号、吊销原因 |
| 签名策略 | `policy` | 策略 | 策略名称、算法类型、密钥长度 |
| 频率限制 | `throttle` | 频率 | 限制编号、请求上限、时间窗口 |
| 时间戳服务 | `timestamp` | 时间戳 | 时间戳编号、签章时间、时间戳令牌 |
| 批量签名 | `batch_sign` | 批量签名 | 批次编号、待签数量、完成数量 |
| 证书链 | `chain` | 证书链 | 链编号、根证书号、中间证书 |
| 在线验证 | `ocsp` | 在线验证 | 验证编号、证书编号、验证时间 |
| 加密机状态 | `hsm` | 加密机 | 设备编号、运行状态、密钥槽数 |
| 密钥备份 | `backup` | 密钥备份 | 备份编号、备份日期、备份方式 |
| 租户隔离 | `tenant` | 租户 | 租户编号、租户名称、签章额度 |
| 异常告警 | `alert` | 告警 | 告警编号、告警类型、告警时间 |
| 批量签章 | `batch` | 批量签章 | 批次编号、任务数量、完成条数 |
| 链上存证 | `notarize` | 存证 | 存证编号、交易哈希、存证时间 |
| 额度管理 | `limit` | 额度 | 额度编号、日剩余量、月剩余量 |

## 在线验证结论更正与审计签收

`ocsp`（在线验证）除原有的验证记录 CRUD 外，另有一条“更正—签收—复核”链路：

| 资源 | 说明 |
| --- | --- |
| `verify_correction` | 验证更正材料（更正编号、原申请编号、轮次、更正结论、补查说明） |
| `verify_signoff` | 签收回条（签收方、采用轮次、采用结论、核对单） |
| `verify_review` | 只面向本轮更正的独立复核（复核范围、受理状态） |
| `verify_todo` | 审计签收确认后同步生成的复核待办 |

专用接口（推荐使用，内部按多表事务处理）：

- `GET /api/verify/application/{原申请编号}`：按原申请查询所用结论、处理中的
  更正、已受理独立补核范围、签收回条与复核待办、是否允许新复核先办、待接手去向。
- `POST /api/verify/corrections`：提交结论更正或补查说明。
- `POST /api/verify/signoffs`：验证端或审计端签收，审计端签收同步复核待办。
- `POST /api/verify/reviews`：受理/批准只面向本轮更正的独立复核。

四个资源同时挂在通用资源路由下，可直接用 `GET /api/verify_correction` 等方式查看。

业务规则：

- 更正按“更正编号 + 原申请编号”唯一保存；同号重复提交只保留一份材料，内容不变时
  不新增变更，补齐缺项时原地补全并记一次变更。
- 更正只对原结论做快照，不回写原申请；已签收的原结论始终按原样可查。
- 更正材料必须同时具备更正结论和补查说明才能签收；缺项时既有签收仍能查旧有效结论，
  新审核不签收不完整材料。
- 审计签收必须选择具体结论（持授权但未选结论时拒绝），且采用轮次、采用结论必须与
  同一轮更正一致，不能组合不同轮的结果与更正说明。
- 审计签收后确认结果同步到复核待办，并在审计记录留一条“审计签收”操作痕迹。
- 独立复核批准后，即使旧申请尚未办结也可以先办；同轮更正已签收后不再重复办理。

前端 `在线验证` 页面下方嵌入同一套查询与提交表单（`frontend/src/views/VerificationPanel.vue`）。

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 各模块的校验和状态流转位于对应的服务文件中。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。
