/* =========================================================
   演示数据集（箱包成本核算与经营决策系统）
   说明：无后端时作为静态演示数据源，所有金额单位：元
   ========================================================= */
window.BAG_SEED = (function () {
  const customers = [
    { id: 'C001', name: '杭州云途商贸有限公司', contact: '周敏', phone: '138****2101', region: '浙江·杭州', credit: 300000, term: 45 },
    { id: 'C002', name: '上海锦程箱包有限公司', contact: '吴磊', phone: '139****3322', region: '上海', credit: 500000, term: 60 },
    { id: 'C003', name: '广州汇美贸易有限公司', contact: '林嘉', phone: '137****5566', region: '广东·广州', credit: 200000, term: 30 },
    { id: 'C004', name: '深圳跨境优选科技有限公司', contact: '赵倩', phone: '136****7788', region: '广东·深圳', credit: 800000, term: 90 },
    { id: 'C005', name: '成都悠然百货有限公司', contact: '何静', phone: '135****9900', region: '四川·成都', credit: 150000, term: 30 },
    { id: 'C006', name: '南京瑞丰皮具有限公司', contact: '胡斌', phone: '133****1234', region: '江苏·南京', credit: 260000, term: 60 },
    { id: 'C007', name: '北京华信礼品有限公司', contact: '孙悦', phone: '131****4567', region: '北京', credit: 180000, term: 45 },
    { id: 'C008', name: '义乌小商品城贸易部', contact: '金晨', phone: '130****8899', region: '浙江·义乌', credit: 120000, term: 30 }
  ];

  const products = [
    { id: 'P001', name: '商务双肩背包', category: '双肩包', spec: '15.6 英寸 / 防泼水', stdUnit: 54.00, salePrice: 78, unit: '只' },
    { id: 'P002', name: '轻量拉杆箱', category: '拉杆箱', spec: '20 英寸 / PC 箱体', stdUnit: 148.00, salePrice: 219, unit: '只' },
    { id: 'P003', name: '通勤女式手提包', category: '女包', spec: '头层牛皮 / 中号', stdUnit: 62.00, salePrice: 89, unit: '只' },
    { id: 'P004', name: '复古真皮钱包', category: '钱包', spec: '短款 / 牛皮', stdUnit: 28.00, salePrice: 46, unit: '只' },
    { id: 'P005', name: '户外登山包 45L', category: '双肩包', spec: '尼龙 / 背负系统', stdUnit: 96.00, salePrice: 139, unit: '只' },
    { id: 'P006', name: '儿童卡通书包', category: '双肩包', spec: '轻量护脊', stdUnit: 36.00, salePrice: 55, unit: '只' },
    { id: 'P007', name: '商务公文手提包', category: '女包', spec: '加大号 / 防刮', stdUnit: 88.00, salePrice: 118, unit: '只' },
    { id: 'P008', name: '旅行化妆收纳包', category: '钱包', spec: '防泼水 / 多隔层', stdUnit: 18.00, salePrice: 26, unit: '只' }
  ];

  const users = [
    { id: 'U001', username: 'admin', name: '曾庆佳', role: 'admin', phone: '138****0001', email: 'admin@bagcost.cn', scope: '全部数据', status: 1, lastLogin: '2026-12-02 08:12', createdAt: '2026-09-01' },
    { id: 'U002', username: 'manager', name: '曾宪阳', role: 'manager', phone: '138****0002', email: 'manager@bagcost.cn', scope: '全部数据（只读）', status: 1, lastLogin: '2026-12-01 19:40', createdAt: '2026-09-01' },
    { id: 'U003', username: 'finance', name: '李鑫', role: 'finance', phone: '138****0003', email: 'finance@bagcost.cn', scope: '全部数据', status: 1, lastLogin: '2026-12-02 09:05', createdAt: '2026-09-01' },
    { id: 'U004', username: 'sales', name: '陈锦坤', role: 'sales', phone: '138****0004', email: 'sales@bagcost.cn', scope: '本人客户与订单', status: 1, lastLogin: '2026-12-02 08:47', createdAt: '2026-09-01' },
    { id: 'U005', username: 'wangfang', name: '王芳', role: 'sales', phone: '138****0005', email: 'wangfang@bagcost.cn', scope: '本人客户与订单', status: 0, lastLogin: '2026-11-18 16:20', createdAt: '2026-09-15' }
  ];

  const quotations = [
    {
      no: 'BJ202611001', customerId: 'C002', productId: 'P001', qty: 1000, date: '2026-11-01', deliveryDate: '2026-12-02',
      status: '已转订单', salesman: '陈锦坤', remark: '客户要求加印企业 Logo，已计入加工费。',
      versions: [
        { v: 1, price: 76, date: '2026-11-01 10:20', note: '首次报价', operator: '陈锦坤' },
        { v: 2, price: 78, date: '2026-11-02 14:05', note: '面料涨价，上调 2 元', operator: '陈锦坤' }
      ]
    },
    {
      no: 'BJ202611002', customerId: 'C004', productId: 'P002', qty: 350, date: '2026-11-05', deliveryDate: '2026-12-06',
      status: '已转订单', salesman: '陈锦坤', remark: '跨境订单，需提供英文装箱单。',
      versions: [
        { v: 1, price: 218, date: '2026-11-05 09:30', note: '首次报价', operator: '陈锦坤' },
        { v: 2, price: 210, date: '2026-11-06 11:15', note: '客户批量议价，下调 8 元', operator: '陈锦坤' }
      ]
    },
    {
      no: 'BJ202612001', customerId: 'C003', productId: 'P003', qty: 800, date: '2026-12-01', deliveryDate: '2026-12-28',
      status: '已提交', salesman: '陈锦坤', remark: '客户对五金件镀色有指定要求。',
      versions: [
        { v: 1, price: 86, date: '2026-12-01 09:12', note: '首次报价', operator: '陈锦坤' },
        { v: 2, price: 82, date: '2026-12-02 10:36', note: '客户比价后要求下调', operator: '陈锦坤' }
      ]
    },
    {
      no: 'BJ202612002', customerId: 'C004', productId: 'P002', qty: 600, date: '2026-12-02', deliveryDate: '2026-12-30',
      status: '已提交', salesman: '陈锦坤', remark: '含轮组升级，单价高于常规款。',
      versions: [
        { v: 1, price: 219, date: '2026-12-02 11:02', note: '首次报价', operator: '陈锦坤' }
      ]
    },
    {
      no: 'BJ202612003', customerId: 'C005', productId: 'P006', qty: 1000, date: '2026-12-02', deliveryDate: '2027-01-04',
      status: '草稿', salesman: '陈锦坤', remark: '待确认卡通图案版权。',
      versions: [
        { v: 1, price: 52, date: '2026-12-02 13:20', note: '首次报价（草稿）', operator: '陈锦坤' }
      ]
    },
    {
      no: 'BJ202612004', customerId: 'C006', productId: 'P005', qty: 500, date: '2026-12-02', deliveryDate: '2027-01-08',
      status: '已提交', salesman: '陈锦坤', remark: '户外渠道专供款。',
      versions: [
        { v: 1, price: 138, date: '2026-12-02 14:08', note: '首次报价', operator: '陈锦坤' }
      ]
    },
    {
      no: 'BJ202612005', customerId: 'C007', productId: 'P004', qty: 1500, date: '2026-11-20', deliveryDate: '2026-12-20',
      status: '已过期', salesman: '陈锦坤', remark: '客户未在有效期内确认。',
      versions: [
        { v: 1, price: 39, date: '2026-11-20 15:40', note: '首次报价', operator: '陈锦坤' }
      ]
    },
    {
      no: 'BJ202612006', customerId: 'C008', productId: 'P008', qty: 1500, date: '2026-12-01', deliveryDate: '2027-01-05',
      status: '已提交', salesman: '陈锦坤', remark: '低毛利预警，价格已接近成本线。',
      versions: [
        { v: 1, price: 24, date: '2026-12-01 16:22', note: '首次报价', operator: '陈锦坤' }
      ]
    },
    {
      no: 'BJ202612007', customerId: 'C001', productId: 'P007', qty: 600, date: '2026-12-02', deliveryDate: '2027-01-10',
      status: '草稿', salesman: '陈锦坤', remark: '需确认是否含肩带。',
      versions: [
        { v: 1, price: 96, date: '2026-12-02 15:02', note: '首次报价（草稿）', operator: '陈锦坤' }
      ]
    },
    {
      no: 'BJ202612008', customerId: 'C003', productId: 'P001', qty: 1200, date: '2026-12-02', deliveryDate: '2027-01-12',
      status: '已提交', salesman: '陈锦坤', remark: '年度框架协议首批。',
      versions: [
        { v: 1, price: 77, date: '2026-12-02 16:10', note: '首次报价', operator: '陈锦坤' }
      ]
    }
  ];

  const orders = [
    { moId: 'MO202607001', soId: 'SO202607001', customerId: 'C001', productId: 'P001', qty: 800, unitPrice: 76, orderDate: '2026-07-06', deliveryDate: '2026-08-05', salesman: '陈锦坤', status: '已关账', costStatus: '已关账', cost: { material: 31000, labor: 8200, overhead: 3900, outsourcing: 1200 } },
    { moId: 'MO202607002', soId: 'SO202607002', customerId: 'C007', productId: 'P004', qty: 2000, unitPrice: 40, orderDate: '2026-07-12', deliveryDate: '2026-08-11', salesman: '陈锦坤', status: '已关账', costStatus: '已关账', cost: { material: 39900, labor: 10200, overhead: 5100, outsourcing: 1800 } },
    { moId: 'MO202608001', soId: 'SO202608001', customerId: 'C002', productId: 'P002', qty: 400, unitPrice: 215, orderDate: '2026-08-03', deliveryDate: '2026-09-02', salesman: '陈锦坤', status: '已关账', costStatus: '已关账', cost: { material: 43400, labor: 11160, overhead: 5580, outsourcing: 1860 } },
    { moId: 'MO202608002', soId: 'SO202608002', customerId: 'C005', productId: 'P006', qty: 1200, unitPrice: 50, orderDate: '2026-08-08', deliveryDate: '2026-09-07', salesman: '陈锦坤', status: '已关账', costStatus: '已关账', cost: { material: 31920, labor: 8160, overhead: 4080, outsourcing: 1440 } },
    { moId: 'MO202609001', soId: 'SO202609001', customerId: 'C003', productId: 'P003', qty: 900, unitPrice: 86, orderDate: '2026-09-05', deliveryDate: '2026-10-05', salesman: '陈锦坤', status: '已关账', costStatus: '已关账', cost: { material: 42840, labor: 10980, overhead: 5580, outsourcing: 1800 } },
    { moId: 'MO202609002', soId: 'SO202609002', customerId: 'C004', productId: 'P005', qty: 500, unitPrice: 136, orderDate: '2026-09-15', deliveryDate: '2026-10-15', salesman: '陈锦坤', status: '已关账', costStatus: '已关账', cost: { material: 37450, labor: 9630, overhead: 4920, outsourcing: 1500 } },
    { moId: 'MO202610001', soId: 'SO202610001', customerId: 'C001', productId: 'P001', qty: 1000, unitPrice: 75, orderDate: '2026-10-08', deliveryDate: '2026-11-07', salesman: '陈锦坤', status: '已关账', costStatus: '已关账', cost: { material: 39200, labor: 10400, overhead: 4900, outsourcing: 1500 } },
    { moId: 'MO202610002', soId: 'SO202610002', customerId: 'C003', productId: 'P003', qty: 700, unitPrice: 79, orderDate: '2026-10-12', deliveryDate: '2026-11-11', salesman: '陈锦坤', status: '已关账', costStatus: '已关账', cost: { material: 38220, labor: 10920, overhead: 4200, outsourcing: 1260 } },
    { moId: 'MO202610003', soId: 'SO202610003', customerId: 'C007', productId: 'P004', qty: 1500, unitPrice: 39, orderDate: '2026-10-20', deliveryDate: '2026-11-19', salesman: '陈锦坤', status: '已关账', costStatus: '已关账', cost: { material: 29400, labor: 7500, overhead: 3600, outsourcing: 1500 } },
    { moId: 'MO202611001', soId: 'SO202611001', customerId: 'C002', productId: 'P001', qty: 1000, unitPrice: 78, orderDate: '2026-11-02', deliveryDate: '2026-12-02', salesman: '陈锦坤', status: '已完工', costStatus: '已核算', cost: { material: 41080, labor: 9900, overhead: 3870, outsourcing: 1500 } },
    { moId: 'MO202611002', soId: 'SO202611002', customerId: 'C004', productId: 'P002', qty: 350, unitPrice: 210, orderDate: '2026-11-06', deliveryDate: '2026-12-06', salesman: '陈锦坤', status: '已完工', costStatus: '已核算', cost: { material: 38500, labor: 9800, overhead: 4900, outsourcing: 1400 } },
    { moId: 'MO202611003', soId: 'SO202611003', customerId: 'C006', productId: 'P007', qty: 600, unitPrice: 92, orderDate: '2026-11-15', deliveryDate: '2026-12-15', salesman: '陈锦坤', status: '已完工', costStatus: '已核算', cost: { material: 39600, labor: 10800, overhead: 4800, outsourcing: 1200 } },
    { moId: 'MO202612001', soId: 'SO202612001', customerId: 'C001', productId: 'P001', qty: 1000, unitPrice: 78, orderDate: '2026-12-01', deliveryDate: '2026-12-25', salesman: '陈锦坤', status: '已完工', costStatus: '草稿', cost: { material: 41080, labor: 9900, overhead: 3870, outsourcing: 1500 } },
    { moId: 'MO202612002', soId: 'SO202612002', customerId: 'C004', productId: 'P002', qty: 600, unitPrice: 219, orderDate: '2026-12-02', deliveryDate: '2026-12-30', salesman: '陈锦坤', status: '已完工', costStatus: '草稿', cost: { material: 63000, labor: 16200, overhead: 8100, outsourcing: 2700 } },
    { moId: 'MO202612003', soId: 'SO202612003', customerId: 'C003', productId: 'P003', qty: 800, unitPrice: 82, orderDate: '2026-12-02', deliveryDate: '2026-12-28', salesman: '陈锦坤', status: '已完工', costStatus: '已核算', cost: { material: 40880, labor: 11680, overhead: 4800, outsourcing: 1040 } },
    { moId: 'MO202612004', soId: 'SO202612004', customerId: 'C005', productId: 'P006', qty: 1000, unitPrice: 52, orderDate: '2026-12-03', deliveryDate: '2026-12-30', salesman: '陈锦坤', status: '已完工', costStatus: '草稿', cost: { material: 25600, labor: 6800, overhead: 3200, outsourcing: 1000 } },
    { moId: 'MO202612005', soId: 'SO202612005', customerId: 'C008', productId: 'P008', qty: 1500, unitPrice: 24, orderDate: '2026-12-04', deliveryDate: '2027-01-05', salesman: '陈锦坤', status: '已完工', costStatus: '草稿', cost: { material: 27600, labor: 6200, overhead: 3200, outsourcing: 750 }, defects: ['成本未复核'] },
    { moId: 'MO202612006', soId: 'SO202612006', customerId: 'C006', productId: 'P005', qty: 400, unitPrice: 138, orderDate: '2026-12-05', deliveryDate: '2027-01-08', salesman: '陈锦坤', status: '生产中', costStatus: '草稿', cost: { material: 0, labor: 0, overhead: 0, outsourcing: 0 }, defects: ['未领料', '未报工', '费用未归集'] },
    { moId: 'MO202612007', soId: 'SO202612007', customerId: 'C007', productId: 'P004', qty: 500, unitPrice: 39, orderDate: '2026-12-01', deliveryDate: '2026-12-28', salesman: '陈锦坤', status: '已取消', costStatus: '草稿', cost: { material: 0, labor: 0, overhead: 0, outsourcing: 0 } }
  ];

  // 应收台账：金额 = 订单成交额，回款按客户账期分次登记
  const receivables = [
    { arNo: 'AR202607001', customerId: 'C001', orderNo: 'SO202607001', amount: 60800, received: 60800, startDate: '2026-07-06', term: 45 },
    { arNo: 'AR202607002', customerId: 'C007', orderNo: 'SO202607002', amount: 80000, received: 50000, startDate: '2026-07-12', term: 45 },
    { arNo: 'AR202608001', customerId: 'C002', orderNo: 'SO202608001', amount: 86000, received: 60000, startDate: '2026-08-03', term: 60 },
    { arNo: 'AR202608002', customerId: 'C005', orderNo: 'SO202608002', amount: 60000, received: 60000, startDate: '2026-08-08', term: 30 },
    { arNo: 'AR202609001', customerId: 'C003', orderNo: 'SO202609001', amount: 77400, received: 40000, startDate: '2026-09-05', term: 30 },
    { arNo: 'AR202609002', customerId: 'C004', orderNo: 'SO202609002', amount: 68000, received: 0, startDate: '2026-09-15', term: 90 },
    { arNo: 'AR202610001', customerId: 'C001', orderNo: 'SO202610001', amount: 75000, received: 75000, startDate: '2026-10-08', term: 45 },
    { arNo: 'AR202610002', customerId: 'C003', orderNo: 'SO202610002', amount: 55300, received: 20000, startDate: '2026-10-12', term: 30 },
    { arNo: 'AR202610003', customerId: 'C007', orderNo: 'SO202610003', amount: 58500, received: 0, startDate: '2026-10-20', term: 45 },
    { arNo: 'AR202611001', customerId: 'C002', orderNo: 'SO202611001', amount: 78000, received: 0, startDate: '2026-11-02', term: 60 },
    { arNo: 'AR202611002', customerId: 'C004', orderNo: 'SO202611002', amount: 73500, received: 40000, startDate: '2026-11-06', term: 90 },
    { arNo: 'AR202611003', customerId: 'C006', orderNo: 'SO202611003', amount: 55200, received: 0, startDate: '2026-11-15', term: 60 },
    { arNo: 'AR202612001', customerId: 'C001', orderNo: 'SO202612001', amount: 78000, received: 0, startDate: '2026-12-01', term: 45 },
    { arNo: 'AR202612002', customerId: 'C004', orderNo: 'SO202612002', amount: 131400, received: 50000, startDate: '2026-12-02', term: 90 },
    { arNo: 'AR202612003', customerId: 'C003', orderNo: 'SO202612003', amount: 65600, received: 0, startDate: '2026-12-02', term: 30 },
    { arNo: 'AR202612004', customerId: 'C005', orderNo: 'SO202612004', amount: 52000, received: 0, startDate: '2026-12-03', term: 30 },
    { arNo: 'AR202612005', customerId: 'C008', orderNo: 'SO202612005', amount: 36000, received: 0, startDate: '2026-12-04', term: 30 }
  ];

  const payables = [
    { apNo: 'AP202610001', supplier: '绍兴越纺里布厂', sourceNo: 'PO202610001', amount: 54000, paid: 54000, startDate: '2026-10-11', term: 30 },
    { apNo: 'AP202610002', supplier: '东莞益达拉链科技', sourceNo: 'PO202610002', amount: 41000, paid: 20000, startDate: '2026-10-29', term: 30 },
    { apNo: 'AP202611001', supplier: '杭州宏远面料有限公司', sourceNo: 'PO202611001', amount: 86000, paid: 60000, startDate: '2026-11-05', term: 30 },
    { apNo: 'AP202611002', supplier: '温州精益五金制造', sourceNo: 'PO202611002', amount: 32000, paid: 32000, startDate: '2026-10-31', term: 30 },
    { apNo: 'AP202611003', supplier: '苏州锦艺印花外协厂', sourceNo: 'PO202611003', amount: 18600, paid: 0, startDate: '2026-10-26', term: 30 },
    { apNo: 'AP202611004', supplier: '广州华彩包装制品', sourceNo: 'PO202611004', amount: 12400, paid: 0, startDate: '2026-11-20', term: 30 },
    { apNo: 'AP202612001', supplier: '杭州宏远面料有限公司', sourceNo: 'PO202612001', amount: 96000, paid: 0, startDate: '2026-12-06', term: 30 },
    { apNo: 'AP202612002', supplier: '温州精益五金制造', sourceNo: 'PO202612002', amount: 28000, paid: 10000, startDate: '2026-11-28', term: 30 }
  ];

  const fundRecords = [
    { id: 'FR001', type: 'AR', bizNo: 'AR202607001', amount: 60800, date: '2026-08-18', method: '银行转账', voucher: 'PZ20260818001', operator: '李鑫', note: '全额回款' },
    { id: 'FR002', type: 'AR', bizNo: 'AR202607002', amount: 30000, date: '2026-08-20', method: '银行转账', voucher: 'PZ20260820003', operator: '李鑫', note: '首笔回款' },
    { id: 'FR003', type: 'AR', bizNo: 'AR202607002', amount: 20000, date: '2026-09-06', method: '银行承兑', voucher: 'PZ20260906002', operator: '李鑫', note: '第二笔回款' },
    { id: 'FR004', type: 'AR', bizNo: 'AR202608001', amount: 60000, date: '2026-09-28', method: '银行转账', voucher: 'PZ20260928001', operator: '李鑫', note: '预收转实收' },
    { id: 'FR005', type: 'AR', bizNo: 'AR202608002', amount: 60000, date: '2026-09-05', method: '银行转账', voucher: 'PZ20260905004', operator: '李鑫', note: '全额回款' },
    { id: 'FR006', type: 'AR', bizNo: 'AR202609001', amount: 40000, date: '2026-10-02', method: '银行转账', voucher: 'PZ20261002001', operator: '李鑫', note: '部分回款' },
    { id: 'FR007', type: 'AR', bizNo: 'AR202610001', amount: 75000, date: '2026-11-20', method: '银行转账', voucher: 'PZ20261120002', operator: '李鑫', note: '全额回款' },
    { id: 'FR008', type: 'AR', bizNo: 'AR202610002', amount: 20000, date: '2026-11-08', method: '银行承兑', voucher: 'PZ20261108001', operator: '李鑫', note: '部分回款' },
    { id: 'FR009', type: 'AR', bizNo: 'AR202611002', amount: 40000, date: '2026-11-30', method: '银行转账', voucher: 'PZ20261130003', operator: '李鑫', note: '预付款' },
    { id: 'FR010', type: 'AR', bizNo: 'AR202612002', amount: 50000, date: '2026-12-02', method: '银行转账', voucher: 'PZ20261202001', operator: '李鑫', note: '合同预付款' },
    { id: 'FR011', type: 'AP', bizNo: 'AP202610001', amount: 54000, date: '2026-11-05', method: '银行转账', voucher: 'PZ20261105002', operator: '李鑫', note: '里布货款' },
    { id: 'FR012', type: 'AP', bizNo: 'AP202610002', amount: 20000, date: '2026-11-25', method: '银行转账', voucher: 'PZ20261125001', operator: '李鑫', note: '拉链首付款' },
    { id: 'FR013', type: 'AP', bizNo: 'AP202611001', amount: 60000, date: '2026-11-28', method: '银行承兑', voucher: 'PZ20261128004', operator: '李鑫', note: '面料货款' },
    { id: 'FR014', type: 'AP', bizNo: 'AP202611002', amount: 32000, date: '2026-11-26', method: '银行转账', voucher: 'PZ20261126001', operator: '李鑫', note: '五金结清' },
    { id: 'FR015', type: 'AP', bizNo: 'AP202612002', amount: 10000, date: '2026-12-01', method: '银行转账', voucher: 'PZ20261201002', operator: '李鑫', note: '五金预付款' }
  ];

  const logs = [
    { id: 'LG001', time: '2026-12-02 16:10', user: '陈锦坤', action: '新增报价', target: 'BJ202612008', ip: '192.168.1.24', result: '成功' },
    { id: 'LG002', time: '2026-12-02 15:02', user: '陈锦坤', action: '保存报价草稿', target: 'BJ202612007', ip: '192.168.1.24', result: '成功' },
    { id: 'LG003', time: '2026-12-02 14:08', user: '陈锦坤', action: '提交报价', target: 'BJ202612004', ip: '192.168.1.24', result: '成功' },
    { id: 'LG004', time: '2026-12-02 13:36', user: '李鑫', action: '保存成本核算', target: 'MO202612003', ip: '192.168.1.31', result: '成功' },
    { id: 'LG005', time: '2026-12-02 11:20', user: '李鑫', action: '登记回款', target: 'AR202612002', ip: '192.168.1.31', result: '成功' },
    { id: 'LG006', time: '2026-12-02 10:36', user: '陈锦坤', action: '报价改价', target: 'BJ202612001 V2', ip: '192.168.1.24', result: '成功' },
    { id: 'LG007', time: '2026-12-02 09:05', user: '李鑫', action: '登录系统', target: 'finance', ip: '192.168.1.31', result: '成功' },
    { id: 'LG008', time: '2026-12-02 08:52', user: '王芳', action: '登录系统', target: 'wangfang', ip: '192.168.1.45', result: '拒绝（账号停用）' }
  ];

  const monthlyNotes = {
    '2026-07': '暑期备货季，双肩包与钱包出货集中。',
    '2026-08': '拉杆箱订单交付，材料价格小幅上涨。',
    '2026-09': '开学季儿童书包放量，制造费用上升。',
    '2026-10': '女包订单价格竞争激烈，毛利承压。',
    '2026-11': '双肩包大单交付，整体毛利回升。',
    '2026-12': '年末跨境订单集中，拉杆箱占比提升。'
  };

  return { customers, products, users, quotations, orders, receivables, payables, fundRecords, logs, monthlyNotes };
})();
