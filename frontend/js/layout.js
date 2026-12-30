/* =========================================================
   应用框架脚本：侧边栏、顶栏、角色菜单与页面守卫
   ========================================================= */
(function () {
  'use strict';

  const I = {
    dashboard: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="3" width="7" height="9" rx="1.5"/><rect x="14" y="3" width="7" height="5" rx="1.5"/><rect x="14" y="12" width="7" height="9" rx="1.5"/><rect x="3" y="16" width="7" height="5" rx="1.5"/></svg>',
    quotation: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/><path d="M14 3v5h5"/><path d="M9 13h6M9 17h4"/></svg>',
    cost: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><rect x="4" y="2.5" width="16" height="19" rx="2"/><path d="M8 7h8M8 11h8M8 15h3"/><circle cx="16" cy="16.5" r="3.2"/><path d="M16 15v3"/></svg>',
    fund: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><rect x="2.5" y="6" width="19" height="12" rx="2"/><circle cx="12" cy="12" r="2.6"/><path d="M6 9.5v5M18 9.5v5"/></svg>',
    report: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M4 20V10M10 20V4M16 20v-7M22 20H2"/></svg>',
    agent: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3a7 7 0 0 0-7 7v3.5L3.5 17h17L19 13.5V10a7 7 0 0 0-7-7z"/><path d="M9.5 20.5h5"/><circle cx="9" cy="10" r="1" fill="currentColor" stroke="none"/><circle cx="15" cy="10" r="1" fill="currentColor" stroke="none"/></svg>',
    users: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><circle cx="9" cy="8" r="3.4"/><path d="M2.5 20a6.5 6.5 0 0 1 13 0"/><path d="M16 5.2a3.2 3.2 0 0 1 0 6.1M18.5 20a5.8 5.8 0 0 0-2.3-4.6"/></svg>',
    customer: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M3 21h18"/><path d="M5 21V5.5A1.5 1.5 0 0 1 6.5 4h5A1.5 1.5 0 0 1 13 5.5V21"/><path d="M13 9.5h3.5A1.5 1.5 0 0 1 18 11v10"/><path d="M8 7.5h2M8 11.5h2M8 15.5h2"/></svg>',
    product: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M21 8 12 3 3 8v8l9 5 9-5V8z"/><path d="M3 8l9 5 9-5"/><path d="M12 13v8"/></svg>',
    order: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M6 2h9l3 3v17H6z"/><path d="M14 2v4h4"/><line x1="9" y1="12" x2="15" y2="12"/><line x1="9" y1="16" x2="15" y2="16"/></svg>',
    logout: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4"/><polyline points="16 17 21 12 16 7"/><line x1="21" y1="12" x2="9" y2="12"/></svg>',
    bell: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M18 9a6 6 0 1 0-12 0c0 6-2 7-2 7h16s-2-1-2-7"/><path d="M10 20a2 2 0 0 0 4 0"/></svg>',
    menu: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><line x1="3" y1="6" x2="21" y2="6"/><line x1="3" y1="12" x2="21" y2="12"/><line x1="3" y1="18" x2="21" y2="18"/></svg>',
    chevron: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="6 9 12 15 18 9"/></svg>',
    calendar: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="4.5" width="18" height="17" rx="2"/><line x1="3" y1="9.5" x2="21" y2="9.5"/><line x1="8" y1="2.5" x2="8" y2="6.5"/><line x1="16" y1="2.5" x2="16" y2="6.5"/></svg>',
    bag: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M6 8h12l1.4 11.2a1.8 1.8 0 0 1-1.8 2H6.4a1.8 1.8 0 0 1-1.8-2L6 8z"/><path d="M9 10V6.5a3 3 0 0 1 6 0V10"/><path d="M9.5 14h5"/></svg>',
    archive: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M3 7.2A1.2 1.2 0 0 1 4.2 6h4.3l1.9 2.2h9.4A1.2 1.2 0 0 1 21 9.4V18a1.2 1.2 0 0 1-1.2 1.2H4.2A1.2 1.2 0 0 1 3 18z"/><path d="M7.4 13.2h9.2"/></svg>',
    settings: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .34 1.88l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.7 1.7 0 0 0-1.88-.34 1.7 1.7 0 0 0-1 1.55V21a2 2 0 1 1-4 0v-.09a1.7 1.7 0 0 0-1-1.55 1.7 1.7 0 0 0-1.88.34l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06A1.7 1.7 0 0 0 4.6 15a1.7 1.7 0 0 0-1.55-1H3a2 2 0 1 1 0-4h.09a1.7 1.7 0 0 0 1.55-1 1.7 1.7 0 0 0-.34-1.88l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06A1.7 1.7 0 0 0 9 4.6a1.7 1.7 0 0 0 1-1.55V3a2 2 0 1 1 4 0v.09a1.7 1.7 0 0 0 1 1.55 1.7 1.7 0 0 0 1.88-.34l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06A1.7 1.7 0 0 0 19.4 9c.14.38.45.7.83.85H21a2 2 0 1 1 0 4h-.09a1.7 1.7 0 0 0-1.51 1z"/></svg>',
    home: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M3 10.5 12 3l9 7.5"/><path d="M5.5 9.5V21h13V9.5"/></svg>'
  };

  const MENU = [
    {
      section: '经营概览', items: [
        { key: 'dashboard', label: '经营看板', href: 'dashboard.html', icon: 'dashboard', roles: ['sales', 'finance', 'manager'] }
      ]
    },
    {
      section: '业务管理', items: [
        { key: 'order', label: '订单管理', href: 'order.html', icon: 'order', roles: ['sales', 'finance', 'manager'] },
        { key: 'quotation', label: '报价管理', href: 'quotation.html', icon: 'quotation', roles: ['sales', 'finance', 'manager'] },
        { key: 'customer', label: '客户管理', href: 'customer.html', icon: 'customer', roles: ['sales'] }
      ]
    },
    {
      section: '财务核算', items: [
        { key: 'cost', label: '成本核算', href: 'cost.html', icon: 'cost', roles: ['finance', 'manager'], badge: 'cost' },
        { key: 'fund', label: '应收应付', href: 'fund.html', icon: 'fund', roles: ['finance', 'manager'], badge: 'fundBoth' }
      ]
    },
    {
      section: '报表与智能', items: [
        { key: 'report', label: '报表分析', href: 'report.html', icon: 'report', roles: ['sales', 'finance', 'manager'] },
        { key: 'agent', label: '经营分析智能体', href: 'agent.html', icon: 'agent', roles: ['manager'] }
      ]
    },
    {
      section: '基础数据', items: [
        { key: 'archive', label: '基础档案', href: 'archive.html', icon: 'archive', roles: ['sales', 'finance', 'manager'] }
      ]
    },
    {
      section: '系统管理', items: [
        { key: 'user', label: '用户与权限', href: 'user.html', icon: 'users', roles: ['admin'] },
        { key: 'params', label: '参数配置', href: 'params.html', icon: 'settings', roles: ['admin', 'manager'] },
        { key: 'audit', label: '审计日志', href: 'audit.html', icon: 'report', roles: ['admin'] }
      ]
    }
  ];

  const Layout = {
    I,

    init(opts = {}) {
      const guard = Auth.require(opts.roles);
      if (!guard) return false;
      const user = guard.user;

      this.renderSidebar(user, opts.active, {});
      this.renderTopbar(user, opts.title || '页面', opts, {});

      if (guard.forbidden) {
        this.renderForbidden(user, opts.roles);
        return false;
      }

      this.bind(user);
      // 待办统一显示在顶栏铃铛左侧的操作入口里，不再用弹窗或页面横幅提醒
      API.getBadges().then(b => {
        this.applyBadges(b || {});
      }).catch(() => {});
      // 每 60 秒刷新一次角标，业务员新提交的申请无需刷新页面即可看到
      clearInterval(this._badgeTimer);
      this._badgeTimer = setInterval(() => {
        API.getBadges().then(b => this.applyBadges(b || {})).catch(() => {});
      }, 60000);
      document.title = `${opts.title || '工作台'} · 箱包成本核算与经营决策系统`;
      return true;
    },

    /* 角标与待办由后端接口异步返回后回填，避免阻塞页面渲染 */
    applyBadges(badges) {
      // 应收应付合并成一个角标：收款待核销 + 逾期应收
      const _b = badges || {};
      _b.fundTotal = Number(_b.receiveApply || 0) + Number(_b.overdue || 0);
      document.querySelectorAll('[data-badge]').forEach(el => {
        const n = Number(_b[el.dataset.badge] || 0);
        el.textContent = n ? String(n) : '';
        el.style.display = n ? '' : 'none';
      });
      this.renderNotify(badges);
      this.renderApprovalChip(badges);
    },

    /* 顶栏铃铛左侧的待办入口：管理者看审批，财务看资金类；只有一类时直达对应页面 */
    renderApprovalChip(badges) {
      const chip = document.getElementById('approvalChip');
      if (!chip) return;
      const role = (Auth.current() || {}).role;
      const list = [];
      if (role === 'manager') {
        const q = Number(badges.quotePending || 0);
        const c = Number(badges.cancelPending || 0);
        if (q) list.push({ n: q, text: `${q} 条报价待审批`, href: 'quotation.html?status=待审批' });
        if (c) list.push({ n: c, text: `${c} 笔取消待审批`, href: 'order.html?approval=1' });
      } else if (role === 'finance') {
        const r = Number(badges.receiveApply || 0);
        const o = Number(badges.overdue || 0);
        const k = Number(badges.pendingCost || 0);
        if (r) list.push({ n: r, text: `${r} 笔收款待核销`, href: 'fund.html?pendingApply=1' });
        if (o) list.push({ n: o, text: `${o} 笔应收逾期`, href: 'fund.html?type=AR&status=已逾期' });
        if (k) list.push({ n: k, text: `${k} 个款式待补成本`, href: 'cost.html' });
      } else if (role === 'sales') {
        const a = Number(badges.quoteApproved || 0);
        if (a) list.push({ n: a, text: `${a} 条报价审批通过，待转订单`, href: 'quotation.html?status=已确认' });
      }
      if (!list.length) { chip.style.display = 'none'; return; }
      chip.style.display = '';
      if (list.length === 1) {
        chip.textContent = list[0].text;
        chip.dataset.target = list[0].href;
      } else {
        chip.textContent = `${list.reduce((s, i) => s + i.n, 0)} 项待办`;
        chip.dataset.target = 'notify';
      }
    },

    renderNotify(badges) {
      const box = document.getElementById('notifyList');
      if (!box) return;
      const role = (Auth.current() || {}).role;
      const items = [];
      // 财务：资金类待办；管理者：审批类待办
      if (role === 'finance') {
        if (badges.overdue) items.push({ icon: 'fund', n: Number(badges.overdue), title: `${badges.overdue} 笔应收已逾期`, desc: '按到期日实时判定，建议优先跟进', href: 'fund.html?type=AR&status=已逾期' });
        if (badges.receiveApply) items.push({ icon: 'fund', n: Number(badges.receiveApply), title: `${badges.receiveApply} 笔收款确认待核销`, desc: '业务员已提交到账信息，核销后自动计入回款', href: 'fund.html?pendingApply=1' });
        if (badges.pendingCost) items.push({ icon: 'cost', n: Number(badges.pendingCost), title: `${badges.pendingCost} 个款式未维护成本`, desc: '成本核算页可直接补录四项成本', href: 'cost.html' });
      }
      if (role === 'manager') {
        if (badges.quotePending) items.push({ icon: 'quotation', n: Number(badges.quotePending), title: `${badges.quotePending} 条报价待审批`, desc: '低于红线价的报价，审批通过后置为已确认，由业务员转订单', href: 'quotation.html?status=待审批' });
        if (badges.cancelPending) items.push({ icon: 'order', n: Number(badges.cancelPending), title: `${badges.cancelPending} 笔订单取消待审批`, desc: '下单超 3 天或已发货的取消申请，批准后才真正取消', href: 'order.html?approval=1' });
      }
      if (role === 'sales') {
        if (badges.quoteApproved) items.push({ icon: 'quotation', n: Number(badges.quoteApproved), title: `${badges.quoteApproved} 条报价审批通过`, desc: '管理者已通过你的超红线报价，可去报价管理页转订单', href: 'quotation.html?status=已确认' });
      }
      const count = document.getElementById('notifyCount');
      // 口径与顶栏入口一致：按件数合计，不是按类别数
      if (count) count.textContent = items.reduce((s, i) => s + (i.n || 1), 0) + ' 项';
      // 铃铛已移除，待办入口本身就在顶栏常显，无需再维护红点

      box.innerHTML = items.length ? items.map(n => `
        <a class="dropdown-item" href="${n.href}" style="align-items:flex-start;padding:11px 14px;border-radius:0;gap:10px">
          <span style="width:30px;height:30px;border-radius:8px;background:var(--brand-50);color:var(--brand-600);display:flex;align-items:center;justify-content:center;flex:none">${I[n.icon] || I.report}</span>
          <span style="min-width:0">
            <span style="display:block;font-size:12.5px;font-weight:600;color:var(--ink)">${n.title}</span>
            <span style="display:block;font-size:11px;color:var(--muted);margin-top:1px">${n.desc}</span>
          </span>
        </a>`).join('')
        : '<div style="padding:22px 14px;text-align:center;font-size:12px;color:var(--muted)">暂无待办提醒</div>';
    },

    renderSidebar(user, active, badges) {
      const el = document.getElementById('sidebar');
      if (!el) return;
      const role = Auth.ROLES[user.role] || { label: user.role };
      let nav = '';
      MENU.forEach(group => {
        const items = group.items.filter(it => it.roles.includes(user.role));
        if (!items.length) return;
        // 分组标题始终显示，标题名与该组实际内容对应
        nav += `<div class="nav-group"><div class="nav-group-title">${group.section}</div>`;
        items.forEach(it => {
          let count = '';
          if (it.badge === 'overdue') count = `<span class="nav-count" data-badge="overdue" style="display:none"></span>`;
          if (it.badge === 'receiveApply') count = `<span class="nav-count" data-badge="receiveApply" style="display:none"></span>`;
          // 应收应付角标只给财务，合并成一个数字（收款待核销 + 逾期应收）；管理者看数据不做提醒
          if (it.badge === 'fundBoth') {
            count = user.role === 'finance'
              ? `<span class="nav-count" data-badge="fundTotal" style="display:none" title="资金待办合计（收款待核销 + 逾期应收）"></span>`
              : '';
          }
          if (it.badge === 'cost') count = user.role === 'finance' ? `<span class="nav-count" data-badge="pendingCost" style="display:none" title="未维护成本的款式"></span>` : '';
          // 管理者：报价 / 订单菜单上直接显示待审批条数
          if (it.key === 'quotation' && user.role === 'manager') {
            count = `<span class="nav-count" data-badge="quotePending" style="display:none" title="待审批报价"></span>`;
          }
          if (it.key === 'order' && user.role === 'manager') {
            count = `<span class="nav-count" data-badge="cancelPending" style="display:none" title="待审批的取消申请"></span>`;
          }
          nav += `<a class="nav-item ${active === it.key ? 'active' : ''}" href="${it.href}" title="${it.label}">
            ${I[it.icon] || I.dashboard}<span class="nav-label">${it.label}</span>${count}
          </a>`;
        });
        nav += '</div>';
      });

      el.innerHTML = `
        <div class="sidebar-brand" id="sidebarBrand">
          <div class="brand-text">
            <div class="brand-name">箱包成本核算与经营决策系统</div>
            <div class="brand-sub">COST & DECISION SYSTEM</div>
          </div>
        </div>
        <div class="sidebar-scroll">${nav}</div>`;
    },

    renderTopbar(user, title, opts, badges) {
      const el = document.getElementById('topbar');
      if (!el) return;
      const role = Auth.ROLES[user.role] || { label: user.role };
      const crumbs = opts.breadcrumb || ['工作台', title];
      const crumbHtml = crumbs.map((c, i) => i === crumbs.length - 1
        ? `<span class="current">${Utils.esc(c)}</span>`
        : `<span>${Utils.esc(c)}</span>${I.chevron}`).join('');

      const notifyPlaceholder = '<div style="padding:22px 14px;text-align:center;font-size:12px;color:var(--muted)">正在读取待办…</div>';

      el.innerHTML = `
        <div class="topbar-left">
          <button class="topbar-toggle" id="sidebarToggle" title="展开 / 收起侧边栏">${I.menu}</button>
          <div class="crumb">${I.home}${crumbHtml}</div>
        </div>
        <div class="topbar-right">
          <div class="topbar-date">${I.calendar}<span>${Utils.todayCN()}</span></div>
          ${(user.role === 'manager' || user.role === 'finance') ? `
          <div class="dropdown" id="notifyDropdown">
            <button class="approval-chip" id="approvalChip" style="display:none" title="查看待办明细"></button>
            <div class="dropdown-menu" style="width:300px;padding:0;overflow:hidden">
              <div style="padding:13px 15px;border-bottom:1px solid var(--line);display:flex;justify-content:space-between;align-items:center">
                <span style="font-size:13px;font-weight:600">待办提醒</span>
                <span class="tag tag-red" id="notifyCount">— 项</span>
              </div>
              <div style="max-height:300px;overflow:auto" id="notifyList">${notifyPlaceholder}</div>
            </div>
          </div>` : ''}
          <div class="user-chip static" id="userChip" title="${Utils.esc(role.label)}">
            <span class="avatar">${Utils.esc(user.name.slice(0, 1))}</span>
            <span class="uc-line">
              <span class="uc-name">${Utils.esc(user.name)}</span>
              <span class="uc-sep">·</span>
              <span class="uc-id">工号 ${Utils.esc(user.id || '—')}</span>
              <span class="uc-sep">·</span>
              <span class="uc-role">${Utils.esc(role.label)}</span>
            </span>
          </div>
          <button class="icon-btn" id="topbarLogout" title="退出登录">${I.logout}</button>
        </div>`;
    },

    renderForbidden(user, roles) {
      const map = { sales: '业务员', finance: '财务人员', manager: '管理者', admin: '管理员' };
      const allowed = (roles || []).map(r => map[r] || r).join('、');
      const body = document.getElementById('pageBody');
      if (!body) return;
      body.innerHTML = `
        <div class="forbidden">
          <div class="code">403</div>
          <div class="title">当前角色无权访问该页面</div>
          <div class="desc">你的角色是「${Auth.ROLES[user.role]?.label || user.role}」，本页面仅对 ${allowed} 开放。如需访问，请联系管理员调整角色权限。</div>
          <a class="btn btn-primary mt-20" href="${Auth.homeFor(user.role)}">返回我的工作台</a>
        </div>`;
    },

    bind(user) {
      const shell = document.querySelector('.app-shell');
      const toggleBtn = document.getElementById('sidebarToggle');
      const brand = document.getElementById('sidebarBrand');

      if (localStorage.getItem('bag_sidebar_collapsed') === '1' && window.innerWidth > 980) {
        shell.classList.add('collapsed');
      }

      toggleBtn && toggleBtn.addEventListener('click', () => {
        if (window.innerWidth <= 980) shell.classList.toggle('mobile-open');
        else {
          shell.classList.toggle('collapsed');
          localStorage.setItem('bag_sidebar_collapsed', shell.classList.contains('collapsed') ? '1' : '0');
        }
      });

      brand && brand.addEventListener('click', () => { location.href = Auth.homeFor(user.role); });

      const logout = () => Auth.logout();
      const sidebarLogout = document.getElementById('sidebarLogout');
      sidebarLogout && sidebarLogout.addEventListener('click', e => { e.stopPropagation(); logout(); });
      const topbarLogout = document.getElementById('topbarLogout');
      topbarLogout && topbarLogout.addEventListener('click', e => { e.stopPropagation(); logout(); });

      // 账号信息（名字 + 账号）常显在顶栏，不再需要下拉面板

      const notifyDropdown = document.getElementById('notifyDropdown');

      // 顶栏待办入口：单一类型直达页面；多类待办展开同一入口的下拉明细
      const approvalChip = document.getElementById('approvalChip');
      approvalChip && approvalChip.addEventListener('click', e => {
        e.stopPropagation();
        const target = approvalChip.dataset.target;
        if (target && target !== 'notify') { location.href = target; return; }
        notifyDropdown?.classList.toggle('open');
      });

      document.addEventListener('click', e => {
        if (!e.target.closest('#notifyDropdown')) notifyDropdown?.classList.remove('open');
        if (window.innerWidth <= 980 && shell.classList.contains('mobile-open') && !e.target.closest('.sidebar') && !e.target.closest('#sidebarToggle')) {
          shell.classList.remove('mobile-open');
        }
      });

      // 会话保活
      let last = 0;
      ['click', 'keydown', 'mousemove'].forEach(evt => document.addEventListener(evt, () => {
        const now = Date.now();
        if (now - last > 60000) { last = now; Auth.touch(); }
      }, { passive: true }));

      // 30 分钟无操作自动退出
      let idleTimer = null;
      const resetIdle = () => {
        clearTimeout(idleTimer);
        idleTimer = setTimeout(() => {
          toast('长时间未操作，会话已过期，请重新登录', 'info', 3000);
          setTimeout(() => Auth.logout(), 900);
        }, 30 * 60 * 1000);
      };
      ['click', 'keydown', 'mousemove', 'scroll'].forEach(evt => document.addEventListener(evt, resetIdle, { passive: true }));
      resetIdle();
    }
  };

  /* =========================================================
     统一弹窗：替代浏览器原生 confirm / prompt / alert
     UI.confirm(opts) -> Promise<boolean>
     UI.prompt(opts)  -> Promise<string|null>
     UI.alert(opts)   -> Promise<void>
     UI.form(opts)    -> Promise<object|null>
     ========================================================= */
  const UI = (function () {
    const CLOSE_SVG = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><line x1="6" y1="6" x2="18" y2="18"/><line x1="18" y1="6" x2="6" y2="18"/></svg>';
    let box = null, overlay = null, titleEl = null, subEl = null, textEl = null,
      fieldsEl = null, okBtn = null, cancelBtn = null, closeBtn = null, altBtn = null;
    let resolver = null, fields = [], mode = 'confirm';

    function esc(s) {
      return String(s == null ? '' : s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
    }

    function ensure() {
      if (box) return;
      document.body.insertAdjacentHTML('beforeend', `
        <div class="overlay" id="uiOverlay"></div>
        <div class="modal modal-sm" id="uiModal" role="dialog" aria-modal="true">
          <div class="modal-head">
            <div>
              <div class="modal-title" id="uiTitle">提示</div>
              <div class="modal-sub" id="uiSub" style="display:none"></div>
            </div>
            <button class="modal-close" id="uiClose" type="button" aria-label="关闭">${CLOSE_SVG}</button>
          </div>
          <div class="modal-body">
            <div class="ui-text" id="uiText" style="display:none"></div>
            <div class="ui-fields" id="uiFields"></div>
          </div>
          <div class="modal-foot">
            <button class="btn" id="uiAlt" type="button" style="display:none"></button>
            <button class="btn" id="uiCancel" type="button">取消</button>
            <button class="btn btn-primary" id="uiOk" type="button">确定</button>
          </div>
        </div>`);
      overlay = document.getElementById('uiOverlay');
      box = document.getElementById('uiModal');
      titleEl = document.getElementById('uiTitle');
      subEl = document.getElementById('uiSub');
      textEl = document.getElementById('uiText');
      fieldsEl = document.getElementById('uiFields');
      okBtn = document.getElementById('uiOk');
      cancelBtn = document.getElementById('uiCancel');
      closeBtn = document.getElementById('uiClose');
      altBtn = document.getElementById('uiAlt');
      overlay.addEventListener('click', () => settle(null));
      closeBtn.addEventListener('click', () => settle(null));
      cancelBtn.addEventListener('click', () => settle(null));
      altBtn.addEventListener('click', () => settle('alt'));
      okBtn.addEventListener('click', () => confirmOk());
      box.addEventListener('keydown', e => {
        if (e.key === 'Escape') { e.stopPropagation(); settle(null); return; }
        if (e.key === 'Enter' && e.target.tagName !== 'TEXTAREA') { e.preventDefault(); confirmOk(); }
      });
    }

    function readValues() {
      const out = {};
      fields.forEach(f => {
        const el = fieldsEl.querySelector('[data-input="' + f.key + '"]');
        out[f.key] = el ? el.value.trim() : '';
      });
      return out;
    }

    function confirmOk() {
      if (mode === 'confirm' || mode === 'alert') { settle(true); return; }
      if (mode === 'choice') { settle('ok'); return; }
      const vals = readValues();
      let ok = true;
      fields.forEach(f => {
        const wrap = fieldsEl.querySelector('[data-key="' + f.key + '"]');
        const val = vals[f.key];
        let msg = '';
        if (f.required && !val) msg = f.error || '请填写该项';
        else if (f.maxlength && val.length > f.maxlength) msg = '不能超过 ' + f.maxlength + ' 字';
        else if (typeof f.validate === 'function') msg = f.validate(val, vals) || '';
        const errEl = wrap && wrap.querySelector('.error-text');
        if (errEl) errEl.textContent = msg || f.error || '请填写该项';
        if (wrap) wrap.classList.toggle('has-error', !!msg);
        if (msg) ok = false;
      });
      if (!ok) return;
      settle(vals);
    }

    function settle(payload) {
      const fn = resolver;
      resolver = null;
      box.classList.remove('open');
      overlay.classList.remove('open');
      if (fn) fn(payload);
    }

    function open(opts) {
      ensure();
      mode = opts.mode || 'confirm';
      fields = opts.fields || [];
      titleEl.textContent = opts.title || (mode === 'alert' ? '提示' : '确认操作');
      subEl.textContent = opts.sub || '';
      subEl.style.display = opts.sub ? 'block' : 'none';
      textEl.textContent = opts.message || '';
      textEl.style.display = opts.message ? 'block' : 'none';
      okBtn.textContent = opts.okText || (mode === 'alert' ? '知道了' : '确定');
      okBtn.className = 'btn ' + (opts.danger ? 'btn-danger' : 'btn-primary');
      cancelBtn.textContent = opts.cancelText || '取消';
      cancelBtn.style.display = (mode === 'alert' && !opts.cancelText) ? 'none' : '';
      closeBtn.style.display = (mode === 'alert' && !opts.cancelText) ? 'none' : '';
      if (opts.altText) {
        altBtn.textContent = opts.altText;
        altBtn.style.display = '';
      } else {
        altBtn.style.display = 'none';
      }
      fieldsEl.innerHTML = fields.map(f => {
        const req = f.required ? ' <span class="req">*</span>' : '';
        const ph = f.placeholder ? ' placeholder="' + esc(f.placeholder) + '"' : '';
        const max = f.maxlength ? ' maxlength="' + f.maxlength + '"' : '';
        const input = f.type === 'textarea'
          ? '<textarea class="textarea" data-input="' + f.key + '"' + ph + max + '>' + esc(f.value || '') + '</textarea>'
          : '<input class="input" type="' + (f.type || 'text') + '" data-input="' + f.key + '" value="' + esc(f.value || '') + '"' + ph + max + '>';
        return '<div class="field" data-key="' + f.key + '">'
          + '<label>' + esc(f.label || '') + req + '</label>' + input
          + '<div class="error-text">' + esc(f.error || '请填写该项') + '</div></div>';
      }).join('');
      overlay.classList.add('open');
      box.classList.add('open');
      const firstInput = fieldsEl.querySelector('[data-input]');
      setTimeout(() => { if (firstInput) { firstInput.focus(); firstInput.select && firstInput.select(); } else { okBtn.focus(); } }, 120);
      return new Promise(res => { resolver = res; });
    }

    return {
      confirm(opts) {
        return open(Object.assign({ mode: 'confirm' }, opts)).then(v => v === true);
      },
      alert(opts) {
        return open(Object.assign({ mode: 'alert' }, opts)).then(() => undefined);
      },
      prompt(opts) {
        const f = {
          key: 'value',
          label: opts.label || '',
          placeholder: opts.placeholder || '',
          value: opts.value || '',
          type: opts.multiline ? 'textarea' : 'text',
          required: !!opts.required,
          maxlength: opts.maxlength || 200,
          error: opts.error || ''
        };
        return open(Object.assign({ mode: 'form' }, opts, { fields: [f] }))
          .then(v => (v ? v.value : null));
      },
      form(opts) {
        return open(Object.assign({ mode: 'form' }, opts)).then(v => v || null);
      },
      /* 三态选择：返回 'ok' | 'alt' | null */
      choice(opts) {
        return open(Object.assign({ mode: 'choice' }, opts));
      }
    };
  })();

  window.UI = UI;
  window.Layout = Layout;
})();
