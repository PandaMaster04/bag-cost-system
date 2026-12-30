/* =========================================================
   公共脚本：工具函数 / 登录鉴权 / API 封装（含静态演示数据）
   ========================================================= */
(function () {
  'use strict';

  /* ---------------- 通用工具 ---------------- */
  const Utils = {
    money(n, digits = 2) {
      const v = Number(n || 0);
      return '¥' + v.toLocaleString('zh-CN', { minimumFractionDigits: digits, maximumFractionDigits: digits });
    },
    number(n, digits = 0) {
      return Number(n || 0).toLocaleString('zh-CN', { minimumFractionDigits: digits, maximumFractionDigits: digits });
    },
    pct(n, digits = 1) {
      return (Number(n || 0) * 100).toFixed(digits) + '%';
    },
    round2(n) { return Math.round((Number(n) + Number.EPSILON) * 100) / 100; },
    esc(s) {
      return String(s == null ? '' : s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
    },
    today() {
      const d = new Date();
      const p = n => String(n).padStart(2, '0');
      return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`;
    },
    todayCN() {
      const d = new Date();
      const w = ['日', '一', '二', '三', '四', '五', '六'][d.getDay()];
      return `${d.getFullYear()} 年 ${d.getMonth() + 1} 月 ${d.getDate()} 日 · 星期${w}`;
    },
    addDays(dateStr, days) {
      const d = new Date(dateStr + 'T00:00:00');
      d.setDate(d.getDate() + Number(days || 0));
      const p = n => String(n).padStart(2, '0');
      return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`;
    },
    daysBetween(from, to) {
      const a = new Date(from + 'T00:00:00');
      const b = new Date(to + 'T00:00:00');
      return Math.floor((b - a) / 86400000);
    },
    monthLabel(period) {
      const [y, m] = period.split('-');
      return `${Number(m)} 月`;
    },
    monthFull(period) {
      const [y, m] = period.split('-');
      return `${y} 年 ${Number(m)} 月`;
    },
    downloadCSV(filename, headers, rows) {
      const csv = [headers, ...rows].map(r => r.map(c => {
        const s = String(c == null ? '' : c).replace(/"/g, '""');
        return /[",\n]/.test(s) ? `"${s}"` : s;
      }).join(',')).join('\r\n');
      const blob = new Blob(['\ufeff' + csv], { type: 'text/csv;charset=utf-8;' });
      const a = document.createElement('a');
      a.href = URL.createObjectURL(blob);
      a.download = filename;
      document.body.appendChild(a);
      a.click();
      setTimeout(() => { URL.revokeObjectURL(a.href); a.remove(); }, 500);
    },
    debounce(fn, wait) {
      let t;
      return function (...args) {
        clearTimeout(t);
        t = setTimeout(() => fn.apply(this, args), wait);
      };
    },
    qs(name) { return new URLSearchParams(location.search).get(name); }
  };

  /* ---------------- 轻提示 ---------------- */
  const ICON_TOAST = {
    success: '<svg class="toast-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"/><polyline points="8.5 12.5 11 15 15.5 9.5"/></svg>',
    error: '<svg class="toast-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"/><line x1="12" y1="7.5" x2="12" y2="13"/><circle cx="12" cy="16.5" r=".6" fill="currentColor"/></svg>',
    info: '<svg class="toast-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"/><line x1="12" y1="11" x2="12" y2="16.5"/><circle cx="12" cy="7.6" r=".6" fill="currentColor"/></svg>'
  };
  function toast(message, type = 'success', duration = 2600) {
    let stack = document.querySelector('.toast-stack');
    if (!stack) {
      stack = document.createElement('div');
      stack.className = 'toast-stack';
      document.body.appendChild(stack);
    }
    const el = document.createElement('div');
    el.className = `toast toast-${type}`;
    el.innerHTML = `${ICON_TOAST[type] || ICON_TOAST.info}<div class="toast-text">${Utils.esc(message)}</div>`;
    stack.appendChild(el);
    setTimeout(() => {
      el.classList.add('leaving');
      setTimeout(() => el.remove(), 220);
    }, duration);
  }

  /* ---------------- 角色定义 ---------------- */
  const ROLES = {
    sales: { label: '业务员', short: '业务', cls: 'tag-teal' },
    finance: { label: '财务人员', short: '财务', cls: 'tag-blue' },
    manager: { label: '管理者', short: '管理', cls: 'tag-brass' },
    admin: { label: '管理员', short: '管理', cls: 'tag-gray' }
  };

  /* ---------------- 鉴权 ---------------- */
  const AUTH_KEY = 'bag_auth_v1';
  const LOCK_KEY = 'bag_login_lock_v1';
  const SESSION_LIMIT_MS = 30 * 60 * 1000;

  function readAuth() {
    let raw = localStorage.getItem(AUTH_KEY);
    if (!raw) raw = sessionStorage.getItem(AUTH_KEY);
    if (!raw) return null;
    try {
      const data = JSON.parse(raw);
      if (!data || !data.user || !data.lastActive) return null;
      if (Date.now() - data.lastActive > SESSION_LIMIT_MS) {
        clearAuth();
        return null;
      }
      return data;
    } catch (e) { return null; }
  }
  function writeAuth(data, remember) {
    const raw = JSON.stringify(data);
    if (remember) localStorage.setItem(AUTH_KEY, raw);
    else sessionStorage.setItem(AUTH_KEY, raw);
  }
  function clearAuth() {
    localStorage.removeItem(AUTH_KEY);
    sessionStorage.removeItem(AUTH_KEY);
  }

  const Auth = {
    ROLES,
    login(username, password, remember) {
      return new Promise((resolve, reject) => {
        let lock = {};
        try { lock = JSON.parse(localStorage.getItem(LOCK_KEY) || '{}'); } catch (e) { lock = {}; }
        if (lock.until && Date.now() < lock.until) {
          const mins = Math.ceil((lock.until - Date.now()) / 60000);
          return reject(new Error(`账号已锁定，请 ${mins} 分钟后再试`));
        }
        setTimeout(() => {
          const db = DB.load();
          const user = db.users.find(u => u.username === username.trim());
          if (!user || password !== '123456') {
            const count = (lock.count || 0) + 1;
            const next = { count, until: count >= 5 ? Date.now() + 10 * 60 * 1000 : 0 };
            localStorage.setItem(LOCK_KEY, JSON.stringify(next));
            if (count >= 5) {
              return reject(new Error('连续 5 次登录失败，账号已锁定 10 分钟'));
            }
            return reject(new Error(`账号或密码错误，还可尝试 ${5 - count} 次`));
          }
          if (user.status !== 1) {
            return reject(new Error('该账号已停用，请联系系统管理员'));
          }
          localStorage.removeItem(LOCK_KEY);
          user.lastLogin = new Date().toLocaleString('zh-CN', { hour12: false }).replace(/\//g, '-');
          const now = new Date();
          const p = n => String(n).padStart(2, '0');
          user.lastLogin = `${now.getFullYear()}-${p(now.getMonth() + 1)}-${p(now.getDate())} ${p(now.getHours())}:${p(now.getMinutes())}`;
          DB.save(db);
          const data = {
            token: 'demo.' + btoa(unescape(encodeURIComponent(user.id + ':' + Date.now()))).replace(/=+$/, ''),
            user: { id: user.id, username: user.username, name: user.name, role: user.role, email: user.email, phone: user.phone, scope: user.scope },
            loginAt: Date.now(),
            lastActive: Date.now(),
            remember: !!remember
          };
          writeAuth(data, remember);
          DB.addLog('登录系统', user.username, '成功', user.name);
          resolve(data);
        }, 420);
      });
    },
    logout() {
      const data = readAuth();
      if (data) DB.addLog('退出登录', data.user.username, '成功', data.user.name);
      clearAuth();
      location.href = Auth.loginUrl();
    },
    current() {
      const data = readAuth();
      if (data) {
        data.lastActive = Date.now();
        writeAuth(data, data.remember);
      }
      return data ? data.user : null;
    },
    touch() {
      const data = readAuth();
      if (data) {
        data.lastActive = Date.now();
        writeAuth(data, data.remember);
      }
    },
    isLoggedIn() { return !!readAuth(); },
    loginUrl() { return location.pathname.includes('/pages/') ? '../index.html' : 'index.html'; },
    homeUrl() { return location.pathname.includes('/pages/') ? 'dashboard.html' : 'pages/dashboard.html'; },
    homeFor(role) {
      const prefix = location.pathname.includes('/pages/') ? '' : 'pages/';
      if (role === 'admin') return prefix + 'user.html';
      if (role === 'sales') return prefix + 'quotation.html';
      return prefix + 'dashboard.html';
    },
    require(roles) {
      const user = Auth.current();
      if (!user) {
        location.replace(Auth.loginUrl());
        return null;
      }
      if (roles && !roles.includes(user.role)) return { user, forbidden: true };
      return { user, forbidden: false };
    }
  };

  /* ---------------- 数据仓库 ---------------- */
  const DB_KEY = 'bagcost_db_v3';
  let memoryDB = null;

  const DB = {
    load() {
      if (memoryDB) return memoryDB;
      try {
        const raw = localStorage.getItem(DB_KEY);
        if (raw) {
          memoryDB = JSON.parse(raw);
          if (memoryDB && memoryDB.orders && memoryDB.orders.length) return memoryDB;
        }
      } catch (e) { /* ignore */ }
      memoryDB = JSON.parse(JSON.stringify(window.BAG_SEED));
      memoryDB.costChanges = [];
      memoryDB.chatLogs = [];
      memoryDB.savedAt = Utils.today();
      DB.save(memoryDB);
      return memoryDB;
    },
    save(db) {
      memoryDB = db;
      try { localStorage.setItem(DB_KEY, JSON.stringify(db)); } catch (e) { /* ignore quota */ }
    },
    reset() {
      localStorage.removeItem(DB_KEY);
      memoryDB = null;
      return DB.load();
    },
    addLog(action, target, result, userName) {
      const db = DB.load();
      if (!db.logs) db.logs = [];
      const now = new Date();
      const p = n => String(n).padStart(2, '0');
      db.logs.unshift({
        id: 'LG' + Date.now(),
        time: `${now.getFullYear()}-${p(now.getMonth() + 1)}-${p(now.getDate())} ${p(now.getHours())}:${p(now.getMinutes())}`,
        user: userName || (Auth.current() ? Auth.current().name : '系统'),
        action, target, ip: '192.168.1.' + (10 + Math.floor(Math.random() * 40)), result
      });
      if (db.logs.length > 60) db.logs.length = 60;
      DB.save(db);
    }
  };

  /* ---------------- 业务计算 ---------------- */
  function productOf(db, id) { return db.products.find(p => p.id === id) || {}; }
  function customerOf(db, id) { return db.customers.find(c => c.id === id) || {}; }
  function round2(n) { return Utils.round2(n); }

  function calcOrder(o) {
    const revenue = round2(Number(o.qty) * Number(o.unitPrice));
    const totalCost = round2(o.cost.material + o.cost.labor + o.cost.overhead + o.cost.outsourcing);
    const unitCost = o.qty ? round2(totalCost / o.qty) : 0;
    const gross = round2(revenue - totalCost);
    const margin = revenue ? gross / revenue : 0;
    return { revenue, totalCost, unitCost, gross, margin };
  }

  const EXCLUDED_STATUS = ['生产中', '已下达', '已取消'];
  function isReportable(o) { return !EXCLUDED_STATUS.includes(o.status) && Number(o.qty) > 0; }
  function periodOf(o) { return String(o.orderDate).slice(0, 7); }
  function todayStr() { return Utils.today(); }
  function dueDateOf(row) { return Utils.addDays(row.startDate, row.term); }

  function enrichReceivable(db, r) {
    const balance = round2(r.amount - r.received);
    const dueDate = dueDateOf(r);
    const today = todayStr();
    const overdueDays = balance > 0 ? Utils.daysBetween(dueDate, today) : 0;
    const overdue = overdueDays > 0;
    let status, key;
    if (balance <= 0) { status = '已结清'; key = 'settled'; }
    else if (overdue) { status = '已逾期'; key = 'overdue'; }
    else if (r.received > 0) { status = '部分收回'; key = 'partial'; }
    else { status = '未收'; key = 'unpaid'; }
    let aging = '';
    if (overdue) aging = overdueDays <= 30 ? '1—30 天' : (overdueDays <= 90 ? '31—90 天' : '90 天以上');
    return {
      ...r,
      customerName: customerOf(db, r.customerId).name || '—',
      balance, dueDate, overdue, overdueDays, status, statusKey: key, aging,
      progress: r.amount ? Math.min(1, r.received / r.amount) : 0
    };
  }

  function enrichPayable(db, r) {
    const balance = round2(r.amount - r.paid);
    const dueDate = dueDateOf(r);
    const today = todayStr();
    const overdueDays = balance > 0 ? Utils.daysBetween(dueDate, today) : 0;
    const overdue = overdueDays > 0;
    let status, key;
    if (balance <= 0) { status = '已结清'; key = 'settled'; }
    else if (overdue) { status = '已逾期'; key = 'overdue'; }
    else if (r.paid > 0) { status = '部分付款'; key = 'partial'; }
    else { status = '未付'; key = 'unpaid'; }
    let aging = '';
    if (overdue) aging = overdueDays <= 30 ? '1—30 天' : (overdueDays <= 90 ? '31—90 天' : '90 天以上');
    return {
      ...r,
      supplierName: r.supplier,
      balance, dueDate, overdue, overdueDays, status, statusKey: key, aging,
      progress: r.amount ? Math.min(1, r.paid / r.amount) : 0
    };
  }

  function aggregateByProduct(db, orders) {
    const map = {};
    orders.forEach(o => {
      const p = productOf(db, o.productId);
      const c = calcOrder(o);
      if (!map[o.productId]) {
        map[o.productId] = {
          productId: o.productId, product: p.name || o.productId, category: p.category || '—',
          qty: 0, orderCount: 0, revenue: 0, cost: 0, gross: 0
        };
      }
      const row = map[o.productId];
      row.qty += Number(o.qty);
      row.orderCount += 1;
      row.revenue = round2(row.revenue + c.revenue);
      row.cost = round2(row.cost + c.totalCost);
      row.gross = round2(row.revenue - row.cost);
    });
    return Object.values(map).map(r => ({ ...r, margin: r.revenue ? r.gross / r.revenue : 0 }));
  }

  function aggregateByCustomer(db, orders) {
    const map = {};
    orders.forEach(o => {
      const c = customerOf(db, o.customerId);
      const k = calcOrder(o);
      if (!map[o.customerId]) {
        map[o.customerId] = { customerId: o.customerId, customer: c.name, region: c.region, orderCount: 0, revenue: 0, cost: 0, gross: 0, qty: 0 };
      }
      const row = map[o.customerId];
      row.orderCount += 1;
      row.qty += Number(o.qty);
      row.revenue = round2(row.revenue + k.revenue);
      row.cost = round2(row.cost + k.totalCost);
      row.gross = round2(row.revenue - row.cost);
    });
    return Object.values(map).map(r => ({ ...r, margin: r.revenue ? r.gross / r.revenue : 0 }));
  }

  function monthlyTrend(db) {
    const months = ['2026-07', '2026-08', '2026-09', '2026-10', '2026-11', '2026-12'];
    return months.map(m => {
      const os = db.orders.filter(o => isReportable(o) && periodOf(o) === m);
      const revenue = round2(os.reduce((s, o) => s + calcOrder(o).revenue, 0));
      const cost = round2(os.reduce((s, o) => s + calcOrder(o).totalCost, 0));
      return { month: m, label: Utils.monthLabel(m), revenue, cost, gross: round2(revenue - cost), margin: revenue ? (revenue - cost) / revenue : 0, orderCount: os.length };
    });
  }

  function costStructure(db, orders) {
    const sum = { material: 0, labor: 0, overhead: 0, outsourcing: 0 };
    orders.forEach(o => { sum.material += o.cost.material; sum.labor += o.cost.labor; sum.overhead += o.cost.overhead; sum.outsourcing += o.cost.outsourcing; });
    return [
      { name: '直接材料', value: round2(sum.material), color: '#14657a' },
      { name: '直接人工', value: round2(sum.labor), color: '#3e93a8' },
      { name: '制造费用', value: round2(sum.overhead), color: '#c08a4a' },
      { name: '委外加工', value: round2(sum.outsourcing), color: '#8aa9b5' }
    ];
  }

  function buildCostTrace(db, order) {
    const p = productOf(db, order.productId);
    const c = order.cost;
    const suffix = order.moId.slice(-3);
    const materialNames = {
      '双肩包': ['1680D 牛津布', '210D 里布', '五金扣件（插扣、调节扣）'],
      '拉杆箱': ['PC 箱体板材', '铝合金拉杆', '万向轮组'],
      '女包': ['头层牛皮', '五金锁扣', '涤纶里布'],
      '钱包': ['头层牛皮', '金属拉链', '包装材料']
    }[p.category] || ['面料', '里布', '五金辅料'];

    let materialLines;
    if (order.moId === 'MO202611001' || order.moId === 'MO202612001') {
      materialLines = [
        { source: 'LL' + suffix + '01', desc: '1680D 牛津布（1,200 米 × ¥12.00）', qty: 1200, price: 12.00, amount: 14400 },
        { source: 'LL' + suffix + '02', desc: '210D 里布（800 米 × ¥6.00）', qty: 800, price: 6.00, amount: 4800 },
        { source: 'LL' + suffix + '03', desc: '5 号树脂拉链（3,000 条 × ¥2.50）', qty: 3000, price: 2.50, amount: 7500 },
        { source: 'LL' + suffix + '04', desc: '五金扣件（4,000 套 × ¥2.00）', qty: 4000, price: 2.00, amount: 8000 },
        { source: 'LL' + suffix + '05', desc: '织带（1,600 米 × ¥1.80）', qty: 1600, price: 1.80, amount: 2880 },
        { source: 'LL' + suffix + '06', desc: '商标与吊牌（1,000 套 × ¥1.20）', qty: 1000, price: 1.20, amount: 1200 },
        { source: 'LL' + suffix + '07', desc: '纸箱与包装袋（1,000 套 × ¥1.10）', qty: 1000, price: 1.10, amount: 1100 },
        { source: 'LL' + suffix + '08', desc: '材料损耗计提（标准损耗率 3%）', qty: null, price: null, amount: 1200 }
      ];
    } else {
      const amts = splitAmount(c.material, [0.58, 0.22, 0.20]);
      materialLines = amts.map((amt, i) => ({
        source: 'LL' + suffix + String(i + 1).padStart(2, '0'),
        desc: materialNames[i] + ' 领用',
        qty: null, price: null, amount: amt
      }));
    }

    let laborLines;
    if (order.moId === 'MO202611001' || order.moId === 'MO202612001') {
      laborLines = [
        { source: 'BG' + suffix + '01', desc: '裁断工序（80 工时 × ¥22.00）', qty: 80, price: 22.00, amount: 1760 },
        { source: 'BG' + suffix + '02', desc: '车缝工序（320 工时 × ¥22.00）', qty: 320, price: 22.00, amount: 7040 },
        { source: 'BG' + suffix + '03', desc: '包装工序（50 工时 × ¥22.00）', qty: 50, price: 22.00, amount: 1100 }
      ];
    } else {
      const hours = round2(c.labor / 22);
      const amts = splitAmount(c.labor, [0.32, 0.5, 0.18]);
      const hsplit = splitAmount(hours, [0.32, 0.5, 0.18]);
      laborLines = amts.map((amt, i) => ({
        source: 'BG' + suffix + String(i + 1).padStart(2, '0'),
        desc: ['裁断工序', '车缝工序', '包装工序'][i] + `（${hsplit[i]} 工时 × ¥22.00）`,
        qty: hsplit[i], price: 22.00, amount: amt
      }));
    }

    const hours = round2(c.labor / 22);
    const rate = hours ? round2(c.overhead / hours * 100) / 100 : 0;
    return [
      { item: '直接材料', amount: c.material, lines: materialLines },
      { item: '直接人工', amount: c.labor, lines: laborLines },
      {
        item: '制造费用', amount: c.overhead, lines: [
          { source: 'FY20261201', desc: `按工时分摊（${hours} 工时 × ¥${rate.toFixed(2)}）`, qty: hours, price: rate, amount: c.overhead }
        ]
      },
      {
        item: '委外加工', amount: c.outsourcing, lines: c.outsourcing > 0 ? [
          { source: 'WW' + suffix + '01', desc: '印花外协加工（含往返运费）', qty: order.qty, price: round2(c.outsourcing / order.qty * 100) / 100, amount: c.outsourcing }
        ] : []
      }
    ];
  }

  function splitAmount(total, ratios) {
    total = round2(total);
    const out = [];
    let used = 0;
    ratios.forEach((r, i) => {
      if (i === ratios.length - 1) out.push(round2(total - used));
      else { const v = round2(total * r); used = round2(used + v); out.push(v); }
    });
    return out;
  }

  /* ---------------- 模拟接口 ---------------- */
  const delay = (ms = 260) => new Promise(r => setTimeout(r, ms));

  const API = {
    mode: 'mock',
    BASE_URL: '/api',

    /* 登录 */
    login: Auth.login,

    /* 基础数据 */
    async getMeta() {
      await delay(80);
      const db = DB.load();
      return {
        customers: db.customers.map(c => ({ ...c })),
        products: db.products.map(p => ({ ...p })),
        users: db.users.map(u => ({ ...u })),
        roles: ROLES
      };
    },
    getBadges() {
      const db = DB.load();
      const overdue = db.receivables.filter(r => {
        const e = enrichReceivable(db, r);
        return e.overdue;
      }).length;
      const pendingCost = db.orders.filter(o => o.costStatus !== '已关账' && o.status !== '已取消' && periodOf(o) === '2026-12').length;
      return { overdue, pendingCost };
    },

    /* 看板 */
    async getDashboard(period = '2026-12') {
      await delay(320);
      const db = DB.load();
      const reportable = db.orders.filter(isReportable);
      const isAll = period === 'last6';
      const current = isAll ? reportable : reportable.filter(o => periodOf(o) === period);
      const revenue = round2(current.reduce((s, o) => s + calcOrder(o).revenue, 0));
      const cost = round2(current.reduce((s, o) => s + calcOrder(o).totalCost, 0));
      const gross = round2(revenue - cost);
      const margin = revenue ? gross / revenue : 0;

      const prevPeriod = period === '2026-12' ? '2026-11' : (period === '2026-11' ? '2026-10' : '2026-09');
      const prevOrders = reportable.filter(o => periodOf(o) === prevPeriod);
      const prevRevenue = round2(prevOrders.reduce((s, o) => s + calcOrder(o).revenue, 0));
      const prevGross = round2(prevOrders.reduce((s, o) => s + calcOrder(o).gross, 0));
      const prevMargin = prevRevenue ? prevGross / prevRevenue : 0;

      const receivables = db.receivables.map(r => enrichReceivable(db, r));
      const overdueList = receivables.filter(r => r.overdue).sort((a, b) => b.overdueDays - a.overdueDays);
      const overdueAmount = round2(overdueList.reduce((s, r) => s + r.balance, 0));

      const productRows = aggregateByProduct(db, isAll ? reportable : current);
      const lossProducts = productRows.filter(r => r.margin < 0).sort((a, b) => a.margin - b.margin);
      const lowProducts = productRows.slice().sort((a, b) => a.margin - b.margin).slice(0, 5);

      const categoryMap = {};
      (isAll ? reportable : current).forEach(o => {
        const p = productOf(db, o.productId);
        const c = calcOrder(o);
        if (!categoryMap[p.category]) categoryMap[p.category] = { name: p.category, revenue: 0, cost: 0, gross: 0 };
        categoryMap[p.category].revenue = round2(categoryMap[p.category].revenue + c.revenue);
        categoryMap[p.category].cost = round2(categoryMap[p.category].cost + c.totalCost);
        categoryMap[p.category].gross = round2(categoryMap[p.category].revenue - categoryMap[p.category].cost);
      });
      const category = Object.values(categoryMap).map(c => ({ ...c, margin: c.revenue ? c.gross / c.revenue : 0 })).sort((a, b) => a.margin - b.margin);

      const producing = db.orders.filter(o => ['生产中', '已下达'].includes(o.status));
      const pendingCost = db.orders.filter(o => o.costStatus !== '已关账' && o.status !== '已取消' && (isAll || periodOf(o) === period));

      const recentOrders = (isAll ? reportable : current).slice().sort((a, b) => b.orderDate.localeCompare(a.orderDate)).slice(0, 6).map(o => {
        const c = calcOrder(o);
        return {
          moId: o.moId, customer: customerOf(db, o.customerId).name, product: productOf(db, o.productId).name,
          qty: o.qty, date: o.orderDate, revenue: c.revenue, gross: c.gross, margin: c.margin, status: o.status
        };
      });

      return {
        period,
        periodLabel: isAll ? '近 6 个月' : Utils.monthFull(period),
        kpi: {
          revenue, cost, gross, margin,
          revenueDelta: prevRevenue ? (revenue - prevRevenue) / prevRevenue : 0,
          grossDelta: prevGross ? (gross - prevGross) / prevGross : 0,
          marginDelta: margin - prevMargin,
          overdueAmount, overdueCount: overdueList.length,
          producingCount: producing.length,
          pendingCost: pendingCost.length,
          lossCount: lossProducts.length,
          orderCount: (isAll ? reportable : current).length
        },
        trend: monthlyTrend(db),
        structure: costStructure(db, isAll ? reportable : current),
        category,
        overdueList: overdueList.slice(0, 5),
        lossProducts: (lossProducts.length ? lossProducts : lowProducts).slice(0, 5),
        recentOrders,
        note: isAll ? '统计区间：2026-07-01 ～ 2026-12-31' : `统计区间：${period}-01 ～ ${period}-31`
      };
    },

    /* 报价 */
    async getQuotations(filters = {}) {
      await delay(220);
      const db = DB.load();
      let rows = db.quotations.map(q => {
        const latest = q.versions[q.versions.length - 1];
        const p = productOf(db, q.productId);
        const c = customerOf(db, q.customerId);
        const estimateCost = p.stdUnit || 0;
        const margin = latest.price ? (latest.price - estimateCost) / latest.price : 0;
        return {
          ...q,
          version: latest.v,
          price: latest.price,
          versionCount: q.versions.length,
          customerName: c.name,
          customerTerm: c.term,
          productName: p.name,
          category: p.category,
          spec: p.spec,
          stdUnit: p.stdUnit,
          total: round2(q.qty * latest.price),
          estimateMargin: margin,
          lastVersion: latest
        };
      });
      if (filters.keyword) {
        const k = filters.keyword.trim().toLowerCase();
        rows = rows.filter(r => (r.no + r.customerName + r.productName).toLowerCase().includes(k));
      }
      if (filters.status && filters.status !== '全部') rows = rows.filter(r => r.status === filters.status);
      if (filters.customerId && filters.customerId !== '全部') rows = rows.filter(r => r.customerId === filters.customerId);
      rows.sort((a, b) => (b.date + b.no).localeCompare(a.date + a.no));
      return { rows };
    },

    async saveQuotation(payload) {
      await delay(360);
      const db = DB.load();
      const user = Auth.current() || { name: '陈锦坤' };
      const now = new Date();
      const p = n => String(n).padStart(2, '0');
      const stamp = `${now.getFullYear()}-${p(now.getMonth() + 1)}-${p(now.getDate())} ${p(now.getHours())}:${p(now.getMinutes())}`;
      let quote;
      if (payload.no) {
        quote = db.quotations.find(q => q.no === payload.no);
        if (!quote) throw new Error('报价单不存在');
        if (quote.status === '已转订单') throw new Error('已转订单的报价不能改价，请先撤回订单');
        const nextV = quote.versions.length ? quote.versions[quote.versions.length - 1].v + 1 : 1;
        quote.versions.push({ v: nextV, price: round2(payload.price), date: stamp, note: payload.note || '客户议价调整', operator: user.name });
        quote.qty = Number(payload.qty);
        quote.deliveryDate = payload.deliveryDate;
        quote.remark = payload.remark || quote.remark;
        if (quote.status === '草稿') quote.status = '已提交';
        DB.addLog('报价改价', `${quote.no} V${nextV}`, '成功', user.name);
      } else {
        const seq = String(db.quotations.length + 1).padStart(3, '0');
        const dateKey = now.getFullYear() + p(now.getMonth() + 1);
        let no = 'BJ' + dateKey + seq;
        while (db.quotations.some(q => q.no === no)) no = 'BJ' + dateKey + seq + 'X';
        quote = {
          no, customerId: payload.customerId, productId: payload.productId,
          qty: Number(payload.qty), date: stamp.slice(0, 10), deliveryDate: payload.deliveryDate,
          status: payload.draft ? '草稿' : '已提交', salesman: user.name,
          remark: payload.remark || '',
          versions: [{ v: 1, price: round2(payload.price), date: stamp, note: '首次报价', operator: user.name }]
        };
        db.quotations.unshift(quote);
        DB.addLog('新增报价', quote.no, '成功', user.name);
      }
      DB.save(db);
      return { no: quote.no, version: quote.versions[quote.versions.length - 1].v, quotes: quote };
    },

    async convertQuotation(no) {
      await delay(380);
      const db = DB.load();
      const quote = db.quotations.find(q => q.no === no);
      if (!quote) throw new Error('报价单不存在');
      if (quote.status === '已转订单') throw new Error('该报价已转为订单，不能重复转单');
      if (quote.status === '已过期') throw new Error('报价已过期，请重新提交后再转订单');
      const latest = quote.versions[quote.versions.length - 1];
      quote.status = '已转订单';
      const seq = String(db.orders.length + 2).padStart(3, '0');
      const dateKey = quote.date.replace(/-/g, '').slice(0, 6);
      const soId = 'SO' + dateKey + seq;
      const moId = 'MO' + dateKey + seq;
      db.orders.push({
        moId, soId, customerId: quote.customerId, productId: quote.productId,
        qty: quote.qty, unitPrice: latest.price, orderDate: quote.date, deliveryDate: quote.deliveryDate,
        salesman: quote.salesman, status: '已下达', costStatus: '草稿',
        cost: { material: 0, labor: 0, overhead: 0, outsourcing: 0 },
        defects: ['未领料', '未报工', '费用未归集']
      });
      DB.addLog('报价转订单', `${quote.no} → ${soId}`, '成功', Auth.current()?.name);
      DB.save(db);
      return { soId, moId };
    },

    /* 成本核算 */
    async getCostOrders(period = '2026-12') {
      await delay(240);
      const db = DB.load();
      const rows = db.orders
        .filter(o => o.status !== '已取消' && (periodOf(o) === period || o.status === '生产中'))
        .map(o => {
          const c = calcOrder(o);
          const p = productOf(db, o.productId);
          const defects = (o.defects || []).slice();
          if (o.cost.material <= 0 && !defects.includes('未领料')) defects.push('未领料');
          if (o.cost.labor <= 0 && !defects.includes('未报工')) defects.push('未报工');
          return {
            ...o, ...c, productName: p.name, category: p.category, spec: p.spec,
            customerName: customerOf(db, o.customerId).name,
            stdUnit: p.stdUnit, defects,
            variance: round2(c.unitCost - (p.stdUnit || 0)),
            closed: o.costStatus === '已关账'
          };
        });
      rows.sort((a, b) => {
        const rank = r => (r.closed ? 2 : (r.defects.length ? 1 : 0));
        return rank(b) - rank(a) || b.orderDate.localeCompare(a.orderDate);
      });
      return {
        rows,
        summary: {
          total: rows.length,
          pending: rows.filter(r => !r.closed).length,
          defect: rows.filter(r => r.defects.length).length,
          closed: rows.filter(r => r.closed).length,
          totalCost: round2(rows.filter(r => r.qty > 0).reduce((s, r) => s + r.totalCost, 0))
        }
      };
    },

    async getCostSheet(moId) {
      await delay(200);
      const db = DB.load();
      const o = db.orders.find(x => x.moId === moId);
      if (!o) throw new Error('订单不存在');
      const c = calcOrder(o);
      const p = productOf(db, o.productId);
      const changes = (db.costChanges || []).filter(x => x.moId === moId);
      return {
        order: { ...o, ...c, productName: p.name, category: p.category, spec: p.spec, stdUnit: p.stdUnit, customerName: customerOf(db, o.customerId).name, customerTerm: customerOf(db, o.customerId).term },
        defects: o.defects || [],
        variance: round2(c.unitCost - (p.stdUnit || 0)),
        stdTotal: round2((p.stdUnit || 0) * o.qty),
        changes
      };
    },

    async saveCostSheet(moId, cost, reason) {
      await delay(360);
      const db = DB.load();
      const o = db.orders.find(x => x.moId === moId);
      if (!o) throw new Error('订单不存在');
      if (o.costStatus === '已关账') throw new Error('成本计算单已关账，如需修改请先执行反核算');
      const values = ['material', 'labor', 'overhead', 'outsourcing'].map(k => Number(cost[k]));
      if (values.some(v => !isFinite(v) || v < 0)) throw new Error('成本金额必须为不小于 0 的数字');
      const before = { ...o.cost };
      const changed = ['material', 'labor', 'overhead', 'outsourcing'].some(k => round2(Number(cost[k])) !== round2(Number(before[k])));
      if (changed && !String(reason || '').trim()) throw new Error('修改成本金额必须填写修改原因');
      const after = { material: round2(values[0]), labor: round2(values[1]), overhead: round2(values[2]), outsourcing: round2(values[3]) };
      o.cost = after;
      if (o.costStatus === '草稿') o.costStatus = '已核算';
      if (o.defects) o.defects = o.defects.filter(d => d !== '成本未复核');
      if (changed) {
        db.costChanges = db.costChanges || [];
        const user = Auth.current() || { name: '李鑫' };
        const now = new Date();
        const p = n => String(n).padStart(2, '0');
        db.costChanges.unshift({
          id: 'CH' + Date.now(), moId, time: `${now.getFullYear()}-${p(now.getMonth() + 1)}-${p(now.getDate())} ${p(now.getHours())}:${p(now.getMinutes())}`,
          operator: user.name, reason: String(reason).trim(), before, after,
          beforeTotal: round2(before.material + before.labor + before.overhead + before.outsourcing),
          afterTotal: round2(after.material + after.labor + after.overhead + after.outsourcing)
        });
        DB.addLog('修改成本', moId, '成功', user.name);
      } else {
        DB.addLog('保存成本核算', moId, '成功', Auth.current()?.name);
      }
      DB.save(db);
      return this.getCostSheet(moId);
    },

    async closeCostSheet(moId) {
      await delay(360);
      const db = DB.load();
      const o = db.orders.find(x => x.moId === moId);
      if (!o) throw new Error('订单不存在');
      if (o.costStatus === '已关账') throw new Error('该成本计算单已关账');
      const total = o.cost.material + o.cost.labor + o.cost.overhead + o.cost.outsourcing;
      if (total <= 0) throw new Error('四项成本均为 0，不能提交关账');
      if (o.defects && o.defects.length) throw new Error('存在缺项：' + o.defects.join('、') + '，请补齐后再关账');
      o.costStatus = '已关账';
      o.status = '已关账';
      DB.addLog('成本关账', moId, '成功', Auth.current()?.name);
      DB.save(db);
      return { ok: true };
    },

    async getCostTrace(moId) {
      await delay(200);
      const db = DB.load();
      const o = db.orders.find(x => x.moId === moId);
      if (!o) throw new Error('订单不存在');
      return { groups: buildCostTrace(db, o), order: o };
    },

    async getCostVariance(moId) {
      await delay(180);
      const db = DB.load();
      const o = db.orders.find(x => x.moId === moId);
      const p = productOf(db, o.productId);
      const c = calcOrder(o);
      const stdUnit = p.stdUnit || 0;
      const totalVar = round2(c.unitCost - stdUnit);
      const parts = [
        { name: '材料价格差异', value: 1.32, desc: '牛津布采购单价上涨' },
        { name: '材料数量差异', value: 0.46, desc: '裁断损耗高于标准' },
        { name: '人工效率差异', value: 0.41, desc: '返工工时增加' },
        { name: '制造费用差异', value: round2(totalVar - 1.32 - 0.46 - 0.41), desc: '费用分配率变动' }
      ];
      return { unitCost: c.unitCost, stdUnit, totalVar, parts };
    },

    /* 应收应付 */
    async getFund(type = 'AR', filters = {}) {
      await delay(240);
      const db = DB.load();
      const isAR = type === 'AR';
      let rows = isAR
        ? db.receivables.map(r => enrichReceivable(db, r))
        : db.payables.map(r => enrichPayable(db, r));
      const allRows = rows.slice();

      if (filters.status && filters.status !== '全部') {
        if (filters.status === '已逾期') rows = rows.filter(r => r.overdue);
        else rows = rows.filter(r => r.status === filters.status);
      }
      if (filters.keyword) {
        const k = filters.keyword.trim().toLowerCase();
        rows = rows.filter(r => {
          const party = isAR ? r.customerName : r.supplierName;
          const doc = isAR ? r.orderNo : r.sourceNo;
          return String((party || '') + (doc || '') + (isAR ? r.arNo : r.apNo)).toLowerCase().includes(k);
        });
      }

      const totalAmount = round2(allRows.reduce((s, r) => s + r.amount, 0));
      const totalPaid = round2(allRows.reduce((s, r) => s + (isAR ? r.received : r.paid), 0));
      const balance = round2(totalAmount - totalPaid);
      const overdueRows = allRows.filter(r => r.overdue);
      const overdueAmount = round2(overdueRows.reduce((s, r) => s + r.balance, 0));

      return {
        type,
        rows,
        summary: {
          totalAmount, totalPaid, balance, overdueAmount,
          overdueCount: overdueRows.length,
          settledCount: allRows.filter(r => r.statusKey === 'settled').length,
          partialCount: allRows.filter(r => r.statusKey === 'partial').length,
          customerCount: new Set(rows.map(r => isAR ? r.customerId : r.supplier)).size
        }
      };
    },

    async addFundRecord(payload) {
      await delay(360);
      const db = DB.load();
      const isAR = payload.type === 'AR';
      const list = isAR ? db.receivables : db.payables;
      const row = list.find(r => (isAR ? r.arNo : r.apNo) === payload.bizNo);
      if (!row) throw new Error('台账记录不存在');
      const amount = round2(payload.amount);
      const paid = isAR ? row.received : row.paid;
      const balance = round2(row.amount - paid);
      if (!isFinite(amount) || amount <= 0) throw new Error('登记金额必须大于 0');
      if (amount > balance) throw new Error(`登记金额不能超过未收余额 ${Utils.money(balance)}`);
      if (!payload.date) throw new Error('请选择收付日期');
      const user = Auth.current() || { name: '李鑫' };
      if (isAR) row.received = round2(row.received + amount);
      else row.paid = round2(row.paid + amount);
      db.fundRecords.unshift({
        id: 'FR' + Date.now(), type: isAR ? 'AR' : 'AP', bizNo: payload.bizNo,
        amount, date: payload.date, method: payload.method || '银行转账',
        voucher: payload.voucher || '', operator: user.name, note: payload.note || ''
      });
      DB.addLog(isAR ? '登记回款' : '登记付款', payload.bizNo, '成功', user.name);
      DB.save(db);
      return isAR ? enrichReceivable(db, row) : enrichPayable(db, row);
    },

    async getFundRecords(bizNo) {
      await delay(160);
      const db = DB.load();
      return db.fundRecords.filter(r => r.bizNo === bizNo).sort((a, b) => b.date.localeCompare(a.date));
    },

    /* 报表 */
    async getReport(dimension = 'order', filters = {}) {
      await delay(300);
      const db = DB.load();
      const from = filters.from || '2026-07-01';
      const to = filters.to || '2026-12-31';
      let orders = db.orders.filter(o => isReportable(o) && o.orderDate >= from && o.orderDate <= to);
      if (filters.category && filters.category !== '全部') {
        orders = orders.filter(o => productOf(db, o.productId).category === filters.category);
      }
      if (filters.customerId && filters.customerId !== '全部') {
        orders = orders.filter(o => o.customerId === filters.customerId);
      }

      const totals = { revenue: 0, cost: 0, gross: 0, qty: 0, orderCount: orders.length };
      orders.forEach(o => {
        const c = calcOrder(o);
        totals.revenue = round2(totals.revenue + c.revenue);
        totals.cost = round2(totals.cost + c.totalCost);
        totals.gross = round2(totals.gross + c.gross);
        totals.qty += Number(o.qty);
      });
      totals.margin = totals.revenue ? totals.gross / totals.revenue : 0;

      let rows;
      if (dimension === 'product') {
        rows = aggregateByProduct(db, orders).sort((a, b) => a.margin - b.margin || b.revenue - a.revenue);
        rows = rows.map(r => ({ ...r, share: totals.revenue ? r.revenue / totals.revenue : 0 }));
      } else if (dimension === 'customer') {
        rows = aggregateByCustomer(db, orders).sort((a, b) => b.revenue - a.revenue);
        const arMap = {};
        db.receivables.map(r => enrichReceivable(db, r)).forEach(r => {
          if (!arMap[r.customerId]) arMap[r.customerId] = 0;
          arMap[r.customerId] = round2(arMap[r.customerId] + r.balance);
        });
        rows = rows.map(r => ({ ...r, receivableBalance: arMap[r.customerId] || 0, share: totals.revenue ? r.revenue / totals.revenue : 0 }));
      } else {
        rows = orders.slice().sort((a, b) => b.orderDate.localeCompare(a.orderDate)).map(o => {
          const c = calcOrder(o);
          const p = productOf(db, o.productId);
          return {
            moId: o.moId, soId: o.soId, date: o.orderDate, customer: customerOf(db, o.customerId).name,
            customerId: o.customerId, product: p.name, category: p.category, qty: o.qty,
            price: o.unitPrice, revenue: c.revenue, cost: c.totalCost, gross: c.gross, margin: c.margin,
            status: o.status, costStatus: o.costStatus
          };
        });
      }

      const chart = dimension === 'order'
        ? orders.slice().sort((a, b) => a.orderDate.localeCompare(b.orderDate)).map(o => ({
          name: o.moId.slice(-6), margin: calcOrder(o).margin, gross: calcOrder(o).gross
        }))
        : rows.map(r => ({ name: dimension === 'product' ? r.product : r.customer, margin: r.margin, gross: r.gross }));

      return { dimension, rows, totals, chart, range: { from, to }, orderCount: orders.length };
    },

    /* 智能体 */
    async chat(question) {
      await delay(1150);
      const db = DB.load();
      const q = String(question || '').trim();
      const range = '2026-07-01 ～ 2026-12-02';
      const base = { question: q, range, source: '经营看板 / 利润报表', elapsed: (1.6 + Math.random() * 1.4).toFixed(1) };

      if (/汇率|股价|股票|天气|房价|油价|预测明年|宏观经济/.test(q)) {
        return {
          ...base, intent: '超出范围', type: 'refusal',
          conclusion: '这个问题超出系统数据范围。我只能回答成本、毛利、应收应付等经营数据相关问题，无法预测汇率、股价等外部市场走势。',
          table: null,
          suggestions: ['建议改为查询“本月毛利变化及原因”', '或查看“应收逾期情况”，辅助现金流判断']
        };
      }

      if (/亏损|亏本|亏了|负毛利/.test(q)) {
        const products = aggregateByProduct(db, db.orders.filter(isReportable)).filter(r => r.margin < 0).sort((a, b) => a.margin - b.margin);
        const lossTotal = round2(products.reduce((s, r) => s + r.gross, 0));
        return {
          ...base, intent: '查询', type: 'query',
          conclusion: `统计区间内共有 ${products.length} 个亏损款式，合计亏损 ${Utils.money(Math.abs(lossTotal))}。亏损集中在女包与低价钱包品类，建议优先复核定价与材料成本。`,
          table: {
            columns: ['款式', '品类', '订单数', '收入', '成本', '毛利', '毛利率'],
            rows: products.map(r => [r.product, r.category, r.orderCount, Utils.money(r.revenue), Utils.money(r.cost), Utils.money(r.gross), Utils.pct(r.margin)])
          },
          suggestions: [
            '对亏损款式启动报价重算，按当前材料价重新核定最低售价',
            '核对女包五金件采购价，材料成本占比高于同品类 6 个百分点',
            '低价钱包款建议减少接单或改为外协生产以降低固定费用分摊'
          ]
        };
      }

      if (/为什么|原因|下滑|下降|归因|毛利变化/.test(q)) {
        const p = db.products.find(x => x.id === 'P003');
        const sep = db.orders.filter(o => o.productId === 'P003' && periodOf(o) === '2026-09').reduce((a, o) => {
          const c = calcOrder(o); a.revenue += c.revenue; a.cost += c.totalCost; a.qty += o.qty; return a;
        }, { revenue: 0, cost: 0, qty: 0 });
        const oct = db.orders.filter(o => o.productId === 'P003' && periodOf(o) === '2026-10').reduce((a, o) => {
          const c = calcOrder(o); a.revenue += c.revenue; a.cost += c.totalCost; a.qty += o.qty; return a;
        }, { revenue: 0, cost: 0, qty: 0 });
        const sepMargin = sep.revenue ? (sep.revenue - sep.cost) / sep.revenue : 0;
        const octMargin = oct.revenue ? (oct.revenue - oct.cost) / oct.revenue : 0;
        return {
          ...base, intent: '归因', type: 'attribution',
          conclusion: `10 月女包毛利率由 9 月的 ${Utils.pct(sepMargin)} 降至 ${Utils.pct(octMargin)}，主要原因是“降价 + 单位成本上升”双重挤压：销量减少 200 只，单位售价下降 7 元，单位成本上升 10 元，毛利额减少 ${Utils.money((sep.revenue - sep.cost) - (oct.revenue - oct.cost))}。`,
          table: {
            columns: ['指标', '2026 年 9 月', '2026 年 10 月', '变化'],
            rows: [
              ['销量（只）', Utils.number(sep.qty), Utils.number(oct.qty), (oct.qty - sep.qty) + ' 只'],
              ['平均单价', Utils.money(sep.revenue / sep.qty), Utils.money(oct.revenue / oct.qty), Utils.money(oct.revenue / oct.qty - sep.revenue / sep.qty)],
              ['平均单位成本', Utils.money(sep.cost / sep.qty), Utils.money(oct.cost / oct.qty), Utils.money(oct.cost / oct.qty - sep.cost / sep.qty)],
              ['收入', Utils.money(sep.revenue), Utils.money(oct.revenue), Utils.money(oct.revenue - sep.revenue)],
              ['毛利额', Utils.money(sep.revenue - sep.cost), Utils.money(oct.revenue - oct.cost), Utils.money((oct.revenue - oct.cost) - (sep.revenue - sep.cost))],
              ['毛利率', Utils.pct(sepMargin), Utils.pct(octMargin), Utils.pct(octMargin - sepMargin)]
            ]
          },
          suggestions: [
            '与客户协商恢复 82 元以上的成交价，或改为小批量分批交付',
            '复核该款五金锁扣与头层牛皮领用价，目标是把单位成本压回 70 元以内',
            '该客户 10 月同期订单可引导转向毛利更高的通勤款'
          ]
        };
      }

      if (/应收|逾期|回款|现金流|欠款/.test(q)) {
        const rows = db.receivables.map(r => enrichReceivable(db, r));
        const overdue = rows.filter(r => r.overdue).sort((a, b) => b.overdueDays - a.overdueDays);
        const overdueAmount = round2(overdue.reduce((s, r) => s + r.balance, 0));
        return {
          ...base, intent: '查询', type: 'query',
          conclusion: `截至 ${Utils.today()}，应收台账余额 ${Utils.money(round2(rows.reduce((s, r) => s + r.balance, 0)))}，其中逾期 ${overdue.length} 笔、金额 ${Utils.money(overdueAmount)}，最长逾期 ${overdue[0] ? overdue[0].overdueDays : 0} 天。建议优先跟进 90 天以上账龄客户。`,
          table: {
            columns: ['客户', '订单号', '应收', '已收', '余额', '到期日', '逾期'],
            rows: overdue.slice(0, 6).map(r => [r.customerName, r.orderNo, Utils.money(r.amount), Utils.money(r.received), Utils.money(r.balance), r.dueDate, r.overdueDays + ' 天'])
          },
          suggestions: [
            '对逾期超过 60 天的客户暂停新订单排产，待回款后恢复',
            '本周内完成 3 笔 90 天以内逾期客户的电话催收并登记跟进记录',
            '对部分收回客户按合同条款计收逾期利息'
          ]
        };
      }

      if (/优先|排产|产能|先生产|产品结构|建议/.test(q)) {
        const products = aggregateByProduct(db, db.orders.filter(isReportable)).map(r => ({
          ...r, unitPrice: r.qty ? r.revenue / r.qty : 0, unitCost: r.qty ? r.cost / r.qty : 0
        })).map(r => ({ ...r, unitGross: r.unitPrice - r.unitCost })).sort((a, b) => b.unitGross - a.unitGross);
        return {
          ...base, intent: '建议', type: 'advice',
          conclusion: `按单位毛利排序，产能受限时建议优先安排 ${products[0].product}、${products[1].product} 与 ${products[2].product}。其中 ${products[0].product} 单位毛利 ${Utils.money(products[0].unitGross)}，每占用一小时车缝工时产生的毛利最高。`,
          table: {
            columns: ['优先级', '款式', '均价', '单位成本', '单位毛利', '毛利率'],
            rows: products.slice(0, 5).map((r, i) => [i + 1, r.product, Utils.money(r.unitPrice), Utils.money(r.unitCost), Utils.money(r.unitGross), Utils.pct(r.margin)])
          },
          suggestions: [
            '旺季优先排产拉杆箱与商务双肩包，压缩低价化妆包产能',
            '对毛利率低于 5% 的款式设置接单审批，避免挤占产能',
            '与客户协商将女包订单合并批次，降低换线工时'
          ]
        };
      }

      if (/报价|测算|定价|卖多少钱/.test(q)) {
        const o = db.orders.find(x => x.moId === 'MO202612001');
        const c = calcOrder(o);
        const periodRate = 0.08;
        const fullCost = round2(c.unitCost * (1 + periodRate));
        const target = 0.22;
        const suggest = round2(fullCost / (1 - target));
        return {
          ...base, intent: '建议', type: 'advice',
          conclusion: `以商务双肩背包当前单位成本 ${Utils.money(c.unitCost)} 测算，计入 8% 期间费用后单位完全成本 ${Utils.money(fullCost)}；按 22% 目标毛利率反算，建议报价 ${Utils.money(suggest)}（取整 ${Utils.money(Math.round(suggest))}）。`,
          table: {
            columns: ['项目', '数值', '口径'],
            rows: [
              ['单位成本', Utils.money(c.unitCost), '2026-12 成本计算单'],
              ['期间费用率', '8.0%', '核算参数'],
              ['单位完全成本', Utils.money(fullCost), '单位成本 ×(1+期间费用率)'],
              ['目标毛利率', '22.0%', '产品线参数'],
              ['建议报价', Utils.money(suggest), '完全成本 ÷(1−目标毛利率)'],
              ['按报价测算毛利率', Utils.pct((suggest - c.unitCost) / suggest), '未扣期间费用']
            ]
          },
          suggestions: [
            '若客户压价至 74 元，毛利率将降至约 19%，需同步锁定面料价格',
            '批量超过 1,500 只时可摊薄期间费用，建议报价下调空间约 1.2 元',
            '报价前先在报价管理页生成新版本，保留改价依据'
          ]
        };
      }

      const dec = db.orders.filter(o => isReportable(o) && periodOf(o) === '2026-12');
      const revenue = round2(dec.reduce((s, o) => s + calcOrder(o).revenue, 0));
      const cost = round2(dec.reduce((s, o) => s + calcOrder(o).totalCost, 0));
      const gross = round2(revenue - cost);
      const decProducts = aggregateByProduct(db, dec);
      const decLoss = decProducts.filter(r => r.margin < 0).sort((a, b) => a.margin - b.margin);
      return {
        ...base, intent: '查询', type: 'query',
        conclusion: `2026 年 12 月（截至 12 月 2 日）已完工订单收入 ${Utils.money(revenue)}，成本 ${Utils.money(cost)}，毛利 ${Utils.money(gross)}，综合毛利率 ${Utils.pct(revenue ? gross / revenue : 0)}。拉杆箱品类贡献毛利最高${decLoss.length ? `，${decLoss.map(r => r.product).join('、')}出现负毛利` : ''}，需关注盈利质量。`,
        table: {
          columns: ['指标', '本月数值', '说明'],
          rows: [
            ['营业收入', Utils.money(revenue), `${dec.length} 张已完工订单`],
            ['营业成本', Utils.money(cost), '四项成本合计'],
            ['毛利额', Utils.money(gross), '收入 − 成本'],
            ['综合毛利率', Utils.pct(revenue ? gross / revenue : 0), '毛利 ÷ 收入'],
            ['亏损款式', `${decLoss.length} 个`, decLoss.length ? decLoss.map(r => r.product).join('、') : '无']
          ]
        },
        suggestions: [
          '查看“亏损款式”明细并按当前成本重算最低售价',
          '关注 12 月应收到期分布，提前安排回款',
          '旺季排产优先保障拉杆箱与商务双肩包产能'
        ]
      };
    },

    /* 用户与权限 */
    async getUsers(filters = {}) {
      await delay(220);
      const db = DB.load();
      let rows = db.users.map(u => ({ ...u, roleLabel: ROLES[u.role]?.label || u.role }));
      if (filters.keyword) {
        const k = filters.keyword.trim().toLowerCase();
        rows = rows.filter(u => (u.name + u.username + u.email).toLowerCase().includes(k));
      }
      if (filters.role && filters.role !== '全部') rows = rows.filter(u => u.role === filters.role);
      if (filters.status && filters.status !== '全部') rows = rows.filter(u => String(u.status) === String(filters.status));
      return {
        rows,
        summary: {
          total: db.users.length,
          active: db.users.filter(u => u.status === 1).length,
          disabled: db.users.filter(u => u.status !== 1).length,
          admin: db.users.filter(u => u.role === 'admin').length,
          finance: db.users.filter(u => u.role === 'finance').length,
          sales: db.users.filter(u => u.role === 'sales').length,
          manager: db.users.filter(u => u.role === 'manager').length
        }
      };
    },

    async saveUser(payload) {
      await delay(320);
      const db = DB.load();
      if (!payload.username || !payload.name || !payload.role) throw new Error('账号、姓名与角色不能为空');
      if (!/^[a-zA-Z][a-zA-Z0-9_]{2,19}$/.test(payload.username)) throw new Error('账号需以字母开头，3—20 位字母、数字或下划线');
      let user = db.users.find(u => u.id === payload.id);
      if (user) {
        if (db.users.some(u => u.id !== user.id && u.username === payload.username)) throw new Error('登录账号已存在');
        Object.assign(user, {
          username: payload.username, name: payload.name, role: payload.role,
          phone: payload.phone || user.phone, email: payload.email || user.email,
          scope: payload.scope || user.scope
        });
        DB.addLog('编辑用户', user.username, '成功', Auth.current()?.name);
      } else {
        if (db.users.some(u => u.username === payload.username)) throw new Error('登录账号已存在');
        const n = db.users.length + 1;
        user = {
          id: 'U' + String(n).padStart(3, '0'), username: payload.username, name: payload.name,
          role: payload.role, phone: payload.phone || '', email: payload.email || '',
          scope: payload.scope || (payload.role === 'sales' ? '本人客户与订单' : '全部数据'),
          status: 1, lastLogin: '—', createdAt: Utils.today()
        };
        db.users.push(user);
        DB.addLog('新增用户', user.username, '成功', Auth.current()?.name);
      }
      DB.save(db);
      return { ...user };
    },

    async toggleUserStatus(id) {
      await delay(240);
      const db = DB.load();
      const user = db.users.find(u => u.id === id);
      if (!user) throw new Error('用户不存在');
      const current = Auth.current();
      if (current && current.id === id) throw new Error('不能停用当前登录账号');
      if (user.role === 'admin' && user.status === 1 && db.users.filter(u => u.role === 'admin' && u.status === 1).length <= 1) {
        throw new Error('系统至少需要保留一个启用的管理员账号');
      }
      user.status = user.status === 1 ? 0 : 1;
      DB.addLog(user.status === 1 ? '启用账号' : '停用账号', user.username, '成功', current?.name);
      DB.save(db);
      return { ...user };
    },

    async resetPassword(id) {
      await delay(260);
      const db = DB.load();
      const user = db.users.find(u => u.id === id);
      if (!user) throw new Error('用户不存在');
      DB.addLog('重置密码', user.username, '成功', Auth.current()?.name);
      DB.save(db);
      return { password: '123456' };
    },

    async getLogs(limit = 8) {
      await delay(160);
      return DB.load().logs.slice(0, limit).map(l => ({ ...l }));
    },

    resetDemoData() { DB.reset(); }
  };

  window.Utils = Utils;
  window.Auth = Auth;
  window.API = API;
  window.DB = DB;
  window.toast = toast;
})();
