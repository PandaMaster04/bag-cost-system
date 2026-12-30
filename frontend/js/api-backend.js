/* =========================================================
   后端联调适配层（真实接口）
   接口来源：项目5_前端对接包 / 03_接口契约_OpenAPI.json
   原则：字段与状态一律以后端为准，前端只做展示层聚合
   ========================================================= */
(function () {
  'use strict';

  const AUTH_KEY = 'bag_auth_v1';
  const BASE_KEY = 'bag_api_base';
  // 页面由 Flask 同源托管时，接口用相对路径（空串）：页面从哪个地址打开，接口就请求哪里。
  // 仅当有人手动填写过「联调设置」里的非回环地址（例如另一台机器的 IP）时，才覆盖相对路径。
  const DEFAULT_BASE = '';

  const API_CONFIG = {
    get baseURL() {
      const saved = String(localStorage.getItem(BASE_KEY) || '').trim();
      const loopback = /^https?:\/\/(127\.0\.0\.1|localhost)(:\d+)?$/i.test(saved);
      const onHttp = /^https?:$/i.test(location.protocol);
      // 同源托管（http/https 打开且未保存或只保存了回环地址）→ 走相对路径
      if (onHttp && (!saved || loopback)) return '';
      return (saved || DEFAULT_BASE).replace(/\/+$/, '').replace(/\/api$/i, '');
    },
    set baseURL(v) {
      localStorage.setItem(BASE_KEY, String(v || '').trim().replace(/\/+$/, '').replace(/\/api$/i, '') || DEFAULT_BASE);
    },
    /* 测试账号（密码均为 123456） */
    credential(role) {
      return { sales: 'sales01', finance: 'fin01', manager: 'mgr01', admin: 'admin' }[role] || role;
    }
  };
  window.API_CONFIG = API_CONFIG;

  const ROLE_OF_CODE = { ADMIN: 'admin', SALES: 'sales', FINANCE: 'finance', MANAGER: 'manager' };
  const CODE_OF_ROLE = { admin: 'ADMIN', sales: 'SALES', finance: 'FINANCE', manager: 'MANAGER' };
  const toRole = code => ROLE_OF_CODE[String(code || '').toUpperCase()] || 'sales';
  const toRoleCode = role => CODE_OF_ROLE[role] || 'SALES';

  const num = v => { const n = Number(String(v == null ? 0 : v).replace(/,/g, '')); return isFinite(n) ? n : 0; };
  const round2 = n => Math.round((Number(n) + Number.EPSILON) * 100) / 100;
  const text = (v, d = '') => (v == null || v === '' ? d : String(v));
  const pick = (o, keys, d = '') => {
    for (const k of keys) if (o && o[k] !== undefined && o[k] !== null && o[k] !== '') return o[k];
    return d;
  };
  const listOf = d => (Array.isArray(d) ? d : (d && Array.isArray(d.list) ? d.list : []));
  const today = () => {
    const d = new Date();
    const p = n => String(n).padStart(2, '0');
    return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`;
  };
  /* Flask 会把 date/datetime 序列化成 "Wed, 02 Dec 2026 00:00:00 GMT"，统一转成本地 YYYY-MM-DD */
  const toDate = (v, d = '') => {
    if (v === undefined || v === null || v === '') return d;
    const s = String(v);
    if (/^\d{4}-\d{2}-\d{2}/.test(s)) return s.slice(0, 10);
    const t = new Date(s);
    if (isNaN(t.getTime())) return d;
    const p = n => String(n).padStart(2, '0');
    return `${t.getFullYear()}-${p(t.getMonth() + 1)}-${p(t.getDate())}`;
  };
  const toDateTime = (v, d = '—') => {
    if (v === undefined || v === null || v === '') return d;
    const s = String(v);
    if (/^\d{4}-\d{2}-\d{2} \d{2}:\d{2}/.test(s)) return s.slice(0, 16);
    const t = new Date(s);
    if (isNaN(t.getTime())) return s;
    const p = n => String(n).padStart(2, '0');
    return `${t.getFullYear()}-${p(t.getMonth() + 1)}-${p(t.getDate())} ${p(t.getHours())}:${p(t.getMinutes())}`;
  };
  /* 后端 datetime 被序列化成 "Thu, 24 Dec 2026 23:40:00 GMT"，其中的日期时分本来就是业务本地时间，
     不能交给 new Date 做时区换算，否则整体偏移 8 小时；这里直接按字符串取年月日时分 */
  const toPlainTime = (v, d = '') => {
    if (v === undefined || v === null || v === '') return d;
    const s = String(v);
    const m = s.match(/^[A-Za-z]{3}, (\d{2}) ([A-Za-z]{3}) (\d{4}) (\d{2}):(\d{2})/);
    if (m) {
      const mon = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'].indexOf(m[2]) + 1;
      return `${m[3]}-${String(mon || 1).padStart(2, '0')}-${m[1]} ${m[4]}:${m[5]}`;
    }
    return toDateTime(s, d);
  };
  const dayDiff = (from, to) => Math.max(0, Math.floor((new Date(to + 'T00:00:00') - new Date(from + 'T00:00:00')) / 86400000));
  const monthOf = d => String(d || '').slice(0, 7);
  const agingOf = days => (days <= 0 ? '' : (days <= 30 ? '1—30 天' : (days <= 90 ? '31—90 天' : '90 天以上')));

  /* ---------------- 登录态 ---------------- */
  function readAuth() {
    for (const store of [localStorage, sessionStorage]) {
      const raw = store.getItem(AUTH_KEY);
      if (!raw) continue;
      try { return JSON.parse(raw); } catch (e) { /* ignore */ }
    }
    return null;
  }
  function clearAuth() {
    localStorage.removeItem(AUTH_KEY);
    sessionStorage.removeItem(AUTH_KEY);
  }
  function token() {
    const a = readAuth();
    return (a && (a.api_token || a.token)) || '';
  }

  /* ---------------- 统一请求 ---------------- */
  async function http(path, opts = {}) {
    const query = opts.query
      ? '?' + new URLSearchParams(Object.entries(opts.query).filter(([, v]) => v !== undefined && v !== null && v !== '')).toString()
      : '';
    const headers = { ...(opts.headers || {}) };
    if (!opts.skipAuth) {
      const t = token();
      if (t) headers.Authorization = 'Bearer ' + t;
    }
    if (opts.body !== undefined) headers['Content-Type'] = 'application/json';

    const controller = new AbortController();
    // 默认 12s；Coze 工作流整体分析约 35~44s，调用方可用 opts.timeout 放宽
    const timer = setTimeout(() => controller.abort(), opts.timeout || 12000);
    let res;
    try {
      res = await fetch(API_CONFIG.baseURL + path + query, {
        method: opts.method || 'GET',
        headers,
        body: opts.body === undefined ? undefined : JSON.stringify(opts.body),
        signal: controller.signal
      });
    } catch (e) {
      throw new Error(e && e.name === 'AbortError'
        ? `连接后端超时（${API_CONFIG.baseURL}），请检查后端是否启动、IP 与端口是否正确。`
        : `无法连接后端（${API_CONFIG.baseURL}），请确认后端已启动并在同一局域网。`);
    } finally {
      clearTimeout(timer);
    }

    let json;
    try { json = await res.json(); } catch (e) {
      throw new Error('数据返回异常（HTTP ' + res.status + '）');
    }
    if (json.code === 200) return json.data;

    if (json.code === 401) {
      clearAuth();
      if (!/index\.html$/.test(location.pathname) && !/\/$/.test(location.pathname)) {
        setTimeout(() => location.replace(Auth.loginUrl()), 150);
      }
    }
    const err = new Error(json.msg || ('请求失败（code ' + json.code + '）'));
    err.code = json.code;
    throw err;
  }

  /* 后端 page_size 上限为 100，超过会被重置为 10，因此统一按 100 分页取全量 */
  async function getAll(path, query = {}, size = 100) {
    const first = await http(path, { query: { page: 1, page_size: size, ...query } });
    const rows = listOf(first).slice();
    const pages = Number(first && first.total_pages) || 1;
    for (let p = 2; p <= pages; p++) {
      const d = await http(path, { query: { page: p, page_size: size, ...query } });
      rows.push(...listOf(d));
    }
    return rows;
  }

  /* ---------------- 缓存 ---------------- */
  const cache = new Map();
  async function cached(key, ttl, loader) {
    const hit = cache.get(key);
    if (hit && Date.now() - hit.at < ttl) return hit.value;
    const value = await loader();
    cache.set(key, { at: Date.now(), value });
    return value;
  }
  function invalidate() { cache.clear(); }

  /* ---------------- 基础档案 ---------------- */
  async function loadStyles() {
    return cached('styles', 30000, async () => {
      const rows = await getAll('/api/style/list');
      return rows.map(s => ({
        id: String(s.style_id),
        styleId: num(s.style_id),
        code: text(s.style_code),
        name: text(s.style_name, '未命名款式'),
        category: text(s.material_type, '未分类'),
        spec: text(s.spec, '—'),
        unit: text(s.unit, '个'),
        remark: text(s.remark, ''),
        onSale: Number(s.is_on_sale) !== 0
      }));
    });
  }

  async function loadCostMap() {
    return cached('costMap', 15000, async () => {
      const map = {};
      const role = (Auth.current() || {}).role;
      // /api/cost/list 仅 FINANCE/MANAGER；SALES/ADMIN 直接跳过，避免发出必然 403 的请求。
      // SALES 改走 S/F/M 开放的 /api/cost/calc 按款式补标准成本；ADMIN 无成本查看权限，返回空表。
      const canListCost = role === 'finance' || role === 'manager';
      let rows = null;
      if (canListCost) {
        try {
          rows = await getAll('/api/cost/list');
        } catch (e) {
          /* 异常时退回按款式调用 cost/calc */
          rows = null;
        }
      }
      if (rows) {
        rows.forEach(c => {
          const sid = String(pick(c, ['style_id']));
          map[sid] = {
            costId: num(pick(c, ['cost_id'])),
            material: num(pick(c, ['material_cost'])),
            labor: num(pick(c, ['labor_cost'])),
            overhead: num(pick(c, ['other_cost'])),
            outsourcing: num(pick(c, ['outsource_cost'])),
            total: num(pick(c, ['total_cost'])),
            materialSupId: num(pick(c, ['material_sup_id'])) || null,
            outsourceSupId: num(pick(c, ['outsource_sup_id'])) || null,
            materials: (c.materials || []).map(m => ({
              matId: num(m.mat_id),
              category: text(m.category, '其他'),
              supId: m.sup_id ? String(m.sup_id) : '',
              supName: text(m.sup_name, ''),
              amount: num(m.amount),
              remark: text(m.remark, '')
            })),
            updateTime: toDateTime(pick(c, ['update_time']), '—')
          };
        });
        return map;
      }
      /* 管理员既无 cost/list 也无 cost/calc 权限，直接返回空表 */
      if ((Auth.current() || {}).role === 'admin') return map;
      const styles = await loadStyles();
      for (const s of styles) {
        try {
          const c = await http('/api/cost/calc', { query: { style_id: s.styleId } });
          map[s.id] = {
            costId: 0,
            material: num(c.material_cost),
            labor: num(c.labor_cost),
            overhead: num(c.overhead_cost),
            outsourcing: num(c.outsource_cost),
            total: num(c.total_cost),
            updateTime: ''
          };
        } catch (e) { /* 该款式暂无成本明细 */ }
      }
      return map;
    });
  }

  async function loadCustomers() {
    return cached('customers', 30000, async () => {
      try {
        const rows = await getAll('/api/customer/list');
        return rows.map(c => ({
          id: String(c.cus_id),
          code: text(c.cus_code),
          name: text(c.cus_name, '未命名客户'),
          contact: text(c.contact),
          phone: text(c.phone),
          address: text(c.address),
          region: text(c.address, '—'),
          creditDays: num(pick(c, ['credit_days'], 30)),
          term: num(pick(c, ['credit_days'], 30)),
          status: num(pick(c, ['status'], 1)),
          createdBy: c.created_by != null ? Number(c.created_by) : null,
          salesmanName: text(pick(c, ['salesman_name']), '—'),
          salesmanAccount: text(pick(c, ['salesman_username']), '')
        }));
      } catch (e) {
        /* 列表失败（未登录 / 网络异常 / 无权限）时降级为空数组，避免阻塞报价、订单等页面 */
        return [];
      }
    });
  }

  async function loadSuppliers() {
    const role = (Auth.current() || {}).role;
    // /api/supplier/list 仅财务与管理者可读，业务员/管理员不发这个必然 403 的请求
    if (role !== 'finance' && role !== 'manager') return [];
    return cached('suppliers', 60000, async () => {
      try {
        const rows = await getAll('/api/supplier/list');
        return rows.map(s => ({
          id: String(s.sup_id),
          code: text(s.sup_code),
          name: text(s.sup_name, '未命名供应商'),
          contact: text(s.contact),
          phone: text(s.phone),
          settleType: text(s.settle_type),
          supType: text(s.sup_type, '综合'),
          materialCategory: text(s.material_category, ''),
          status: num(pick(s, ['status'], 1))
        }));
      } catch (e) {
        /* 供应商列表仅 FINANCE / MANAGER 可读 */
        return [];
      }
    });
  }

  async function loadUsers() {
    try { return await getAll('/api/user/list'); } catch (e) { return []; }
  }

  function styleMapOf(styles) {
    const map = {};
    (styles || []).forEach(s => { map[s.id] = s; });
    return map;
  }
  function customerMapOf(customers) {
    const map = {};
    (customers || []).forEach(c => { map[c.id] = c; });
    return map;
  }

  /* ---------------- 订单数据集（订单 + 订单成本快照 / 款式标准成本） ---------------- */
  function mapOrder(o) {
    const snapUnit = pick(o, ['unit_cost']);
    return {
      id: num(pick(o, ['order_id'])),
      no: text(pick(o, ['order_no']), '—'),
      quoNo: text(pick(o, ['quo_no'])),
      customerId: String(pick(o, ['cus_id'])),
      customerName: text(pick(o, ['cus_name']), '—'),
      styleId: String(pick(o, ['style_id'])),
      styleName: text(pick(o, ['style_name']), '—'),
      qty: num(pick(o, ['order_num'])),
      price: num(pick(o, ['order_price'])),
      revenue: num(pick(o, ['order_amount'])),
      date: toDate(pick(o, ['order_date']), today()),
      dueDate: toDate(pick(o, ['due_date'])),
      payStatus: text(pick(o, ['pay_status']), '未收款'),
      status: text(pick(o, ['order_status']), '待发货'),
      cancelApplyStatus: text(pick(o, ['cancel_apply_status']), ''),
      cancelReason: text(pick(o, ['cancel_reason']), ''),
      remark: text(pick(o, ['remark'])),
      createdBy: pick(o, ['created_by']),
      salesmanName: text(pick(o, ['salesman_name']), '—'),
      salesmanAccount: text(pick(o, ['salesman_username']), ''),
      // 下单时点成本快照（迁移前的老数据可能为空，回落到款式当前成本）
      snapUnitCost: snapUnit == null || snapUnit === '' ? null : num(snapUnit),
      snapCost: {
        material: num(pick(o, ['cost_material'])),
        labor: num(pick(o, ['cost_labor'])),
        overhead: num(pick(o, ['cost_other'])),
        outsourcing: num(pick(o, ['cost_outsource']))
      }
    };
  }

  async function orderDataset() {
    return cached('orderDataset', 8000, async () => {
      const [orders, styles, customers, costs] = await Promise.all([
        getAll('/api/order/list', {}, 100),
        loadStyles().catch(() => []),
        loadCustomers().catch(() => []),
        loadCostMap().catch(() => ({}))
      ]);
      const smap = styleMapOf(styles);
      const cmap = customerMapOf(customers);
      const rows = orders.map(mapOrder).map(o => {
        const st = smap[o.styleId] || {};
        const c = costs[o.styleId] || { material: 0, labor: 0, overhead: 0, outsourcing: 0, total: 0 };
        // 成本口径：优先用下单时点快照，保证历史订单毛利不随后续成本调整而变化
        const hasSnap = o.snapUnitCost != null;
        const costUnit = hasSnap ? o.snapUnitCost : num(c.total);
        const unit = hasSnap
          ? { material: o.snapCost.material, labor: o.snapCost.labor, overhead: o.snapCost.overhead, outsourcing: o.snapCost.outsourcing }
          : { material: num(c.material), labor: num(c.labor), overhead: num(c.overhead), outsourcing: num(c.outsourcing) };
        const totalCost = round2(costUnit * o.qty);
        const gross = round2(o.revenue - totalCost);
        return {
          ...o,
          category: st.category || '未分类',
          spec: st.spec || '—',
          customerRegion: (cmap[o.customerId] || {}).region || '—',
          customerTerm: num((cmap[o.customerId] || {}).term, 30),
          costFromSnapshot: hasSnap,
          costUnit,
          totalCost,
          gross,
          margin: o.revenue ? gross / o.revenue : 0,
          cost: {
            material: round2(unit.material * o.qty),
            labor: round2(unit.labor * o.qty),
            overhead: round2(unit.overhead * o.qty),
            outsourcing: round2(unit.outsourcing * o.qty)
          }
        };
      });
      return { rows, styles, customers, costs };
    });
  }

  /* ---------------- 登录 ---------------- */
  const origCurrent = Auth.current.bind(Auth);

  Auth.login = function (username, password, remember) {
    const name = String(username || '').trim();
    if (!name || !password) return Promise.reject(new Error('请输入账号与密码'));
    return http('/api/login', { method: 'POST', body: { username: name, password }, skipAuth: true }).then(data => {
      const user = {
        id: String(data.user_id),
        username: data.username,
        name: data.real_name || data.username,
        role: toRole(data.role_code),
        roleCode: String(data.role_code || '').toUpperCase()
      };
      const auth = { token: data.token, api_token: data.token, user, loginAt: Date.now(), lastActive: Date.now(), remember: !!remember };
      clearAuth();
      (remember ? localStorage : sessionStorage).setItem(AUTH_KEY, JSON.stringify(auth));
      invalidate();
      return auth;
    });
  };

  Auth.logout = function () {
    clearAuth();
    location.href = Auth.loginUrl();
  };

  Auth.current = function () {
    const raw = readAuth();
    if (!raw || !raw.api_token) { clearAuth(); return null; }
    return origCurrent();
  };

  Auth.isLoggedIn = function () {
    const raw = readAuth();
    return !!(raw && raw.api_token && raw.lastActive && Date.now() - raw.lastActive <= 30 * 60 * 1000);
  };

  API.login = Auth.login;
  API.mode = 'backend';
  Object.defineProperty(API, 'BASE_URL', { get: () => API_CONFIG.baseURL });

  /* ---------------- 基础数据 ---------------- */
  API.getMeta = async function () {
    const [styles, costs, customers, suppliers] = await Promise.all([
      loadStyles(), loadCostMap().catch(() => ({})), loadCustomers(), loadSuppliers()
    ]);
    let users = [];
    if ((Auth.current() || {}).role === 'admin') {
      users = (await loadUsers()).map(u => ({
        id: String(pick(u, ['user_id'])),
        username: text(pick(u, ['username'])),
        name: text(pick(u, ['real_name']), pick(u, ['username'])),
        createdAt: toDateTime(pick(u, ['create_time']), '—')
      }));
    }
    return {
      customers,
      products: styles.map(s => ({ ...s, stdUnit: num((costs[s.id] || {}).total) })),
      suppliers,
      users,
      roles: Auth.ROLES
    };
  };

  API.getBadges = async function () {
    return cached('badges', 30000, async () => {
      const role = (Auth.current() || {}).role;
      // 财务看资金类待办；管理者看审批类待办（超红线报价、超期/已发货取消）；业务员看审批通过待转订单
      if (role === 'manager') {
        try {
          const d = await http('/api/approval/pending');
          return { quotePending: num(d && d.quote_count), cancelPending: num(d && d.order_count) };
        } catch (e) {
          return { quotePending: 0, cancelPending: 0 };
        }
      }
      const isFinance = role === 'finance';
      // 业务员：管理者审批通过、还没转订单的报价（提醒其去转单）
      if (role === 'sales') {
        try {
          const d = await http('/api/quotation/approved_mine');
          return { quoteApproved: num(d && d.count) };
        } catch (e) {
          return { quoteApproved: 0 };
        }
      }
      if (!isFinance) return { overdue: 0, pendingCost: 0, receiveApply: 0 };
      let overdue = 0;
      try {
        const o = await http('/api/order/overdue', { query: { page: 1, page_size: 1 } });
        overdue = num(o && o.total);
      } catch (e) { /* 无权限或后端异常时按 0 处理 */ }
      let pendingCost = 0;
      try {
        const [styles, costs] = await Promise.all([loadStyles(), loadCostMap()]);
        pendingCost = styles.filter(s => !(costs[s.id] && num(costs[s.id].total) > 0)).length;
      } catch (e) { /* 无成本查看权限 */ }
      // 收款确认待核销：同样只提示财务
      let receiveApply = 0;
      {
        try {
          const applies = await API.getReceiveApplies({ status: '待确认' });
          receiveApply = (applies || []).length;
        } catch (e) { /* 接口异常按 0 处理 */ }
      }
      return { overdue, pendingCost, receiveApply };
    });
  };

  /* 管理者待审批汇总 GET /api/approval/pending（超红线报价 + 超期/已发货取消申请） */
  API.getApprovalPending = async function () {
    const d = await http('/api/approval/pending');
    return {
      quoteCount: num(d && d.quote_count),
      orderCount: num(d && d.order_count),
      total: num(d && d.total),
      quotes: (d && d.quotes) || [],
      orders: (d && d.orders) || []
    };
  };

  /* ---------------- 经营看板 ---------------- */
  API.getDashboard = async function () {
    // 按角色分组加载：SALES 仅请求其有权限的 monthly_sales / order/list（业务员排行 salesman_rank 由 loadExtras 单独请求）；
    // overview / style_profit / order_status / profit_trend / overdue 为 F/M 专属，sales 不发起请求，避免 403。
    const role = (Auth.current() || {}).role;
    const isFM = role === 'finance' || role === 'manager';
    // KPI / 品类 / 付款分布 / 客户排行统一按「当月」取数；只有趋势图（销售/回款/成本、月度利润）保持全历史
    const curMonth = monthOf(today());
    const mq = { month: curMonth };
    const [overview, monthly, styleProfit, overdue, profitTrend, ds] = await Promise.all([
      isFM ? http('/api/dashboard/overview', { query: mq }).catch(() => null) : Promise.resolve(null),
      http('/api/dashboard/monthly_sales').catch(() => []),
      isFM ? http('/api/dashboard/style_profit', { query: mq }).catch(() => []) : Promise.resolve([]),
      isFM ? http('/api/order/overdue', { query: { page: 1, page_size: 5 } }).catch(() => null) : Promise.resolve(null),
      isFM ? http('/api/dashboard/profit_trend').catch(() => []) : Promise.resolve([]),
      orderDataset().catch(() => ({ rows: [], styles: [], customers: [] }))
    ]);

    const rows = ds.rows || [];
    // KPI 一律按当月订单口径（趋势仍用全历史 rows 计算）
    const kpiRows = rows.filter(o => monthOf(o.date) === curMonth);
    const revenue = kpiRows.length ? round2(kpiRows.reduce((s, o) => s + o.revenue, 0)) : num(overview && overview.total_sales);
    const cost = round2(kpiRows.reduce((s, o) => s + o.totalCost, 0));
    const gross = round2(revenue - cost);
    const margin = revenue ? gross / revenue : 0;

    const codeMap = {};
    (ds.styles || []).forEach(s => { codeMap[s.code] = s; });

    const catMap = {};
    (styleProfit || []).forEach(s => {
      const st = codeMap[s.style_code] || {};
      const key = st.category || '未分类';
      if (!catMap[key]) catMap[key] = { name: key, price: 0, cost: 0, count: 0, lossCount: 0 };
      const g = catMap[key];
      g.price = round2(g.price + num(s.avg_price));
      g.cost = round2(g.cost + num(s.total_cost));
      g.count += 1;
      if (num(s.gross_profit) < 0) g.lossCount += 1;
    });
    const category = Object.values(catMap).map(g => ({
      ...g,
      gross: round2(g.price - g.cost),
      margin: g.price ? (g.price - g.cost) / g.price : 0
    })).sort((a, b) => a.margin - b.margin);

    let trend = (monthly || []).map(m => {
      const month = text(m.month);
      const mrows = rows.filter(o => monthOf(o.date) === month);
      const mcost = round2(mrows.reduce((s, o) => s + o.totalCost, 0));
      const sales = num(m.sales);
      return {
        month, label: Number(month.slice(5)) + ' 月',
        revenue: sales, cost: mcost, received: num(m.received),
        gross: round2(sales - mcost), margin: sales ? (sales - mcost) / sales : 0
      };
    });
    if (!trend.length) {
      const months = [...new Set(rows.map(o => monthOf(o.date)))].sort();
      trend = months.map(month => {
        const mrows = rows.filter(o => monthOf(o.date) === month);
        const rev = round2(mrows.reduce((s, o) => s + o.revenue, 0));
        const cst = round2(mrows.reduce((s, o) => s + o.totalCost, 0));
        return { month, label: Number(month.slice(5)) + ' 月', revenue: rev, cost: cst, received: 0, gross: round2(rev - cst), margin: rev ? (rev - cst) / rev : 0 };
      });
    }

    const overdueList = listOf(overdue).map(r => {
      const dueDate = toDate(pick(r, ['due_date']));
      const days = dayDiff(dueDate, today());
      return {
        customerName: text(pick(r, ['cus_name']), '—'),
        orderNo: text(pick(r, ['order_no']), '—'),
        amount: num(pick(r, ['order_amount'])),
        received: num(pick(r, ['paid_amount'])),
        balance: num(pick(r, ['receivable_amount'])),
        dueDate, overdueDays: days, aging: agingOf(days)
      };
    });

    return {
      kpi: {
        revenue, cost, gross, margin,
        received: num(overview && overview.total_received),
        receivable: num(overview && overview.total_receivable),
        overdueAmount: num(overdue && overdue.overdue_amount),
        overdueCount: num(overdue && overdue.total),
        lossCount: num(overview && overview.loss_style_count),
        orderCount: kpiRows.length || num(overview && overview.order_count),
        quoteCount: num(overview && overview.quo_count),
        shippingCount: kpiRows.filter(o => o.status === '待发货' || o.status === '已发货').length,
        payStatus: (overview && overview.pay_status) || { 未收款: 0, 部分收款: 0, 已收款: 0 }
      },
      trend, category,
      styleProfit: (styleProfit || []).map(s => ({
        name: text(s.style_name, '—'),
        code: text(s.style_code),
        avgPrice: num(s.avg_price),
        totalCost: num(s.total_cost),
        gross: num(s.gross_profit),
        margin: num(s.gross_margin) / 100,
        isLoss: !!s.is_loss
      })),
      profitTrend: (profitTrend || []).map(p => ({
        month: text(p.month),
        label: p.month ? Number(String(p.month).slice(5)) + ' 月' : '',
        sales: num(p.sales),
        cost: num(p.cost),
        gross: num(p.gross_profit),
        margin: num(p.gross_margin) / 100
      })),
      overdueList,
      isFM,
      curMonth,
      note: isFM
        ? 'KPI / 品类毛利 / 付款分布 / 客户排行均为「当月」口径（' + curMonth + '），趋势与月度利润为全历史；成本取款式标准成本 × 订单数量；逾期应收为截至今日快照'
        : '业务员视图：KPI 与排行按「当月」口径（' + curMonth + '），趋势为全历史月度；仅本人订单，成本按款式标准成本 × 订单数量核算'
    };
  };

  /* ---------------- 报价 ---------------- */
  function mapQuote(q, smap, cmap, costs) {
    const styleId = String(pick(q, ['style_id']));
    const cusId = String(pick(q, ['cus_id']));
    const st = smap[styleId] || {};
    const cus = cmap[cusId] || {};
    const price = num(pick(q, ['quote_price']));
    const stdUnit = num((costs[styleId] || {}).total);
    return {
      quoId: num(pick(q, ['quo_id'])),
      id: String(pick(q, ['quo_id'])),
      no: text(pick(q, ['quo_no']), 'Q' + pick(q, ['quo_id'])),
      customerId: cusId,
      customerName: text(pick(q, ['cus_name']), cus.name || '—'),
      customerTerm: num(cus.term, 30),
      styleId,
      productId: styleId,
      productName: text(pick(q, ['style_name']), st.name || '—'),
      category: st.category || '—',
      spec: st.spec || '—',
      qty: num(pick(q, ['quote_num'])),
      price,
      total: num(pick(q, ['total_amount'])),
      date: toDate(pick(q, ['quo_date']), today()),
      status: text(pick(q, ['status']), '待确认'),
      remark: text(pick(q, ['remark'])),
      stdUnit,
      estimateMargin: price ? (price - stdUnit) / price : 0,
      approveStatus: text(pick(q, ['approve_status']), ''),
      applyReason: text(pick(q, ['apply_reason']), ''),
      approveRemark: text(pick(q, ['approve_remark']), ''),
      voidReason: text(pick(q, ['void_reason']), ''),
      voidTime: toPlainTime(pick(q, ['void_time']), ''),
      createdBy: pick(q, ['created_by']),
      salesmanName: text(pick(q, ['salesman_name']), '—'),
      salesmanAccount: text(pick(q, ['salesman_username']), '')
    };
  }

  async function quotationContext() {
    const [styles, customers, costs, quotes] = await Promise.all([
      loadStyles(), loadCustomers(), loadCostMap().catch(() => ({})),
      getAll('/api/quotation/list', {}, 100)
    ]);
    return { styles: styleMapOf(styles), customers: customerMapOf(customers), costs, quotes };
  }

  API.getQuotations = async function (filters = {}) {
    const ctx = await quotationContext();
    let rows = ctx.quotes.map(q => mapQuote(q, ctx.styles, ctx.customers, ctx.costs));
    if (filters.status && filters.status !== '全部') rows = rows.filter(r => r.status === filters.status);
    if (filters.customerId && filters.customerId !== '全部') rows = rows.filter(r => r.customerId === String(filters.customerId));
    if (filters.keyword) {
      const k = String(filters.keyword).trim().toLowerCase();
      rows = rows.filter(r => (r.no + r.customerName + r.productName).toLowerCase().includes(k));
    }
    // 时间筛选：按报价日期（YYYY-MM-DD）
    if (filters.dateFrom) rows = rows.filter(r => String(r.date || '').slice(0, 10) >= filters.dateFrom);
    if (filters.dateTo) rows = rows.filter(r => String(r.date || '').slice(0, 10) <= filters.dateTo);
    rows.sort((a, b) => (b.date + String(b.quoId).padStart(8, '0')).localeCompare(a.date + String(a.quoId).padStart(8, '0')));
    return { rows };
  };

  /* 报价指导价：按款式标准成本 + 建议/红线毛利率算出的建议价与红线价 */
  API.getQuoteGuide = async function (styleId) {
    if (!styleId) return null;
    let data = null;
    try {
      data = await http('/api/quotation/guide_price', { query: { style_id: num(styleId) } });
    } catch (e) {
      return null;
    }
    if (!data) return null;
    return {
      styleId: num(pick(data, ['style_id'])),
      stdUnitCost: num(pick(data, ['std_unit_cost'])),
      targetMargin: num(pick(data, ['target_margin'])),
      redMargin: num(pick(data, ['red_margin'])),
      suggestedPrice: num(pick(data, ['suggested_price'])),
      redLinePrice: num(pick(data, ['red_line_price']))
    };
  };

  API.saveQuotation = async function (payload) {
    const body = {
      quote_price: num(payload.price),
      quote_num: num(payload.qty),
      remark: payload.remark || ''
    };
    if (payload.applyReason) body.apply_reason = payload.applyReason;
    if (!body.quote_price || !body.quote_num) throw new Error('数量与单价必须大于 0');
    let quoId = payload.quoId ? num(payload.quoId) : null;
    let approvalRequired = false;
    if (quoId) {
      const d = await http('/api/quotation/update', { method: 'POST', body: { quo_id: quoId, ...body } });
      approvalRequired = !!(d && (d.approval_required || d.status === '待审批'));
    } else {
      if (!payload.customerId || !payload.productId) throw new Error('请选择客户与款式');
      const data = await http('/api/quotation/add', {
        method: 'POST',
        body: {
          cus_id: num(payload.customerId),
          style_id: num(payload.productId),
          quo_date: payload.date || today(),
          ...body
        }
      });
      quoId = num(pick(data, ['quo_id']));
      approvalRequired = !!pick(data, ['approval_required']);
    }
    invalidate();
    const list = await API.getQuotations({});
    return { quoId, approvalRequired, quote: list.rows.find(q => q.quoId === quoId) || null };
  };

  /* 报价审批：管理者通过 / 驳回（通过后报价置为已确认，由业务员自行转订单） */
  API.approveQuotation = async function (quoId, action, remark) {
    const d = await http('/api/quotation/approve', {
      method: 'POST',
      body: { quo_id: num(quoId), action, remark: remark || '' }
    });
    invalidate();
    return d;
  };

  /* 本人已审批通过、还没转订单的报价 GET /api/quotation/approved_mine */
  API.getApprovedQuotes = async function () {
    const d = await http('/api/quotation/approved_mine');
    return { count: num(d && d.count), quotes: (d && d.quotes) || [] };
  };

  /* 订单取消审批：管理者通过 / 驳回 */
  API.approveOrderCancel = async function (orderId, action, remark) {
    const d = await http('/api/order/cancel_approve', {
      method: 'POST',
      body: { order_id: num(orderId), action, remark: remark || '' }
    });
    invalidate();
    return d;
  };

  API.setQuotationStatus = async function (quoId, status, reason) {
    const body = { quo_id: num(quoId), status };
    if (reason) body.reason = reason;
    await http('/api/quotation/status', { method: 'POST', body });
    invalidate();
    return { quoId: num(quoId), status, reason: reason || '' };
  };

  API.deleteQuotation = async function (quoId) {
    await http('/api/quotation/delete', { method: 'POST', body: { quo_id: num(quoId) } });
    invalidate();
    return { ok: true };
  };

  API.convertQuotation = async function (quoId) {
    const list = await API.getQuotations({});
    const q = list.rows.find(x => x.quoId === num(quoId));
    if (!q) throw new Error('报价单不存在');
    if (q.status === '已转订单') throw new Error('该报价已转为订单，不能重复转单');
    if (q.status === '已失效') throw new Error('报价已失效，不能转订单');
    if (q.approveStatus === '待审批') throw new Error('该报价低于红线价，需管理者审批通过后再转订单');
    const data = await http('/api/order/add', {
      method: 'POST',
      body: {
        cus_id: num(q.customerId),
        style_id: num(q.styleId),
        order_price: q.price,
        order_num: q.qty,
        quo_id: q.quoId,
        remark: '由报价单 ' + q.no + ' 转入'
      }
    });
    invalidate();
    return { orderId: num(pick(data, ['order_id'])), orderNo: text(pick(data, ['order_no'])) };
  };

  /* ---------------- 成本（款式成本明细） ---------------- */
  API.getStyleCosts = async function (filters = {}) {
    const [styles, costs, quotes] = await Promise.all([
      loadStyles(), loadCostMap().catch(() => ({})), getAll('/api/quotation/list', {}, 100).catch(() => [])
    ]);
    const priceMap = {};
    quotes.forEach(q => {
      const sid = String(q.style_id);
      if (!priceMap[sid]) priceMap[sid] = { sum: 0, count: 0 };
      priceMap[sid].sum += num(q.quote_price);
      priceMap[sid].count += 1;
    });

    let rows = styles.map(s => {
      const c = costs[s.id] || {};
      const p = priceMap[s.id] || { sum: 0, count: 0 };
      const avgPrice = p.count ? round2(p.sum / p.count) : 0;
      const total = num(c.total);
      return {
        id: s.id,
        styleId: s.styleId,
        code: s.code,
        name: s.name,
        category: s.category,
        spec: s.spec,
        unit: s.unit,
        remark: s.remark,
        costId: num(c.costId),
        hasCost: total > 0,
        material: num(c.material),
        labor: num(c.labor),
        overhead: num(c.overhead),
        outsourcing: num(c.outsourcing),
        materialSupId: c.materialSupId || null,
        outsourceSupId: c.outsourceSupId || null,
        materials: c.materials || [],
        total,
        updateTime: text(c.updateTime, '—'),
        quoteCount: p.count,
        avgPrice,
        gross: avgPrice ? round2(avgPrice - total) : 0,
        margin: avgPrice ? (avgPrice - total) / avgPrice : 0
      };
    });
    if (filters.keyword) {
      const k = String(filters.keyword).trim().toLowerCase();
      rows = rows.filter(r => (r.code + r.name + r.category).toLowerCase().includes(k));
    }
    rows.sort((a, b) => Number(a.hasCost) - Number(b.hasCost) || a.margin - b.margin);
    return {
      rows,
      summary: {
        total: rows.length,
        withCost: rows.filter(r => r.hasCost).length,
        missing: rows.filter(r => !r.hasCost).length,
        totalCost: round2(rows.reduce((s, r) => s + r.total, 0)),
        lossCount: rows.filter(r => r.hasCost && r.quoteCount && r.margin < 0).length
      }
    };
  };

  API.saveStyleCost = async function (styleId, cost) {
    const values = ['material', 'labor', 'overhead', 'outsourcing'].map(k => num(cost[k]));
    if (values.some(v => v < 0)) throw new Error('成本金额必须为不小于 0 的数字');
    const materials = (cost.materials || []).map(m => ({
      category: m.category || '其他',
      sup_id: m.supId ? num(m.supId) : null,
      amount: round2(num(m.amount)),
      remark: m.remark || ''
    }));
    if (materials.some(m => m.amount < 0)) throw new Error('材料金额必须为不小于 0 的数字');
    const body = {
      style_id: num(styleId),
      labor_cost: round2(values[1]),
      outsource_cost: round2(values[3]),
      other_cost: round2(values[2]),
      outsource_sup_id: cost.outsourceSupId ? num(cost.outsourceSupId) : null,
      materials: materials
    };
    // /api/cost/save：材料成本由材料构成合计得出，与四项成本同一事务写入
    await http('/api/cost/save', { method: 'POST', body });
    invalidate();
    const list = await API.getStyleCosts({});
    return list.rows.find(r => r.id === String(styleId)) || null;
  };

  API.deleteStyleCost = async function (costId) {
    if (!costId) throw new Error('该款式暂无成本明细');
    await http('/api/cost/delete', { method: 'POST', body: { cost_id: num(costId) } });
    invalidate();
    return { ok: true };
  };

  /* ---- 成本批量调价：preview=true 只预览，不落库 ---- */
  API.batchAdjustCost = async function (p) {
    const body = {
      scope: p.scope || { type: 'all' },
      dims: p.dims || [],
      material_categories: p.materialCategories || [],
      mode: p.mode === 'amount' ? 'amount' : 'percent',
      value: num(p.value),
      preview: !!p.preview,
      remark: p.remark || ''
    };
    const d = await http('/api/cost/batch_adjust', { method: 'POST', body, timeout: 30000 });
    if (!p.preview) invalidate();
    return d;
  };
  API.getCostAdjustLogs = async function (limit) {
    return http('/api/cost/adjust_logs', { query: { limit: limit || 5 } });
  };

  /* ---------------- 应收 / 应付 ---------------- */
  async function receivableRows() {
    const [ds, receives] = await Promise.all([
      orderDataset(),
      getAll('/api/receive/list', {}, 100).catch(() => null)
    ]);
    const recMap = {};
    if (receives) {
      receives.forEach(r => {
        const oid = String(pick(r, ['order_id']));
        recMap[oid] = round2((recMap[oid] || 0) + num(pick(r, ['rec_money'])));
      });
    }
    return ds.rows.filter(o => o.status !== '已取消').map(o => {
      const amount = round2(o.revenue);
      let received = recMap[String(o.id)];
      if (received === undefined) received = o.payStatus === '已收款' ? amount : 0;
      received = round2(Math.min(received, amount));
      const dueDate = o.dueDate || o.date;
      const balance = round2(amount - received);
      const overdueDays = balance > 0 ? dayDiff(dueDate, today()) : 0;
      const overdue = overdueDays > 0;
      const statusKey = balance <= 0 ? 'settled' : (overdue ? 'overdue' : (received > 0 ? 'partial' : 'unpaid'));
      return {
        kind: 'AR',
        bizNo: o.no,
        arNo: o.no,
        orderNo: o.no,
        orderId: o.id,
        customerId: o.customerId,
        customerName: o.customerName,
        amount, received, balance,
        dueDate, startDate: o.date,
        term: dueDate ? dayDiff(o.date, dueDate) : 0,
        progress: amount ? Math.min(1, received / amount) : 0,
        overdue, overdueDays, aging: agingOf(overdueDays),
        statusKey,
        status: { settled: '已结清', overdue: '已逾期', partial: '部分收回', unpaid: '未收' }[statusKey]
      };
    });
  }

  async function payableRows() {
    const rows = await getAll('/api/payable/list', {}, 100);
    return rows.map(p => {
      const amount = num(pick(p, ['ap_amount']));
      const paid = round2(num(pick(p, ['paid_amount'])));
      const startDate = toDate(pick(p, ['ap_date']), today());
      const dueDate = toDate(pick(p, ['due_date']), startDate);
      const balance = round2(amount - paid);
      const overdueDays = balance > 0 ? dayDiff(dueDate, today()) : 0;
      const overdue = overdueDays > 0;
      const statusKey = balance <= 0 ? 'settled' : (overdue ? 'overdue' : (paid > 0 ? 'partial' : 'unpaid'));
      return {
        kind: 'AP',
        bizNo: text(pick(p, ['ap_no']), 'AP' + pick(p, ['ap_id'])),
        apNo: text(pick(p, ['ap_no']), 'AP' + pick(p, ['ap_id'])),
        apId: num(pick(p, ['ap_id'])),
        supplierId: String(pick(p, ['sup_id'])),
        supplierName: text(pick(p, ['sup_name']), '—'),
        sourceNo: text(pick(p, ['source_no']), '—'),
        orderId: num(pick(p, ['order_id'])) || null,
        apKind: text(pick(p, ['ap_kind']), ''),
        remark: text(pick(p, ['remark']), ''),
        amount, paid, balance,
        dueDate, startDate,
        term: dueDate ? dayDiff(startDate, dueDate) : 0,
        progress: amount ? Math.min(1, paid / amount) : 0,
        overdue, overdueDays, aging: agingOf(overdueDays),
        statusKey,
        status: { settled: '已结清', overdue: '已逾期', partial: '部分付款', unpaid: '未付' }[statusKey]
      };
    });
  }

  API.getFund = async function (type = 'AR', filters = {}) {
    const isAR = type === 'AR';
    const all = isAR ? await receivableRows() : await payableRows();
    /* 已结清（余额为 0）的记录不再进入台账列表，只计入上方汇总 */
    let rows = all.filter(r => r.balance > 0);
    if (filters.status && filters.status !== '全部') {
      rows = filters.status === '已逾期' ? rows.filter(r => r.overdue) : rows.filter(r => r.status === filters.status);
    }
    if (filters.keyword) {
      const k = String(filters.keyword).trim().toLowerCase();
      rows = rows.filter(r => {
        const party = isAR ? r.customerName : r.supplierName;
        const doc = isAR ? r.orderNo : r.sourceNo;
        return String((party || '') + (doc || '') + r.bizNo).toLowerCase().includes(k);
      });
    }
    /* 排序：余额 / 时间（起算日、到期日） */
    const sortKey = filters.sort || 'default';
    const cmpStr = (a, b) => String(a || '').localeCompare(String(b || ''));
    const sorters = {
      balance_desc: (a, b) => b.balance - a.balance,
      balance_asc: (a, b) => a.balance - b.balance,
      due_asc: (a, b) => cmpStr(a.dueDate, b.dueDate),
      due_desc: (a, b) => cmpStr(b.dueDate, a.dueDate),
      date_desc: (a, b) => cmpStr(b.startDate, a.startDate),
      date_asc: (a, b) => cmpStr(a.startDate, b.startDate),
      amount_desc: (a, b) => b.amount - a.amount
    };
    if (sorters[sortKey]) rows = rows.slice().sort(sorters[sortKey]);

    const paidOf = r => (isAR ? r.received : r.paid);
    const totalAmount = round2(all.reduce((s, r) => s + r.amount, 0));
    const totalPaid = round2(all.reduce((s, r) => s + paidOf(r), 0));
    return {
      type,
      rows,
      summary: {
        totalAmount,
        totalPaid,
        balance: round2(totalAmount - totalPaid),
        overdueAmount: round2(all.filter(r => r.overdue).reduce((s, r) => s + r.balance, 0)),
        overdueCount: all.filter(r => r.overdue).length,
        settledCount: all.filter(r => r.statusKey === 'settled').length,
        partialCount: all.filter(r => r.statusKey === 'partial').length,
        partyCount: new Set(rows.map(r => (isAR ? r.customerId : r.supplierId))).size
      }
    };
  };

  API.addFundRecord = async function (payload) {
    const isAR = payload.type !== 'AP';
    const amount = num(payload.amount);
    if (!(amount > 0)) throw new Error('登记金额必须大于 0');
    const list = await API.getFund(isAR ? 'AR' : 'AP', {});
    const row = list.rows.find(r => r.bizNo === payload.bizNo);
    if (!row) throw new Error('台账记录不存在');
    if (amount > row.balance) throw new Error('登记金额不能超过未结余额 ' + row.balance.toFixed(2));

    if (isAR) {
      await http('/api/receive/add', {
        method: 'POST',
        body: { order_id: row.orderId, rec_money: amount, rec_date: payload.date || today(), remark: payload.note || '' }
      });
    } else {
      await http('/api/payable/pay', {
        method: 'POST',
        body: { ap_id: row.apId, pay_money: amount, pay_date: payload.date || today(), remark: payload.note || '' }
      });
    }
    invalidate();
    const fresh = await API.getFund(isAR ? 'AR' : 'AP', {});
    return fresh.rows.find(r => r.bizNo === payload.bizNo) || row;
  };

  API.getFundRecords = async function (bizNo, type) {
    const isAR = type !== 'AP';
    if (isAR) {
      const rows = await API.getFund('AR', {});
      const row = rows.rows.find(r => r.bizNo === bizNo);
      if (!row) return [];
      const list = await getAll('/api/receive/list', { order_id: row.orderId }, 100).catch(() => []);
      return list.map(r => ({
        id: String(pick(r, ['rec_id'])),
        amount: num(pick(r, ['rec_money'])),
        date: toDate(pick(r, ['rec_date']), today()),
        note: text(pick(r, ['remark']))
      }));
    }
    const rows = await API.getFund('AP', {});
    const row = rows.rows.find(r => r.bizNo === bizNo);
    if (!row) return [];
    const detail = await http('/api/payable/detail', { query: { ap_id: row.apId } }).catch(() => null);
    return listOf(detail && detail.records).map(r => ({
      id: String(pick(r, ['rec_id'])),
      amount: num(pick(r, ['pay_money'])),
      date: toDate(pick(r, ['pay_date']), today()),
      note: text(pick(r, ['remark']))
    }));
  };

  /* ---------------- 报表（订单 × 款式标准成本） ---------------- */
  API.getReport = async function (dimension = 'order', filters = {}) {
    const ds = await orderDataset();
    const from = filters.from || '';
    const to = filters.to || '';
    let rows0 = ds.rows.filter(o => o.status !== '已取消');
    if (from) rows0 = rows0.filter(o => o.date >= from);
    if (to) rows0 = rows0.filter(o => o.date <= to);
    if (filters.category && filters.category !== '全部') rows0 = rows0.filter(o => o.category === filters.category);
    if (filters.customerId && filters.customerId !== '全部') rows0 = rows0.filter(o => o.customerId === String(filters.customerId));

    const totals = { revenue: 0, cost: 0, gross: 0, qty: 0, labor: 0, material: 0, outsourcing: 0, orderCount: rows0.length };
    rows0.forEach(o => {
      totals.revenue = round2(totals.revenue + o.revenue);
      totals.cost = round2(totals.cost + o.totalCost);
      totals.qty += o.qty;
      const cb = o.cost || {};
      totals.labor = round2(totals.labor + num(cb.labor));
      totals.material = round2(totals.material + num(cb.material));
      totals.outsourcing = round2(totals.outsourcing + num(cb.outsourcing));
    });
    totals.gross = round2(totals.revenue - totals.cost);
    totals.margin = totals.revenue ? totals.gross / totals.revenue : 0;

    const group = (keyFn, nameFn) => {
      const map = {};
      rows0.forEach(o => {
        const k = keyFn(o) || '—';
        if (!map[k]) map[k] = { key: k, name: nameFn(o), qty: 0, orderCount: 0, revenue: 0, cost: 0, gross: 0, labor: 0 };
        const g = map[k];
        g.qty += o.qty;
        g.orderCount += 1;
        g.revenue = round2(g.revenue + o.revenue);
        g.cost = round2(g.cost + o.totalCost);
        g.labor = round2(g.labor + num((o.cost || {}).labor));
        g.gross = round2(g.revenue - g.cost);
      });
      return Object.values(map).map(g => ({ ...g, margin: g.revenue ? g.gross / g.revenue : 0 }));
    };

    let rows;
    if (dimension === 'product') {
      rows = group(o => o.styleId, o => o.styleName)
        .map(g => ({
          product: g.name, category: (ds.rows.find(o => o.styleId === g.key) || {}).category || '—',
          qty: g.qty, orderCount: g.orderCount, revenue: g.revenue, cost: g.cost, labor: g.labor,
          gross: g.gross,
          margin: g.margin, share: totals.revenue ? g.revenue / totals.revenue : 0
        }))
        .sort((a, b) => a.margin - b.margin);
    } else if (dimension === 'customer') {
      const cmap = customerMapOf(ds.customers);
      rows = group(o => o.customerId, o => o.customerName)
        .map(g => ({
          customer: g.name, customerId: g.key,
          region: (cmap[g.key] || {}).region || '—',
          qty: g.qty, orderCount: g.orderCount, revenue: g.revenue, cost: g.cost, labor: g.labor, gross: g.gross,
          margin: g.margin, receivableBalance: 0, share: totals.revenue ? g.revenue / totals.revenue : 0
        }))
        .sort((a, b) => b.revenue - a.revenue);
      const fund = await API.getFund('AR', {}).catch(() => null);
      if (fund) {
        const arMap = {};
        fund.rows.forEach(r => { arMap[r.customerId] = round2((arMap[r.customerId] || 0) + r.balance); });
        rows = rows.map(r => ({ ...r, receivableBalance: arMap[r.customerId] || 0 }));
      }
    } else {
      rows = rows0.slice().sort((a, b) => b.date.localeCompare(a.date)).map(o => ({
        id: o.id, no: o.no, date: o.date, customer: o.customerName, customerId: o.customerId,
        product: o.styleName, category: o.category, qty: o.qty, price: o.price,
        revenue: o.revenue, cost: o.totalCost, gross: o.gross, margin: o.margin,
        status: o.status, payStatus: o.payStatus
      }));
    }

    return {
      dimension, rows, totals,
      range: { from: from || '—', to: to || '—' },
      orderCount: rows0.length
    };
  };

  /* ---------------- 智能体（/api/agent/overview） ---------------- */
  API.chat = async function (question) {
    const q = String(question || '').trim();
    const started = Date.now();
    if (/汇率|股价|股票|天气|房价|油价|宏观经济|预测明年/.test(q)) {
      return {
        intent: '超出范围', type: 'refusal',
        conclusion: '这个问题超出系统数据范围。我只能依据系统内的订单、成本、报价、应收应付数据回答经营问题。',
        table: null,
        suggestions: ['改为询问“哪些款式在亏损”', '或查看“本月应收逾期情况”'],
        range: '—', source: '/api/agent/overview', elapsed: '0.0'
      };
    }

    const ov = await http('/api/agent/overview').catch(() => null);
    if (!ov) throw new Error('无法获取智能体聚合数据（需要业务员/财务/管理者角色）');
    const elapsed = ((Date.now() - started) / 1000).toFixed(1);
    const base = {
      range: text(ov.generate_time, '系统实时数据'),
      source: '/api/agent/overview',
      elapsed
    };
    const summary = ov.order_summary || {};
    const month = ov.month || {};
    const styles = Array.isArray(ov.style_profit_list) ? ov.style_profit_list : [];
    const lossStyles = Array.isArray(ov.loss_styles) ? ov.loss_styles : [];
    const rank = Array.isArray(ov.customer_receivable_rank) ? ov.customer_receivable_rank : [];
    const money = v => '¥' + num(v).toFixed(2);

    if (/亏损|亏本|负毛利/.test(q)) {
      return {
        ...base, intent: '查询', type: 'query',
        conclusion: `后端聚合数据中有 ${lossStyles.length} 个亏损款式，合计负毛利 ${money(lossStyles.reduce((s, x) => s + num(x.gross_profit), 0))}。建议优先复核这些款式的报价与材料成本。`,
        table: {
          columns: ['款式编码', '款式', '标准成本', '报价均价', '毛利'],
          rows: lossStyles.map(s => [text(s.style_code), text(s.style_name), money(s.total_cost), money(s.avg_quote_price), money(s.gross_profit)])
        },
        suggestions: ['核对亏损款式的材料采购价与标准成本', '对负毛利报价重新审批', '减少低毛利款式接单']
      };
    }
    if (/应收|逾期|回款|欠款|现金流/.test(q)) {
      return {
        ...base, intent: '查询', type: 'query',
        conclusion: `订单数 ${num(summary.order_count)} 个，订单总额 ${money(summary.total_order_amount)}，已回款 ${money(summary.total_received)}，应收余额 ${money(summary.receivable_amount)}。客户欠款排行如下，建议优先跟进大额客户。`,
        table: {
          columns: ['客户', '订单数', '订单金额', '已回款', '应收'],
          rows: rank.slice(0, 8).map(r => [text(r.cus_name), num(r.order_count), money(r.order_amount), money(r.paid_amount), money(r.receivable)])
        },
        suggestions: ['按逾期天数排序跟进客户', '核对回款流水与订单核销', '对高风险客户控制账期']
      };
    }
    if (/报价|状态|待确认/.test(q)) {
      const dist = Array.isArray(ov.quote_status_distribution) ? ov.quote_status_distribution : [];
      return {
        ...base, intent: '查询', type: 'query',
        conclusion: `当前报价单状态分布如下，共 ${dist.reduce((s, x) => s + num(x.cnt), 0)} 张报价单。`,
        table: {
          columns: ['状态', '数量'],
          rows: dist.map(x => [text(x.status), num(x.cnt)])
        },
        suggestions: ['待确认报价及时跟进客户', '已失效报价重新出价', '已转订单报价核对订单金额']
      };
    }
    if (/款式|毛利|成本|利润/.test(q)) {
      return {
        ...base, intent: '查询', type: 'query',
        conclusion: `按款式看，当前毛利率最低的是 ${styles.slice().sort((a, b) => num(a.gross_margin) - num(b.gross_margin)).slice(0, 3).map(s => text(s.style_name)).join('、')}，建议优先复核其标准成本。`,
        table: {
          columns: ['款式', '标准成本', '报价均价', '毛利', '毛利率'],
          rows: styles.slice().sort((a, b) => num(a.gross_margin) - num(b.gross_margin)).slice(0, 8).map(s => [
            text(s.style_name), money(s.total_cost), money(s.avg_quote_price), money(s.gross_profit),
            (num(s.gross_margin)).toFixed(1) + '%'
          ])
        },
        suggestions: ['复核低毛利款式的材料成本', '按当前成本重新测算最低售价', '与客户协商调整成交价']
      };
    }
    return {
      ...base, intent: '查询', type: 'query',
      conclusion: `后端聚合数据：订单 ${num(summary.order_count)} 个，总额 ${money(summary.total_order_amount)}，已回款 ${money(summary.total_received)}，应收 ${money(summary.receivable_amount)}；本月销售 ${money(month.month_sales)}，本月回款 ${money(month.month_received)}。`,
      table: {
        columns: ['指标', '数值'],
        rows: [
          ['订单数', num(summary.order_count)],
          ['订单总额', money(summary.total_order_amount)],
          ['已回款', money(summary.total_received)],
          ['应收余额', money(summary.receivable_amount)],
          ['本月销售', money(month.month_sales)],
          ['本月回款', money(month.month_received)],
          ['亏损款式', lossStyles.length + ' 个']
        ]
      },
      suggestions: ['查看款式毛利明细定位亏损款', '跟进应收逾期客户', '对低毛利款式重新核价']
    };
  };

  /* ---------------- 智能体对话（真实 Coze，经后端 /api/agent/chat 代理） ---------------- */
  // 后端负责带 COZE_PAT 调 Coze（发起→轮询→取 answer），前端只传问题，令牌不暴露给浏览器。
  // 超时放宽到 90s（工作流整体分析约 35~44s）。返回 {answer, chatId, conversationId, elapsed}。
  API.agentChat = async function (question, conversationId) {
    const q = String(question || '').trim();
    if (!q) throw new Error('问题不能为空');
    const data = await http('/api/agent/chat', {
      method: 'POST',
      timeout: 90000,
      body: { question: q, conversation_id: conversationId || null }
    });
    const ans = (data && data.answer) || {
      intent: '查询', type: 'query', conclusion: '智能体未返回有效回答。', source: 'Coze 箱包经营分析顾问', elapsed: ''
    };
    return {
      ...ans,
      chatId: data.chat_id || '',
      conversationId: data.conversation_id || '',
      elapsed: data.elapsed || ans.elapsed || ''
    };
  };

  /* ---------------- 用户（ADMIN） ---------------- */
  API.getUsers = async function (filters = {}) {
    const query = {};
    if (filters.keyword) query.keyword = filters.keyword;
    const data = await http('/api/user/list', { query: { page: 1, page_size: 100, ...query } });
    const rows = listOf(data).map(u => ({
      id: String(pick(u, ['user_id'])),
      username: text(pick(u, ['username'])),
      name: text(pick(u, ['real_name']), pick(u, ['username'])),
      role: toRole(pick(u, ['role_code'])),
      roleCode: text(pick(u, ['role_code'])),
      status: Number(pick(u, ['status'], 1)) === 0 ? 0 : 1,
      createdAt: toDateTime(pick(u, ['create_time']), '—')
    }));
    return { rows, summary: { total: num(data && data.total) || rows.length } };
  };

  API.saveUser = async function (payload) {
    if (!payload.username || !payload.name || !payload.role) throw new Error('账号、姓名与角色不能为空');
    if (!/^[a-zA-Z][a-zA-Z0-9_]{2,19}$/.test(payload.username)) throw new Error('账号需以字母开头，3—20 位字母、数字或下划线');
    await http('/api/user/add', {
      method: 'POST',
      body: {
        username: payload.username,
        password: payload.password || '123456',
        real_name: payload.name,
        role_code: toRoleCode(payload.role)
      }
    });
    invalidate();
    return { ok: true };
  };

  /* 修改用户资料 POST /api/user/update（ADMIN；不改密码，密码仍走 resetPassword） */
  API.updateUser = async function (payload) {
    if (!payload.id) throw new Error('缺少用户 ID');
    if (!payload.name || !payload.role) throw new Error('姓名与角色不能为空');
    const body = {
      user_id: num(payload.id),
      real_name: payload.name,
      role_code: toRoleCode(payload.role),
      status: payload.status === 0 || payload.status === '0' ? 0 : 1
    };
    await http('/api/user/update', { method: 'POST', body });
    invalidate();
    return { ok: true };
  };

  API.resetPassword = async function (id, password) {
    const pwd = password || '123456';
    await http('/api/user/reset_pwd', { method: 'POST', body: { user_id: num(id), new_password: pwd } });
    return { password: pwd };
  };

  /* ============================================================
     补全段：覆盖后端全部 54 个接口（此前未接的 25 个 + 页面所需列表/新增）
     ============================================================ */

  /* ---- 当前登录人信息 GET /api/user/info（所有登录角色） ---- */
  API.getUserInfo = async function () {
    return http('/api/user/info');
  };

  /* ---- 报价详情 GET /api/quotation/detail（复用 mapQuote 映射为前端行） ---- */
  API.getQuotationDetail = async function (quoId) {
    const d = await http('/api/quotation/detail', { query: { quo_id: num(quoId) } });
    if (!d) return null;
    const ctx = await quotationContext().catch(() => ({ styles: {}, customers: {}, costs: {} }));
    return mapQuote(d, ctx.styles, ctx.customers, ctx.costs);
  };

  /* ---- 订单列表（分页 + 后端支持的筛选） ---- */
  API.getOrders = async function (filters = {}, page = 1, pageSize = 100) {
    const query = { page, page_size: pageSize };
    if (filters.cusId) query.cus_id = num(filters.cusId);
    if (filters.payStatus) query.pay_status = filters.payStatus;
    if (filters.includeCancel) query.include_cancel = 1;
    const data = await http('/api/order/list', { query });
    const rows = listOf(data).map(mapOrder);
    return {
      rows,
      total: num(data.total),
      page: num(data.page),
      pageSize: num(data.page_size),
      totalPages: num(data.total_pages)
    };
  };

  /* ---- 逾期应收列表 GET /api/order/overdue（仅 FINANCE/MANAGER；自动翻页取全部） ---- */
  API.getOverdueOrders = async function (filters = {}) {
    const query = { page: 1, page_size: 100 };
    if (filters.cusId) query.cus_id = num(filters.cusId);
    const first = await http('/api/order/overdue', { query });
    const rows = listOf(first).slice();
    const pages = Number(first && first.total_pages) || 1;
    for (let p = 2; p <= pages; p++) {
      const d = await http('/api/order/overdue', { query: { ...query, page: p } });
      rows.push(...listOf(d));
    }
    return {
      rows,
      total: num(first && first.total) || rows.length,
      overdueAmount: num(first && first.overdue_amount)
    };
  };

  /* ---- 新增订单 POST /api/order/add（日期/单号/到期日由后端生成） ---- */
  API.addOrder = async function (p) {
    const body = {
      cus_id: num(p.customerId),
      style_id: num(p.styleId),
      order_price: num(p.price),
      order_num: num(p.qty),
      remark: p.remark || ''
    };
    if (p.quoId) body.quo_id = num(p.quoId);
    const d = await http('/api/order/add', { method: 'POST', body });
    invalidate();
    return d;
  };

  /* ---- 订单详情 GET /api/order/detail ---- */
  API.getOrderDetail = async function (orderId) {
    return http('/api/order/detail', { query: { order_id: num(orderId) } });
  };

  /* ---- 订单更新 POST /api/order/update ---- */
  API.updateOrder = async function (p) {
    const body = { order_id: num(p.orderId) };
    if (p.orderPrice !== undefined && p.orderPrice !== null && p.orderPrice !== '') body.order_price = num(p.orderPrice);
    if (p.orderNum !== undefined && p.orderNum !== null && p.orderNum !== '') body.order_num = num(p.orderNum);
    if (p.remark !== undefined) body.remark = p.remark || '';
    const d = await http('/api/order/update', { method: 'POST', body });
    invalidate();
    return d;
  };

  /* ---- 订单状态流转 POST /api/order/status（待发货/已发货/已完成） ---- */
  API.setOrderStatus = async function (orderId, orderStatus) {
    const d = await http('/api/order/status', { method: 'POST', body: { order_id: num(orderId), order_status: orderStatus } });
    invalidate();
    return d;
  };

  /* ---- 订单取消 POST /api/order/cancel（有回款会被后端拦截） ---- */
  API.cancelOrder = async function (orderId, cancelReason) {
    const d = await http('/api/order/cancel', { method: 'POST', body: { order_id: num(orderId), cancel_reason: cancelReason || '' } });
    invalidate();
    return d;
  };

  /* ---- 订单删除 POST /api/order/delete（有收款记录会被拦截） ---- */
  API.deleteOrder = async function (orderId) {
    const d = await http('/api/order/delete', { method: 'POST', body: { order_id: num(orderId) } });
    invalidate();
    return d;
  };

  /* ---- 订单导出 GET /api/order/export（后端返回 xlsx 文件流，需带 token） ---- */
  API.exportOrders = async function (query = {}) {
    const q = {};
    if (query.cusId) q.cus_id = num(query.cusId);
    if (query.payStatus) q.pay_status = query.payStatus;
    if (query.includeCancel) q.include_cancel = 1;
    if (query.startDate) q.start_date = query.startDate;
    if (query.endDate) q.end_date = query.endDate;
    const qs = new URLSearchParams(q).toString();
    const res = await fetch(API_CONFIG.baseURL + '/api/order/export' + (qs ? '?' + qs : ''), {
      method: 'GET',
      headers: { Authorization: 'Bearer ' + token() }
    });
    if (!res.ok) {
      let msg = '导出失败（HTTP ' + res.status + '）';
      try { const j = await res.json(); if (j.msg) msg = j.msg; } catch (e) { /* 非 JSON */ }
      throw new Error(msg);
    }
    const blob = await res.blob();
    const disposition = res.headers.get('Content-Disposition') || '';
    let filename = '销售订单.xlsx';
    const m = /filename\*?=(?:UTF-8'')?["']?([^"';]+)/i.exec(disposition);
    if (m) { try { filename = decodeURIComponent(m[1]); } catch (e) { filename = m[1]; } }
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url; a.download = filename; document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 4000);
    return { ok: true, filename };
  };

  /* ---- 回款汇总 GET /api/receive/summary ---- */
  API.getReceiveSummary = async function (orderId) {
    return http('/api/receive/summary', { query: { order_id: num(orderId) } });
  };

  /* ---- 订单关联应付款与付款流水 GET /api/order/payables ---- */
  API.getOrderPayables = async function (orderId) {
    return http('/api/order/payables', { query: { order_id: num(orderId) } });
  };

  /* ---- 删除回款记录 POST /api/receive/delete（自动回滚订单付款状态） ---- */
  API.deleteReceive = async function (recId) {
    const d = await http('/api/receive/delete', { method: 'POST', body: { rec_id: num(recId) } });
    invalidate();
    return d;
  };

  /* ---- 收款确认申请：列表 GET /api/receive/apply/list ---- */
  API.getReceiveApplies = async function (query = {}) {
    const q = {};
    if (query.orderId) q.order_id = num(query.orderId);
    if (query.status) q.status = query.status;
    const rows = await http('/api/receive/apply/list', { query: q });
    return Array.isArray(rows) ? rows : [];
  };

  /* ---- 收款确认申请：业务员提交 POST /api/receive/apply ---- */
  API.applyReceive = async function (p) {
    const d = await http('/api/receive/apply', {
      method: 'POST',
      body: {
        order_id: num(p.orderId),
        apply_money: num(p.money),
        apply_date: p.date || today(),
        remark: p.remark || ''
      }
    });
    return d;
  };

  /* ---- 收款确认申请：财务核销/驳回 POST /api/receive/apply/handle ---- */  API.handleReceiveApply = async function (applyId, action, remark) {
    const d = await http('/api/receive/apply/handle', {
      method: 'POST',
      body: { apply_id: num(applyId), action, remark: remark || '' }
    });
    invalidate();
    return d;
  };

  /* ---- 新增应付单 POST /api/payable/add（FINANCE） ---- */
  API.addPayable = async function (p) {
    const body = {
      sup_id: num(p.supplierId),
      ap_amount: num(p.amount),
      ap_date: p.apDate || today(),
      due_date: p.dueDate || '',
      source_no: p.sourceNo || '',
      remark: p.remark || ''
    };
    const d = await http('/api/payable/add', { method: 'POST', body });
    invalidate();
    return d;
  };

  /* ---- 编辑应付单 POST /api/payable/update（仅未付款） ---- */
  API.updatePayable = async function (p) {
    const d = await http('/api/payable/update', {
      method: 'POST', body: {
        ap_id: num(p.apId),
        sup_id: num(p.supplierId),
        ap_amount: num(p.amount),
        ap_date: p.apDate || today(),
        due_date: p.dueDate || '',
        source_no: p.sourceNo || '',
        remark: p.remark || ''
      }
    });
    invalidate();
    return d;
  };

  /* ---- 删除应付单 POST /api/payable/delete（仅未付款） ---- */
  API.deletePayable = async function (apId) {
    const d = await http('/api/payable/delete', { method: 'POST', body: { ap_id: num(apId) } });
    invalidate();
    return d;
  };

  /* ---- 按订单自动生成应付 POST /api/payable/generate_from_order（FINANCE） ---- */
  API.generatePayableFromOrder = async function (orderId) {
    const d = await http('/api/payable/generate_from_order', { method: 'POST', body: { order_id: num(orderId) } });
    invalidate();
    return d;
  };

  /* ---- 删除付款记录 POST /api/payable/pay_delete（自动回滚应付状态） ---- */
  API.deletePayRecord = async function (recId) {
    const d = await http('/api/payable/pay_delete', { method: 'POST', body: { rec_id: num(recId) } });
    invalidate();
    return d;
  };

  /* ---- 应付汇总 GET /api/payable/summary ---- */
  API.getPayableSummary = async function () {
    return http('/api/payable/summary');
  };

  /* ---- 看板：客户销售排行 GET /api/dashboard/customer_rank（F/M；month=YYYY-MM 时按当月） ---- */
  API.getCustomerRank = async function (month) {
    const rows = await http('/api/dashboard/customer_rank', { query: month ? { month } : {} });
    return Array.isArray(rows) ? rows : [];
  };

  /* ---- 看板：业务员销售排行 GET /api/dashboard/salesman_rank（S/F/M；month=YYYY-MM 时按当月，SALES 恒为本人当月） ---- */
  API.getSalesmanRank = async function (month) {
    const rows = await http('/api/dashboard/salesman_rank', { query: month ? { month } : {} });
    return Array.isArray(rows) ? rows : [];
  };

  /* ---- 看板：订单付款状态分布 GET /api/dashboard/order_status（month 可选） ---- */
  API.getOrderStatusDist = async function (month) {
    const rows = await http('/api/dashboard/order_status', { query: month ? { month } : {} });
    return Array.isArray(rows) ? rows : [];
  };

  /* ---- 看板：月度利润趋势 GET /api/dashboard/profit_trend（F/M） ---- */
  API.getProfitTrend = async function () {
    const rows = await http('/api/dashboard/profit_trend');
    return Array.isArray(rows) ? rows : [];
  };

  /* ---- 基础档案：款式列表（复用缓存） ---- */
  API.listStyles = async function () { return loadStyles(); };
  /* ---- 基础档案：客户列表（复用缓存） ---- */
  API.listCustomers = async function () { return loadCustomers(); };
  /* ---- 基础档案：供应商列表（复用缓存） ---- */
  API.listSuppliers = async function () { return loadSuppliers(); };

  /* ---- 款式 CRUD（写：FINANCE，管理者可代管） ---- */
  API.addStyle = async function (p) {
    const d = await http('/api/style/add', {
      method: 'POST', body: {
        style_code: p.code, style_name: p.name, material_type: p.category || '',
        spec: p.spec || '', unit: p.unit || '件', remark: p.remark || '',
        is_on_sale: Number(p.onSale) === 1 ? 1 : 0
      }
    });
    invalidate(); return d;
  };
  API.updateStyle = async function (p) {
    const d = await http('/api/style/update', {
      method: 'POST', body: {
        style_id: num(p.styleId), style_code: p.code, style_name: p.name, material_type: p.category || '',
        spec: p.spec || '', unit: p.unit || '件', remark: p.remark || '',
        is_on_sale: Number(p.onSale) === 1 ? 1 : 0
      }
    });
    invalidate(); return d;
  };
  /* ---- 款式上下架 POST /api/style/status ---- */
  API.setStyleStatus = async function (styleId, onSale) {
    const d = await http('/api/style/status', {
      method: 'POST', body: { style_id: num(styleId), is_on_sale: onSale ? 1 : 0 }
    });
    invalidate(); return d;
  };
  API.deleteStyle = async function (styleId) {
    const d = await http('/api/style/delete', { method: 'POST', body: { style_id: num(styleId) } });
    invalidate(); return d;
  };
  /* ---- 按款式查成本 GET /api/cost/get_by_style ---- */
  API.getCostByStyle = async function (styleId) {
    return http('/api/cost/get_by_style', { query: { style_id: num(styleId) } });
  };

  /* ---- 客户 CRUD（SALES） ---- */
  API.addCustomer = async function (p) {
    const d = await http('/api/customer/add', {
      method: 'POST', body: {
        cus_code: p.code, cus_name: p.name, contact: p.contact || '', phone: p.phone || '',
        address: p.address || '', credit_days: num(p.creditDays) || 30, status: p.status === 0 ? 0 : 1
      }
    });
    invalidate(); return d;
  };
  API.updateCustomer = async function (p) {
    const d = await http('/api/customer/update', {
      method: 'POST', body: {
        cus_id: num(p.customerId), cus_code: p.code, cus_name: p.name, contact: p.contact || '', phone: p.phone || '',
        address: p.address || '', credit_days: num(p.creditDays) || 30, status: p.status === 0 ? 0 : 1
      }
    });
    invalidate(); return d;
  };
  API.deleteCustomer = async function (cusId) {
    const d = await http('/api/customer/delete', { method: 'POST', body: { cus_id: num(cusId) } });
    invalidate(); return d;
  };

  /* ---- 供应商 CRUD（写：FINANCE，管理者只读） ---- */
  API.addSupplier = async function (p) {
    const d = await http('/api/supplier/add', {
      method: 'POST', body: {
        sup_code: p.code, sup_name: p.name, contact: p.contact || '', phone: p.phone || '',
        address: p.address || '', settle_type: p.settleType || '', sup_type: p.supType || '综合',
        material_category: p.materialCategory || '', status: p.status === 0 ? 0 : 1
      }
    });
    invalidate(); return d;
  };
  API.updateSupplier = async function (p) {
    const d = await http('/api/supplier/update', {
      method: 'POST', body: {
        sup_id: num(p.supplierId), sup_code: p.code, sup_name: p.name, contact: p.contact || '', phone: p.phone || '',
        address: p.address || '', settle_type: p.settleType || '', sup_type: p.supType || '综合',
        material_category: p.materialCategory || '', status: p.status === 0 ? 0 : 1
      }
    });
    invalidate(); return d;
  };
  API.deleteSupplier = async function (supId) {
    const d = await http('/api/supplier/delete', { method: 'POST', body: { sup_id: num(supId) } });
    invalidate(); return d;
  };

  /* ---------------- 系统参数（业务规则归 MANAGER，技术参数归 ADMIN，接口按参数分组校验） ---------------- */
  API.getSysParams = async function () {
    const rows = await http('/api/config/list');
    return Array.isArray(rows) ? rows : [];
  };
  API.saveSysParam = async function (key, value) {
    const d = await http('/api/config/update', { method: 'POST', body: { key, value } });
    invalidate();
    return d;
  };

  /* ---------------- 审计日志（ADMIN，只读） ---------------- */
  API.getAuditLogs = async function (q = {}) {
    const d = await http('/api/audit/list', {
      query: { page: q.page || 1, page_size: q.pageSize || 20, action: q.action, username: q.username, start: q.start, end: q.end }
    });
    return {
      list: (d && d.list) || [],
      total: num(d && d.total),
      page: num(d && d.page) || 1,
      pageSize: num(d && d.page_size) || 20,
      totalPages: num(d && d.total_pages) || 1
    };
  };

  /* ---------------- 通用表格导出：前端算好的数据 → 规范 Excel ---------------- */
  API.exportXlsx = async function (filename, headers, rows, widths, sheetName) {
    const t = token();
    const res = await fetch(API_CONFIG.baseURL + '/api/export/xlsx', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...(t ? { Authorization: 'Bearer ' + t } : {}) },
      body: JSON.stringify({ filename, headers, rows, widths, sheet_name: sheetName || '' })
    });
    const ct = res.headers.get('content-type') || '';
    if (!ct.includes('spreadsheet') && !ct.includes('octet-stream')) {
      let msg = '导出失败';
      try {
        const j = await res.json();
        msg = j.msg || msg;
      } catch (e) { /* ignore */ }
      throw new Error(msg);
    }
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = (filename || '导出数据') + '.xlsx';
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 3000);
    return true;
  };

  /* 多工作表 Excel 导出：sheets = [{name, headers, rows, widths}]，看板/报表用 */
  API.exportWorkbook = async function (filename, sheets) {
    const t = token();
    const res = await fetch(API_CONFIG.baseURL + '/api/export/xlsx', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...(t ? { Authorization: 'Bearer ' + t } : {}) },
      body: JSON.stringify({ filename, sheets })
    });
    const ct = res.headers.get('content-type') || '';
    if (!ct.includes('spreadsheet') && !ct.includes('octet-stream')) {
      let msg = '导出失败';
      try {
        const j = await res.json();
        msg = j.msg || msg;
      } catch (e) { /* ignore */ }
      throw new Error(msg);
    }
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = (filename || '导出数据') + '.xlsx';
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 3000);
    return true;
  };

  /* 供页面在写操作后手动清理缓存 */
  API.invalidate = invalidate;
})();
