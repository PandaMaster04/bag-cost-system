# config.example.py
# 复制本文件为 config.py 后填入自己的配置；config.py 不会进入版本库。

DB_CONFIG = {
    "host": "127.0.0.1",
    "port": 3306,
    "user": "root",
    "password": "your_mysql_password",
    "database": "bag_cost_db",
    "charset": "utf8mb4"
}

# 登录 token 签名密钥，随便一串足够长的随机字符串
JWT_SECRET_KEY = "change_me_to_a_random_string"

# ===== 只读 API Key（供 Coze 等外部智能体只读调用，仅放行 GET）=====
# 留空则关闭该能力；也可用环境变量 BAG_READONLY_API_KEY 覆盖（优先级更高）
READONLY_API_KEY = ""
# 只读身份账号：建议单独建一个只读角色账号，不要复用管理者
READONLY_USERNAME = "mgr01"

# ===== 报价指导价与红线毛利率 =====
# 指导价 = 单位成本 ÷ (1 - 毛利率)
QUOTE_TARGET_MARGIN = 0.30
QUOTE_REDLINE_MARGIN = 0.15

# ===== Coze 智能体接入 =====
# 个人访问令牌（PAT），留空则 /api/agent/chat 返回 503 并提示未配置
# 强烈建议用环境变量 COZE_PAT 注入，不要写进任何会提交的文件
COZE_PAT = ""
COZE_BOT_ID = ""
COZE_API_BASE = "https://api.coze.cn"

# ===== 订单取消规则 =====
# 下单日起 N 天内允许业务员自行取消，超过需管理者审批
ORDER_CANCEL_DAYS = 3
