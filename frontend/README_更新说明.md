# 箱包成本核算与经营决策系统 · 前端对接版（2026-12-14）

纯静态 HTML + JS 工程，**无需 npm install / 构建**，解压后直接用浏览器打开 `index.html` 即可。

## 一、如何运行与连接后端

1. 解压本压缩包，保持 `bag-cost-web/` 目录结构不变（`css/ js/ pages/` 与 `index.html` 同级）。
2. 双击 `index.html` 打开登录页。
3. 在「后端地址」输入框填写后端地址，默认 `http://127.0.0.1:5000`。
   - **前后端在同一台电脑开发时，用回环地址 `127.0.0.1` 即可**：它不随 Wi‑Fi 切换、开关机、DHCP 重新分配而变化，无需每次改 IP。
   - 只有从手机 / 其它电脑访问时，才需要填后端所在电脑的当前局域网 IP（如 `http://10.133.12.122:5000`），换网络后可能要更新；想固定可在路由器做 DHCP 静态绑定，或用内网穿透得到固定域名。
   - 地址会保存在浏览器 localStorage（键 `bag_api_base`），下次自动带出；想恢复默认，在「联调设置」里清空地址即可。
4. 输入账号密码登录。登录态 token 有效期 2 小时，过期自动跳回登录页。

> 登录失败排查顺序：后端是否启动 → 两台电脑是否同一局域网 / 校园网是否开启 AP 隔离 → 后端 IP 是否变化 → Windows 防火墙 5000 端口是否放行 → 浏览器是否缓存旧地址（可在登录页重新填写）。

## 二、测试账号（密码均为 `123456`）

| 账号 | 角色 | 主要可见模块 |
|---|---|---|
| `admin` | ADMIN 管理员 | 用户与权限、基础档案（款式 / 供应商增删改） |
| `sales01` | SALES 业务员 | 客户、报价、订单（仅本人数据）、销售报表、智能体 |
| `fin01` | FINANCE 财务 | 应收应付、成本核算、经营看板、报表、智能体、新增应付 / 登记与删除收付款 |
| `mgr01` | MANAGER 经理 | 经营看板、报价 / 订单 / 应收应付只读、成本、报表、智能体 |

> 不同角色看到的菜单与按钮不同；调用无权限接口返回 `403 无权限` 属正常现象，不是 bug。

## 三、本次更新内容（相对上一版）

### 1. `js/api-backend.js`：接口封装补全
- 此前仅封装 / 调用 29 个接口，本次补全后端现有全部路由对应的前端方法（订单全套、回款 / 应付全套、看板排行与状态分布、款式 / 客户 / 供应商档案 CRUD、报价详情、用户信息、订单导出等）。
- 统一 `Authorization: Bearer <token>`、12s 超时、401 自动清登录态、分页 `page_size=100` 自动翻页、文件流下载（订单导出 xlsx）。

### 2. 新增 `pages/order.html` 订单管理（销售 / 财务 / 经理）
- 订单列表、关键字 / 客户 / 付款状态 / 订单状态筛选、包含已取消、前端分页。
- 订单详情抽屉（基本信息 + 回款流水 + 回款汇总）。
- 新建订单、编辑（数量 / 单价 / 备注）、状态流转（待发货 → 已发货 → 已完成）、取消（填原因）、删除、导出 xlsx。
- 按钮按角色显隐：写操作仅 SALES；财务 / 经理只读。

### 3. 新增 `pages/archive.html` 基础档案（全部角色，按角色控制读写）
- 三个标签页：款式档案 / 客户档案 / 供应商档案。
- ADMIN：款式、供应商增删改查 + 款式成本查看（`/api/cost/get_by_style`）。
- SALES：客户增删改查（新增客户自动归属本人），款式只读。
- FINANCE / MANAGER：客户、款式只读；供应商只读（用于新增应付选供应商）。

### 4. `js/layout.js`
- 侧边菜单新增「订单管理」「基础档案」。
- 顶栏「账号信息」改为调用 `GET /api/user/info` 展示真实姓名 / 角色 / 用户 ID。

### 5. `pages/fund.html` 应收应付增强
- 应付台账新增「新增应付」弹窗（`POST /api/payable/add`，供应商下拉来自 `/api/supplier/list`）。
- 应付汇总优先使用 `GET /api/payable/summary`（含状态分布）。
- 台账明细抽屉的收付流水支持删除：回款 `POST /api/receive/delete`、付款 `POST /api/payable/pay_delete`，删除后后端自动回滚订单 / 应付状态（仅 FINANCE）。

### 6. `pages/dashboard.html` 看板增强
- 新增「客户销售排行 TOP10」（`GET /api/dashboard/customer_rank`）。
- 新增「订单付款状态分布」环形图（`GET /api/dashboard/order_status`）。

### 7. `pages/quotation.html`
- 报价详情面板新增「同步详情」按钮，调用 `GET /api/quotation/detail` 拉取最新单条并刷新。

## 四、后端配套改动（重要）

为让财务在「新增应付」时能选择供应商，后端 `D:\bag_system\app.py` 中：

- `GET /api/supplier/list` 的权限由 `@require_role("ADMIN")` 调整为 `@require_role("ADMIN", "FINANCE", "MANAGER")`（**仅放开只读列表**；供应商的新增 / 修改 / 删除仍仅 ADMIN）。

若后端以 `debug=True` 运行会自动重载生效；若以其他方式运行，请重启一次 `app.py`。

## 五、目录结构

```
bag-cost-web/
├─ index.html              登录页（含后端地址配置）
├─ css/                    common.css、layout.css
├─ js/
│  ├─ api.js               前端 API 基类 / 工具（Utils、Auth）
│  ├─ api-backend.js       真实后端接口封装（本次主要更新）
│  ├─ layout.js            侧边菜单 / 顶栏 / 权限守卫（本次更新）
│  ├─ mock-data.js         离线演示数据（后端模式下不使用）
│  └─ lib/echarts.min.js   图表库
└─ pages/
   ├─ dashboard.html      经营看板（本次增强）
   ├─ order.html           订单管理（新增）
   ├─ archive.html         基础档案（新增）
   ├─ quotation.html       报价管理（本次增强）
   ├─ cost.html            成本核算
   ├─ fund.html            应收应付（本次增强）
   ├─ report.html          销售报表
   ├─ agent.html           智能体助手
   └─ user.html           用户与权限（ADMIN）
```

## 六、联调说明

- 所有接口响应统一为 `{ "code": 200, "msg": "...", "data": ... }`，`code !== 200` 时前端按 `msg` 弹出错误提示。
- 分页响应 `data: { list, total, page, page_size, total_pages }`。
- 订单导出为文件流（xlsx），前端已处理 `Content-Disposition` 文件名并自动下载。
- 智能体（Coze）对接不在本前端包内，另行参考《智能体对接说明》与接口契约 OpenAPI。
