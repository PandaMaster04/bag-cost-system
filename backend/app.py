# app.py

import hashlib
import hmac
import math
import os
import re
import json
import time
import pymysql
import datetime
import urllib.request
import urllib.error
from decimal import Decimal

from io import BytesIO
from flask import send_file, send_from_directory
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from functools import wraps
from flask import Flask, jsonify, request
from db import get_db_conn
import config
from flask_cors import CORS
from itsdangerous import URLSafeTimedSerializer, BadSignature, SignatureExpired

app = Flask(__name__)
app.json.ensure_ascii = False   # 中文不转义，直接显示
CORS(app)  # 开启全部跨域

# 订单可取消时限（下单日期起 N 天内），可由 config.py 覆盖
ORDER_CANCEL_DAYS = int(getattr(config, "ORDER_CANCEL_DAYS", 30))

# ========== 通用分页工具 ==========
def get_page_params():
    """从请求中读取 page / page_size，返回 (页码, 每页条数, 偏移量)"""
    page = request.args.get("page", 1, type=int)
    page_size = request.args.get("page_size", 10, type=int)
    if page < 1:
        page = 1
    if page_size < 1 or page_size > 100:
        page_size = 10
    offset = (page - 1) * page_size
    return page, page_size, offset

# 登录 token 密钥：优先环境变量 BAG_SECRET_KEY，其次 config.py 的 JWT_SECRET_KEY
SECRET_KEY = (
    os.environ.get("BAG_SECRET_KEY")
    or getattr(config, "JWT_SECRET_KEY", "")
    or "dev_only_change_me"
)
serializer = URLSafeTimedSerializer(SECRET_KEY)

# ========== 只读 API Key（供 Coze 等外部智能体只读调用） ==========
# 优先级：环境变量 BAG_READONLY_API_KEY > config.py 的 READONLY_API_KEY > 空（关闭该能力）
READONLY_API_KEY = (
    os.environ.get("BAG_READONLY_API_KEY")
    or getattr(config, "READONLY_API_KEY", "")
    or ""
)
# 只读身份账号（已连库核实：mgr01 / user_id=4 / MANAGER / status=1，可查看全部业务数据）
READONLY_USERNAME = (
    os.environ.get("BAG_READONLY_USERNAME")
    or getattr(config, "READONLY_USERNAME", "mgr01")
    or "mgr01"
)

# ========== Coze 智能体对话配置（仅服务器端，禁止写前端 / 入库 / 进文档） ==========
# 优先级：环境变量 COZE_PAT > config.py 的 COZE_PAT > 空（对话能力关闭并返回明确提示）
COZE_PAT = (
    os.environ.get("COZE_PAT")
    or getattr(config, "COZE_PAT", "")
    or ""
)
COZE_BOT_ID = os.environ.get("COZE_BOT_ID") or getattr(config, "COZE_BOT_ID", "7719822763212783631")
COZE_API_BASE = (os.environ.get("COZE_API_BASE") or getattr(config, "COZE_API_BASE", "https://api.coze.cn")).rstrip("/")
COZE_CHAT_TIMEOUT = int(os.environ.get("COZE_CHAT_TIMEOUT", "90"))  # 单次 HTTP 超时（秒）
COZE_POLL_INTERVAL = 2                                              # 轮询间隔（秒）
COZE_POLL_MAX = 45                                                  # 最多轮询次数（约 90 秒）


def _readonly_api_key_user():
    """仅对 GET 请求校验请求头 X-API-Key。
    命中且对应账号存在、status=1 时返回用户 dict；否则返回 None（回退到 token 鉴权）。
    写操作（POST/PUT/DELETE 等）一律不接受 API Key。"""
    if request.method != "GET" or not READONLY_API_KEY:
        return None
    provided = request.headers.get("X-API-Key", "") or ""
    if not provided or not hmac.compare_digest(
        provided.encode("utf-8"), READONLY_API_KEY.encode("utf-8")
    ):
        return None
    try:
        conn = get_db_conn()
        cur = conn.cursor(pymysql.cursors.DictCursor)
        cur.execute(
            "SELECT user_id, username, real_name, role_code, status FROM sys_user WHERE username=%s",
            (READONLY_USERNAME,),
        )
        user = cur.fetchone()
        cur.close()
        conn.close()
    except Exception:
        return None
    if not user or user.get("status") != 1:
        return None
    return user

# ========== 登录鉴权接口 ==========

# 密码简单加密（课程作业用 MD5，仅用于演示；正式项目用 bcrypt）
def hash_password(pwd):
    return hashlib.md5(pwd.encode("utf-8")).hexdigest()


# 登录接口
@app.route("/api/login", methods=["POST"])
def login():
    body = request.get_json() or {}
    username = body.get("username", "").strip()
    password = body.get("password", "").strip()
    if not username or not password:
        return jsonify({"code": 400, "msg": "用户名和密码不能为空", "data": None})

    conn = get_db_conn()
    cur = conn.cursor(pymysql.cursors.DictCursor)
    cur.execute(
        "SELECT user_id, username, password, real_name, role_code, status FROM sys_user WHERE username=%s",
        (username,)
    )
    user = cur.fetchone()
    cur.close()
    conn.close()

    if not user:
        audit_log("LOGIN_FAIL", "/api/login", "账号不存在：%s" % username[:40], user={"username": username})
        return jsonify({"code": 401, "msg": "用户名或密码错误", "data": None})

    # 兼容明文与 MD5 两种密码
    md5_pwd = hashlib.md5(password.encode()).hexdigest()
    if user["password"] != password and user["password"] != md5_pwd:
        audit_log("LOGIN_FAIL", "/api/login", "密码错误：%s" % username[:40], user={"username": username})
        return jsonify({"code": 401, "msg": "用户名或密码错误", "data": None})

    if user["status"] != 1:
        return jsonify({"code": 403, "msg": "账号已停用，请联系管理员", "data": None})

    token = serializer.dumps({"user_id": user["user_id"], "username": user["username"],
                              "role_code": user["role_code"], "real_name": user["real_name"]})
    audit_log("LOGIN_OK", "/api/login", "登录成功：%s（%s）" % (user["username"], user["role_code"]),
              user={"user_id": user["user_id"], "username": user["username"],
                    "real_name": user["real_name"], "role_code": user["role_code"]})
    return jsonify({
        "code": 200,
        "msg": "登录成功",
        "data": {
            "token": token,
            "user_id": user["user_id"],
            "username": user["username"],
            "real_name": user["real_name"],
            "role_code": user["role_code"]
        }
    })


# ========== 系统审计日志（管理员专属：能看见“谁做了什么”，但看不见业务金额） ==========
def _client_ip():
    try:
        xff = request.headers.get("X-Forwarded-For", "")
        if xff:
            return xff.split(",")[0].strip()[:64]
        return (request.remote_addr or "")[:64]
    except Exception:
        return ""


def audit_log(action, target="", detail="", user=None):
    """写一条审计日志。任何异常都不影响主流程。"""
    try:
        u = user or getattr(request, "current_user", None) or {}
        uid = u.get("user_id")
        uname = u.get("username") or ""
        real = u.get("real_name") or ""
        role = u.get("role_code") or ""
        conn = get_db_conn()
        # 姓名兜底：写操作走的是 token 里的身份，若为空则按 user_id / username 回查 sys_user
        if not real and (uid or uname):
            cur0 = conn.cursor(pymysql.cursors.DictCursor)
            if uid:
                cur0.execute("SELECT real_name, username, role_code FROM sys_user WHERE user_id=%s", (uid,))
            else:
                cur0.execute("SELECT real_name, username, role_code FROM sys_user WHERE username=%s", (uname,))
            row = cur0.fetchone()
            cur0.close()
            if row:
                real = row["real_name"] or real
                uname = row["username"] or uname
                role = row["role_code"] or role
        cur = conn.cursor()
        cur.execute(
            """INSERT INTO sys_audit_log
               (user_id, username, real_name, role_code, action, target, detail, ip)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s)""",
            (uid, uname,
             real or (uname if uname else ""),
             role, str(action)[:50], str(target)[:120],
             str(detail)[:450], _client_ip())
        )
        conn.commit()
        cur.close()
        conn.close()
    except Exception:
        pass


@app.after_request
def _auto_audit(resp):
    """统一拦截：所有写操作（POST/PUT/DELETE）与订单导出自动留痕，管理员事后可查。"""
    try:
        path = request.path or ""
        if not path.startswith("/api/"):
            return resp
        if request.method in ("POST", "PUT", "DELETE", "PATCH") and path != "/api/login":
            if path == "/api/export/xlsx":
                body = request.get_json(silent=True) or {}
                audit_log("EXPORT 表格导出", path,
                          "文件：%s，行数：%s" % (str(body.get("filename") or "")[:60], len(body.get("rows") or [])),
                          )
                return resp
            body = request.get_json(silent=True)
            brief = ""
            if isinstance(body, dict):
                safe = {k: v for k, v in body.items()
                        if k not in ("password", "new_password", "old_password", "token", "pwd")}
                brief = json.dumps(safe, ensure_ascii=False)
            # 业务码（400/403 等）才是真正的执行结果，HTTP 层永远是 200，日志里记业务码
            try:
                payload = resp.get_json(silent=True)
                biz_code = payload.get("code") if isinstance(payload, dict) else None
            except Exception:
                biz_code = None
            audit_log("%s %s" % (request.method, path), path,
                      ("结果 %s %s" % (biz_code if biz_code is not None else resp.status_code, brief))[:450])
        elif request.method == "GET" and path == "/api/order/export":
            audit_log("EXPORT 订单导出", path, (request.query_string or b"").decode("utf-8", "ignore")[:300])
    except Exception:
        pass
    return resp


# ========== 系统参数（管理员可改，改完立即生效，不用重启） ==========
_DEFAULT_PARAMS = {
    "QUOTE_TARGET_MARGIN": float(getattr(config, "QUOTE_TARGET_MARGIN", 0.30)),
    "QUOTE_REDLINE_MARGIN": float(getattr(config, "QUOTE_REDLINE_MARGIN", 0.15)),
    "ORDER_CANCEL_DAYS": int(getattr(config, "ORDER_CANCEL_DAYS", 3)),
    "EXPORT_MAX_ROWS": 20000,
}


def sys_param(key, default=None):
    """优先取库里 sys_config 的值（管理员可改），取不到回退 config.py / 默认值。"""
    fallback = _DEFAULT_PARAMS.get(key, default)
    try:
        conn = get_db_conn()
        cur = conn.cursor()
        cur.execute("SELECT cfg_value FROM sys_config WHERE cfg_key=%s", (key,))
        row = cur.fetchone()
        cur.close()
        conn.close()
        if row and row[0] not in (None, ""):
            return float(row[0])
    except Exception:
        pass
    return fallback


# token 校验装饰器：加在需要登录的接口上
def login_required(func):
    def wrapper(*args, **kwargs):
        # 只读 API Key 分支：仅 GET 放行，身份等价只读账号
        ro_user = _readonly_api_key_user()
        if ro_user is not None:
            request.current_user = {
                "user_id": ro_user["user_id"],
                "username": ro_user["username"],
                "real_name": ro_user["real_name"],
                "role_code": ro_user["role_code"],
            }
            return func(*args, **kwargs)
        token = request.headers.get("Authorization", "")
        # 前端约定格式：Bearer xxx
        if token.startswith("Bearer "):
            token = token[7:]
        if not token:
            return jsonify({"code": 401, "msg": "未登录，请先登录", "data": None}), 401
        try:
            data = serializer.loads(token, max_age=7200)
        except SignatureExpired:
            return jsonify({"code": 401, "msg": "登录已过期，请重新登录", "data": None}), 401
        except BadSignature:
            return jsonify({"code": 401, "msg": "token 无效", "data": None}), 401
        request.current_user = data
        return func(*args, **kwargs)
    wrapper.__name__ = func.__name__
    return wrapper

def require_role(*roles):
    """角色权限装饰器：先校验登录，再校验角色，最后校验账号状态"""
    def decorator(f):
        @wraps(f)
        def wrapper(*args, **kwargs):
            # 只读 API Key 分支：仅 GET 放行；仍需通过本接口的角色校验
            ro_user = _readonly_api_key_user()
            if ro_user is not None:
                if roles and ro_user["role_code"] not in roles:
                    return jsonify({"code": 403, "msg": "API Key 账号无权限执行该操作", "data": None}), 403
                request.current_user = {
                    "user_id": ro_user["user_id"],
                    "username": ro_user["username"],
                    "role_code": ro_user["role_code"],
                }
                return f(*args, **kwargs)
            token = request.headers.get("Authorization", "").replace("Bearer ", "")
            if not token:
                return jsonify({"code": 401, "msg": "未登录或token缺失", "data": None}), 401
            try:
                data = serializer.loads(token, max_age=7200)
            except Exception:
                return jsonify({"code": 401, "msg": "token无效或已过期", "data": None}), 401

            conn = get_db_conn()
            cur = conn.cursor(pymysql.cursors.DictCursor)
            cur.execute(
                "SELECT user_id, username, real_name, role_code, status FROM sys_user WHERE user_id=%s",
                (data["user_id"],)
            )
            user = cur.fetchone()
            cur.close()
            conn.close()

            if not user:
                return jsonify({"code": 401, "msg": "用户不存在", "data": None}), 401
            if user["status"] != 1:
                return jsonify({"code": 403, "msg": "账号已停用，请联系管理员", "data": None}), 403
            if roles and user["role_code"] not in roles:
                return jsonify({"code": 403, "msg": "无权限执行该操作", "data": None}), 403

            request.current_user = {
                "user_id": user["user_id"],
                "username": user["username"],
                "real_name": user["real_name"] or "",
                "role_code": user["role_code"],
            }

            return f(*args, **kwargs)
        return wrapper
    return decorator



# 获取当前登录用户信息（前端带 token 调用）
@app.route("/api/user/info", methods=["GET"])
@login_required
def user_info():
    u = request.current_user
    return jsonify({
        "code": 200,
        "msg": "success",
        "data": {
            "user_id": u["user_id"],
            "username": u["username"],
            "real_name": u["real_name"],
            "role_code": u["role_code"]
        }
    })


# 测试接口：获取全部箱包款式
@app.route("/api/style/list", methods=["GET"])
@require_role("SALES", "FINANCE", "MANAGER")   # 款式基础信息：管理员不碰业务数据
def get_style_list():
    page, page_size, offset = get_page_params()
    keyword = request.args.get("keyword", "")
    where = "WHERE 1=1"
    params = []
    if keyword:
        where += " AND (style_code LIKE %s OR style_name LIKE %s)"
        params.extend([f"%{keyword}%", f"%{keyword}%"])

    conn = get_db_conn()
    cur = conn.cursor(pymysql.cursors.DictCursor)

    cur.execute(f"SELECT COUNT(*) AS total FROM bag_style {where}", params)
    total = cur.fetchone()["total"]

    cur.execute(
        f"SELECT * FROM bag_style {where} ORDER BY style_id DESC LIMIT %s OFFSET %s",
        params + [page_size, offset]
    )
    data = cur.fetchall()

    cur.close()
    conn.close()

    return jsonify({
        "code": 200,
        "msg": "success",
        "data": {
            "list": data,
            "total": total,
            "page": page,
            "page_size": page_size,
            "total_pages": (total + page_size - 1) // page_size
        }
    })


# 客户列表接口
@app.route("/api/customer/list", methods=["GET"])
# ADMIN 不再拥有客户数据访问权（管理员只管系统本身，不碰业务数据）
@require_role("SALES", "FINANCE", "MANAGER")   # 客户档案：管理员不碰业务数据
def customer_list():
    page, page_size, offset = get_page_params()
    keyword = request.args.get("keyword", "")

    where = "WHERE 1=1"
    params = []

    # 业务员只能看本人创建的客户；财务/管理者看全部
    if request.current_user["role_code"] == "SALES":
        where += " AND c.created_by = %s"
        params.append(request.current_user["user_id"])

    if keyword:
        # 关键词匹配客户编码 / 名称 / 联系人 / 电话
        where += " AND (c.cus_code LIKE %s OR c.cus_name LIKE %s OR c.contact LIKE %s OR c.phone LIKE %s)"
        params.extend([f"%{keyword}%", f"%{keyword}%", f"%{keyword}%", f"%{keyword}%"])

    conn = get_db_conn()
    cur = conn.cursor(pymysql.cursors.DictCursor)

    cur.execute(f"SELECT COUNT(*) AS total FROM customer c {where}", params)
    total = cur.fetchone()["total"]

    cur.execute(
        f"""SELECT c.*,
                   COALESCE(NULLIF(u.real_name, ''), u.username) AS salesman_name,
                   u.username AS salesman_username
            FROM customer c
            LEFT JOIN sys_user u ON c.created_by = u.user_id
            {where} ORDER BY c.cus_id DESC LIMIT %s OFFSET %s""",
        params + [page_size, offset]
    )
    data = cur.fetchall()

    cur.close()
    conn.close()

    return jsonify({
        "code": 200,
        "msg": "success",
        "data": {
            "list": data,
            "total": total,
            "page": page,
            "page_size": page_size,
            "total_pages": (total + page_size - 1) // page_size
        }
    })

# 供应商列表：财务维护应付、管理者查看应付需要选择供应商；管理员不碰业务数据
@app.route("/api/supplier/list", methods=["GET"])
@require_role("FINANCE", "MANAGER")            # 供应商档案：管理员不碰
def supplier_list():
    page, page_size, offset = get_page_params()
    keyword = request.args.get("keyword", "")

    where = "WHERE 1=1"
    params = []
    if keyword:
        where += " AND (sup_code LIKE %s OR sup_name LIKE %s OR contact LIKE %s)"
        params.extend([f"%{keyword}%", f"%{keyword}%", f"%{keyword}%"])

    conn = get_db_conn()
    cur = conn.cursor(pymysql.cursors.DictCursor)

    cur.execute(f"SELECT COUNT(*) AS total FROM supplier {where}", params)
    total = cur.fetchone()["total"]

    cur.execute(
        f"SELECT * FROM supplier {where} ORDER BY sup_id DESC LIMIT %s OFFSET %s",
        params + [page_size, offset]
    )
    data = cur.fetchall()

    cur.close()
    conn.close()

    return jsonify({
        "code": 200,
        "msg": "success",
        "data": {
            "list": data,
            "total": total,
            "page": page,
            "page_size": page_size,
            "total_pages": (total + page_size - 1) // page_size
        }
    })

# 成本明细列表接口
@app.route("/api/cost/list", methods=["GET"])
@require_role("FINANCE", "MANAGER")
def cost_list():
    page, page_size, offset = get_page_params()
    style_id = request.args.get("style_id", type=int)

    where = "WHERE 1=1"
    params = []
    if style_id:
        where += " AND c.style_id = %s"
        params.append(style_id)

    conn = get_db_conn()
    cur = conn.cursor(pymysql.cursors.DictCursor)

    cur.execute(f"SELECT COUNT(*) AS total FROM cost_detail c {where}", params)
    total = cur.fetchone()["total"]

    sql = f"""
        SELECT c.*, s.style_code, s.style_name
        FROM cost_detail c
        LEFT JOIN bag_style s ON c.style_id = s.style_id
        {where}
        ORDER BY c.cost_id DESC
        LIMIT %s OFFSET %s
    """
    params.extend([page_size, offset])
    cur.execute(sql, params)
    data = cur.fetchall()

    # 材料构成（按品类分供应商），一次批量取回，避免逐款式查询
    if data:
        ids = [r["style_id"] for r in data]
        holders = ",".join(["%s"] * len(ids))
        cur.execute(
            """SELECT m.style_id, m.mat_id, m.category, m.sup_id, m.amount, m.remark, m.sort_no,
                      s.sup_name, s.sup_code
               FROM style_material m LEFT JOIN supplier s ON m.sup_id = s.sup_id
               WHERE m.style_id IN (%s) ORDER BY m.style_id, m.sort_no, m.mat_id""" % holders,
            ids
        )
        mat_map = {}
        for m in cur.fetchall():
            m["amount"] = float(m["amount"] or 0)
            mat_map.setdefault(m["style_id"], []).append(m)
        for r in data:
            r["materials"] = mat_map.get(r["style_id"], [])

    cur.close()
    conn.close()

    return jsonify({
        "code": 200,
        "msg": "success",
        "data": {
            "list": data,
            "total": total,
            "page": page,
            "page_size": page_size,
            "total_pages": (total + page_size - 1) // page_size
        }
    })

# 成本核算接口：按款式ID计算总成本、毛利、毛利率
@app.route("/api/cost/calc", methods=["GET"])
@require_role("SALES", "FINANCE", "MANAGER")
def cost_calc():
    style_id = request.args.get("style_id", type=int)
    if not style_id:
        return jsonify({"code": 400, "msg": "缺少参数 style_id", "data": None})

    conn = get_db_conn()
    cur = conn.cursor(pymysql.cursors.DictCursor)

    # 关联款式表 + 成本明细表
    sql = """
        SELECT s.style_id, s.style_code, s.style_name, s.material_type,
               c.material_cost, c.labor_cost, c.outsource_cost, c.other_cost, c.total_cost
        FROM bag_style s
        LEFT JOIN cost_detail c ON s.style_id = c.style_id
        WHERE s.style_id = %s
    """
    cur.execute(sql, (style_id,))
    row = cur.fetchone()
    cur.close()
    conn.close()

    if not row:
        return jsonify({"code": 404, "msg": "未找到该款式", "data": None})

    # 成本项（制造费用存在 other_cost 字段）
    material = float(row["material_cost"] or 0)
    labor = float(row["labor_cost"] or 0)
    outsource = float(row["outsource_cost"] or 0)
    overhead = float(row["other_cost"] or 0)
    total_cost = round(material + labor + outsource + overhead, 2)

    # 参考售价：款式表没有价格列，先从成本明细/报价取；这里暂用前端传入或默认0
    # 如需售价，可让前端传 price 参数：/api/cost/calc?style_id=1&price=168
    price = request.args.get("price", type=float)
    if price is None:
        price = float(row["total_cost"] or 0)  # 没传售价时，毛利按0处理

    gross_profit = round(price - total_cost, 2)
    gross_margin = round(gross_profit / price * 100, 2) if price > 0 else 0.0

    result = {
        "style_id": row["style_id"],
        "style_code": row["style_code"],
        "style_name": row["style_name"],
        "material_type": row["material_type"],
        "material_cost": material,
        "labor_cost": labor,
        "outsource_cost": outsource,
        "overhead_cost": overhead,
        "total_cost": total_cost,
        "ref_price": price,
        "gross_profit": gross_profit,
        "gross_margin": gross_margin,
        "is_loss": gross_profit < 0
    }
    return jsonify({"code": 200, "msg": "success", "data": result})

# ========== 报价单接口 ==========

# 1. 报价单列表（关联客户、款式名称，支持按客户/款式/状态筛选）
@app.route("/api/quotation/list", methods=["GET"])
@require_role("SALES", "FINANCE", "MANAGER")
def quotation_list():
    page, page_size, offset = get_page_params()
    cus_id = request.args.get("cus_id", type=int)
    style_id = request.args.get("style_id", type=int)
    status = request.args.get("status", "")

    where = "WHERE 1=1"
    params = []
    # 业务员只能看本人创建的报价单；财务/管理者看全部
    if request.current_user["role_code"] == "SALES":
        where += " AND q.created_by = %s"
        params.append(request.current_user["user_id"])

    if cus_id:
        where += " AND q.cus_id = %s"
        params.append(cus_id)
    if style_id:
        where += " AND q.style_id = %s"
        params.append(style_id)
    if status:
        where += " AND q.status = %s"
        params.append(status)

    conn = get_db_conn()
    cur = conn.cursor(pymysql.cursors.DictCursor)

    cur.execute(f"SELECT COUNT(*) AS total FROM quotation q {where}", params)
    total = cur.fetchone()["total"]

    sql = f"""
        SELECT q.*, c.cus_name, s.style_name,
               COALESCE(NULLIF(u.real_name, ''), u.username) AS salesman_name,
               u.username AS salesman_username
        FROM quotation q
        LEFT JOIN customer c ON q.cus_id = c.cus_id
        LEFT JOIN bag_style s ON q.style_id = s.style_id
        LEFT JOIN sys_user u ON q.created_by = u.user_id
        {where}
        ORDER BY q.quo_id DESC
        LIMIT %s OFFSET %s
    """
    params.extend([page_size, offset])
    cur.execute(sql, params)
    data = cur.fetchall()

    cur.close()
    conn.close()

    return jsonify({
        "code": 200,
        "msg": "success",
        "data": {
            "list": data,
            "total": total,
            "page": page,
            "page_size": page_size,
            "total_pages": (total + page_size - 1) // page_size
        }
    })


# 2. 新增报价单（自动生成报价单号、自动算总金额）
# ===== 报价指导价 / 红线价（业务员报价参考 + 后端红线校验） =====
def _style_unit_cost(style_id):
    """取款式单位标准成本（cost_detail.total_cost）；无成本明细返回 None。"""
    conn = get_db_conn()
    cur = conn.cursor(pymysql.cursors.DictCursor)
    try:
        cur.execute(
            "SELECT total_cost FROM cost_detail WHERE style_id = %s ORDER BY cost_id DESC LIMIT 1",
            (style_id,)
        )
        row = cur.fetchone()
    finally:
        cur.close()
        conn.close()
    if not row or row.get("total_cost") is None:
        return None
    cost = float(row["total_cost"])
    return cost if cost > 0 else None


def _style_cost_snapshot(style_id):
    """取款式当前成本快照（总额 + 四项构成），供报价 / 转订单时点固化。
    返回 None 表示该款式尚未维护成本明细。"""
    conn = get_db_conn()
    cur = conn.cursor(pymysql.cursors.DictCursor)
    try:
        cur.execute(
            "SELECT material_cost, labor_cost, outsource_cost, other_cost, total_cost "
            "FROM cost_detail WHERE style_id = %s ORDER BY cost_id DESC LIMIT 1",
            (style_id,)
        )
        row = cur.fetchone()
    finally:
        cur.close()
        conn.close()
    if not row or row.get("total_cost") is None:
        return None
    return {
        "unit_cost": float(row["total_cost"] or 0),
        "cost_material": float(row["material_cost"] or 0),
        "cost_labor": float(row["labor_cost"] or 0),
        "cost_outsource": float(row["outsource_cost"] or 0),
        "cost_other": float(row["other_cost"] or 0),
    }


def _quote_guide(style_id):
    """按标准成本与建议/红线毛利率算指导价；无成本返回 None。
    口径：毛利率 =（报价 - 成本）/ 报价  →  报价 = 成本 /（1 - 毛利率）
    """
    cost = _style_unit_cost(style_id)
    if not cost:
        return None
    target = sys_param("QUOTE_TARGET_MARGIN", 0.30)
    red = sys_param("QUOTE_REDLINE_MARGIN", 0.15)
    target = min(max(target, 0.0), 0.95)
    red = min(max(red, 0.0), target)
    suggested = math.ceil(cost / (1 - target) * 2) / 2.0   # 向上取 0.5 元
    red_line = math.ceil(cost / (1 - red) * 100) / 100.0   # 向上取 0.01 元
    return {
        "style_id": style_id,
        "std_unit_cost": round(cost, 2),
        "target_margin": round(target, 4),
        "red_margin": round(red, 4),
        "suggested_price": round(suggested, 2),
        "red_line_price": round(red_line, 2),
    }


@app.route("/api/quotation/guide_price", methods=["GET"])
@require_role("SALES", "FINANCE", "MANAGER")
def quotation_guide_price():
    style_id = request.args.get("style_id", type=int)
    if not style_id:
        return jsonify({"code": 400, "msg": "缺少参数 style_id", "data": None})
    guide = _quote_guide(style_id)
    if not guide:
        return jsonify({"code": 200, "msg": "该款式尚未维护成本明细，无法计算指导价", "data": None})
    return jsonify({"code": 200, "msg": "ok", "data": guide})


@app.route("/api/quotation/add", methods=["POST"])
@require_role("SALES")            # 报价只能由业务员录入，管理者只审批不代录，守住职责分离
def quotation_add():
    body = request.get_json(silent=True) or {}
    cus_id = body.get("cus_id")
    style_id = body.get("style_id")
    quote_price = body.get("quote_price")
    quote_num = body.get("quote_num", 1)
    quo_date = body.get("quo_date")
    remark = body.get("remark", "")
    apply_reason = (body.get("apply_reason") or "").strip()
    created_by = request.current_user["user_id"]

    # 参数校验
    if not cus_id or not style_id or quote_price is None:
        return jsonify({"code": 400, "msg": "客户、款式、报价单价不能为空", "data": None})

    # 客户与款式必须真实存在，否则外键报错会直接 500
    _c = get_db_conn()
    _cur = _c.cursor(pymysql.cursors.DictCursor)
    _cur.execute("SELECT cus_id, cus_name, status FROM customer WHERE cus_id=%s", (cus_id,))
    _cus = _cur.fetchone()
    if not _cus:
        _cur.close(); _c.close()
        return jsonify({"code": 400, "msg": "所选客户不存在，请刷新后重选", "data": None})
    if int(_cus.get("status") or 1) == 0:
        _cur.close(); _c.close()
        return jsonify({"code": 400, "msg": "客户「%s」已停用，不能新建报价" % _cus["cus_name"], "data": None})
    _cur.execute("SELECT style_id, is_on_sale FROM bag_style WHERE style_id=%s", (style_id,))
    _sty = _cur.fetchone()
    _cur.close(); _c.close()
    if not _sty:
        return jsonify({"code": 400, "msg": "所选款式不存在，请刷新后重选", "data": None})
    if _sty.get("is_on_sale") is not None and int(_sty["is_on_sale"]) == 0:
        return jsonify({"code": 400, "msg": "该款式已下架，不能再新建报价", "data": None})

    try:
        quote_price = float(quote_price)
        quote_num = int(quote_num)
    except (TypeError, ValueError):
        return jsonify({"code": 400, "msg": "单价或数量格式错误", "data": None})

    # 0 元单、负数单、0 数量在业务上没有意义，必须在入库前挡住（红线校验放行后同样适用）
    if quote_price <= 0:
        return jsonify({"code": 400, "msg": "报价单价必须大于 0", "data": None})
    if quote_num <= 0:
        return jsonify({"code": 400, "msg": "报价数量必须大于 0", "data": None})

    total_amount = round(quote_price * quote_num, 2)

    # 红线毛利率：低于红线不再直接拒绝，业务员填理由后转「待审批」，由管理者审批
    guide = _quote_guide(style_id)
    is_manager = request.current_user["role_code"] == "MANAGER"
    below_red = bool(guide and quote_price < guide["red_line_price"])
    if below_red and not is_manager and not apply_reason:
        return jsonify({
            "code": 400,
            "msg": "报价单价 ¥%.2f 低于红线价 ¥%.2f（红线毛利率 %.0f%%），需填写申请理由后提交管理者审批"
                   % (quote_price, guide["red_line_price"], guide["red_margin"] * 100),
            "data": {"need_reason": True, "red_line_price": guide["red_line_price"],
                     "suggested_price": guide["suggested_price"], "red_margin": guide["red_margin"]}
        })
    if len(apply_reason) > 200:
        return jsonify({"code": 400, "msg": "申请理由不能超过 200 字", "data": None})

    # 低于红线：业务员提交 → 待审批；管理者自己录价 → 直接视为已通过
    if below_red and not is_manager:
        status, approve_status = "待审批", "待审批"
        approve_by, approve_time, approve_remark = None, None, None
    elif below_red and is_manager:
        status, approve_status = "待确认", "已通过"
        approve_by, approve_time, approve_remark = created_by, datetime.datetime.now(), "管理者直接录价"
    else:
        status, approve_status = "待确认", None
        approve_by, approve_time, approve_remark = None, None, None

    conn = get_db_conn()
    cur = conn.cursor(pymysql.cursors.DictCursor)

    # 自动生成报价单号：Q + 年月日 + 3位序号
    today = datetime.date.today().strftime("%Y%m%d")
    cur.execute("SELECT COUNT(*) AS cnt FROM quotation WHERE quo_no LIKE %s", (f"Q{today}%",))
    cnt = cur.fetchone()["cnt"]
    quo_no = f"Q{today}{str(cnt + 1).zfill(3)}"

    sql = """
        INSERT INTO quotation
            (quo_no, cus_id, style_id, quote_price, quote_num, total_amount, quo_date, status, remark,
             created_by, apply_reason, approve_status, approve_by, approve_time, approve_remark,
             unit_cost, cost_material, cost_labor, cost_outsource, cost_other)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
    """
    # 报价时点固化成本快照：此后成本调整不影响本报价的毛利口径
    snap = _style_cost_snapshot(style_id) or {}
    cur.execute(sql, (quo_no, cus_id, style_id, quote_price, quote_num, total_amount, quo_date, status, remark,
                      created_by, apply_reason or None, approve_status, approve_by, approve_time, approve_remark,
                      snap.get("unit_cost"), snap.get("cost_material"), snap.get("cost_labor"),
                      snap.get("cost_outsource"), snap.get("cost_other")))
    conn.commit()
    new_id = cur.lastrowid
    cur.close()
    conn.close()

    if below_red and not is_manager:
        return jsonify({
            "code": 200,
            "msg": "报价已提交管理者审批（低于红线价 %.2f%%），审批通过后由业务员在报价管理页转订单" % (guide["red_margin"] * 100),
            "data": {"quo_id": new_id, "quo_no": quo_no, "total_amount": total_amount,
                     "status": "待审批", "approval_required": True,
                     "red_line_price": guide["red_line_price"]}
        })

    return jsonify({
        "code": 200,
        "msg": "报价单创建成功",
        "data": {"quo_id": new_id, "quo_no": quo_no, "total_amount": total_amount,
                 "status": status, "approval_required": False}
    })


# 3. 报价单详情（按ID查单条）
@app.route("/api/quotation/detail", methods=["GET"])
@require_role("SALES", "FINANCE", "MANAGER")
def quotation_detail():
    quo_id = request.args.get("quo_id", type=int)
    if not quo_id:
        return jsonify({"code": 400, "msg": "缺少参数 quo_id", "data": None})

    conn = get_db_conn()
    cur = conn.cursor(pymysql.cursors.DictCursor)
    sql = """
        SELECT q.*, c.cus_name, s.style_code, s.style_name,
               COALESCE(NULLIF(u.real_name, ''), u.username) AS salesman_name,
               u.username AS salesman_username
        FROM quotation q
        LEFT JOIN customer c ON q.cus_id = c.cus_id
        LEFT JOIN bag_style s ON q.style_id = s.style_id
        LEFT JOIN sys_user u ON q.created_by = u.user_id
        WHERE q.quo_id = %s
    """
    cur.execute(sql, (quo_id,))
    row = cur.fetchone()
    cur.close()
    conn.close()

    if not row:
        return jsonify({"code": 404, "msg": "报价单不存在", "data": None})
    # 业务员只能查看本人报价
    if request.current_user["role_code"] == "SALES" and int(row.get("created_by") or 0) != int(request.current_user["user_id"]):
        return jsonify({"code": 403, "msg": "只能查看本人报价单", "data": None})
    return jsonify({"code": 200, "msg": "success", "data": row})

# ========== 销售订单接口 ==========

# 1. 订单列表（关联客户、款式、报价单号，支持按客户/付款状态筛选）
@app.route("/api/order/list", methods=["GET"])
@require_role("SALES", "FINANCE", "MANAGER")
def order_list():
    page, page_size, offset = get_page_params()
    cus_id = request.args.get("cus_id", type=int)
    pay_status = request.args.get("pay_status", "")

    # 动态拼接查询条件
    where = "WHERE 1=1"
    params = []

    # 默认排除已取消订单（如需查看可传 include_cancel=1）
    include_cancel = request.args.get("include_cancel", type=int, default=0)
    if not include_cancel:
        where += " AND o.order_status != '已取消'"
    # 业务员只能看本人创建的订单；财务/管理者看全部
    if request.current_user["role_code"] == "SALES":
        where += " AND o.created_by = %s"
        params.append(request.current_user["user_id"])

    if cus_id:
        where += " AND o.cus_id = %s"
        params.append(cus_id)
    if pay_status:
        where += " AND o.pay_status = %s"
        params.append(pay_status)

    conn = get_db_conn()
    cur = conn.cursor(pymysql.cursors.DictCursor)

    # 1. 查总条数
    cur.execute(f"SELECT COUNT(*) AS total FROM sale_order o {where}", params)
    total = cur.fetchone()["total"]

    # 2. 查当前页数据（LIMIT 分页）
    sql = f"""
        SELECT o.*, c.cus_name, s.style_name, q.quo_no,
               COALESCE(NULLIF(u.real_name, ''), u.username) AS salesman_name,
               u.username AS salesman_username
        FROM sale_order o
        LEFT JOIN customer c ON o.cus_id = c.cus_id
        LEFT JOIN bag_style s ON o.style_id = s.style_id
        LEFT JOIN quotation q ON o.quo_id = q.quo_id
        LEFT JOIN sys_user u ON o.created_by = u.user_id
        {where}
        ORDER BY o.order_id DESC
        LIMIT %s OFFSET %s
    """
    params.extend([page_size, offset])
    cur.execute(sql, params)
    data = cur.fetchall()

    cur.close()
    conn.close()

    return jsonify({
        "code": 200,
        "msg": "success",
        "data": {
            "list": data,
            "total": total,
            "page": page,
            "page_size": page_size,
            "total_pages": (total + page_size - 1) // page_size
        }
    })


# 2. 新增订单（自动生成订单号、算总金额、按客户账期算应回款日期）
@app.route("/api/order/add", methods=["POST"])
@require_role("SALES")
def order_add():
    # 流程约束：订单统一由报价单转入，不允许绕过报价直接新建（quo_id 必填）
    body = request.get_json(silent=True) or {}
    cus_id = body.get("cus_id")
    style_id = body.get("style_id")
    order_price = body.get("order_price")
    order_num = body.get("order_num")
    quo_id = body.get("quo_id")
    remark = body.get("remark", "")
    created_by = request.current_user["user_id"]

    if not quo_id:
        return jsonify({"code": 400, "msg": "订单须由报价单转入，不支持直接新建订单", "data": None})
    if not cus_id or not style_id or order_price is None or not order_num:
        return jsonify({"code": 400, "msg": "客户、款式、单价、数量不能为空", "data": None})

    try:
        order_price = float(order_price)
        order_num = int(order_num)
        quo_id = int(quo_id)
    except (TypeError, ValueError):
        return jsonify({"code": 400, "msg": "报价单、单价或数量格式错误", "data": None})
    if order_price <= 0 or order_num <= 0:
        return jsonify({"code": 400, "msg": "单价和数量必须大于 0", "data": None})
    order_date = datetime.date.today()

    conn = get_db_conn()
    cur = conn.cursor(pymysql.cursors.DictCursor)

    # 校验报价单：存在、归属本人、状态可转、提交内容与报价一致（防止绕过报价改价/改客户）
    cur.execute(
        "SELECT quo_id, cus_id, style_id, quote_price, quote_num, status, created_by, approve_status, "
        "       unit_cost, cost_material, cost_labor, cost_outsource, cost_other "
        "FROM quotation WHERE quo_id = %s",
        (quo_id,)
    )
    quo = cur.fetchone()
    if not quo:
        cur.close(); conn.close()
        return jsonify({"code": 404, "msg": "报价单不存在", "data": None})
    if quo["approve_status"] == "待审批":
        cur.close(); conn.close()
        return jsonify({"code": 403, "msg": "该报价低于红线价，仍在等待管理者审批，审批通过后请再转订单", "data": None})
    if quo["created_by"] != created_by:
        cur.close(); conn.close()
        return jsonify({"code": 403, "msg": "只能将本人创建的报价单转为订单", "data": None})
    if quo["status"] == "已转订单":
        cur.close(); conn.close()
        return jsonify({"code": 400, "msg": "该报价已转为订单，不能重复转单", "data": None})
    if quo["status"] == "已失效":
        cur.close(); conn.close()
        return jsonify({"code": 400, "msg": "报价已失效，不能转订单", "data": None})
    if quo["status"] != "已确认":
        cur.close(); conn.close()
        return jsonify({"code": 400,
                        "msg": f"报价当前状态【{quo['status']}】不能转订单；需客户确认报价后才可转单",
                        "data": None})
    if int(cus_id) != int(quo["cus_id"]) or int(style_id) != int(quo["style_id"]) \
       or order_num != int(quo["quote_num"]) or abs(order_price - float(quo["quote_price"])) > 0.01:
        cur.close(); conn.close()
        return jsonify({"code": 400, "msg": "订单客户/款式/数量/单价与报价单不一致，请从报价单重新转单", "data": None})

    # 以报价单为准锁定客户、款式、单价、数量与金额
    cus_id = int(quo["cus_id"])
    style_id = int(quo["style_id"])
    order_price = float(quo["quote_price"])
    order_num = int(quo["quote_num"])
    order_amount = round(order_price * order_num, 2)

    # 校验客户、款式是否存在
    cur.execute("SELECT cus_id FROM customer WHERE cus_id = %s", (cus_id,))
    if not cur.fetchone():
        cur.close(); conn.close()
        return jsonify({"code": 400, "msg": "客户不存在", "data": None})
    cur.execute("SELECT style_id FROM bag_style WHERE style_id = %s", (style_id,))
    if not cur.fetchone():
        cur.close(); conn.close()
        return jsonify({"code": 400, "msg": "款式不存在", "data": None})

    # 生成订单号 O + 年月日 + 3位序号
    today_str = order_date.strftime("%Y%m%d")
    cur.execute("SELECT COUNT(*) AS cnt FROM sale_order WHERE order_no LIKE %s", (f"O{today_str}%",))
    cnt = cur.fetchone()["cnt"]
    order_no = f"O{today_str}{cnt + 1:03d}"

    # 客户账期计算到期日
    cur.execute("SELECT credit_days FROM customer WHERE cus_id = %s", (cus_id,))
    cus = cur.fetchone()
    credit_days = cus["credit_days"] if cus and cus["credit_days"] else 30
    due_date = order_date + datetime.timedelta(days=credit_days)

    try:
        # 成本快照随报价带入订单：历史订单毛利不随后续成本调整而变化
        snap_cost = quo.get("unit_cost")
        if snap_cost is None:
            s = _style_cost_snapshot(style_id) or {}
            snap_cost = s.get("unit_cost")
            snap_mat = s.get("cost_material")
            snap_lab = s.get("cost_labor")
            snap_out = s.get("cost_outsource")
            snap_oth = s.get("cost_other")
        else:
            snap_mat = quo.get("cost_material")
            snap_lab = quo.get("cost_labor")
            snap_out = quo.get("cost_outsource")
            snap_oth = quo.get("cost_other")
        cur.execute(
            """INSERT INTO sale_order (order_no, quo_id, cus_id, style_id, order_price, order_num,
               order_amount, order_date, due_date, pay_status, remark, created_by,
               unit_cost, cost_material, cost_labor, cost_outsource, cost_other)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, '未收款', %s, %s, %s, %s, %s, %s, %s)""",
            (order_no, quo_id, cus_id, style_id, order_price, order_num,
             order_amount, order_date, due_date, remark, created_by,
             snap_cost, snap_mat, snap_lab, snap_out, snap_oth)
        )
        new_id = cur.lastrowid

        # 联动：仅当报价仍处于可转状态时置为「已转订单」；rowcount=1 防止并发重复转单
        cur.execute(
            "UPDATE quotation SET status = '已转订单' WHERE quo_id = %s AND status IN ('待确认', '已确认')",
            (quo_id,)
        )
        if cur.rowcount != 1:
            raise pymysql.err.IntegrityError("报价状态已变更，转单中止")

        conn.commit()
    except pymysql.err.IntegrityError:
        conn.rollback()
        cur.close()
        conn.close()
        return jsonify({"code": 400, "msg": "订单编号重复或报价状态已变更，请重试", "data": None})

    cur.close()
    conn.close()

    return jsonify({
        "code": 200,
        "msg": "订单创建成功，报价单已转为已转订单",
        "data": {"order_id": new_id, "order_no": order_no}
    })

# 订单取消（联动：冻结应收、回退报价、报表剔除）
@app.route("/api/order/cancel", methods=["POST"])
@require_role("SALES")
def order_cancel():
    body = request.get_json(silent=True) or {}
    order_id = body.get("order_id")
    cancel_reason = (body.get("cancel_reason") or "").strip()

    if not order_id:
        return jsonify({"code": 400, "msg": "缺少 order_id", "data": None})

    # 取消原因必填（审计要求：谁取消、为什么取消必须留痕）
    if not cancel_reason:
        return jsonify({"code": 400, "msg": "请填写取消原因（必填）", "data": None})
    if len(cancel_reason) > 200:
        return jsonify({"code": 400, "msg": "取消原因不能超过 200 字", "data": None})

    conn = get_db_conn()
    cur = conn.cursor(pymysql.cursors.DictCursor)

    # 1. 查订单
    cur.execute(
        "SELECT order_id, order_no, quo_id, order_amount, pay_status, order_status, "
        "       order_date, created_by, cancel_apply_status "
        "FROM sale_order WHERE order_id = %s",
        (order_id,)
    )
    order = cur.fetchone()
    if not order:
        cur.close(); conn.close()
        return jsonify({"code": 404, "msg": "订单不存在", "data": None})

    # 1.1 业务员只能取消本人订单
    if order.get("created_by") != request.current_user["user_id"]:
        cur.close(); conn.close()
        return jsonify({"code": 403, "msg": "只能取消本人创建的订单", "data": None})

    # 1.2 状态优先判断：已取消 / 已完成 不允许再取消
    if order["order_status"] == "已取消":
        cur.close(); conn.close()
        return jsonify({"code": 400, "msg": "该订单已取消，无需重复操作", "data": None})
    if order["order_status"] == "已完成":
        cur.close(); conn.close()
        return jsonify({
            "code": 400,
            "msg": "订单已完成交付，不能取消；如需处理请走退货/作废流程",
            "data": None
        })

    # 1.3 有未核销的收款确认申请时不允许取消（避免钱在路上订单已撤）
    cur.execute(
        "SELECT COUNT(*) AS cnt FROM receive_apply WHERE order_id = %s AND status = '待确认'",
        (order_id,)
    )
    if cur.fetchone()["cnt"]:
        cur.close(); conn.close()
        return jsonify({
            "code": 400,
            "msg": "该订单有未核销的收款确认申请，请先让财务核销或驳回到账申请后再取消",
            "data": None
        })

    # 1.4 判断是否需要管理者审批：超可取消时限（默认 3 天）或已发货
    cancel_days = int(sys_param("ORDER_CANCEL_DAYS", ORDER_CANCEL_DAYS))
    order_date = order.get("order_date")
    days = 0
    if order_date:
        if isinstance(order_date, str):
            order_date = datetime.datetime.strptime(order_date[:10], "%Y-%m-%d").date()
        days = (datetime.date.today() - order_date).days
    over_days = cancel_days <= 0 or days > cancel_days
    shipped = order["order_status"] == "已发货"

    if over_days or shipped:
        if order.get("cancel_apply_status") == "待审批":
            cur.close(); conn.close()
            return jsonify({"code": 400, "msg": "该订单的取消申请正在等待管理者审批，请勿重复提交", "data": None})

        reason_text = "订单已发货" if shipped else f"已下单 {days} 天，超过可取消时限（{cancel_days} 天）"
        try:
            cur.execute(
                "UPDATE sale_order SET cancel_apply_status = '待审批', cancel_apply_by = %s, "
                "       cancel_apply_time = NOW(), cancel_reason = %s WHERE order_id = %s",
                (request.current_user["user_id"], cancel_reason, order_id)
            )
            conn.commit()
        except Exception as e:
            conn.rollback()
            cur.close(); conn.close()
            return jsonify({"code": 500, "msg": f"提交失败：{str(e)}", "data": None})

        cur.close(); conn.close()
        return jsonify({
            "code": 200,
            "msg": f"{reason_text}，已提交管理者审批；审批通过后订单才会取消，当前订单状态不变",
            "data": {"order_id": order_id, "order_no": order["order_no"],
                     "cancel_apply_status": "待审批", "approval_required": True,
                     "order_status": order["order_status"]}
        })

    # 1.5 时限内、未发货：已收款（部分/全额）拦截，简化版不做退款
    if order["pay_status"] in ("部分收款", "已收款"):
        cur.close(); conn.close()
        return jsonify({
            "code": 400,
            "msg": f"该订单已有回款（{order['pay_status']}），请先处理退款/回款后再取消",
            "data": None
        })

    try:
        # 4. 置为已取消（同时落取消原因/时间/操作人，便于追溯）
        cur.execute(
            "UPDATE sale_order SET order_status = '已取消', cancel_reason = %s, "
            "       cancel_time = NOW(), cancel_by = %s, cancel_apply_status = NULL WHERE order_id = %s",
            (cancel_reason, request.current_user["user_id"], order_id)
        )

        # 5. 联动回退报价：若由报价转来，状态从「已转订单」回退为「已确认」
        if order["quo_id"]:
            cur.execute(
                "UPDATE quotation SET status = '已确认' WHERE quo_id = %s AND status = '已转订单'",
                (order["quo_id"],)
            )

        conn.commit()
    except Exception as e:
        conn.rollback()
        cur.close(); conn.close()
        return jsonify({"code": 500, "msg": f"取消失败：{str(e)}", "data": None})

    cur.close(); conn.close()
    return jsonify({
        "code": 200,
        "msg": "订单已取消，关联报价已回退为已确认",
        "data": {"order_id": order_id, "order_no": order["order_no"], "order_status": "已取消",
                 "cancel_reason": cancel_reason}
    })


# 订单取消审批：管理者通过后订单才真正取消（超时限 / 已发货的取消申请）
@app.route("/api/order/cancel_approve", methods=["POST"])
@require_role("MANAGER")
def order_cancel_approve():
    body = request.get_json(silent=True) or {}
    order_id = body.get("order_id")
    action = body.get("action")
    remark = (body.get("remark") or "").strip()

    if not order_id or action not in ("approve", "reject"):
        return jsonify({"code": 400, "msg": "缺少 order_id，或审批动作只能是 approve / reject", "data": None})
    if len(remark) > 200:
        return jsonify({"code": 400, "msg": "审批意见不能超过 200 字", "data": None})

    conn = get_db_conn()
    cur = conn.cursor(pymysql.cursors.DictCursor)
    cur.execute(
        "SELECT order_id, order_no, quo_id, order_status, cancel_apply_status, cancel_reason "
        "FROM sale_order WHERE order_id = %s", (order_id,))
    order = cur.fetchone()
    if not order:
        cur.close(); conn.close()
        return jsonify({"code": 404, "msg": "订单不存在", "data": None})
    if order["cancel_apply_status"] != "待审批":
        cur.close(); conn.close()
        return jsonify({"code": 400, "msg": "该订单没有待审批的取消申请", "data": None})
    if order["order_status"] == "已取消":
        cur.close(); conn.close()
        return jsonify({"code": 400, "msg": "该订单已取消，无需重复审批", "data": None})

    approver = request.current_user["user_id"]
    try:
        if action == "approve":
            cur.execute(
                "UPDATE sale_order SET order_status = '已取消', cancel_apply_status = '已通过', "
                "       cancel_time = NOW(), cancel_by = %s, cancel_approve_by = %s, cancel_approve_time = NOW() "
                "WHERE order_id = %s",
                (approver, approver, order_id)
            )
            # 联动回退报价：已转订单 → 已确认
            if order["quo_id"]:
                cur.execute(
                    "UPDATE quotation SET status = '已确认' WHERE quo_id = %s AND status = '已转订单'",
                    (order["quo_id"],)
                )
        else:
            cur.execute(
                "UPDATE sale_order SET cancel_apply_status = '已驳回', cancel_approve_by = %s, "
                "       cancel_approve_time = NOW() WHERE order_id = %s",
                (approver, order_id)
            )
        conn.commit()
    except Exception as e:
        conn.rollback()
        cur.close(); conn.close()
        return jsonify({"code": 500, "msg": f"审批失败：{str(e)}", "data": None})

    cur.close(); conn.close()

    if action == "approve":
        return jsonify({
            "code": 200,
            "msg": f"已批准取消订单 {order['order_no']}，订单已置为已取消，关联报价已回退",
            "data": {"order_id": order_id, "order_status": "已取消", "cancel_apply_status": "已通过"}
        })
    return jsonify({
        "code": 200,
        "msg": f"已驳回订单 {order['order_no']} 的取消申请，订单保持原状态",
        "data": {"order_id": order_id, "order_status": order["order_status"], "cancel_apply_status": "已驳回"}
    })


# 3. 订单详情（按ID查单条）
@app.route("/api/order/detail", methods=["GET"])
@require_role("SALES", "FINANCE", "MANAGER")
def order_detail():
    order_id = request.args.get("order_id", type=int)
    if not order_id:
        return jsonify({"code": 400, "msg": "缺少参数 order_id", "data": None})

    conn = get_db_conn()
    cur = conn.cursor(pymysql.cursors.DictCursor)
    sql = """
        SELECT o.*, c.cus_name, s.style_code, s.style_name, q.quo_no,
               COALESCE(o.unit_cost, cst.total_cost) AS std_unit_cost,
               COALESCE(o.cost_material, cst.material_cost) AS mat_unit_cost,
               COALESCE(o.cost_labor, cst.labor_cost) AS labor_unit_cost,
               COALESCE(o.cost_outsource, cst.outsource_cost) AS outsource_unit_cost,
               COALESCE(o.cost_other, cst.other_cost) AS other_unit_cost,
               COALESCE(o.unit_cost, cst.total_cost) AS snap_unit_cost,
               (CASE WHEN COALESCE(o.unit_cost, cst.total_cost) IS NULL THEN NULL
                     WHEN o.unit_cost IS NOT NULL THEN 1 ELSE 0 END) AS cost_from_snapshot,
               CASE WHEN COALESCE(o.unit_cost, cst.total_cost) IS NULL THEN NULL
                    ELSE ROUND(o.order_num * COALESCE(o.unit_cost, cst.total_cost), 2) END AS cost_amount,
               CASE WHEN COALESCE(o.cost_material, cst.material_cost) IS NULL THEN NULL
                    ELSE ROUND(o.order_num * COALESCE(o.cost_material, cst.material_cost), 2) END AS mat_amount,
               CASE WHEN COALESCE(o.cost_labor, cst.labor_cost) IS NULL THEN NULL
                    ELSE ROUND(o.order_num * COALESCE(o.cost_labor, cst.labor_cost), 2) END AS labor_amount,
               CASE WHEN COALESCE(o.cost_outsource, cst.outsource_cost) IS NULL THEN NULL
                    ELSE ROUND(o.order_num * COALESCE(o.cost_outsource, cst.outsource_cost), 2) END AS outsource_amount,
               CASE WHEN COALESCE(o.cost_other, cst.other_cost) IS NULL THEN NULL
                    ELSE ROUND(o.order_num * COALESCE(o.cost_other, cst.other_cost), 2) END AS other_amount,
               CASE WHEN COALESCE(o.unit_cost, cst.total_cost) IS NULL THEN NULL
                    ELSE ROUND(o.order_amount - o.order_num * COALESCE(o.unit_cost, cst.total_cost), 2) END AS gross_profit,
               CASE WHEN COALESCE(o.unit_cost, cst.total_cost) IS NULL THEN NULL
                    WHEN o.order_amount > 0
                    THEN ROUND((o.order_amount - o.order_num * COALESCE(o.unit_cost, cst.total_cost)) / o.order_amount * 100, 2)
                    ELSE 0 END AS gross_margin,
               COALESCE(NULLIF(u.real_name, ''), u.username) AS salesman_name,
               u.username AS salesman_username,
               (SELECT COALESCE(SUM(r.rec_money), 0) FROM receive_record r
                 WHERE r.order_id = o.order_id) AS paid_amount
        FROM sale_order o
        LEFT JOIN customer c ON o.cus_id = c.cus_id
        LEFT JOIN bag_style s ON o.style_id = s.style_id
        LEFT JOIN quotation q ON o.quo_id = q.quo_id
        LEFT JOIN cost_detail cst ON o.style_id = cst.style_id
        LEFT JOIN sys_user u ON o.created_by = u.user_id
        WHERE o.order_id = %s
    """
    cur.execute(sql, (order_id,))
    row = cur.fetchone()
    cur.close()
    conn.close()

    if not row:
        return jsonify({"code": 404, "msg": "订单不存在", "data": None})
    # 业务员只能查看本人订单详情（列表已按 created_by 隔离，详情同样守住）
    if request.current_user["role_code"] == "SALES" and int(row.get("created_by") or 0) != int(request.current_user["user_id"]):
        return jsonify({"code": 403, "msg": "只能查看本人订单详情", "data": None})
    return jsonify({"code": 200, "msg": "success", "data": row})


# 订单关联的应付款与付款流水（材料款 / 外发加工费只对外付款，人工与制造费用属内部成本不进应付）
@app.route("/api/order/payables", methods=["GET"])
@require_role("SALES", "FINANCE", "MANAGER")
def order_payables():
    order_id = request.args.get("order_id", type=int)
    if not order_id:
        return jsonify({"code": 400, "msg": "缺少参数 order_id", "data": None})

    conn = get_db_conn()
    cur = conn.cursor(pymysql.cursors.DictCursor)

    # 业务员只能看本人订单的应付
    if request.current_user["role_code"] == "SALES":
        cur.execute("SELECT created_by FROM sale_order WHERE order_id = %s", (order_id,))
        own = cur.fetchone()
        if not own or int(own["created_by"] or 0) != int(request.current_user["user_id"]):
            cur.close()
            conn.close()
            return jsonify({"code": 403, "msg": "只能查看本人订单的应付信息", "data": None})

    cur.execute(
        "SELECT p.ap_id, p.ap_no, p.order_id, p.sup_id, s.sup_name, p.ap_kind, p.ap_amount, "
        "p.paid_amount, p.ap_date, p.due_date, p.pay_status, p.remark, p.create_time, "
        "ROUND(p.ap_amount - p.paid_amount, 2) AS unpaid_amount "
        "FROM payable p LEFT JOIN supplier s ON p.sup_id = s.sup_id "
        "WHERE p.order_id = %s ORDER BY p.ap_id",
        (order_id,)
    )
    ap_list = cur.fetchall()

    records = []
    if ap_list:
        ap_ids = [int(a["ap_id"]) for a in ap_list]
        placeholders = ",".join(["%s"] * len(ap_ids))
        cur.execute(
            "SELECT rec_id, ap_id, pay_money, pay_date, remark, create_time FROM pay_record "
            "WHERE ap_id IN (" + placeholders + ") ORDER BY pay_date DESC, rec_id DESC",
            ap_ids
        )
        records = cur.fetchall()

    cur.close()
    conn.close()

    # 日期直接给成 YYYY-MM-DD，避免 Flask 默认序列化成 "Sat, 26 Dec 2026 00:00:00 GMT"
    for a in ap_list:
        for k in ("ap_date", "due_date"):
            if a.get(k):
                a[k] = a[k].strftime("%Y-%m-%d")
        if a.get("create_time"):
            a["create_time"] = a["create_time"].strftime("%Y-%m-%d %H:%M:%S")
    for r in records:
        if r.get("pay_date"):
            r["pay_date"] = r["pay_date"].strftime("%Y-%m-%d")
        if r.get("create_time"):
            r["create_time"] = r["create_time"].strftime("%Y-%m-%d %H:%M:%S")

    total_ap = round(sum(float(a["ap_amount"] or 0) for a in ap_list), 2)
    total_paid = round(sum(float(a["paid_amount"] or 0) for a in ap_list), 2)
    return jsonify({
        "code": 200,
        "msg": "success",
        "data": {
            "list": ap_list,
            "records": records,
            "summary": {
                "ap_amount": total_ap,
                "paid_amount": total_paid,
                "unpaid_amount": round(total_ap - total_paid, 2),
                "count": len(ap_list)
            }
        }
    })

# ========== 收款记录接口 ==========

# 1. 收款记录列表（关联订单号、客户名，支持按订单筛选；业务员只读本人订单的回款）
@app.route("/api/receive/list", methods=["GET"])
@require_role("SALES", "FINANCE", "MANAGER")
def receive_list():
    page, page_size, offset = get_page_params()
    order_id = request.args.get("order_id", type=int)

    where = "WHERE 1=1"
    params = []
    # 业务员只能看到本人订单的回款（user_id 为会话内整数，直接内联，避免与 LIKE/日期格式符冲突）
    if request.current_user["role_code"] == "SALES":
        where += " AND o.created_by = %d" % int(request.current_user["user_id"])
    if order_id:
        where += " AND r.order_id = %s"
        params.append(order_id)

    conn = get_db_conn()
    cur = conn.cursor(pymysql.cursors.DictCursor)

    cur.execute(
        f"SELECT COUNT(*) AS total FROM receive_record r "
        f"LEFT JOIN sale_order o ON r.order_id = o.order_id {where}",
        params
    )
    total = cur.fetchone()["total"]

    sql = f"""
        SELECT r.*, o.order_no, c.cus_name
        FROM receive_record r
        LEFT JOIN sale_order o ON r.order_id = o.order_id
        LEFT JOIN customer c ON o.cus_id = c.cus_id
        {where}
        ORDER BY r.rec_id DESC
        LIMIT %s OFFSET %s
    """
    params.extend([page_size, offset])
    cur.execute(sql, params)
    data = cur.fetchall()

    cur.close()
    conn.close()

    return jsonify({
        "code": 200,
        "msg": "success",
        "data": {
            "list": data,
            "total": total,
            "page": page,
            "page_size": page_size,
            "total_pages": (total + page_size - 1) // page_size
        }
    })


# 2. 登记回款（写入记录 + 自动更新订单付款状态）
@app.route("/api/receive/add", methods=["POST"])
@require_role("FINANCE")
def receive_add():
    body = request.get_json(silent=True) or {}
    order_id = body.get("order_id")
    rec_money = body.get("rec_money")
    rec_date = body.get("rec_date")
    remark = body.get("remark", "")

    if not order_id or rec_money is None:
        return jsonify({"code": 400, "msg": "订单ID和回款金额不能为空", "data": None})

    try:
        rec_money = float(rec_money)
    except (TypeError, ValueError):
        return jsonify({"code": 400, "msg": "回款金额格式错误", "data": None})

    if rec_money <= 0:
        return jsonify({"code": 400, "msg": "回款金额必须大于0", "data": None})

    if not rec_date:
        rec_date = datetime.date.today().isoformat()

    conn = get_db_conn()
    cur = conn.cursor(pymysql.cursors.DictCursor)

    # 校验订单存在
    cur.execute("SELECT * FROM sale_order WHERE order_id = %s", (order_id,))
    order = cur.fetchone()
    if not order:
        cur.close()
        conn.close()
        return jsonify({"code": 404, "msg": "订单不存在", "data": None})

    # 已取消订单不允许再登记回款
    if order.get("order_status") == "已取消":
        cur.close()
        conn.close()
        return jsonify({"code": 400, "msg": "该订单已取消，不能登记回款", "data": None})

    order_amount = float(order["order_amount"])

    # 登记前校验累计回款不得超过订单金额
    cur.execute(
        "SELECT COALESCE(SUM(rec_money), 0) AS paid FROM receive_record WHERE order_id = %s",
        (order_id,)
    )
    paid_before = float(cur.fetchone()["paid"])
    if paid_before + rec_money > order_amount + 0.001:
        cur.close()
        conn.close()
        return jsonify({"code": 400, "msg": f"回款金额不能超过未收余额 {round(order_amount - paid_before, 2)}", "data": None})

    # 写入收款记录
    cur.execute(
        "INSERT INTO receive_record (order_id, rec_money, rec_date, remark) VALUES (%s, %s, %s, %s)",
        (order_id, rec_money, rec_date, remark)
    )
    rec_id = cur.lastrowid

    # 汇总该订单累计已收金额
    cur.execute(
        "SELECT COALESCE(SUM(rec_money), 0) AS paid FROM receive_record WHERE order_id = %s",
        (order_id,)
    )
    paid = float(cur.fetchone()["paid"])

    # 自动判断付款状态
    if paid >= order_amount:
        pay_status = "已收款"
    elif paid > 0:
        pay_status = "部分收款"
    else:
        pay_status = "未收款"

    cur.execute("UPDATE sale_order SET pay_status = %s WHERE order_id = %s", (pay_status, order_id))
    conn.commit()
    cur.close()
    conn.close()

    return jsonify({
        "code": 200,
        "msg": "回款登记成功",
        "data": {
            "rec_id": rec_id,
            "order_id": order_id,
            "rec_money": rec_money,
            "paid_total": round(paid, 2),
            "order_amount": order_amount,
            "unpaid": round(order_amount - paid, 2),
            "pay_status": pay_status
        }
    })


# 3. 订单收款汇总（查某订单已收/未收/状态；业务员仅限本人订单）
@app.route("/api/receive/summary", methods=["GET"])
@require_role("SALES", "FINANCE", "MANAGER")
def receive_summary():
    order_id = request.args.get("order_id", type=int)
    if not order_id:
        return jsonify({"code": 400, "msg": "缺少参数 order_id", "data": None})

    conn = get_db_conn()
    cur = conn.cursor(pymysql.cursors.DictCursor)
    cur.execute(
        """
        SELECT o.order_id, o.order_no, o.order_amount, o.pay_status, o.created_by,
               COALESCE((SELECT SUM(r.rec_money) FROM receive_record r WHERE r.order_id = o.order_id), 0) AS paid_amount
        FROM sale_order o
        WHERE o.order_id = %s
        """,
        (order_id,)
    )
    row = cur.fetchone()
    cur.close()
    conn.close()

    if not row:
        return jsonify({"code": 404, "msg": "订单不存在", "data": None})

    # 业务员只能查本人订单的回款
    if (request.current_user["role_code"] == "SALES"
            and row.get("created_by") != request.current_user["user_id"]):
        return jsonify({"code": 403, "msg": "只能查看本人订单的回款", "data": None})

    row.pop("created_by", None)
    paid = float(row["paid_amount"])
    amount = float(row["order_amount"])
    row["paid_amount"] = round(paid, 2)
    row["unpaid_amount"] = round(amount - paid, 2)
    return jsonify({"code": 200, "msg": "success", "data": row})


# ==================== 收款确认申请（业务员提交 → 财务核销） ====================
# 背景：钱到没到只有财务能核；业务员负责催款与提供到账信息，故做成「申请 + 核销」两段式，
#       业务员不动账，财务确认后由后端写入正式回款记录并重算订单付款状态。

# 1. 申请列表（业务员只看本人订单；财务/管理者看全部）
@app.route("/api/receive/apply/list", methods=["GET"])
@require_role("SALES", "FINANCE", "MANAGER")
def receive_apply_list():
    order_id = request.args.get("order_id", type=int)
    status = (request.args.get("status") or "").strip()

    where = "WHERE 1=1"
    params = []
    if request.current_user["role_code"] == "SALES":
        where += " AND o.created_by = %d" % int(request.current_user["user_id"])
    if order_id:
        where += " AND a.order_id = %s"
        params.append(order_id)
    if status:
        where += " AND a.status = %s"
        params.append(status)

    conn = get_db_conn()
    cur = conn.cursor(pymysql.cursors.DictCursor)
    cur.execute(f"""
        SELECT a.apply_id, a.order_id, a.apply_money, a.apply_date, a.remark, a.status,
               a.create_time, a.handle_time, a.handle_remark,
               o.order_no, o.pay_status, o.order_amount,
               c.cus_name,
               COALESCE(NULLIF(u.real_name, ''), u.username) AS applicant_name,
               u.username AS applicant_username
        FROM receive_apply a
        LEFT JOIN sale_order o ON a.order_id = o.order_id
        LEFT JOIN customer c ON o.cus_id = c.cus_id
        LEFT JOIN sys_user u ON a.created_by = u.user_id
        {where}
        ORDER BY a.apply_id DESC
        LIMIT 200
    """, params)
    rows = cur.fetchall()
    cur.close()
    conn.close()
    for r in rows:
        r["apply_money"] = round(float(r["apply_money"]), 2)
        r["order_amount"] = round(float(r["order_amount"] or 0), 2)
        # pymysql 返回 datetime/date 对象，Flask 默认序列化成 RFC822 英文格式（Sun, 20 Dec 2026 GMT），
        # 这里统一转成前端可直接展示的 “YYYY-MM-DD HH:MM:SS” / “YYYY-MM-DD”
        if r.get("apply_date") is not None:
            r["apply_date"] = r["apply_date"].strftime("%Y-%m-%d")
        for k in ("create_time", "handle_time"):
            if r.get(k) is not None:
                r[k] = r[k].strftime("%Y-%m-%d %H:%M:%S")
    return jsonify({"code": 200, "msg": "success", "data": rows})


# 2. 业务员提交收款确认申请（不动账，只登记「客户称已付」）
@app.route("/api/receive/apply", methods=["POST"])
@require_role("SALES")
def receive_apply_add():
    body = request.get_json(silent=True) or {}
    order_id = body.get("order_id")
    apply_money = body.get("apply_money")
    apply_date = body.get("apply_date")
    remark = (body.get("remark") or "").strip()

    if not order_id or apply_money is None:
        return jsonify({"code": 400, "msg": "订单ID与到账金额不能为空", "data": None})
    try:
        apply_money = float(apply_money)
    except (TypeError, ValueError):
        return jsonify({"code": 400, "msg": "到账金额格式错误", "data": None})
    if apply_money <= 0:
        return jsonify({"code": 400, "msg": "到账金额必须大于 0", "data": None})
    if len(remark) > 200:
        return jsonify({"code": 400, "msg": "备注不能超过 200 字", "data": None})
    if not apply_date:
        apply_date = datetime.date.today().isoformat()

    conn = get_db_conn()
    cur = conn.cursor(pymysql.cursors.DictCursor)
    cur.execute("SELECT * FROM sale_order WHERE order_id = %s", (order_id,))
    order = cur.fetchone()
    if not order:
        cur.close(); conn.close()
        return jsonify({"code": 404, "msg": "订单不存在", "data": None})
    if order.get("created_by") != request.current_user["user_id"]:
        cur.close(); conn.close()
        return jsonify({"code": 403, "msg": "只能为本人订单提交收款确认", "data": None})
    if order["order_status"] == "已取消":
        cur.close(); conn.close()
        return jsonify({"code": 400, "msg": "已取消订单不能提交收款确认", "data": None})

    order_amount = float(order["order_amount"])
    cur.execute("SELECT COALESCE(SUM(rec_money),0) AS paid FROM receive_record WHERE order_id = %s", (order_id,))
    paid = float(cur.fetchone()["paid"])
    cur.execute(
        "SELECT COALESCE(SUM(apply_money),0) AS pending FROM receive_apply "
        "WHERE order_id = %s AND status = '待确认'",
        (order_id,)
    )
    pending = float(cur.fetchone()["pending"])
    unpaid = round(order_amount - paid - pending, 2)
    if unpaid <= 0.001:
        cur.close(); conn.close()
        return jsonify({"code": 400, "msg": "该订单没有待收余额（含待核销申请），无需再提交", "data": None})
    if apply_money > unpaid + 0.001:
        cur.close(); conn.close()
        return jsonify({"code": 400, "msg": f"申请金额不能超过待收余额 {unpaid}", "data": None})

    cur.execute(
        "INSERT INTO receive_apply (order_id, apply_money, apply_date, remark, status, created_by) "
        "VALUES (%s, %s, %s, %s, '待确认', %s)",
        (order_id, apply_money, apply_date, remark, request.current_user["user_id"])
    )
    apply_id = cur.lastrowid
    conn.commit()
    cur.close(); conn.close()
    return jsonify({
        "code": 200, "msg": "已提交，等待财务核销",
        "data": {"apply_id": apply_id, "apply_money": round(apply_money, 2), "status": "待确认"}
    })


# 3. 财务核销 / 驳回（核销成功才真正写入回款记录）
@app.route("/api/receive/apply/handle", methods=["POST"])
@require_role("FINANCE")
def receive_apply_handle():
    body = request.get_json(silent=True) or {}
    apply_id = body.get("apply_id")
    action = (body.get("action") or "").strip()
    handle_remark = (body.get("remark") or "").strip()

    if not apply_id or action not in ("confirm", "reject"):
        return jsonify({"code": 400, "msg": "参数错误：需要 apply_id 与 action(confirm/reject)", "data": None})
    if len(handle_remark) > 200:
        return jsonify({"code": 400, "msg": "处理意见不能超过 200 字", "data": None})

    conn = get_db_conn()
    cur = conn.cursor(pymysql.cursors.DictCursor)
    cur.execute("SELECT * FROM receive_apply WHERE apply_id = %s", (apply_id,))
    apply = cur.fetchone()
    if not apply:
        cur.close(); conn.close()
        return jsonify({"code": 404, "msg": "申请不存在", "data": None})
    if apply["status"] != "待确认":
        cur.close(); conn.close()
        return jsonify({"code": 400, "msg": f"该申请已处理（{apply['status']}）", "data": None})

    order_id = apply["order_id"]
    cur.execute("SELECT * FROM sale_order WHERE order_id = %s", (order_id,))
    order = cur.fetchone()
    if not order:
        cur.close(); conn.close()
        return jsonify({"code": 404, "msg": "关联订单不存在", "data": None})
    if order["order_status"] == "已取消":
        cur.close(); conn.close()
        return jsonify({"code": 400, "msg": "关联订单已取消，无法核销", "data": None})

    try:
        if action == "reject":
            cur.execute(
                "UPDATE receive_apply SET status='已驳回', handled_by=%s, handle_time=NOW(), handle_remark=%s "
                "WHERE apply_id=%s",
                (request.current_user["user_id"], handle_remark, apply_id)
            )
            conn.commit()
            cur.close(); conn.close()
            return jsonify({"code": 200, "msg": "已驳回该申请", "data": {"apply_id": apply_id, "status": "已驳回"}})

        # confirm：写正式回款 + 重算订单付款状态
        money = float(apply["apply_money"])
        order_amount = float(order["order_amount"])
        cur.execute("SELECT COALESCE(SUM(rec_money),0) AS paid FROM receive_record WHERE order_id = %s", (order_id,))
        paid_before = float(cur.fetchone()["paid"])
        if paid_before + money > order_amount + 0.001:
            cur.close(); conn.close()
            return jsonify({
                "code": 400,
                "msg": f"核销后回款将超过订单金额（未收余额 {round(order_amount - paid_before, 2)}），请先核对申请金额",
                "data": None
            })

        cur.execute(
            "INSERT INTO receive_record (order_id, rec_money, rec_date, remark) VALUES (%s, %s, %s, %s)",
            (order_id, money, apply["apply_date"],
             "收款确认#%d %s" % (apply_id, apply["remark"] or ""))
        )
        rec_id = cur.lastrowid
        cur.execute("SELECT COALESCE(SUM(rec_money),0) AS paid FROM receive_record WHERE order_id = %s", (order_id,))
        paid = float(cur.fetchone()["paid"])
        pay_status = "已收款" if paid >= order_amount else ("部分收款" if paid > 0 else "未收款")
        cur.execute("UPDATE sale_order SET pay_status = %s WHERE order_id = %s", (pay_status, order_id))
        cur.execute(
            "UPDATE receive_apply SET status='已核销', handled_by=%s, handle_time=NOW(), handle_remark=%s "
            "WHERE apply_id=%s",
            (request.current_user["user_id"], handle_remark, apply_id)
        )
        conn.commit()
    except Exception as e:
        conn.rollback()
        cur.close(); conn.close()
        return jsonify({"code": 500, "msg": f"处理失败：{str(e)}", "data": None})

    cur.close(); conn.close()
    return jsonify({
        "code": 200, "msg": f"已核销并登记回款 ¥{money:,.2f}，订单付款状态更新为【{pay_status}】",
        "data": {"apply_id": apply_id, "rec_id": rec_id, "pay_status": pay_status, "paid_amount": round(paid, 2)}
    })


# ==================== 应付模块（采购/外发付款） ====================

# 应付单列表（分页 + 供应商/状态筛选 + 关键字）
@app.route("/api/payable/list", methods=["GET"])
@require_role("FINANCE", "MANAGER")
def payable_list():
    page, page_size, offset = get_page_params()
    sup_id = request.args.get("sup_id", type=int)
    pay_status = request.args.get("pay_status", "").strip()
    keyword = request.args.get("keyword", "").strip()

    where = "WHERE 1=1"
    params = []
    if sup_id:
        where += " AND p.sup_id = %s"
        params.append(sup_id)
    if pay_status:
        where += " AND p.pay_status = %s"
        params.append(pay_status)
    if keyword:
        where += " AND (p.ap_no LIKE %s OR s.sup_name LIKE %s OR p.source_no LIKE %s)"
        params.extend(["%" + keyword + "%", "%" + keyword + "%", "%" + keyword + "%"])

    conn = get_db_conn()
    cur = conn.cursor(pymysql.cursors.DictCursor)

    cur.execute("SELECT COUNT(*) AS total FROM payable p LEFT JOIN supplier s ON p.sup_id = s.sup_id " + where, params)
    total = cur.fetchone()["total"]

    list_sql = (
        "SELECT p.ap_id, p.ap_no, p.sup_id, s.sup_name, p.source_no, p.order_id, p.ap_kind, "
        "p.ap_amount, p.paid_amount, p.ap_date, p.due_date, p.pay_status, p.remark, p.create_time "
        "FROM payable p LEFT JOIN supplier s ON p.sup_id = s.sup_id "
        + where +
        " ORDER BY p.ap_id DESC LIMIT %s OFFSET %s"
    )
    list_params = list(params) + [page_size, offset]
    cur.execute(list_sql, list_params)
    data = cur.fetchall()

    cur.close()
    conn.close()

    return jsonify({
        "code": 200,
        "msg": "success",
        "data": {
            "list": data,
            "total": total,
            "page": page,
            "page_size": page_size,
            "total_pages": (total + page_size - 1) // page_size
        }
    })


# 应付单详情（含付款流水）
@app.route("/api/payable/detail", methods=["GET"])
@require_role("FINANCE", "MANAGER")
def payable_detail():
    ap_id = request.args.get("ap_id", type=int)
    if not ap_id:
        return jsonify({"code": 400, "msg": "缺少 ap_id", "data": None})

    conn = get_db_conn()
    cur = conn.cursor(pymysql.cursors.DictCursor)

    cur.execute(
        "SELECT p.*, s.sup_name FROM payable p LEFT JOIN supplier s ON p.sup_id = s.sup_id WHERE p.ap_id = %s",
        (ap_id,)
    )
    ap = cur.fetchone()
    if not ap:
        cur.close()
        conn.close()
        return jsonify({"code": 404, "msg": "应付单不存在", "data": None})

    cur.execute(
        "SELECT * FROM pay_record WHERE ap_id = %s ORDER BY pay_date DESC, rec_id DESC",
        (ap_id,)
    )
    records = cur.fetchall()

    cur.close()
    conn.close()

    return jsonify({"code": 200, "msg": "success", "data": {"payable": ap, "records": records}})


# 新增应付单（自动生成 AP 单号、按供应商账期算到期日）
@app.route("/api/payable/add", methods=["POST"])
@require_role("FINANCE")
def payable_add():
    body = request.get_json(silent=True) or {}
    sup_id = body.get("sup_id")
    ap_amount = body.get("ap_amount")
    ap_date = body.get("ap_date")
    due_date = body.get("due_date")
    source_no = (body.get("source_no") or "").strip()
    remark = (body.get("remark") or "").strip()

    if not sup_id:
        return jsonify({"code": 400, "msg": "请选择供应商", "data": None})
    if ap_amount is None or float(ap_amount) <= 0:
        return jsonify({"code": 400, "msg": "应付金额必须大于0", "data": None})
    if not ap_date:
        ap_date = datetime.date.today().strftime("%Y-%m-%d")

    conn = get_db_conn()
    cur = conn.cursor(pymysql.cursors.DictCursor)

    try:
        # 校验供应商存在并取账期
        cur.execute("SELECT sup_id, settle_type FROM supplier WHERE sup_id = %s", (sup_id,))
        sup = cur.fetchone()
        if not sup:
            return jsonify({"code": 404, "msg": "供应商不存在", "data": None})

        # 生成 AP+YYYYMMDD+3位序号
        today_str = datetime.date.today().strftime("%Y%m%d")
        cur.execute("SELECT COUNT(*) AS c FROM payable WHERE ap_no LIKE %s", ("AP" + today_str + "%",))
        seq = cur.fetchone()["c"] + 1
        ap_no = "AP" + today_str + "%03d" % seq

        # 到期日：前端传了用前端的，否则按应付日期 + 30 天默认
        if not due_date:
            d = datetime.datetime.strptime(ap_date, "%Y-%m-%d").date()
            due_date = (d + datetime.timedelta(days=30)).strftime("%Y-%m-%d")

        cur.execute(
            "INSERT INTO payable (ap_no, sup_id, source_no, ap_amount, paid_amount, ap_date, due_date, pay_status, remark) "
            "VALUES (%s, %s, %s, %s, 0, %s, %s, '未付款', %s)",
            (ap_no, sup_id, source_no, ap_amount, ap_date, due_date, remark)
        )
        new_id = cur.lastrowid
        conn.commit()

        cur.close()
        conn.close()
        return jsonify({"code": 200, "msg": "应付单创建成功", "data": {"ap_id": new_id, "ap_no": ap_no}})

    except pymysql.err.IntegrityError:
        conn.rollback()
        cur.close()
        conn.close()
        return jsonify({"code": 400, "msg": "应付单号重复，请重试", "data": None})
    except Exception as e:
        conn.rollback()
        cur.close()
        conn.close()
        return jsonify({"code": 500, "msg": "服务器错误：" + str(e), "data": None})


# 编辑应付单（仅未付款可改；已有付款记录需先删除付款记录）
@app.route("/api/payable/update", methods=["POST"])
@require_role("FINANCE")
def payable_update():
    body = request.get_json(silent=True) or {}
    ap_id = body.get("ap_id")
    if not ap_id:
        return jsonify({"code": 400, "msg": "缺少 ap_id", "data": None})
    sup_id = body.get("sup_id")
    ap_amount = body.get("ap_amount")
    ap_date = body.get("ap_date")
    due_date = body.get("due_date")
    source_no = (body.get("source_no") or "").strip()
    remark = (body.get("remark") or "").strip()

    if not sup_id:
        return jsonify({"code": 400, "msg": "请选择供应商", "data": None})
    try:
        ap_amount = float(ap_amount)
    except (TypeError, ValueError):
        return jsonify({"code": 400, "msg": "应付金额格式错误", "data": None})
    if ap_amount <= 0:
        return jsonify({"code": 400, "msg": "应付金额必须大于0", "data": None})
    if not ap_date:
        ap_date = datetime.date.today().strftime("%Y-%m-%d")

    conn = get_db_conn()
    cur = conn.cursor(pymysql.cursors.DictCursor)
    try:
        cur.execute("SELECT * FROM payable WHERE ap_id=%s FOR UPDATE", (ap_id,))
        ap = cur.fetchone()
        if not ap:
            return jsonify({"code": 404, "msg": "应付单不存在", "data": None})
        if float(ap["paid_amount"] or 0) > 0 or ap["pay_status"] != "未付款":
            return jsonify({"code": 400, "msg": "该应付单已有付款记录，不能编辑；请先删除付款记录", "data": None})
        cur.execute("SELECT sup_id FROM supplier WHERE sup_id=%s", (sup_id,))
        if not cur.fetchone():
            return jsonify({"code": 404, "msg": "供应商不存在", "data": None})
        if not due_date:
            d = datetime.datetime.strptime(ap_date, "%Y-%m-%d").date()
            due_date = (d + datetime.timedelta(days=30)).strftime("%Y-%m-%d")
        cur.execute(
            """UPDATE payable SET sup_id=%s, ap_amount=%s, ap_date=%s, due_date=%s,
               source_no=%s, remark=%s WHERE ap_id=%s""",
            (sup_id, ap_amount, ap_date, due_date, source_no, remark, ap_id)
        )
        conn.commit()
        cur.close(); conn.close()
        return jsonify({"code": 200, "msg": "应付单已更新", "data": {"ap_id": ap_id}})
    except Exception as e:
        conn.rollback(); cur.close(); conn.close()
        return jsonify({"code": 500, "msg": "服务器错误：" + str(e), "data": None})


# 删除应付单（仅未付款可删；已有付款流水需先删除付款记录）
@app.route("/api/payable/delete", methods=["POST"])
@require_role("FINANCE")
def payable_delete():
    body = request.get_json(silent=True) or {}
    ap_id = body.get("ap_id")
    if not ap_id:
        return jsonify({"code": 400, "msg": "缺少 ap_id", "data": None})
    conn = get_db_conn()
    cur = conn.cursor(pymysql.cursors.DictCursor)
    try:
        cur.execute("SELECT * FROM payable WHERE ap_id=%s", (ap_id,))
        ap = cur.fetchone()
        if not ap:
            return jsonify({"code": 404, "msg": "应付单不存在", "data": None})
        if float(ap["paid_amount"] or 0) > 0 or ap["pay_status"] != "未付款":
            return jsonify({"code": 400, "msg": "该应付单已有付款记录，不能删除；请先删除付款记录", "data": None})
        cur.execute("SELECT COUNT(*) AS c FROM pay_record WHERE ap_id=%s", (ap_id,))
        if cur.fetchone()["c"] > 0:
            return jsonify({"code": 400, "msg": "该应付单存在付款流水，不能删除", "data": None})
        cur.execute("DELETE FROM payable WHERE ap_id=%s", (ap_id,))
        conn.commit()
        cur.close(); conn.close()
        return jsonify({"code": 200, "msg": "应付单已删除", "data": None})
    except Exception as e:
        conn.rollback(); cur.close(); conn.close()
        return jsonify({"code": 500, "msg": "服务器错误：" + str(e), "data": None})


# 按销售订单 + 款式标准成本自动生成应付（材料款 / 外发加工费）
@app.route("/api/payable/generate_from_order", methods=["POST"])
@require_role("FINANCE")
def payable_generate_from_order():
    body = request.get_json(silent=True) or {}
    order_id = body.get("order_id")
    if not order_id:
        return jsonify({"code": 400, "msg": "缺少 order_id", "data": None})

    conn = get_db_conn()
    cur = conn.cursor(pymysql.cursors.DictCursor)
    try:
        cur.execute("SELECT * FROM sale_order WHERE order_id=%s", (order_id,))
        order = cur.fetchone()
        if not order:
            return jsonify({"code": 404, "msg": "订单不存在", "data": None})
        if order["order_status"] == "已取消":
            return jsonify({"code": 400, "msg": "已取消订单不能生成应付", "data": None})

        cur.execute("SELECT * FROM cost_detail WHERE style_id=%s", (order["style_id"],))
        cost = cur.fetchone()
        if not cost:
            return jsonify({"code": 400, "msg": "该订单款式尚未维护成本明细，无法按标准成本估算应付", "data": None})

        order_num = float(order["order_num"] or 0)
        mat_cost = float(cost["material_cost"] or 0)
        out_cost = float(cost["outsource_cost"] or 0)

        # 材料款按款式「材料构成」分供应商汇总：一家供应商一张应付单
        cur.execute(
            """SELECT category, sup_id, amount FROM style_material
               WHERE style_id=%s AND amount > 0 ORDER BY sort_no, mat_id""",
            (order["style_id"],)
        )
        mat_rows = cur.fetchall()
        candidates = []
        if mat_rows:
            grouped = {}
            for m in mat_rows:
                g = grouped.setdefault(m["sup_id"], {"unit_cost": 0.0, "cats": []})
                g["unit_cost"] += float(m["amount"] or 0)
                g["cats"].append(m["category"])
            for sid, g in grouped.items():
                unit = round(g["unit_cost"], 2)
                candidates.append(("材料款", sid, unit, round(order_num * unit, 2), "、".join(g["cats"])))
        elif mat_cost > 0:
            # 兼容老数据：没有材料构成明细时退回单供应商口径
            candidates.append(("材料款", cost.get("material_sup_id"), mat_cost,
                               round(order_num * mat_cost, 2), "材料"))
        if out_cost > 0:
            candidates.append(("外发加工费", cost.get("outsource_sup_id"), out_cost,
                               round(order_num * out_cost, 2), "外发加工"))

        generated = []
        skipped = []
        today_str = datetime.date.today().strftime("%Y%m%d")
        ap_date = datetime.date.today().strftime("%Y-%m-%d")
        due_date = (datetime.date.today() + datetime.timedelta(days=30)).strftime("%Y-%m-%d")
        order_no = order["order_no"]

        for kind, sup_id, unit_cost, amount, note in candidates:
            if not sup_id:
                skipped.append({"ap_kind": kind,
                                "reason": ("材料构成「%s」未绑定供应商" % note) if kind == "材料款" and note != "材料"
                                          else "成本明细未绑定默认供应商"})
                continue
            if amount <= 0:
                skipped.append({"ap_kind": kind, "reason": "估算金额为 0"})
                continue
            cur.execute("SELECT sup_id, sup_name, status FROM supplier WHERE sup_id=%s", (sup_id,))
            sup = cur.fetchone()
            if not sup:
                skipped.append({"ap_kind": kind, "reason": "绑定的供应商不存在"})
                continue
            if int(sup["status"] or 0) != 1:
                skipped.append({"ap_kind": kind, "reason": "供应商「%s」已停用" % sup["sup_name"]})
                continue
            cur.execute("SELECT ap_id, ap_no FROM payable WHERE order_id=%s AND ap_kind=%s AND sup_id=%s",
                        (order_id, kind, sup_id))
            exist = cur.fetchone()
            if exist:
                skipped.append({"ap_kind": kind, "reason": "已生成过（%s），请勿重复生成" % exist["ap_no"]})
                continue

            cur.execute("SELECT COUNT(*) AS c FROM payable WHERE ap_no LIKE %s", ("AP" + today_str + "%",))
            seq = cur.fetchone()["c"] + 1
            ap_no = "AP" + today_str + "%03d" % seq
            remark = "按订单 %s 标准成本估算生成（%s · %s：%g × %.2f），请财务复核" % (
                order_no, kind, note, order_num, unit_cost)
            cur.execute(
                """INSERT INTO payable (ap_no, sup_id, source_no, order_id, ap_kind, ap_amount, paid_amount,
                   ap_date, due_date, pay_status, remark) VALUES (%s, %s, %s, %s, %s, %s, 0, %s, %s, '未付款', %s)""",
                (ap_no, sup_id, order_no, order_id, kind, amount, ap_date, due_date, remark)
            )
            generated.append({"ap_id": cur.lastrowid, "ap_no": ap_no, "ap_kind": kind,
                              "category": note, "sup_id": sup_id, "sup_name": sup["sup_name"],
                              "ap_amount": amount})

        conn.commit()
        cur.close(); conn.close()
        return jsonify({"code": 200, "msg": "已生成 %d 笔应付，跳过 %d 项" % (len(generated), len(skipped)),
                        "data": {"order_id": order_id, "order_no": order_no,
                                 "generated": generated, "skipped": skipped}})
    except Exception as e:
        conn.rollback(); cur.close(); conn.close()
        return jsonify({"code": 500, "msg": "服务器错误：" + str(e), "data": None})


# 登记付款（写流水 + 自动回写应付状态）
@app.route("/api/payable/pay", methods=["POST"])
@require_role("FINANCE")
def payable_pay():
    body = request.get_json(silent=True) or {}
    ap_id = body.get("ap_id")
    pay_money = body.get("pay_money")
    pay_date = body.get("pay_date")
    remark = (body.get("remark") or "").strip()

    if not ap_id:
        return jsonify({"code": 400, "msg": "缺少 ap_id", "data": None})
    if pay_money is None or float(pay_money) <= 0:
        return jsonify({"code": 400, "msg": "付款金额必须大于0", "data": None})
    if not pay_date:
        pay_date = datetime.date.today().strftime("%Y-%m-%d")

    conn = get_db_conn()
    cur = conn.cursor(pymysql.cursors.DictCursor)

    try:
        cur.execute("SELECT * FROM payable WHERE ap_id = %s FOR UPDATE", (ap_id,))
        ap = cur.fetchone()
        if not ap:
            return jsonify({"code": 404, "msg": "应付单不存在", "data": None})
        if ap["pay_status"] == "已付款":
            return jsonify({"code": 400, "msg": "该应付单已付清，无需重复付款", "data": None})

        # 本次付款不能超过未付余额
        unpaid = float(ap["ap_amount"]) - float(ap["paid_amount"])
        if float(pay_money) > unpaid + 0.001:
            return jsonify({"code": 400, "msg": "付款金额不能超过未付余额 %.2f" % unpaid, "data": None})

        # 写付款流水
        cur.execute(
            "INSERT INTO pay_record (ap_id, pay_money, pay_date, remark) VALUES (%s, %s, %s, %s)",
            (ap_id, pay_money, pay_date, remark)
        )

        # 重新汇总已付金额并更新状态
        cur.execute("SELECT IFNULL(SUM(pay_money),0) AS paid FROM pay_record WHERE ap_id = %s", (ap_id,))
        paid = float(cur.fetchone()["paid"])
        ap_amount = float(ap["ap_amount"])
        if paid >= ap_amount - 0.001:
            new_status = "已付款"
        elif paid > 0:
            new_status = "部分付款"
        else:
            new_status = "未付款"

        cur.execute(
            "UPDATE payable SET paid_amount = %s, pay_status = %s WHERE ap_id = %s",
            (paid, new_status, ap_id)
        )
        conn.commit()

        cur.close()
        conn.close()
        return jsonify({
            "code": 200,
            "msg": "付款登记成功",
            "data": {"ap_id": ap_id, "paid_amount": paid, "pay_status": new_status}
        })

    except Exception as e:
        conn.rollback()
        cur.close()
        conn.close()
        return jsonify({"code": 500, "msg": "服务器错误：" + str(e), "data": None})


# 删除付款记录（自动回滚应付状态）
@app.route("/api/payable/pay_delete", methods=["POST"])
@require_role("FINANCE")
def payable_pay_delete():
    body = request.get_json(silent=True) or {}
    rec_id = body.get("rec_id")
    if not rec_id:
        return jsonify({"code": 400, "msg": "缺少 rec_id", "data": None})

    conn = get_db_conn()
    cur = conn.cursor(pymysql.cursors.DictCursor)

    try:
        cur.execute("SELECT ap_id FROM pay_record WHERE rec_id = %s", (rec_id,))
        rec = cur.fetchone()
        if not rec:
            return jsonify({"code": 404, "msg": "付款记录不存在", "data": None})
        ap_id = rec["ap_id"]

        cur.execute("DELETE FROM pay_record WHERE rec_id = %s", (rec_id,))

        # 重算已付与状态
        cur.execute("SELECT IFNULL(SUM(pay_money),0) AS paid FROM pay_record WHERE ap_id = %s", (ap_id,))
        paid = float(cur.fetchone()["paid"])
        cur.execute("SELECT ap_amount FROM payable WHERE ap_id = %s", (ap_id,))
        ap_amount = float(cur.fetchone()["ap_amount"])
        if paid >= ap_amount - 0.001:
            new_status = "已付款"
        elif paid > 0:
            new_status = "部分付款"
        else:
            new_status = "未付款"
        cur.execute("UPDATE payable SET paid_amount = %s, pay_status = %s WHERE ap_id = %s", (paid, new_status, ap_id))
        conn.commit()

        cur.close()
        conn.close()
        return jsonify({"code": 200, "msg": "付款记录已删除，应付状态已回滚", "data": None})

    except Exception as e:
        conn.rollback()
        cur.close()
        conn.close()
        return jsonify({"code": 500, "msg": "服务器错误：" + str(e), "data": None})


# 应付汇总（总额/已付/未付/逾期应付）
@app.route("/api/payable/summary", methods=["GET"])
@require_role("FINANCE", "MANAGER")
def payable_summary():
    conn = get_db_conn()
    cur = conn.cursor(pymysql.cursors.DictCursor)

    cur.execute(
        "SELECT IFNULL(SUM(ap_amount),0) AS total_amount, "
        "IFNULL(SUM(paid_amount),0) AS paid_amount, "
        "IFNULL(SUM(ap_amount - paid_amount),0) AS unpaid_amount, "
        "IFNULL(SUM(CASE WHEN due_date < CURDATE() AND pay_status IN ('未付款','部分付款') THEN ap_amount - paid_amount ELSE 0 END),0) AS overdue_amount "
        "FROM payable"
    )
    row = cur.fetchone()

    cur.execute(
        "SELECT pay_status, COUNT(*) AS cnt, IFNULL(SUM(ap_amount - paid_amount),0) AS unpaid "
        "FROM payable GROUP BY pay_status"
    )
    status_dist = cur.fetchall()

    cur.close()
    conn.close()

    return jsonify({
        "code": 200,
        "msg": "success",
        "data": {
            "total_amount": float(row["total_amount"]),
            "paid_amount": float(row["paid_amount"]),
            "unpaid_amount": float(row["unpaid_amount"]),
            "overdue_amount": float(row["overdue_amount"]),
            "status_distribution": status_dist
        }
    })


# ========== 经营统计看板接口 ==========

def _month_range(month_str):
    """把 'YYYY-MM' 解析成 [start, next_month_start)，用于按月过滤（避免 DATE_FORMAT 与参数化冲突）"""
    try:
        y, m = int(str(month_str)[:4]), int(str(month_str)[5:7])
        if not (1 <= m <= 12):
            return None, None
    except (TypeError, ValueError):
        return None, None
    start = datetime.date(y, m, 1)
    end = datetime.date(y + (1 if m == 12 else 0), 1 if m == 12 else m + 1, 1)
    return start, end


# 1. 顶部核心指标概览（可选 month=YYYY-MM，只看当月；不传为全历史）
@app.route("/api/dashboard/overview", methods=["GET"])
@require_role("FINANCE", "MANAGER")
def dashboard_overview():
    month = (request.args.get("month") or "").strip()
    start, end = _month_range(month) if month else (None, None)

    conn = get_db_conn()
    cur = conn.cursor(pymysql.cursors.DictCursor)

    # 订单总数、销售总额（排除已取消）
    order_where = "WHERE order_status != '已取消'"
    order_params = []
    if start:
        order_where += " AND order_date >= %s AND order_date < %s"
        order_params += [start, end]
    cur.execute(
        f"SELECT COUNT(*) AS order_count, COALESCE(SUM(order_amount),0) AS total_sales "
        f"FROM sale_order {order_where}",
        order_params
    )
    order_stat = cur.fetchone()

    # 已回款总额（按月时按回款日期所在月）
    if start:
        cur.execute(
            "SELECT COALESCE(SUM(rec_money),0) AS total_received FROM receive_record "
            "WHERE rec_date >= %s AND rec_date < %s",
            (start, end)
        )
    else:
        cur.execute("SELECT COALESCE(SUM(rec_money),0) AS total_received FROM receive_record")
    rec_stat = cur.fetchone()

    # 应收 = 销售总额 - 已回款（按月时为「本月销售 - 本月回款」的当月净应收）
    total_sales = float(order_stat["total_sales"])
    total_received = float(rec_stat["total_received"])
    total_receivable = round(total_sales - total_received, 2)

    # 报价单数量
    if start:
        cur.execute(
            "SELECT COUNT(*) AS quo_count FROM quotation WHERE quo_date >= %s AND quo_date < %s",
            (start, end)
        )
    else:
        cur.execute("SELECT COUNT(*) AS quo_count FROM quotation")
    quo_count = cur.fetchone()["quo_count"]

    # 亏损款式数（成本明细里，售价需前端/报价关联；这里按成本>参考价判断，参考价取报价均价）
    if start:
        cur.execute(
            """
            SELECT COUNT(DISTINCT o.style_id) AS loss_count
            FROM sale_order o
            LEFT JOIN cost_detail c ON o.style_id = c.style_id
            WHERE o.order_status != '已取消'
              AND o.order_date >= %s AND o.order_date < %s
              AND o.order_price < COALESCE(o.unit_cost, c.total_cost)
            """,
            (start, end)
        )
    else:
        cur.execute("""
            SELECT COUNT(*) AS loss_count
            FROM cost_detail c
            JOIN bag_style s ON c.style_id = s.style_id
            WHERE c.total_cost > (
                SELECT COALESCE(AVG(q.quote_price), 0) FROM quotation q WHERE q.style_id = c.style_id
            )
            AND EXISTS (SELECT 1 FROM quotation q WHERE q.style_id = c.style_id)
        """)
    loss_count = cur.fetchone()["loss_count"]

    # 各付款状态订单数（排除已取消）
    cur.execute(
        f"SELECT pay_status, COUNT(*) AS cnt FROM sale_order {order_where} GROUP BY pay_status",
        order_params
    )
    status_rows = cur.fetchall()
    status_map = {r["pay_status"]: r["cnt"] for r in status_rows}

    cur.close()
    conn.close()

    return jsonify({
        "code": 200,
        "msg": "success",
        "data": {
            "month": month or None,
            "order_count": order_stat["order_count"],
            "total_sales": round(total_sales, 2),
            "total_received": round(total_received, 2),
            "total_receivable": total_receivable,
            "quo_count": quo_count,
            "loss_style_count": loss_count,
            "pay_status": {
                "未收款": status_map.get("未收款", 0),
                "部分收款": status_map.get("部分收款", 0),
                "已收款": status_map.get("已收款", 0)
            }
        }
    })



# 2. 近6个月销售与回款趋势
@app.route("/api/dashboard/monthly_sales", methods=["GET"])
@require_role("SALES", "FINANCE", "MANAGER")
def dashboard_monthly_sales():
    conn = get_db_conn()
    cur = conn.cursor(pymysql.cursors.DictCursor)

    # 业务员只看本人订单（订单创建人=本人）的销售额与回款；财务/管理者看全公司
    # 注意：SQL 里含 DATE_FORMAT 的 %Y/%m，必须无参数执行，因此把会话里的 user_id（整数）直接内联
    is_sales = request.current_user["role_code"] == "SALES"
    uid = int(request.current_user["user_id"])
    order_cond = " AND o.created_by = %d" % uid if is_sales else ""

    # 销售额按订单日期月份汇总（排除已取消）
    cur.execute("""
        SELECT DATE_FORMAT(o.order_date, '%Y-%m') AS month,
               COALESCE(SUM(o.order_amount), 0) AS sales
        FROM sale_order o
        WHERE o.order_status != '已取消'""" + order_cond + """
        GROUP BY DATE_FORMAT(o.order_date, '%Y-%m')
        ORDER BY month
    """)
    sales_rows = cur.fetchall()

    # 回款按回款日期月份汇总（业务员按本人订单口径）
    cur.execute("""
        SELECT DATE_FORMAT(r.rec_date, '%Y-%m') AS month,
               COALESCE(SUM(r.rec_money), 0) AS received
        FROM receive_record r
        JOIN sale_order o ON r.order_id = o.order_id
        WHERE 1=1""" + order_cond + """
        GROUP BY DATE_FORMAT(r.rec_date, '%Y-%m')
        ORDER BY month
    """)
    rec_rows = cur.fetchall()

    cur.close()
    conn.close()

    # 合并月份
    month_map = {}
    for r in sales_rows:
        month_map.setdefault(r["month"], {})["sales"] = round(float(r["sales"]), 2)
    for r in rec_rows:
        month_map.setdefault(r["month"], {})["received"] = round(float(r["received"]), 2)

    months = sorted(month_map.keys())
    data = [
        {
            "month": m,
            "sales": month_map[m].get("sales", 0),
            "received": month_map[m].get("received", 0)
        }
        for m in months
    ]
    return jsonify({"code": 200, "msg": "success", "data": data})

# 3. 客户销售额排行（Top 10）
@app.route("/api/dashboard/customer_rank", methods=["GET"])
@require_role("SALES", "FINANCE", "MANAGER")
def dashboard_customer_rank():
    conn = get_db_conn()
    cur = conn.cursor(pymysql.cursors.DictCursor)
    # 业务员只看本人、且只看当月订单对应的客户排行；财务/管理者默认全历史，传 month=YYYY-MM 时看当月
    is_sales = request.current_user["role_code"] == "SALES"
    month = (request.args.get("month") or "").strip()
    start, end = _month_range(month) if month else (None, None)
    join_cond = " AND o.order_status != '已取消'"
    if is_sales:
        join_cond += " AND o.created_by = %d" % int(request.current_user["user_id"])
    if start:
        # start/end 来自 _month_range 解析出的 date 对象，格式化后内联无注入风险
        join_cond += " AND o.order_date >= '%s' AND o.order_date < '%s'" % (start.isoformat(), end.isoformat())
    if is_sales and not start:
        join_cond += " AND DATE_FORMAT(o.order_date, '%Y-%m') = DATE_FORMAT(CURDATE(), '%Y-%m')"
    cur.execute("""
        SELECT c.cus_id, c.cus_name,
               COUNT(o.order_id) AS order_count,
               COALESCE(SUM(o.order_amount), 0) AS total_amount
        FROM customer c
        LEFT JOIN sale_order o
               ON c.cus_id = o.cus_id""" + join_cond + """
        GROUP BY c.cus_id, c.cus_name
        HAVING total_amount > 0
        ORDER BY total_amount DESC
        LIMIT 10
    """)
    rows = cur.fetchall()
    cur.close()
    conn.close()
    for r in rows:
        r["total_amount"] = round(float(r["total_amount"]), 2)
    return jsonify({"code": 200, "msg": "success", "data": rows})


# 3.1 业务员销售额排行（Top 10，按订单创建人聚合，仅返回业务员维度，不含客户明细）
@app.route("/api/dashboard/salesman_rank", methods=["GET"])
@require_role("SALES", "FINANCE", "MANAGER")
def dashboard_salesman_rank():
    conn = get_db_conn()
    cur = conn.cursor(pymysql.cursors.DictCursor)
    # 业务员只看本人当月排名（不暴露他人业绩）；财务/管理者看全部，传 month=YYYY-MM 时只看当月
    is_sales = request.current_user["role_code"] == "SALES"
    own_cond = " AND o.created_by = %d" % int(request.current_user["user_id"]) if is_sales else ""
    month = (request.args.get("month") or "").strip()
    start, end = _month_range(month) if month else (None, None)
    if start:
        # start/end 来自 _month_range 解析出的 date 对象，格式化后内联无注入风险
        month_cond = " AND o.order_date >= '%s' AND o.order_date < '%s'" % (start.isoformat(), end.isoformat())
    elif is_sales:
        month_cond = " AND DATE_FORMAT(o.order_date, '%Y-%m') = DATE_FORMAT(CURDATE(), '%Y-%m')"
    else:
        month_cond = ""
    cur.execute("""
        SELECT u.user_id AS salesman_id,
               COALESCE(NULLIF(u.real_name, ''), u.username) AS salesman_name,
               u.username AS salesman_username,
               COUNT(o.order_id) AS order_count,
               COALESCE(SUM(o.order_amount), 0) AS total_amount
        FROM sale_order o
        LEFT JOIN sys_user u ON u.user_id = o.created_by
        WHERE o.order_status != '已取消'
          AND o.created_by IS NOT NULL""" + own_cond + month_cond + """
        GROUP BY o.created_by, u.user_id, u.real_name, u.username
        HAVING total_amount > 0
        ORDER BY total_amount DESC
        LIMIT 10
    """)
    rows = cur.fetchall()
    cur.close()
    conn.close()
    for r in rows:
        r["total_amount"] = round(float(r["total_amount"]), 2)
    return jsonify({"code": 200, "msg": "success", "data": rows})


# 4. 款式成本与毛利（用于柱状图，取有报价的款式；可选 month=YYYY-MM，只看当月成交订单涉及的款式）
@app.route("/api/dashboard/style_profit", methods=["GET"])
@require_role("FINANCE", "MANAGER")
def dashboard_style_profit():
    month = (request.args.get("month") or "").strip()
    start, end = _month_range(month) if month else (None, None)

    conn = get_db_conn()
    cur = conn.cursor(pymysql.cursors.DictCursor)
    if start:
        # 当月口径：按当月订单的实际成交均价 vs 订单成本快照（加权单位成本）
        cur.execute("""
            SELECT s.style_code, s.style_name,
                   ROUND(SUM(o.order_num * COALESCE(o.unit_cost, c.total_cost))
                         / NULLIF(SUM(o.order_num), 0), 2) AS total_cost,
                   ROUND(SUM(o.order_amount) / NULLIF(SUM(o.order_num), 0), 2) AS avg_price
            FROM sale_order o
            JOIN bag_style s ON o.style_id = s.style_id
            LEFT JOIN cost_detail c ON o.style_id = c.style_id
            WHERE o.order_status != '已取消'
              AND o.order_date >= %s AND o.order_date < %s
            GROUP BY s.style_id, s.style_code, s.style_name
            ORDER BY s.style_id
        """, (start, end))
    else:
        cur.execute("""
            SELECT s.style_code, s.style_name,
                   c.total_cost,
                   (SELECT COALESCE(AVG(q.quote_price), 0) FROM quotation q WHERE q.style_id = s.style_id) AS avg_price
            FROM bag_style s
            LEFT JOIN cost_detail c ON s.style_id = c.style_id
            WHERE EXISTS (SELECT 1 FROM quotation q WHERE q.style_id = s.style_id)
            ORDER BY s.style_id
        """)
    rows = cur.fetchall()
    cur.close()
    conn.close()

    data = []
    for r in rows:
        cost = float(r["total_cost"] or 0)
        price = float(r["avg_price"] or 0)
        profit = round(price - cost, 2)
        margin = round(profit / price * 100, 2) if price > 0 else 0.0
        data.append({
            "style_code": r["style_code"],
            "style_name": r["style_name"],
            "total_cost": round(cost, 2),
            "avg_price": round(price, 2),
            "gross_profit": profit,
            "gross_margin": margin,
            "is_loss": profit < 0
        })
    return jsonify({"code": 200, "msg": "success", "data": data})


# 5. 订单付款状态分布（饼图；可选 month=YYYY-MM，只看当月订单）
@app.route("/api/dashboard/order_status", methods=["GET"])
@require_role("FINANCE", "MANAGER")
def dashboard_order_status():
    month = (request.args.get("month") or "").strip()
    start, end = _month_range(month) if month else (None, None)

    conn = get_db_conn()
    cur = conn.cursor(pymysql.cursors.DictCursor)
    where = "WHERE order_status != '已取消'"
    params = []
    if start:
        where += " AND order_date >= %s AND order_date < %s"
        params += [start, end]
    cur.execute(
        f"SELECT pay_status AS name, COUNT(*) AS value FROM sale_order {where} GROUP BY pay_status",
        params
    )
    rows = cur.fetchall()
    cur.close()
    conn.close()
    return jsonify({"code": 200, "msg": "success", "data": rows})


# 6. 月度利润趋势（FINANCE/MANAGER）
# 口径说明（与 monthly_sales / style_profit / 前端 orderDataset 保持一致）：
#   收入 sales   = sale_order.order_amount 按 order_date 所在月份汇总，排除「已取消」订单；
#   成本 cost    = 订单数量 order_num × 订单成本快照 sale_order.unit_cost
#                  （快照在下单时由报价带入；历史数据迁移时已回填，无快照时回落到 cost_detail.total_cost）；
#                  未维护成本的款式按 0 计；
#   毛利 gross_profit = sales - cost；gross_margin = gross_profit / sales × 100（sales 为 0 时记 0）。
#   注意：成本按「下单时点快照」口径，成本调整只影响之后新报价的新订单，历史订单毛利不变。
@app.route("/api/dashboard/profit_trend", methods=["GET"])
@require_role("FINANCE", "MANAGER")
def dashboard_profit_trend():
    conn = get_db_conn()
    cur = conn.cursor(pymysql.cursors.DictCursor)

    # 收入：按订单月份汇总（排除已取消），与 /api/dashboard/monthly_sales 的销售额口径一致
    cur.execute("""
        SELECT DATE_FORMAT(o.order_date, '%Y-%m') AS month,
               COALESCE(SUM(o.order_amount), 0) AS sales
        FROM sale_order o
        WHERE o.order_status != '已取消'
        GROUP BY DATE_FORMAT(o.order_date, '%Y-%m')
    """)
    sales_rows = cur.fetchall()

    # 成本：订单数量 × 订单成本快照（无快照时回落到当前标准成本；均无则贡献 0）
    cur.execute("""
        SELECT DATE_FORMAT(o.order_date, '%Y-%m') AS month,
               COALESCE(SUM(o.order_num * COALESCE(o.unit_cost, c.total_cost)), 0) AS cost
        FROM sale_order o
        LEFT JOIN cost_detail c ON o.style_id = c.style_id
        WHERE o.order_status != '已取消'
        GROUP BY DATE_FORMAT(o.order_date, '%Y-%m')
    """)
    cost_rows = cur.fetchall()

    cur.close()
    conn.close()

    month_map = {}
    for r in sales_rows:
        month_map.setdefault(r["month"], {})["sales"] = round(float(r["sales"] or 0), 2)
    for r in cost_rows:
        month_map.setdefault(r["month"], {})["cost"] = round(float(r["cost"] or 0), 2)

    data = []
    for m in sorted(month_map.keys()):
        sales = month_map[m].get("sales", 0.0)
        cost = month_map[m].get("cost", 0.0)
        gross = round(sales - cost, 2)
        margin = round(gross / sales * 100, 2) if sales > 0 else 0.0
        data.append({
            "month": m,
            "sales": sales,
            "cost": cost,
            "gross_profit": gross,
            "gross_margin": margin
        })
    return jsonify({"code": 200, "msg": "success", "data": data})


# ========== 款式管理 CRUD ==========

# 新增款式
@app.route("/api/style/add", methods=["POST"])
@require_role("FINANCE", "MANAGER")   # 款式档案由财务/技术维护，管理者可代管；管理员与业务只读
def style_add():
    body = request.get_json(silent=True) or {}
    style_code = body.get("style_code", "").strip()
    style_name = body.get("style_name", "").strip()
    if not style_code or not style_name:
        return jsonify({"code": 400, "msg": "款式编码和名称不能为空", "data": None})

    # 新增款式默认下架：成本未维护完、未经审核前不进入正常报价流程，由上架操作放行
    is_on_sale = 1 if str(body.get("is_on_sale")) in ("1", "true", "True") else 0

    conn = get_db_conn()
    cur = conn.cursor(pymysql.cursors.DictCursor)
    try:
        cur.execute(
            """INSERT INTO bag_style (style_code, style_name, material_type, spec, unit, remark, is_on_sale)
               VALUES (%s, %s, %s, %s, %s, %s, %s)""",
            (style_code, style_name, body.get("material_type"), body.get("spec"),
             body.get("unit", "件"), body.get("remark"), is_on_sale)
        )
        conn.commit()
        new_id = cur.lastrowid
    except pymysql.err.IntegrityError:
        conn.rollback()
        cur.close(); conn.close()
        return jsonify({"code": 400, "msg": "款式编码已存在", "data": None})
    cur.close(); conn.close()
    return jsonify({"code": 200, "msg": "款式新增成功", "data": {"style_id": new_id}})


# 编辑款式
@app.route("/api/style/update", methods=["POST"])
@require_role("FINANCE", "MANAGER")
def style_update():
    body = request.get_json(silent=True) or {}
    style_id = body.get("style_id")
    if not style_id:
        return jsonify({"code": 400, "msg": "缺少 style_id", "data": None})

    conn = get_db_conn()
    cur = conn.cursor(pymysql.cursors.DictCursor)
    cur.execute("SELECT * FROM bag_style WHERE style_id = %s", (style_id,))
    old = cur.fetchone()
    if not old:
        cur.close(); conn.close()
        return jsonify({"code": 404, "msg": "款式不存在", "data": None})

    # 未传的字段沿用原值，避免局部提交把编码/名称冲成空
    def pick(key, default=None):
        v = body.get(key)
        return old.get(key) if v is None else v

    try:
        cur.execute(
            """UPDATE bag_style SET style_code=%s, style_name=%s, material_type=%s,
               spec=%s, unit=%s, remark=%s, is_on_sale=%s WHERE style_id=%s""",
            (pick("style_code"), pick("style_name"), pick("material_type"),
             pick("spec"), pick("unit"), pick("remark"),
             pick("is_on_sale", 1), style_id)
        )
        conn.commit()
    except pymysql.err.IntegrityError:
        conn.rollback()
        cur.close(); conn.close()
        return jsonify({"code": 400, "msg": "款式编码重复", "data": None})
    cur.close(); conn.close()
    return jsonify({"code": 200, "msg": "款式更新成功", "data": None})


# 删除款式（有关联成本/报价/订单时禁止删除）
@app.route("/api/style/delete", methods=["POST"])
@require_role("FINANCE", "MANAGER")
def style_delete():
    body = request.get_json(silent=True) or {}
    style_id = body.get("style_id")
    if not style_id:
        return jsonify({"code": 400, "msg": "缺少 style_id", "data": None})

    conn = get_db_conn()
    cur = conn.cursor(pymysql.cursors.DictCursor)
    cur.execute("SELECT style_id FROM bag_style WHERE style_id = %s", (style_id,))
    if not cur.fetchone():
        cur.close(); conn.close()
        return jsonify({"code": 404, "msg": "款式不存在", "data": None})
    for table in ["cost_detail", "quotation", "sale_order"]:
        cur.execute(f"SELECT COUNT(*) AS cnt FROM {table} WHERE style_id = %s", (style_id,))
        if cur.fetchone()["cnt"] > 0:
            cur.close(); conn.close()
            return jsonify({"code": 400, "msg": f"该款式已被{table}引用，不能删除", "data": None})
    cur.execute("DELETE FROM bag_style WHERE style_id = %s", (style_id,))
    conn.commit()
    cur.close(); conn.close()
    return jsonify({"code": 200, "msg": "款式删除成功", "data": None})


# 款式上下架（下架款式不再参与新的报价选款；历史报价/订单不受影响）
@app.route("/api/style/status", methods=["POST"])
@require_role("FINANCE", "MANAGER")
def style_status():
    body = request.get_json(silent=True) or {}
    style_id = body.get("style_id")
    if not style_id:
        return jsonify({"code": 400, "msg": "缺少 style_id", "data": None})
    # 1 上架 / 0 下架，缺省视为下架
    is_on_sale = 1 if str(body.get("is_on_sale")) in ("1", "true", "True") else 0

    conn = get_db_conn()
    cur = conn.cursor(pymysql.cursors.DictCursor)
    cur.execute("SELECT style_code, is_on_sale FROM bag_style WHERE style_id = %s", (style_id,))
    row = cur.fetchone()
    if not row:
        cur.close(); conn.close()
        return jsonify({"code": 404, "msg": "款式不存在", "data": None})
    cur.execute("UPDATE bag_style SET is_on_sale = %s WHERE style_id = %s", (is_on_sale, style_id))
    conn.commit()
    cur.close(); conn.close()
    return jsonify({"code": 200,
                    "msg": "款式已上架" if is_on_sale else "款式已下架",
                    "data": {"style_id": style_id, "is_on_sale": is_on_sale}})


# ========== 客户管理 CRUD ==========

@app.route("/api/customer/add", methods=["POST"])
@require_role("SALES")   # 客户档案只由业务员创建并归属本人
def customer_add():
    body = request.get_json(silent=True) or {}
    cus_code = (body.get("cus_code") or "").strip()
    cus_name = (body.get("cus_name") or "").strip()
    created_by = request.current_user["user_id"]

    if not cus_name:
        return jsonify({"code": 400, "msg": "客户名称不能为空", "data": None})

    conn = get_db_conn()
    cur = conn.cursor(pymysql.cursors.DictCursor)
    auto_code = not cus_code
    new_id = None
    try:
        if auto_code:
            # 未填编码时自动生成 CUS-XXX：取现有 CUS 前缀编码与最大主键，跳过已占用号
            cur.execute("SELECT cus_code FROM customer WHERE cus_code LIKE 'CUS%'")
            used = {r["cus_code"] for r in cur.fetchall()}
            cur.execute("SELECT COALESCE(MAX(cus_id), 0) AS m FROM customer")
            seq = int(cur.fetchone()["m"]) + 1
            while ("CUS-%03d" % seq) in used:
                seq += 1
            cus_code = "CUS-%03d" % seq

        for _attempt in range(5):
            try:
                cur.execute(
                    """INSERT INTO customer (cus_code, cus_name, contact, phone, address, credit_days, status, created_by)
                       VALUES (%s, %s, %s, %s, %s, %s, %s, %s)""",
                    (cus_code, cus_name, body.get("contact"), body.get("phone"), body.get("address"),
                     body.get("credit_days", 30), body.get("status", 1), created_by)
                )
                conn.commit()
                new_id = cur.lastrowid
                break
            except pymysql.err.IntegrityError:
                conn.rollback()
                if not auto_code:
                    return jsonify({"code": 400, "msg": "客户编码已存在", "data": None})
                # 自动编码并发撞号：顺延序号重试
                seq += 1
                cus_code = "CUS-%03d" % seq
        else:
            return jsonify({"code": 500, "msg": "客户编码生成失败，请稍后重试", "data": None})
    finally:
        cur.close()
        conn.close()

    return jsonify({"code": 200, "msg": "客户新增成功",
                    "data": {"cus_id": new_id, "cus_code": cus_code, "cus_name": cus_name}})

@app.route("/api/customer/update", methods=["POST"])
@require_role("SALES")
def customer_update():

    body = request.get_json(silent=True) or {}
    cus_id = body.get("cus_id")
    if not cus_id:
        return jsonify({"code": 400, "msg": "缺少 cus_id", "data": None})

    conn = get_db_conn()
    cur = conn.cursor(pymysql.cursors.DictCursor)
    # 客户档案归业务员本人维护：只能改自己创建的客户
    cur.execute("SELECT created_by FROM customer WHERE cus_id=%s", (cus_id,))
    own = cur.fetchone()
    if not own:
        cur.close(); conn.close()
        return jsonify({"code": 404, "msg": "客户不存在", "data": None})
    if int(own["created_by"] or 0) != int(request.current_user["user_id"]):
        cur.close(); conn.close()
        return jsonify({"code": 403, "msg": "只能修改本人创建的客户档案", "data": None})
    try:
        cus_code = (body.get("cus_code") or "").strip()
        if not cus_code:
            # 编码留空时保留原编码，避免被清空
            cur.execute("SELECT cus_code FROM customer WHERE cus_id=%s", (cus_id,))
            old = cur.fetchone()
            if not old:
                cur.close(); conn.close()
                return jsonify({"code": 404, "msg": "客户不存在", "data": None})
            cus_code = old["cus_code"]
        cur.execute(
            """UPDATE customer SET cus_code=%s, cus_name=%s, contact=%s, phone=%s,
               address=%s, credit_days=%s, status=%s WHERE cus_id=%s""",
            (cus_code, body.get("cus_name"), body.get("contact"), body.get("phone"),
             body.get("address"), body.get("credit_days", 30), body.get("status", 1), cus_id)
        )
        conn.commit()
    except pymysql.err.IntegrityError:
        conn.rollback()
        cur.close(); conn.close()
        return jsonify({"code": 400, "msg": "客户编码重复", "data": None})
    cur.close(); conn.close()
    return jsonify({"code": 200, "msg": "客户更新成功", "data": None})


@app.route("/api/customer/delete", methods=["POST"])
@require_role("SALES")
def customer_delete():
    body = request.get_json(silent=True) or {}
    cus_id = body.get("cus_id")
    if not cus_id:
        return jsonify({"code": 400, "msg": "缺少 cus_id", "data": None})

    conn = get_db_conn()
    cur = conn.cursor(pymysql.cursors.DictCursor)
    cur.execute("SELECT cus_id, created_by FROM customer WHERE cus_id = %s", (cus_id,))
    cus = cur.fetchone()
    if not cus:
        cur.close(); conn.close()
        return jsonify({"code": 404, "msg": "客户不存在", "data": None})
    if int(cus["created_by"] or 0) != int(request.current_user["user_id"]):
        cur.close(); conn.close()
        return jsonify({"code": 403, "msg": "只能删除本人创建的客户档案", "data": None})
    for table in ["quotation", "sale_order"]:
        cur.execute(f"SELECT COUNT(*) AS cnt FROM {table} WHERE cus_id = %s", (cus_id,))
        if cur.fetchone()["cnt"] > 0:
            cur.close(); conn.close()
            return jsonify({"code": 400, "msg": f"该客户已有{table}记录，不能删除", "data": None})
    cur.execute("DELETE FROM customer WHERE cus_id = %s", (cus_id,))
    conn.commit()
    cur.close(); conn.close()
    return jsonify({"code": 200, "msg": "客户删除成功", "data": None})


# ========== 供应商管理 CRUD ==========

@app.route("/api/supplier/add", methods=["POST"])
@require_role("FINANCE")                       # 供应商维护归财务
def supplier_add():
    body = request.get_json(silent=True) or {}
    sup_code = body.get("sup_code", "").strip()
    sup_name = body.get("sup_name", "").strip()
    if not sup_code or not sup_name:
        return jsonify({"code": 400, "msg": "供应商编码和名称不能为空", "data": None})

    conn = get_db_conn()
    cur = conn.cursor(pymysql.cursors.DictCursor)
    try:
        cur.execute(
            """INSERT INTO supplier (sup_code, sup_name, contact, phone, address, settle_type, sup_type, material_category, status)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)""",
            (sup_code, sup_name, body.get("contact"), body.get("phone"), body.get("address"),
             body.get("settle_type"), body.get("sup_type") or "综合",
             body.get("material_category") or None, body.get("status", 1))
        )
        conn.commit()
        new_id = cur.lastrowid
    except pymysql.err.IntegrityError:
        conn.rollback()
        cur.close(); conn.close()
        return jsonify({"code": 400, "msg": "供应商编码已存在", "data": None})
    cur.close(); conn.close()
    return jsonify({"code": 200, "msg": "供应商新增成功", "data": {"sup_id": new_id}})


@app.route("/api/supplier/update", methods=["POST"])
@require_role("FINANCE")
def supplier_update():
    body = request.get_json(silent=True) or {}
    sup_id = body.get("sup_id")
    if not sup_id:
        return jsonify({"code": 400, "msg": "缺少 sup_id", "data": None})

    conn = get_db_conn()
    cur = conn.cursor(pymysql.cursors.DictCursor)
    try:
        cur.execute(
            """UPDATE supplier SET sup_code=%s, sup_name=%s, contact=%s, phone=%s,
               address=%s, settle_type=%s, sup_type=%s, material_category=%s, status=%s WHERE sup_id=%s""",
            (body.get("sup_code"), body.get("sup_name"), body.get("contact"), body.get("phone"),
             body.get("address"), body.get("settle_type"), body.get("sup_type") or "综合",
             body.get("material_category") or None, body.get("status", 1), sup_id)
        )
        conn.commit()
    except pymysql.err.IntegrityError:
        conn.rollback()
        cur.close(); conn.close()
        return jsonify({"code": 400, "msg": "供应商编码重复", "data": None})
    cur.close(); conn.close()
    return jsonify({"code": 200, "msg": "供应商更新成功", "data": None})


@app.route("/api/supplier/delete", methods=["POST"])
@require_role("FINANCE")
def supplier_delete():
    body = request.get_json(silent=True) or {}
    sup_id = body.get("sup_id")
    if not sup_id:
        return jsonify({"code": 400, "msg": "缺少 sup_id", "data": None})

    conn = get_db_conn()
    cur = conn.cursor(pymysql.cursors.DictCursor)
    # 存在性校验
    cur.execute("SELECT sup_id FROM supplier WHERE sup_id = %s", (sup_id,))
    if not cur.fetchone():
        cur.close(); conn.close()
        return jsonify({"code": 404, "msg": "供应商不存在", "data": None})
    # 被应付单引用时禁止删除
    cur.execute("SELECT COUNT(*) AS cnt FROM payable WHERE sup_id = %s", (sup_id,))
    if cur.fetchone()["cnt"] > 0:
        cur.close(); conn.close()
        return jsonify({"code": 400, "msg": "该供应商已被应付单引用，不能删除", "data": None})
    cur.execute("DELETE FROM supplier WHERE sup_id = %s", (sup_id,))
    conn.commit()
    cur.close(); conn.close()
    return jsonify({"code": 200, "msg": "供应商删除成功", "data": None})

# ========== 成本明细管理 CRUD ==========

# 新增成本明细（自动计算总成本）
@app.route("/api/cost/add", methods=["POST"])
@require_role("FINANCE")
def cost_add():
    body = request.get_json(silent=True) or {}
    style_id = body.get("style_id")
    if not style_id:
        return jsonify({"code": 400, "msg": "缺少 style_id", "data": None})

    try:
        material = float(body.get("material_cost", 0) or 0)
        labor = float(body.get("labor_cost", 0) or 0)
        outsource = float(body.get("outsource_cost", 0) or 0)
        overhead = float(body.get("other_cost", 0) or 0)  # 制造费用存 other_cost
    except (TypeError, ValueError):
        return jsonify({"code": 400, "msg": "成本金额格式错误", "data": None})
    if min(material, labor, outsource, overhead) < 0:
        return jsonify({"code": 400, "msg": "成本各项金额不能为负数", "data": None})
    total_cost = round(material + labor + outsource + overhead, 2)

    conn = get_db_conn()
    cur = conn.cursor(pymysql.cursors.DictCursor)

    # 同一款式只允许一条成本明细
    cur.execute("SELECT cost_id FROM cost_detail WHERE style_id = %s", (style_id,))
    if cur.fetchone():
        cur.close(); conn.close()
        return jsonify({"code": 400, "msg": "该款式已有成本明细，请使用编辑接口", "data": None})

    try:
        material_sup_id = body.get("material_sup_id") or None
        outsource_sup_id = body.get("outsource_sup_id") or None
        cur.execute(
            """INSERT INTO cost_detail (style_id, material_cost, labor_cost, outsource_cost, other_cost, total_cost, material_sup_id, outsource_sup_id)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s)""",
            (style_id, material, labor, outsource, overhead, total_cost, material_sup_id, outsource_sup_id)
        )
        conn.commit()
        new_id = cur.lastrowid
    except pymysql.err.IntegrityError:
        conn.rollback()
        cur.close(); conn.close()
        return jsonify({"code": 400, "msg": "该款式成本记录已存在", "data": None})
    cur.close(); conn.close()

    return jsonify({
        "code": 200,
        "msg": "成本明细新增成功",
        "data": {"cost_id": new_id, "total_cost": total_cost}
    })


# 编辑成本明细（自动重算总成本）
@app.route("/api/cost/update", methods=["POST"])
@require_role("FINANCE")
def cost_update():
    body = request.get_json(silent=True) or {}
    cost_id = body.get("cost_id")
    if not cost_id:
        return jsonify({"code": 400, "msg": "缺少 cost_id", "data": None})

    try:
        material = float(body.get("material_cost", 0) or 0)
        labor = float(body.get("labor_cost", 0) or 0)
        outsource = float(body.get("outsource_cost", 0) or 0)
        overhead = float(body.get("other_cost", 0) or 0)
    except (TypeError, ValueError):
        return jsonify({"code": 400, "msg": "成本金额格式错误", "data": None})
    if min(material, labor, outsource, overhead) < 0:
        return jsonify({"code": 400, "msg": "成本各项金额不能为负数", "data": None})
    total_cost = round(material + labor + outsource + overhead, 2)

    conn = get_db_conn()
    cur = conn.cursor(pymysql.cursors.DictCursor)
    cur.execute("SELECT cost_id FROM cost_detail WHERE cost_id = %s", (cost_id,))
    if not cur.fetchone():
        cur.close(); conn.close()
        return jsonify({"code": 404, "msg": "成本明细不存在", "data": None})
    cur.execute(
        """UPDATE cost_detail SET material_cost=%s, labor_cost=%s, outsource_cost=%s,
           other_cost=%s, total_cost=%s, material_sup_id=%s, outsource_sup_id=%s WHERE cost_id=%s""",
        (material, labor, outsource, overhead, total_cost,
         body.get("material_sup_id") or None, body.get("outsource_sup_id") or None, cost_id)
    )
    conn.commit()
    cur.close(); conn.close()

    return jsonify({"code": 200, "msg": "成本明细更新成功", "data": {"cost_id": cost_id, "total_cost": total_cost}})


# 删除成本明细
@app.route("/api/cost/delete", methods=["POST"])
@require_role("FINANCE")
def cost_delete():
    body = request.get_json(silent=True) or {}
    cost_id = body.get("cost_id")
    if not cost_id:
        return jsonify({"code": 400, "msg": "缺少 cost_id", "data": None})

    conn = get_db_conn()
    cur = conn.cursor(pymysql.cursors.DictCursor)
    cur.execute("SELECT cost_id FROM cost_detail WHERE cost_id = %s", (cost_id,))
    if not cur.fetchone():
        cur.close(); conn.close()
        return jsonify({"code": 404, "msg": "成本明细不存在", "data": None})
    cur.execute("DELETE FROM cost_detail WHERE cost_id = %s", (cost_id,))
    conn.commit()
    cur.close(); conn.close()
    return jsonify({"code": 200, "msg": "成本明细删除成功", "data": None})


# ========== 成本批量调价（人工/材料整体涨价时一次调整多个款式）==========
COST_DIM_FIELDS = {
    "material": "material_cost",
    "labor": "labor_cost",
    "outsource": "outsource_cost",
    "other": "other_cost",
}
COST_DIM_LABELS = {"material": "材料", "labor": "人工", "outsource": "委外", "other": "制造费用"}


def _adjust_amount(old, mode, value):
    """按百分比或固定金额调整单笔成本，结果保留两位小数且不为负。"""
    old = float(old or 0)
    new = old * (1 + float(value) / 100.0) if mode == "percent" else old + float(value)
    return round(max(new, 0.0), 2)


@app.route("/api/cost/batch_adjust", methods=["POST"])
@require_role("FINANCE")
def cost_batch_adjust():
    """批量调价：可按全部/品类/勾选款式，对四项成本按比例或金额统一调整。
    preview=true 只返回影响预览，不落库；正式提交会写 cost_adjust_log 批次留痕。
    历史报价/订单已固化成本快照，不受影响。"""
    body = request.get_json(silent=True) or {}
    scope = body.get("scope") or {}
    dims = [d for d in (body.get("dims") or []) if d in COST_DIM_FIELDS]
    mode = body.get("mode")
    if mode not in ("percent", "amount"):
        return jsonify({"code": 400, "msg": "调价方式只能是 percent 或 amount", "data": None})
    if not dims:
        return jsonify({"code": 400, "msg": "请至少选择一个调价维度", "data": None})
    try:
        value = float(body.get("value"))
    except (TypeError, ValueError):
        return jsonify({"code": 400, "msg": "调价幅度必须是数字", "data": None})
    if mode == "percent" and value <= -100:
        return jsonify({"code": 400, "msg": "下调比例不能小于 100%", "data": None})
    if mode == "amount" and value == 0:
        return jsonify({"code": 400, "msg": "调整金额不能为 0", "data": None})
    if mode == "percent" and value == 0:
        return jsonify({"code": 400, "msg": "调整比例不能为 0", "data": None})

    mat_cats = [c for c in (body.get("material_categories") or []) if c]
    preview = bool(body.get("preview"))
    remark = (body.get("remark") or "").strip()[:190]

    stype = (scope.get("type") or "all").lower()
    where, params = "WHERE 1=1", []
    if stype == "category":
        cat = (scope.get("category") or "").strip()
        if not cat:
            return jsonify({"code": 400, "msg": "请选择款式品类", "data": None})
        where += " AND s.material_type = %s"
        params.append(cat)
    elif stype == "styles":
        ids = []
        for x in (scope.get("style_ids") or []):
            try:
                ids.append(int(x))
            except (TypeError, ValueError):
                continue
        if not ids:
            return jsonify({"code": 400, "msg": "请选择要调价的款式", "data": None})
        where += " AND c.style_id IN (%s)" % ",".join(["%s"] * len(ids))
        params.extend(ids)

    conn = get_db_conn()
    cur = conn.cursor(pymysql.cursors.DictCursor)
    try:
        cur.execute(
            f"""SELECT c.cost_id, c.style_id, c.material_cost, c.labor_cost, c.outsource_cost,
                       c.other_cost, c.total_cost, s.style_code, s.style_name, s.material_type
                FROM cost_detail c JOIN bag_style s ON c.style_id = s.style_id
                {where} ORDER BY s.style_code""",
            params
        )
        costs = cur.fetchall()
        if not costs:
            cur.close(); conn.close()
            return jsonify({"code": 400, "msg": "所选范围里没有已维护成本的款式", "data": None})

        style_ids = [c["style_id"] for c in costs]
        holders = ",".join(["%s"] * len(style_ids))
        cur.execute(
            f"""SELECT mat_id, style_id, category, amount FROM style_material
                WHERE style_id IN ({holders}) ORDER BY style_id, sort_no, mat_id""",
            style_ids
        )
        mat_map = {}
        for m in cur.fetchall():
            m["amount"] = float(m["amount"] or 0)
            mat_map.setdefault(m["style_id"], []).append(m)

        # 范围内但尚无成本记录的款式数，用于提示
        cur.execute(f"SELECT COUNT(*) AS n FROM bag_style s {where}", params)
        style_in_scope = cur.fetchone()["n"]

        rows, mat_updates = [], []
        before_sum = after_sum = 0.0
        unchanged = 0
        for c in costs:
            before = {k: float(c[COST_DIM_FIELDS[k]] or 0) for k in COST_DIM_FIELDS}
            after = dict(before)
            mats = mat_map.get(c["style_id"], [])

            if "material" in dims:
                if not mats:
                    # 该款式没有材料构成明细（老数据）：直接调整材料成本总额
                    after["material"] = _adjust_amount(before["material"], mode, value)
                else:
                    hits = [m for m in mats if (not mat_cats or m["category"] in mat_cats)]
                    if hits:
                        total = 0.0
                        for m in mats:
                            if not mat_cats or m["category"] in mat_cats:
                                new_amt = _adjust_amount(m["amount"], mode, value)
                                mat_updates.append((new_amt, m["mat_id"]))
                                total += new_amt
                            else:
                                total += m["amount"]
                        after["material"] = round(total, 2)
                    # 有材料行但都不在指定品类：材料成本保持不变

            for k in ("labor", "outsource", "other"):
                if k in dims:
                    after[k] = _adjust_amount(before[k], mode, value)

            after["total"] = round(sum(after.values()), 2)
            before["total"] = round(sum(before.values()), 2)
            # 只是被范围覆盖、实际没变化的款式（例如没有该品类材料）不进预览表
            if all(abs(after[k] - before[k]) < 0.001 for k in before):
                unchanged += 1
                continue
            before_sum += before["total"]
            after_sum += after["total"]
            rows.append({
                "style_id": c["style_id"], "cost_id": c["cost_id"],
                "style_code": c["style_code"], "style_name": c["style_name"],
                "category": c["material_type"],
                "before": before, "after": after,
                "delta": round(after["total"] - before["total"], 2),
                "mat_changed": abs(after["material"] - before["material"]) > 0.001
            })

        scope_desc = {"all": "全部款式", "category": "品类：" + (scope.get("category") or ""),
                      "styles": "勾选 %d 款" % len(style_ids)}.get(stype, "全部款式")
        dims_desc = "、".join(COST_DIM_LABELS[d] for d in dims)
        if "material" in dims and mat_cats:
            dims_desc += "（材料限：%s）" % "、".join(mat_cats)

        batch_no = None
        if not preview:
            batch_no = "ADJ" + datetime.datetime.now().strftime("%Y%m%d%H%M%S")
            for new_amt, mat_id in mat_updates:
                cur.execute("UPDATE style_material SET amount = %s WHERE mat_id = %s", (new_amt, mat_id))
            for r in rows:
                a = r["after"]
                cur.execute(
                    """UPDATE cost_detail SET material_cost=%s, labor_cost=%s, outsource_cost=%s,
                       other_cost=%s, total_cost=%s, update_time=NOW() WHERE cost_id=%s""",
                    (a["material"], a["labor"], a["outsource"], a["other"], a["total"], r["cost_id"])
                )
            operator = (request.current_user or {}).get("real_name") or (request.current_user or {}).get("username") or ""
            cur.execute(
                """INSERT INTO cost_adjust_log (batch_no, operator, scope_desc, dims, mat_categories, mode,
                   adj_value, style_count, before_sum, after_sum, remark, detail_json)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                (batch_no, operator, scope_desc, dims_desc, "、".join(mat_cats), mode, value,
                 len(rows), round(before_sum, 2), round(after_sum, 2), remark,
                 json.dumps([{k: r[k] for k in ("style_id", "style_code", "before", "after")} for r in rows],
                            ensure_ascii=False))
            )
            conn.commit()
    except Exception as e:
        conn.rollback()
        cur.close(); conn.close()
        return jsonify({"code": 500, "msg": "服务器错误：" + str(e), "data": None})

    cur.close(); conn.close()
    if not rows:
        return jsonify({"code": 400,
                        "msg": "所选范围与维度下没有任何成本会发生变化（检查材料品类是否命中）",
                        "data": None})
    return jsonify({
        "code": 200,
        "msg": ("预览完成" if preview else "已按批次 %s 完成调价" % batch_no),
        "data": {
            "preview": preview, "batch_no": batch_no,
            "scope_desc": scope_desc, "dims_desc": dims_desc,
            "mode": mode, "value": value, "material_categories": mat_cats,
            "affected": len(rows), "style_in_scope": style_in_scope,
            "unchanged": unchanged,
            "skipped_without_cost": max(style_in_scope - len(rows) - unchanged, 0),
            "before_sum": round(before_sum, 2), "after_sum": round(after_sum, 2),
            "delta_sum": round(after_sum - before_sum, 2),
            "rows": rows
        }
    })


# 成本调价批次记录（财务可查最近几次调价，便于追溯）
@app.route("/api/cost/adjust_logs", methods=["GET"])
@require_role("FINANCE", "MANAGER")
def cost_adjust_logs():
    limit = min(request.args.get("limit", type=int) or 5, 20)
    conn = get_db_conn()
    cur = conn.cursor(pymysql.cursors.DictCursor)
    cur.execute(
        """SELECT adj_id, batch_no, operator, scope_desc, dims, mode, adj_value, style_count,
                  before_sum, after_sum, remark, create_time
           FROM cost_adjust_log ORDER BY adj_id DESC LIMIT %s""",
        (limit,)
    )
    rows = cur.fetchall()
    for r in rows:
        for k in ("adj_value", "before_sum", "after_sum"):
            r[k] = float(r[k] or 0)
        if r.get("create_time"):
            r["create_time"] = r["create_time"].strftime("%Y-%m-%d %H:%M")
    cur.close(); conn.close()
    return jsonify({"code": 200, "msg": "success", "data": rows})


# 按款式ID查询成本明细（前端编辑回显用）
@app.route("/api/cost/get_by_style", methods=["GET"])
@require_role("SALES", "FINANCE", "MANAGER")
def cost_get_by_style():
    style_id = request.args.get("style_id", type=int)
    if not style_id:
        return jsonify({"code": 400, "msg": "缺少 style_id", "data": None})

    conn = get_db_conn()
    cur = conn.cursor(pymysql.cursors.DictCursor)
    cur.execute(
        """SELECT c.*, s.style_code, s.style_name
           FROM cost_detail c LEFT JOIN bag_style s ON c.style_id = s.style_id
           WHERE c.style_id = %s""",
        (style_id,)
    )
    row = cur.fetchone()
    if not row:
        cur.close(); conn.close()
        return jsonify({"code": 404, "msg": "该款式暂无成本明细", "data": None})
    # 材料构成：按品类分供应商的多行明细
    cur.execute(
        """SELECT m.mat_id, m.category, m.sup_id, m.amount, m.remark, m.sort_no, s.sup_name
           FROM style_material m LEFT JOIN supplier s ON m.sup_id = s.sup_id
           WHERE m.style_id = %s ORDER BY m.sort_no, m.mat_id""",
        (style_id,)
    )
    mats = cur.fetchall()
    for m in mats:
        m["amount"] = float(m["amount"] or 0)
    row["materials"] = mats
    cur.close(); conn.close()
    return jsonify({"code": 200, "msg": "success", "data": row})

MATERIAL_CATEGORIES = ["面料", "皮革", "五金", "辅料", "箱壳", "其他"]


# 保存款式成本：四项成本 + 材料构成（多品类、多供应商）一次提交，同一事务内重算材料成本与总成本
@app.route("/api/cost/save", methods=["POST"])
@require_role("FINANCE")
def cost_save():
    body = request.get_json(silent=True) or {}
    style_id = body.get("style_id")
    if not style_id:
        return jsonify({"code": 400, "msg": "缺少 style_id", "data": None})
    try:
        style_id = int(style_id)
        labor = float(body.get("labor_cost", 0) or 0)
        outsource = float(body.get("outsource_cost", 0) or 0)
        overhead = float(body.get("other_cost", 0) or 0)
    except (TypeError, ValueError):
        return jsonify({"code": 400, "msg": "成本金额格式错误", "data": None})
    if min(labor, outsource, overhead) < 0:
        return jsonify({"code": 400, "msg": "成本各项金额不能为负数", "data": None})

    raw_mats = body.get("materials")
    if raw_mats is None:
        raw_mats = []
    if not isinstance(raw_mats, list):
        return jsonify({"code": 400, "msg": "materials 必须是数组", "data": None})

    mats = []
    for i, m in enumerate(raw_mats):
        if not isinstance(m, dict):
            return jsonify({"code": 400, "msg": "材料明细格式错误", "data": None})
        cat = (m.get("category") or "").strip()
        if cat not in MATERIAL_CATEGORIES:
            return jsonify({"code": 400, "msg": "材料品类只能是：" + "、".join(MATERIAL_CATEGORIES), "data": None})
        try:
            amt = round(float(m.get("amount", 0) or 0), 2)
        except (TypeError, ValueError):
            return jsonify({"code": 400, "msg": "材料金额格式错误", "data": None})
        if amt < 0:
            return jsonify({"code": 400, "msg": "材料金额不能为负数", "data": None})
        sup_id = m.get("sup_id") or None
        if sup_id is not None:
            try:
                sup_id = int(sup_id)
            except (TypeError, ValueError):
                return jsonify({"code": 400, "msg": "材料供应商 ID 格式错误", "data": None})
        mats.append({"category": cat, "sup_id": sup_id, "amount": amt,
                     "remark": (m.get("remark") or "").strip()[:100], "sort_no": i})

    outsource_sup_id = body.get("outsource_sup_id") or None
    if outsource_sup_id is not None:
        try:
            outsource_sup_id = int(outsource_sup_id)
        except (TypeError, ValueError):
            return jsonify({"code": 400, "msg": "外发加工厂 ID 格式错误", "data": None})

    material = round(sum(x["amount"] for x in mats), 2)
    total_cost = round(material + labor + outsource + overhead, 2)

    conn = get_db_conn()
    cur = conn.cursor(pymysql.cursors.DictCursor)
    try:
        cur.execute("SELECT style_id FROM bag_style WHERE style_id=%s", (style_id,))
        if not cur.fetchone():
            cur.close(); conn.close()
            return jsonify({"code": 404, "msg": "款式不存在", "data": None})

        sup_ids = {x["sup_id"] for x in mats if x["sup_id"]}
        if outsource_sup_id:
            sup_ids.add(outsource_sup_id)
        for sid in sup_ids:
            cur.execute("SELECT sup_id FROM supplier WHERE sup_id=%s", (sid,))
            if not cur.fetchone():
                cur.close(); conn.close()
                return jsonify({"code": 400, "msg": "供应商不存在（sup_id=%s）" % sid, "data": None})

        # 兼容字段：material_sup_id 指向金额最大的那家，旧接口与旧报表仍可读
        main_sup_id = None
        if mats:
            main_sup_id = sorted(mats, key=lambda x: -x["amount"])[0]["sup_id"]

        cur.execute("SELECT cost_id FROM cost_detail WHERE style_id=%s", (style_id,))
        exist = cur.fetchone()
        if exist:
            cost_id = exist["cost_id"]
            cur.execute(
                """UPDATE cost_detail SET material_cost=%s, labor_cost=%s, outsource_cost=%s,
                   other_cost=%s, total_cost=%s, material_sup_id=%s, outsource_sup_id=%s WHERE cost_id=%s""",
                (material, labor, outsource, overhead, total_cost, main_sup_id, outsource_sup_id, cost_id)
            )
        else:
            cur.execute(
                """INSERT INTO cost_detail (style_id, material_cost, labor_cost, outsource_cost, other_cost,
                   total_cost, material_sup_id, outsource_sup_id) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)""",
                (style_id, material, labor, outsource, overhead, total_cost, main_sup_id, outsource_sup_id)
            )
            cost_id = cur.lastrowid

        cur.execute("DELETE FROM style_material WHERE style_id=%s", (style_id,))
        for m in mats:
            cur.execute(
                """INSERT INTO style_material (style_id, category, sup_id, amount, remark, sort_no)
                   VALUES (%s,%s,%s,%s,%s,%s)""",
                (style_id, m["category"], m["sup_id"], m["amount"], m["remark"], m["sort_no"])
            )
        conn.commit()
    except Exception as e:
        conn.rollback()
        cur.close(); conn.close()
        return jsonify({"code": 500, "msg": "服务器错误：" + str(e), "data": None})

    cur.close(); conn.close()
    return jsonify({
        "code": 200,
        "msg": "成本已保存（材料 %d 项）" % len(mats),
        "data": {"cost_id": cost_id, "style_id": style_id, "material_cost": material,
                 "labor_cost": labor, "outsource_cost": outsource, "other_cost": overhead,
                 "total_cost": total_cost, "material_count": len(mats)}
    })


# ========== 报价单状态流转 ==========

# 报价单状态更新（确认 / 转订单 / 失效）
@app.route("/api/quotation/status", methods=["POST"])
@require_role("SALES")
def quotation_status():
    body = request.get_json(silent=True) or {}
    quo_id = body.get("quo_id")
    status = body.get("status")

    reason = (body.get("reason") or "").strip()

    if not quo_id or not status:
        return jsonify({"code": 400, "msg": "缺少 quo_id 或 status", "data": None})

    # 允许的状态值
    allowed = ["待确认", "已确认", "已转订单", "已失效"]
    if status not in allowed:
        return jsonify({"code": 400, "msg": f"状态只能是：{ '、'.join(allowed) }", "data": None})

    conn = get_db_conn()
    cur = conn.cursor(pymysql.cursors.DictCursor)
    cur.execute("SELECT quo_id, quo_no, status, approve_status, created_by FROM quotation WHERE quo_id = %s", (quo_id,))
    quo = cur.fetchone()
    if not quo:
        cur.close(); conn.close()
        return jsonify({"code": 404, "msg": "报价单不存在", "data": None})

    # 业务员只能操作本人创建的报价单
    if int(quo["created_by"] or 0) != int(request.current_user["user_id"]):
        cur.close(); conn.close()
        return jsonify({"code": 403, "msg": "只能操作本人创建的报价单", "data": None})

    # 状态机（从严）：
    #   待确认 → 已确认（业务员确认报价，确认即锁价）
    #   待确认 / 待审批 / 已确认 → 已失效（作废，必须填原因，单据保留可查）
    #   已失效、已转订单 不能再改状态；转订单走「转订单」接口由订单流程联动
    if status == "已转订单":
        cur.close(); conn.close()
        return jsonify({"code": 400, "msg": "转订单请使用「转订单」操作，报价状态由订单流程联动", "data": None})
    if quo["status"] == "已失效":
        cur.close(); conn.close()
        return jsonify({"code": 400, "msg": "该报价已作废，不能再修改状态；如需重新报价请复制为新报价", "data": None})
    if quo["status"] == "已转订单":
        cur.close(); conn.close()
        return jsonify({"code": 400, "msg": "报价已转订单，状态由订单流程联动，不能手动修改", "data": None})
    if status == "已确认":
        # 待审批中的报价，业务员不能自行确认，必须由管理者审批
        if quo["approve_status"] == "待审批":
            cur.close(); conn.close()
            return jsonify({"code": 403, "msg": "该报价低于红线价，正在等待管理者审批，业务员不能自行确认或转单", "data": None})
        if quo["status"] != "待确认":
            cur.close(); conn.close()
            return jsonify({"code": 400, "msg": f"当前状态【{quo['status']}】不能确认报价", "data": None})
    if status == "已失效":
        if quo["status"] not in ("待确认", "待审批", "已确认"):
            cur.close(); conn.close()
            return jsonify({"code": 400, "msg": f"当前状态【{quo['status']}】不能作废", "data": None})
        if not reason:
            cur.close(); conn.close()
            return jsonify({"code": 400, "msg": "作废报价需要填写原因，便于事后追溯", "data": None})
        if len(reason) > 200:
            cur.close(); conn.close()
            return jsonify({"code": 400, "msg": "作废原因不能超过 200 字", "data": None})
    if status == "待确认":
        cur.close(); conn.close()
        return jsonify({"code": 400, "msg": "报价确认后不能退回待确认；如需改价请作废后复制为新报价", "data": None})

    if status == "已失效":
        # 作废：保留单据、记录原因与时间；同时清掉待审批标记，避免作废的报价还能被审批转单
        cur.execute(
            "UPDATE quotation SET status='已失效', void_reason=%s, void_time=NOW(), "
            "       approve_status = CASE WHEN approve_status='待审批' THEN '已失效' ELSE approve_status END "
            "WHERE quo_id=%s",
            (reason[:200], quo_id)
        )
    else:
        cur.execute("UPDATE quotation SET status = %s WHERE quo_id = %s", (status, quo_id))
    conn.commit()
    cur.close(); conn.close()

    if status == "已失效":
        audit_log("报价作废", quo["quo_no"] or str(quo_id), reason[:450])
        return jsonify({"code": 200, "msg": f"报价 {quo['quo_no']} 已作废", "data": {"quo_id": quo_id, "status": status, "void_reason": reason}})

    return jsonify({"code": 200, "msg": f"报价单状态已更新为【{status}】", "data": {"quo_id": quo_id, "status": status}})


# ========== 待审批汇总（管理者待办提醒） ==========

@app.route("/api/approval/pending", methods=["GET"])
@require_role("MANAGER")
def approval_pending():
    conn = get_db_conn()
    cur = conn.cursor(pymysql.cursors.DictCursor)

    cur.execute("""
        SELECT q.quo_id, q.quo_no, q.quote_price, q.quote_num, q.total_amount,
               q.apply_reason, q.create_time, c.cus_name, s.style_name
        FROM quotation q
        LEFT JOIN customer c ON q.cus_id = c.cus_id
        LEFT JOIN bag_style s ON q.style_id = s.style_id
        WHERE q.approve_status = '待审批'
        ORDER BY q.quo_id DESC
        LIMIT 50
    """)
    quotes = cur.fetchall()

    cur.execute("""
        SELECT o.order_id, o.order_no, o.order_amount, o.order_status,
               o.cancel_reason, o.cancel_apply_time, c.cus_name
        FROM sale_order o
        LEFT JOIN customer c ON o.cus_id = c.cus_id
        WHERE o.cancel_apply_status = '待审批'
        ORDER BY o.order_id DESC
        LIMIT 50
    """)
    orders = cur.fetchall()
    cur.close(); conn.close()

    # 时间统一成「YYYY-MM-DD HH:MM」，避免 datetime 被序列化成 RFC 格式在页面里显示成一串英文
    for q in quotes:
        if q.get("create_time") is not None:
            q["create_time"] = q["create_time"].strftime("%Y-%m-%d %H:%M")
    for o in orders:
        if o.get("cancel_apply_time") is not None:
            o["cancel_apply_time"] = o["cancel_apply_time"].strftime("%Y-%m-%d %H:%M")

    return jsonify({
        "code": 200,
        "msg": "success",
        "data": {
            "quote_count": len(quotes),
            "order_count": len(orders),
            "total": len(quotes) + len(orders),
            "quotes": quotes,
            "orders": orders
        }
    })


# ========== 报价审批（低于红线价） ==========

# 报价审批：管理者通过 / 驳回
# 通过后只把报价置为「已确认」，不直接建单；由业务员在报价管理页自行转订单，责任更清晰

@app.route("/api/quotation/approve", methods=["POST"])
@require_role("MANAGER")
def quotation_approve():
    body = request.get_json(silent=True) or {}
    quo_id = body.get("quo_id")
    action = body.get("action")
    remark = (body.get("remark") or "").strip()

    if not quo_id or action not in ("approve", "reject"):
        return jsonify({"code": 400, "msg": "缺少 quo_id，或审批动作只能是 approve / reject", "data": None})
    if len(remark) > 200:
        return jsonify({"code": 400, "msg": "审批意见不能超过 200 字", "data": None})

    conn = get_db_conn()
    cur = conn.cursor(pymysql.cursors.DictCursor)
    cur.execute(
        "SELECT quo_id, quo_no, cus_id, style_id, quote_price, quote_num, status, created_by, approve_status "
        "FROM quotation WHERE quo_id = %s", (quo_id,))
    quo = cur.fetchone()
    if not quo:
        cur.close(); conn.close()
        return jsonify({"code": 404, "msg": "报价单不存在", "data": None})
    if quo["approve_status"] != "待审批":
        cur.close(); conn.close()
        return jsonify({"code": 400, "msg": "该报价当前没有待审批的申请", "data": None})
    if quo["status"] in ("已转订单", "已失效"):
        cur.close(); conn.close()
        return jsonify({"code": 400, "msg": f"报价当前状态【{quo['status']}】，无需审批", "data": None})

    approver = request.current_user["user_id"]
    try:
        if action == "approve":
            # 审批通过：报价置为「已确认」，业务员会收到待办提醒，由本人去报价管理页转订单
            cur.execute(
                "UPDATE quotation SET status = '已确认', approve_status = '已通过', approve_by = %s, "
                "approve_time = NOW(), approve_remark = %s WHERE quo_id = %s",
                (approver, remark or "审批通过，待业务员转订单", quo_id)
            )
        else:
            cur.execute(
                "UPDATE quotation SET status = '待确认', approve_status = '已驳回', approve_by = %s, "
                "approve_time = NOW(), approve_remark = %s WHERE quo_id = %s",
                (approver, remark or "审批驳回", quo_id)
            )
        conn.commit()
    except Exception as e:
        conn.rollback()
        cur.close(); conn.close()
        return jsonify({"code": 500, "msg": f"审批失败：{str(e)}", "data": None})

    cur.close(); conn.close()

    if action == "approve":
        return jsonify({
            "code": 200,
            "msg": f"审批通过，报价 {quo['quo_no']} 已置为「已确认」，业务员可在报价管理页转订单",
            "data": {"quo_id": quo_id, "status": "已确认", "approve_status": "已通过"}
        })
    return jsonify({
        "code": 200,
        "msg": f"已驳回报价 {quo['quo_no']}，状态回到待确认，业务员可修改后重新提交",
        "data": {"quo_id": quo_id, "status": "待确认", "approve_status": "已驳回"}
    })


# ========== 业务员待转订单提醒（审批通过但还没转订单的报价） ==========

@app.route("/api/quotation/approved_mine", methods=["GET"])
@require_role("SALES")
def quotation_approved_mine():
    """返回本人创建、已审批通过且尚未转订单的报价，用于业务员待办提醒"""
    uid = request.current_user["user_id"]
    conn = get_db_conn()
    cur = conn.cursor(pymysql.cursors.DictCursor)
    cur.execute("""
        SELECT q.quo_id, q.quo_no, q.quote_price, q.quote_num, q.total_amount,
               q.approve_time, q.approve_remark, q.apply_reason,
               c.cus_name, s.style_name
        FROM quotation q
        LEFT JOIN customer c ON q.cus_id = c.cus_id
        LEFT JOIN bag_style s ON q.style_id = s.style_id
        WHERE q.created_by = %s AND q.approve_status = '已通过' AND q.status = '已确认'
        ORDER BY q.approve_time DESC, q.quo_id DESC
        LIMIT 50
    """, (uid,))
    rows = cur.fetchall()
    cur.close(); conn.close()
    return jsonify({"code": 200, "msg": "success",
                    "data": {"count": len(rows), "quotes": rows}})

# ========== 订单业务状态流转 ==========

# 订单业务状态更新（发货 / 完成 / 取消）
@app.route("/api/order/status", methods=["POST"])
@require_role("SALES")
def order_status():
    body = request.get_json(silent=True) or {}
    order_id = body.get("order_id")
    order_status = body.get("order_status")

    if not order_id or not order_status:
        return jsonify({"code": 400, "msg": "缺少 order_id 或 order_status", "data": None})

    # 取消订单必须走 /api/order/cancel（那里有回款校验和报价回退联动），
    # 这里不允许直接把状态改成"已取消"，否则会绕过校验
    if order_status == "已取消":
        return jsonify({"code": 400, "msg": "取消订单请调用 /api/order/cancel 接口", "data": None})

    allowed = ["待发货", "已发货", "已完成"]
    if order_status not in allowed:
        return jsonify({"code": 400, "msg": f"状态只能是：{'、'.join(allowed)}；取消请用取消接口", "data": None})

    conn = get_db_conn()
    cur = conn.cursor(pymysql.cursors.DictCursor)
    cur.execute("SELECT order_id, order_status, pay_status, created_by FROM sale_order WHERE order_id = %s", (order_id,))
    order = cur.fetchone()
    if not order:
        cur.close(); conn.close()
        return jsonify({"code": 404, "msg": "订单不存在", "data": None})

    # 业务员只能推进本人订单的状态
    if int(order["created_by"] or 0) != int(request.current_user["user_id"]):
        cur.close(); conn.close()
        return jsonify({"code": 403, "msg": "只能操作本人创建的订单", "data": None})

    # 已取消的订单不能再流转；已完成不能改回
    if order["order_status"] == "已取消" and order_status != "已取消":
        cur.close(); conn.close()
        return jsonify({"code": 400, "msg": "已取消订单不能再变更状态", "data": None})
    if order["order_status"] == "已完成" and order_status != "已完成":
        cur.close(); conn.close()
        return jsonify({"code": 400, "msg": "已完成订单不能再变更状态", "data": None})

    cur.execute("UPDATE sale_order SET order_status = %s WHERE order_id = %s", (order_status, order_id))
    conn.commit()
    cur.close(); conn.close()

    return jsonify({
        "code": 200,
        "msg": f"订单状态已更新为【{order_status}】",
        "data": {"order_id": order_id, "order_status": order_status}
    })

# ========== 智能体聚合接口（供 Coze / 大模型调用） ==========
@app.route("/api/agent/overview", methods=["GET"])
@require_role("MANAGER")
def agent_overview():
    conn = get_db_conn()
    cur = conn.cursor(pymysql.cursors.DictCursor)

    # 1. 款式成本与毛利（关联成本明细 + 报价均价）
    cur.execute("""
        SELECT s.style_id, s.style_code, s.style_name,
               c.material_cost, c.labor_cost, c.outsource_cost, c.other_cost, c.total_cost,
               (SELECT ROUND(AVG(q.quote_price), 2)
                FROM quotation q WHERE q.style_id = s.style_id) AS avg_quote_price
        FROM bag_style s
        LEFT JOIN cost_detail c ON s.style_id = c.style_id
        ORDER BY s.style_id
    """)
    styles = cur.fetchall()

    # 计算毛利、毛利率、是否亏损
    loss_styles = []
    for row in styles:
        cost = float(row["total_cost"] or 0)
        price = float(row["avg_quote_price"] or 0)
        if price > 0:
            gross_profit = round(price - cost, 2)
            gross_margin = round(gross_profit / price * 100, 2)
        else:
            gross_profit = None
            gross_margin = None
        row["gross_profit"] = gross_profit
        row["gross_margin"] = gross_margin
        row["is_loss"] = 1 if (gross_profit is not None and gross_profit < 0) else 0
        if row["is_loss"] == 1:
            loss_styles.append({
                "style_code": row["style_code"],
                "style_name": row["style_name"],
                "total_cost": cost,
                "avg_quote_price": price,
                "gross_profit": gross_profit,
                "gross_margin": gross_margin
            })

    # 2. 订单与回款汇总
    cur.execute("""
        SELECT
            COUNT(*) AS order_count,
            IFNULL(SUM(order_amount), 0) AS total_order_amount,
            IFNULL(SUM(CASE WHEN pay_status = '已收款' THEN order_amount ELSE 0 END), 0) AS paid_amount,
            IFNULL(SUM(CASE WHEN pay_status IN ('未收款','部分收款') THEN order_amount ELSE 0 END), 0) AS receivable_amount
        FROM sale_order
        WHERE order_status != '已取消'
    """)
    order_summary = cur.fetchone()

    # 3. 已回款总额（收款记录）
    cur.execute("SELECT IFNULL(SUM(rec_money), 0) AS total_received FROM receive_record")
    received = cur.fetchone()["total_received"]

    # 4. 付款状态分布
    cur.execute("""
        SELECT pay_status, COUNT(*) AS cnt, IFNULL(SUM(order_amount), 0) AS amount
        FROM sale_order WHERE order_status != '已取消' GROUP BY pay_status
    """)
    pay_dist = cur.fetchall()

    # 5. 本月销售与回款
    cur.execute("""
        SELECT IFNULL(SUM(order_amount), 0) AS month_sales
        FROM sale_order
        WHERE order_status != '已取消'
          AND DATE_FORMAT(order_date, '%Y-%m') = DATE_FORMAT(CURDATE(), '%Y-%m')
    """)
    month_sales = cur.fetchone()["month_sales"]

    cur.execute("""
        SELECT IFNULL(SUM(r.rec_money), 0) AS month_received
        FROM receive_record r
        WHERE DATE_FORMAT(r.rec_date, '%Y-%m') = DATE_FORMAT(CURDATE(), '%Y-%m')
    """)
    month_received = cur.fetchone()["month_received"]

    # 6. 客户欠款排行（应收 = 订单金额 - 已收，按客户汇总）
    cur.execute("""
        SELECT c.cus_id, c.cus_name,
               COUNT(o.order_id) AS order_count,
               IFNULL(SUM(o.order_amount), 0) AS order_amount,
               IFNULL((SELECT SUM(r.rec_money) FROM receive_record r
                       JOIN sale_order o2 ON r.order_id = o2.order_id
                       WHERE o2.cus_id = c.cus_id), 0) AS paid_amount
        FROM customer c
        LEFT JOIN sale_order o ON c.cus_id = o.cus_id AND o.order_status != '已取消'
        GROUP BY c.cus_id, c.cus_name
        ORDER BY order_amount DESC
        LIMIT 10
    """)
    customer_rank = cur.fetchall()
    for row in customer_rank:
        row["receivable"] = round(float(row["order_amount"] or 0) - float(row["paid_amount"] or 0), 2)

    # 7. 报价单状态统计
    cur.execute("SELECT status, COUNT(*) AS cnt FROM quotation GROUP BY status")
    quote_status = cur.fetchall()

    cur.close()
    conn.close()

    return jsonify({
        "code": 200,
        "msg": "success",
        "data": {
            "generate_time": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "order_summary": {
                "order_count": order_summary["order_count"],
                "total_order_amount": float(order_summary["total_order_amount"]),
                "paid_amount": float(order_summary["paid_amount"]),
                "receivable_amount": float(order_summary["receivable_amount"]),
                "total_received": float(received)
            },
            "month": {
                "month_sales": float(month_sales),
                "month_received": float(month_received)
            },
            "pay_status_distribution": pay_dist,
            "quote_status_distribution": quote_status,
            "loss_styles": loss_styles,
            "style_profit_list": styles,
            "customer_receivable_rank": customer_rank
        }
    })


# ========== Coze 智能体对话代理（POST /api/agent/chat） ==========
# 后端唯一必做的对话接入：前端把问题发给本接口，由后端带 COZE_PAT 调 Coze
# （发起 -> 轮询 retrieve -> message/list 取 answer），避免令牌暴露给前端。

def _coze_http(method, url, headers=None, payload=None, timeout=COZE_CHAT_TIMEOUT):
    """调用 Coze OpenAPI，返回 (http_status, dict_or_text)；网络/HTTP 错误统一捕获。"""
    h = {"Content-Type": "application/json"}
    if headers:
        h.update(headers)
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(url, data=data, headers=h, method=method)
    # Coze 为国内服务，直连即可；禁用系统代理避免错误代理变量拦截
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="ignore")
            try:
                return resp.status, json.loads(raw)
            except Exception:
                return resp.status, {"_raw": raw}
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", errors="ignore")
        try:
            return e.code, json.loads(raw)
        except Exception:
            return e.code, {"_raw": raw}
    except Exception as e:
        return -1, {"_error": repr(e)}


def _coze_cell(v):
    if v is None:
        return ""
    if isinstance(v, (dict, list)):
        return json.dumps(v, ensure_ascii=False)
    return str(v)


def _coze_evidence_table(ev):
    """把工作流返回的 evidence 容错转成前端表格 {columns, rows}；无法结构化时返回 None。"""
    try:
        if isinstance(ev, list) and ev and isinstance(ev[0], dict):
            cols = []
            for row in ev:
                for k in row.keys():
                    if k not in cols:
                        cols.append(k)
            rows = [[_coze_cell(row.get(c)) for c in cols] for row in ev[:20]]
            return {"columns": [str(c) for c in cols], "rows": rows}
        if isinstance(ev, dict):
            for key in ("rows", "list", "items", "data", "records"):
                if isinstance(ev.get(key), list):
                    return _coze_evidence_table(ev[key])
            cols = list(ev.keys())
            return {"columns": [str(c) for c in cols], "rows": [[_coze_cell(ev.get(c)) for c in cols]]}
        if isinstance(ev, list) and ev and all(isinstance(x, (str, int, float)) for x in ev):
            return {"columns": ["依据"], "rows": [[_coze_cell(x)] for x in ev[:20]]}
    except Exception:
        return None
    return None


def _build_agent_answer(content, elapsed):
    """把 Coze 回答文本适配为前端 agentHtml 需要的 answer 结构。
    工作流路径可能返回 {conclusion, evidence, suggestion} 的 JSON 字符串；解析失败按纯文本展示。"""
    base = {"intent": "查询", "type": "query", "source": "Coze 箱包经营分析顾问", "elapsed": str(elapsed)}
    parsed = None
    try:
        obj = json.loads(content)
        if isinstance(obj, dict):
            parsed = obj
    except Exception:
        parsed = None
    if parsed and ("conclusion" in parsed or "evidence" in parsed or "suggestion" in parsed):
        ans = dict(base)
        ans["conclusion"] = str(parsed.get("conclusion") or content)
        table = _coze_evidence_table(parsed.get("evidence"))
        if table:
            ans["table"] = table
        sug = parsed.get("suggestion")
        if isinstance(sug, list):
            ans["suggestions"] = [str(x).strip() for x in sug if str(x).strip()]
        elif isinstance(sug, str) and sug.strip():
            parts = [re.sub(r"^\s*\d+[.、)）]\s*", "", x).strip(" -·.、；;")
                      for x in re.split(r"[\n;；]", sug)]
            ans["suggestions"] = [x for x in parts if x]
        return ans
    return dict(base, conclusion=content)


@app.route("/api/agent/chat", methods=["POST"])
@require_role("MANAGER")
def agent_chat():
    if not COZE_PAT:
        return jsonify({"code": 503, "msg": "智能体未配置 COZE_PAT（服务器环境变量），请配置后再试", "data": None}), 503

    body = request.get_json(silent=True) or {}
    question = (body.get("question") or body.get("content") or "").strip()
    if not question:
        return jsonify({"code": 400, "msg": "问题不能为空", "data": None}), 400
    conversation_id = (body.get("conversation_id") or "").strip() or None
    user_id = (request.current_user.get("username") or "user").strip()
    started = time.time()

    # ① 发起对话（stream=false，异步执行，需轮询）
    chat_payload = {
        "bot_id": COZE_BOT_ID,
        "user_id": user_id,
        "stream": False,
        "additional_messages": [{"role": "user", "content": question, "content_type": "text"}],
    }
    if conversation_id:
        chat_payload["conversation_id"] = conversation_id
    st, resp = _coze_http("POST", COZE_API_BASE + "/v3/chat",
                          headers={"Authorization": "Bearer " + COZE_PAT}, payload=chat_payload)
    if st != 200 or not isinstance(resp, dict) or resp.get("code") not in (0, None):
        msg = (resp.get("msg") if isinstance(resp, dict) else None) or "智能体发起对话失败"
        print("[AGENT_CHAT] create failed status=%s resp=%s" % (st, str(resp)[:500]))
        return jsonify({"code": 502, "msg": "智能体暂时不可用：%s" % msg, "data": None}), 502

    data = resp.get("data") or {}
    # Coze v3/chat 返回的对话 ID 字段名是 id（chat_id 为兼容旧写法保留）
    chat_id = data.get("chat_id") or data.get("id")
    conv_id = data.get("conversation_id") or conversation_id
    if not chat_id:
        return jsonify({"code": 502, "msg": "智能体未返回 chat_id", "data": None}), 502

    # ② 轮询对话状态，直到 completed / failed / requires_action
    final_status = data.get("status") or "in_progress"
    poll = 0
    while final_status in ("in_progress", "created", "queued") and poll < COZE_POLL_MAX:
        time.sleep(COZE_POLL_INTERVAL)
        poll += 1
        qurl = "%s/v3/chat/retrieve?chat_id=%s&conversation_id=%s" % (COZE_API_BASE, chat_id, conv_id)
        st2, r2 = _coze_http("GET", qurl, headers={"Authorization": "Bearer " + COZE_PAT})
        if st2 != 200 or not isinstance(r2, dict) or r2.get("code") not in (0, None):
            print("[AGENT_CHAT] retrieve failed chat_id=%s status=%s resp=%s" % (chat_id, st2, str(r2)[:300]))
            return jsonify({"code": 502, "msg": "智能体状态查询失败，请稍后重试", "data": None}), 502
        d2 = r2.get("data") or {}
        final_status = d2.get("status") or final_status
        if d2.get("conversation_id"):
            conv_id = d2["conversation_id"]

    if final_status == "failed":
        print("[AGENT_CHAT] chat failed chat_id=%s" % chat_id)
        return jsonify({"code": 502, "msg": "智能体处理失败，请稍后重试", "data": None}), 502
    if final_status == "requires_action":
        return jsonify({"code": 502, "msg": "智能体需要额外操作（requires_action），当前演示暂不支持", "data": None}), 502
    if final_status != "completed":
        return jsonify({"code": 504, "msg": "智能体响应超时，请稍后重试", "data": None}), 504

    # ③ 取回答（type=answer / content_type=text）
    murl = "%s/v3/chat/message/list?chat_id=%s&conversation_id=%s" % (COZE_API_BASE, chat_id, conv_id)
    st3, r3 = _coze_http("GET", murl, headers={"Authorization": "Bearer " + COZE_PAT})
    if st3 != 200 or not isinstance(r3, dict) or r3.get("code") not in (0, None):
        print("[AGENT_CHAT] message list failed chat_id=%s resp=%s" % (chat_id, str(r3)[:300]))
        return jsonify({"code": 502, "msg": "智能体回答获取失败，请稍后重试", "data": None}), 502
    messages = (r3.get("data") or [])
    answer_text = ""
    for m in messages:
        if m.get("type") == "answer" and m.get("content_type") == "text" and m.get("content"):
            answer_text = m["content"]
            break
    if not answer_text:
        for m in messages:
            if m.get("content_type") == "text" and m.get("content"):
                answer_text = m["content"]
                break
    if not answer_text:
        return jsonify({"code": 502, "msg": "智能体未返回有效回答", "data": None}), 502

    elapsed = round(time.time() - started, 1)
    answer = _build_agent_answer(answer_text, elapsed)
    return jsonify({
        "code": 200,
        "msg": "success",
        "data": {
            "answer": answer,
            "chat_id": chat_id,
            "conversation_id": conv_id,
            "status": final_status,
            "elapsed": elapsed
        }
    })

# ========== 报价单 编辑 / 删除 ==========

# 编辑报价单（修改价格、数量、备注，自动重算总额）
@app.route("/api/quotation/update", methods=["POST"])
@require_role("SALES")            # 改价由业务员本人执行，管理者只审批
def quotation_update():
    body = request.get_json(silent=True) or {}
    quo_id = body.get("quo_id")
    if not quo_id:
        return jsonify({"code": 400, "msg": "缺少 quo_id", "data": None})

    quote_price = body.get("quote_price")
    quote_num = body.get("quote_num")
    remark = body.get("remark", "")
    apply_reason = (body.get("apply_reason") or "").strip()

    conn = get_db_conn()
    cur = conn.cursor(pymysql.cursors.DictCursor)
    cur.execute("SELECT * FROM quotation WHERE quo_id = %s", (quo_id,))
    quo = cur.fetchone()
    if not quo:
        cur.close(); conn.close()
        return jsonify({"code": 404, "msg": "报价单不存在", "data": None})

    # 业务员只能改本人创建的报价单（列表按 created_by 隔离，写操作同样要守住）
    if request.current_user["role_code"] == "SALES" and int(quo["created_by"] or 0) != int(request.current_user["user_id"]):
        cur.close(); conn.close()
        return jsonify({"code": 403, "msg": "只能修改本人创建的报价单", "data": None})

    # 改价只允许在「待确认」：已确认即客户已接受的价格，已转订单即合同价，都不能直接改
    if quo["status"] != "待确认":
        cur.close(); conn.close()
        return jsonify({
            "code": 403,
            "msg": f"当前状态【{quo['status']}】不能直接改价；如需重新报价，请先作废这张报价，再复制为新报价",
            "data": None
        })

    # 未传的字段沿用原值
    quote_price = float(quote_price) if quote_price is not None else float(quo["quote_price"])
    quote_num = int(quote_num) if quote_num is not None else int(quo["quote_num"])
    if quote_price <= 0:
        cur.close(); conn.close()
        return jsonify({"code": 400, "msg": "改后单价必须大于 0", "data": None})
    if quote_num <= 0:
        cur.close(); conn.close()
        return jsonify({"code": 400, "msg": "改后数量必须大于 0", "data": None})
    total_amount = round(quote_price * quote_num, 2)

    # 改价同样受红线毛利率约束：低于红线要填理由转管理者审批，不能自行确认
    guide = _quote_guide(quo["style_id"])
    is_manager = request.current_user["role_code"] == "MANAGER"
    below_red = bool(guide and quote_price < guide["red_line_price"])
    if below_red and not is_manager and not apply_reason:
        cur.close(); conn.close()
        return jsonify({
            "code": 400,
            "msg": "改后单价 ¥%.2f 低于红线价 ¥%.2f（红线毛利率 %.0f%%），需填写申请理由后提交管理者审批"
                   % (quote_price, guide["red_line_price"], guide["red_margin"] * 100),
            "data": {"need_reason": True, "red_line_price": guide["red_line_price"],
                     "suggested_price": guide["suggested_price"]}
        })

    # 改价视为重新报价：成本快照按当前成本刷新
    snap = _style_cost_snapshot(quo["style_id"]) or {}
    cur.execute(
        """UPDATE quotation SET quote_price=%s, quote_num=%s, total_amount=%s, remark=%s,
                  unit_cost=%s, cost_material=%s, cost_labor=%s, cost_outsource=%s, cost_other=%s
           WHERE quo_id=%s""",
        (quote_price, quote_num, total_amount, remark,
         snap.get("unit_cost"), snap.get("cost_material"), snap.get("cost_labor"),
         snap.get("cost_outsource"), snap.get("cost_other"), quo_id)
    )
    if below_red and not is_manager:
        cur.execute(
            "UPDATE quotation SET status='待审批', approve_status='待审批', apply_reason=%s, "
            "       approve_by=NULL, approve_time=NULL, approve_remark=NULL WHERE quo_id=%s",
            (apply_reason[:200], quo_id)
        )
    elif below_red and is_manager:
        cur.execute(
            "UPDATE quotation SET approve_status='已通过', approve_by=%s, approve_time=NOW(), "
            "       approve_remark='管理者直接改价' WHERE quo_id=%s",
            (request.current_user["user_id"], quo_id)
        )
    conn.commit()
    cur.close(); conn.close()

    if below_red and not is_manager:
        return jsonify({
            "code": 200,
            "msg": "改后单价低于红线价，已提交管理者审批，审批通过后请自行转订单",
            "data": {"quo_id": quo_id, "total_amount": total_amount, "status": "待审批", "approval_required": True}
        })
    return jsonify({"code": 200, "msg": "报价单更新成功", "data": {"quo_id": quo_id, "total_amount": total_amount}})


# 删除报价单（已转订单的不允许删）
@app.route("/api/quotation/delete", methods=["POST"])
@require_role("SALES")
def quotation_delete():
    body = request.get_json(silent=True) or {}
    quo_id = body.get("quo_id")
    if not quo_id:
        return jsonify({"code": 400, "msg": "缺少 quo_id", "data": None})

    conn = get_db_conn()
    cur = conn.cursor(pymysql.cursors.DictCursor)
    cur.execute("SELECT status, created_by FROM quotation WHERE quo_id = %s", (quo_id,))
    quo = cur.fetchone()
    if not quo:
        cur.close(); conn.close()
        return jsonify({"code": 404, "msg": "报价单不存在", "data": None})

    # 业务员只能删本人创建的草稿
    if int(quo["created_by"] or 0) != int(request.current_user["user_id"]):
        cur.close(); conn.close()
        return jsonify({"code": 403, "msg": "只能删除本人创建的报价单", "data": None})

    # 删除只留给还没发出去的草稿：已确认、已失效、已转订单一律走作废，保留审计链
    if quo["status"] != "待确认":
        cur.close(); conn.close()
        return jsonify({
            "code": 400,
            "msg": f"当前状态【{quo['status']}】不能删除；报价单只能作废并保留记录，删除只用于未发出的草稿报价",
            "data": None
        })

    # 已被订单引用的报价单禁止删除
    cur.execute("SELECT order_id FROM sale_order WHERE quo_id = %s LIMIT 1", (quo_id,))
    if cur.fetchone():
        cur.close(); conn.close()
        return jsonify({"code": 400, "msg": "该报价单已生成订单，不能删除", "data": None})

    cur.execute("DELETE FROM quotation WHERE quo_id = %s", (quo_id,))
    conn.commit()
    cur.close(); conn.close()
    return jsonify({"code": 200, "msg": "报价单删除成功", "data": None})

# ========== 销售订单 编辑 / 删除 ==========

# 编辑订单（修改单价、数量、备注，自动重算金额；不允许改已收款金额）
@app.route("/api/order/update", methods=["POST"])
@require_role("MANAGER")
def order_update():
    body = request.get_json(silent=True) or {}
    order_id = body.get("order_id")
    if not order_id:
        return jsonify({"code": 400, "msg": "缺少 order_id", "data": None})

    order_price = body.get("order_price")
    order_num = body.get("order_num")
    remark = body.get("remark", "")

    conn = get_db_conn()
    cur = conn.cursor(pymysql.cursors.DictCursor)
    cur.execute("SELECT * FROM sale_order WHERE order_id = %s", (order_id,))
    order = cur.fetchone()
    if not order:
        cur.close(); conn.close()
        return jsonify({"code": 404, "msg": "订单不存在", "data": None})

    # 已成交订单改单价/数量等于改合同：只有还在「待发货」的单据允许改，
    # 已发货、已完成、已取消都要走作废/取消流程，避免悄悄改掉对客户承诺的金额
    if order["order_status"] != "待发货":
        cur.close(); conn.close()
        return jsonify({"code": 400,
                        "msg": "订单当前为「%s」，不能再改单价和数量；如客户要求变更，请取消后重新报价下单" % order["order_status"],
                        "data": None})
    if order.get("cancel_apply_status") == "待审批":
        cur.close(); conn.close()
        return jsonify({"code": 400, "msg": "该订单有取消申请待审批，暂不能修改", "data": None})

    try:
        order_price = float(order_price) if order_price is not None else float(order["order_price"])
        order_num = int(order_num) if order_num is not None else int(order["order_num"])
    except (TypeError, ValueError):
        cur.close(); conn.close()
        return jsonify({"code": 400, "msg": "单价或数量格式错误", "data": None})
    if order_price <= 0 or order_num <= 0:
        cur.close(); conn.close()
        return jsonify({"code": 400, "msg": "单价和数量必须大于 0", "data": None})
    order_amount = round(order_price * order_num, 2)

    # 若已有回款，新金额不能小于已收金额
    cur.execute("SELECT IFNULL(SUM(rec_money),0) AS paid FROM receive_record WHERE order_id = %s", (order_id,))
    paid = float(cur.fetchone()["paid"])
    if order_amount < paid:
        cur.close(); conn.close()
        return jsonify({"code": 400, "msg": f"订单金额不能小于已回款金额 {paid}", "data": None})

    cur.execute(
        """UPDATE sale_order SET order_price=%s, order_num=%s, order_amount=%s, remark=%s
           WHERE order_id=%s""",
        (order_price, order_num, order_amount, remark, order_id)
    )
    conn.commit()

    # 金额变化后重新计算付款状态
    cur.execute("SELECT IFNULL(SUM(rec_money),0) AS paid FROM receive_record WHERE order_id = %s", (order_id,))
    paid = float(cur.fetchone()["paid"])
    if paid <= 0:
        pay_status = "未收款"
    elif paid >= order_amount:
        pay_status = "已收款"
    else:
        pay_status = "部分收款"
    cur.execute("UPDATE sale_order SET pay_status = %s WHERE order_id = %s", (pay_status, order_id))
    conn.commit()

    cur.close(); conn.close()
    return jsonify({"code": 200, "msg": "订单更新成功", "data": {"order_id": order_id, "order_amount": order_amount, "pay_status": pay_status}})


# 删除订单：已成交单据不做物理删除，避免报价、应付、回款链路断裂
@app.route("/api/order/delete", methods=["POST"])
@require_role("MANAGER")
def order_delete():
    body = request.get_json(silent=True) or {}
    order_id = body.get("order_id")
    if not order_id:
        return jsonify({"code": 400, "msg": "缺少 order_id", "data": None})

    conn = get_db_conn()
    cur = conn.cursor(pymysql.cursors.DictCursor)
    cur.execute("SELECT order_id, order_no, order_status, quo_id FROM sale_order WHERE order_id = %s", (order_id,))
    order = cur.fetchone()
    if not order:
        cur.close(); conn.close()
        return jsonify({"code": 404, "msg": "订单不存在", "data": None})

    # 订单一旦成立就留档：有回款、有应付、或已过「待发货」的单据都不允许物理删除
    cur.execute("SELECT rec_id FROM receive_record WHERE order_id = %s LIMIT 1", (order_id,))
    if cur.fetchone():
        cur.close(); conn.close()
        return jsonify({"code": 400, "msg": "该订单已有回款记录，不能删除；如需终止请走取消流程", "data": None})
    cur.execute("SELECT ap_id FROM payable WHERE order_id = %s LIMIT 1", (order_id,))
    if cur.fetchone():
        cur.close(); conn.close()
        return jsonify({"code": 400, "msg": "该订单已生成应付台账，不能删除；如需终止请走取消流程", "data": None})
    if order["order_status"] not in ("待发货", "已取消"):
        cur.close(); conn.close()
        return jsonify({"code": 400,
                        "msg": "订单当前为「%s」，已进入履约过程，不能删除；请走取消流程" % order["order_status"],
                        "data": None})

    cur.execute("DELETE FROM sale_order WHERE order_id = %s", (order_id,))
    # 订单删掉后，原报价要退回「已确认」，否则这张报价永远卡在已转订单
    if order["quo_id"]:
        cur.execute("UPDATE quotation SET status='已确认' WHERE quo_id=%s AND status='已转订单'", (order["quo_id"],))
    conn.commit()
    cur.close(); conn.close()
    return jsonify({"code": 200, "msg": "订单删除成功", "data": None})

# ========== 收款记录 删除（删后自动重算订单付款状态） ==========
@app.route("/api/receive/delete", methods=["POST"])
@require_role("FINANCE")
def receive_delete():
    body = request.get_json(silent=True) or {}
    rec_id = body.get("rec_id")
    if not rec_id:
        return jsonify({"code": 400, "msg": "缺少 rec_id", "data": None})

    conn = get_db_conn()
    cur = conn.cursor(pymysql.cursors.DictCursor)
    cur.execute("SELECT * FROM receive_record WHERE rec_id = %s", (rec_id,))
    rec = cur.fetchone()
    if not rec:
        cur.close(); conn.close()
        return jsonify({"code": 404, "msg": "收款记录不存在", "data": None})

    order_id = rec["order_id"]
    cur.execute("DELETE FROM receive_record WHERE rec_id = %s", (rec_id,))

    # 删除后重新汇总该订单已收金额，回滚付款状态
    cur.execute("SELECT IFNULL(SUM(rec_money),0) AS paid FROM receive_record WHERE order_id = %s", (order_id,))
    paid = float(cur.fetchone()["paid"])
    cur.execute("SELECT order_amount FROM sale_order WHERE order_id = %s", (order_id,))
    order = cur.fetchone()
    order_amount = float(order["order_amount"]) if order else 0

    if paid <= 0:
        pay_status = "未收款"
    elif paid >= order_amount:
        pay_status = "已收款"
    else:
        pay_status = "部分收款"
    cur.execute("UPDATE sale_order SET pay_status = %s WHERE order_id = %s", (pay_status, order_id))

    conn.commit()
    cur.close(); conn.close()
    return jsonify({"code": 200, "msg": "收款记录已删除，订单付款状态已更新", "data": {"rec_id": rec_id, "pay_status": pay_status}})

# ========== 系统用户管理 ==========

# 用户列表（不返回密码）
@app.route("/api/user/list", methods=["GET"])
@require_role("ADMIN")
def user_list():
    page, page_size, offset = get_page_params()
    keyword = request.args.get("keyword", "")

    where = "WHERE 1=1"
    params = []
    if keyword:
        where += " AND (username LIKE %s OR real_name LIKE %s)"
        params.extend([f"%{keyword}%", f"%{keyword}%"])

    conn = get_db_conn()
    cur = conn.cursor(pymysql.cursors.DictCursor)
    cur.execute(f"SELECT COUNT(*) AS total FROM sys_user {where}", params)
    total = cur.fetchone()["total"]

    # 仅返回非敏感字段：role_code/status 供前端编辑回填与启停展示，严禁查询 password/password_hash
    cur.execute(
        f"SELECT user_id, username, real_name, role_code, status, create_time FROM sys_user {where} ORDER BY user_id DESC LIMIT %s OFFSET %s",
        params + [page_size, offset]
    )
    data = cur.fetchall()
    cur.close(); conn.close()

    return jsonify({
        "code": 200, "msg": "success",
        "data": {"list": data, "total": total, "page": page, "page_size": page_size,
                 "total_pages": (total + page_size - 1) // page_size}
    })


# 新增用户（密码 MD5 存储，与登录接口兼容）
@app.route("/api/user/add", methods=["POST"])
@require_role("ADMIN")
def user_add():
    body = request.get_json(silent=True) or {}
    username = body.get("username")
    password = body.get("password")
    real_name = body.get("real_name", "")
    role_code = body.get("role_code", "SALES")
    status = body.get("status", 1)

    if not username or not password:
        return jsonify({"code": 400, "msg": "用户名和密码不能为空", "data": None})

    if role_code not in ("ADMIN", "SALES", "FINANCE", "MANAGER"):
        return jsonify({"code": 400, "msg": "role_code 只能是 ADMIN/SALES/FINANCE/MANAGER", "data": None})

    pwd_md5 = hashlib.md5(password.encode("utf-8")).hexdigest()

    conn = get_db_conn()
    cur = conn.cursor(pymysql.cursors.DictCursor)
    try:
        cur.execute(
            "INSERT INTO sys_user (username, password, real_name, role_code, status) VALUES (%s, %s, %s, %s, %s)",
            (username, pwd_md5, real_name, role_code, status)
        )
        conn.commit()
        new_id = cur.lastrowid
    except pymysql.err.IntegrityError:
        conn.rollback()
        cur.close(); conn.close()
        return jsonify({"code": 400, "msg": "用户名已存在", "data": None})
    cur.close(); conn.close()

    return jsonify({"code": 200, "msg": "用户新增成功", "data": {"user_id": new_id, "username": username}})


# 重置密码
@app.route("/api/user/reset_pwd", methods=["POST"])
@require_role("ADMIN")
def user_reset_pwd():
    body = request.get_json(silent=True) or {}
    user_id = body.get("user_id")
    new_password = (body.get("new_password") or "").strip()
    if not user_id or not new_password:
        return jsonify({"code": 400, "msg": "缺少 user_id 或新密码", "data": None})
    # 密码规则：6-20 位，允许字母、数字与常用符号，不允许纯空格
    if len(new_password) < 6 or len(new_password) > 20:
        return jsonify({"code": 400, "msg": "密码长度需为 6-20 位", "data": None})

    pwd_md5 = hashlib.md5(new_password.encode("utf-8")).hexdigest()
    conn = get_db_conn()
    cur = conn.cursor(pymysql.cursors.DictCursor)
    cur.execute("UPDATE sys_user SET password = %s WHERE user_id = %s", (pwd_md5, user_id))
    affected = cur.rowcount
    conn.commit()
    cur.close(); conn.close()
    if not affected:
        return jsonify({"code": 404, "msg": "用户不存在", "data": None})
    return jsonify({"code": 200, "msg": "密码重置成功", "data": None})


# 修改用户资料（姓名 / 角色 / 状态）；不涉及密码，密码仍走 /api/user/reset_pwd
@app.route("/api/user/update", methods=["POST"])
@require_role("ADMIN")
def user_update():
    body = request.get_json(silent=True) or {}
    user_id = body.get("user_id")
    real_name = body.get("real_name", "")
    role_code = body.get("role_code", "")
    status = body.get("status", 1)

    if not user_id:
        return jsonify({"code": 400, "msg": "缺少 user_id", "data": None})
    try:
        user_id = int(user_id)
    except (TypeError, ValueError):
        return jsonify({"code": 400, "msg": "user_id 格式错误", "data": None})

    real_name = str(real_name or "").strip()
    if not real_name:
        return jsonify({"code": 400, "msg": "姓名不能为空", "data": None})

    if role_code not in ("ADMIN", "SALES", "FINANCE", "MANAGER"):
        return jsonify({"code": 400, "msg": "role_code 只能是 ADMIN/SALES/FINANCE/MANAGER", "data": None})

    try:
        status = int(status)
    except (TypeError, ValueError):
        return jsonify({"code": 400, "msg": "status 只能为 0 或 1", "data": None})
    if status not in (0, 1):
        return jsonify({"code": 400, "msg": "status 只能为 0（停用）或 1（启用）", "data": None})

    conn = get_db_conn()
    cur = conn.cursor(pymysql.cursors.DictCursor)
    cur.execute("SELECT user_id, username, role_code, status FROM sys_user WHERE user_id = %s", (user_id,))
    target = cur.fetchone()
    if not target:
        cur.close(); conn.close()
        return jsonify({"code": 404, "msg": "目标用户不存在", "data": None})

    # 管理员自我保护：不得停用或降级当前登录的自己，避免把自己锁在系统外
    current_id = request.current_user["user_id"]
    if user_id == current_id and (status != 1 or role_code != "ADMIN"):
        cur.close(); conn.close()
        return jsonify({"code": 400, "msg": "不能停用或降级当前登录的管理员账号", "data": None})

    cur.execute(
        "UPDATE sys_user SET real_name = %s, role_code = %s, status = %s WHERE user_id = %s",
        (real_name, role_code, status, user_id)
    )
    conn.commit()
    cur.close(); conn.close()

    # 返回体不含密码字段
    return jsonify({
        "code": 200,
        "msg": "用户资料已更新",
        "data": {
            "user_id": user_id,
            "username": target["username"],
            "real_name": real_name,
            "role_code": role_code,
            "status": status
        }
    })

# ========== 逾期应收预警 ==========
@app.route("/api/order/overdue", methods=["GET"])
@require_role("FINANCE", "MANAGER")
def order_overdue():
    page, page_size, offset = get_page_params()
    cus_id = request.args.get("cus_id", type=int)

    conditions = [
        "o.pay_status IN ('未收款', '部分收款')",
        "o.due_date < CURDATE()",
        "o.order_status != '已取消'"
    ]
    params = []
    if cus_id:
        conditions.append("o.cus_id = %s")
        params.append(cus_id)
    where_sql = "WHERE " + " AND ".join(conditions)

    conn = get_db_conn()
    cur = conn.cursor(pymysql.cursors.DictCursor)

    cur.execute("SELECT COUNT(*) AS total FROM sale_order o " + where_sql, params)
    total = cur.fetchone()["total"]

    cur.execute(
        "SELECT IFNULL(SUM(o.order_amount - IFNULL((SELECT SUM(r.rec_money) FROM receive_record r WHERE r.order_id = o.order_id), 0)), 0) AS overdue_amount "
        "FROM sale_order o " + where_sql,
        params
    )
    overdue_amount = float(cur.fetchone()["overdue_amount"])

    list_sql = (
        "SELECT o.order_id, o.order_no, o.cus_id, c.cus_name, o.style_id, s.style_name, "
        "o.order_amount, o.due_date, o.pay_status, DATEDIFF(CURDATE(), o.due_date) AS overdue_days, "
        "IFNULL((SELECT SUM(r.rec_money) FROM receive_record r WHERE r.order_id = o.order_id), 0) AS paid_amount, "
        "o.order_amount - IFNULL((SELECT SUM(r.rec_money) FROM receive_record r WHERE r.order_id = o.order_id), 0) AS receivable_amount "
        "FROM sale_order o "
        "LEFT JOIN customer c ON o.cus_id = c.cus_id "
        "LEFT JOIN bag_style s ON o.style_id = s.style_id "
        + where_sql +
        " ORDER BY overdue_days DESC LIMIT %s OFFSET %s"
    )
    list_params = list(params) + [page_size, offset]
    cur.execute(list_sql, list_params)
    data = cur.fetchall()

    cur.close()
    conn.close()

    return jsonify({
        "code": 200,
        "msg": "success",
        "data": {
            "list": data,
            "total": total,
            "page": page,
            "page_size": page_size,
            "total_pages": (total + page_size - 1) // page_size,
            "overdue_amount": overdue_amount
        }
    })

# ========== 订单导出 Excel ==========
@app.route("/api/order/export", methods=["GET"])
@require_role("SALES", "FINANCE", "MANAGER")
def order_export():
    cus_id = request.args.get("cus_id", type=int)
    pay_status = request.args.get("pay_status", "")

    where = "WHERE 1=1"
    params = []
    include_cancel = request.args.get("include_cancel", type=int, default=0)
    if not include_cancel:
        where += " AND o.order_status != '已取消'"
    # 业务员只能导出本人订单；财务/管理者导出全部
    if request.current_user["role_code"] == "SALES":
        where += " AND o.created_by = %s"
        params.append(request.current_user["user_id"])
    if cus_id:
        where += " AND o.cus_id = %s"
        params.append(cus_id)
    if pay_status:
        where += " AND o.pay_status = %s"
        params.append(pay_status)
    # 下单日期范围（YYYY-MM-DD，与页面时间筛选一致）
    start_date = (request.args.get("start_date") or "").strip()
    end_date = (request.args.get("end_date") or "").strip()
    day_re = re.compile(r"^\d{4}-\d{2}-\d{2}$")
    if day_re.match(start_date):
        where += " AND o.order_date >= %s"
        params.append(start_date)
    if day_re.match(end_date):
        where += " AND o.order_date <= %s"
        params.append(end_date)

    conn = get_db_conn()
    cur = conn.cursor(pymysql.cursors.DictCursor)
    cur.execute(f"""
        SELECT o.order_no, c.cus_name, s.style_name, o.order_price, o.order_num,
               o.order_amount, o.order_date, o.due_date, o.pay_status, o.remark
        FROM sale_order o
        LEFT JOIN customer c ON o.cus_id = c.cus_id
        LEFT JOIN bag_style s ON o.style_id = s.style_id
        {where}
        ORDER BY o.order_id DESC
    """, params)
    rows = cur.fetchall()
    cur.close(); conn.close()

    wb = Workbook()
    ws = wb.active
    ws.title = "销售订单"
    headers = ["订单编号", "客户名称", "款式名称", "单价", "数量", "订单金额", "下单日期", "到期日期", "付款状态", "备注"]
    data_rows = []
    for r in rows:
        data_rows.append([
            r["order_no"], r["cus_name"], r["style_name"],
            float(r["order_price"] or 0), r["order_num"], float(r["order_amount"] or 0),
            str(r["order_date"]), str(r["due_date"]), r["pay_status"], r["remark"] or ""
        ])
    # 与 /api/export/xlsx 共用同一套表头样式、列宽规则和金额格式
    _xlsx_write_sheet(ws, headers, data_rows, [16, 24, 22, 12, 8, 15, 13, 13, 11, 26])

    buf = BytesIO()
    wb.save(buf)
    buf.seek(0)

    filename = f"销售订单_{datetime.date.today().strftime('%Y%m%d')}.xlsx"
    return send_file(
        buf,
        as_attachment=True,
        download_name=filename,
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )


# ========== 审计日志（仅管理员可查；日志只增不改，管理员也不能删） ==========
@app.route("/api/audit/list", methods=["GET"])
@require_role("ADMIN")
def audit_list():
    page, page_size, offset = get_page_params()
    action = (request.args.get("action") or "").strip()
    username = (request.args.get("username") or "").strip()
    start = (request.args.get("start") or "").strip()
    end = (request.args.get("end") or "").strip()

    where = "WHERE 1=1"
    params = []
    if action:
        where += " AND action LIKE %s"
        params.append("%" + action + "%")
    if username:
        where += " AND (username LIKE %s OR real_name LIKE %s)"
        params.append("%" + username + "%")
        params.append("%" + username + "%")
    if start:
        where += " AND create_time >= %s"
        params.append(start + " 00:00:00")
    if end:
        where += " AND create_time <= %s"
        params.append(end + " 23:59:59")

    conn = get_db_conn()
    cur = conn.cursor(pymysql.cursors.DictCursor)
    cur.execute("SELECT COUNT(*) AS total FROM sys_audit_log " + where, params)
    total = cur.fetchone()["total"]
    cur.execute(
        "SELECT log_id, user_id, username, real_name, role_code, action, target, detail, ip, create_time "
        "FROM sys_audit_log " + where + " ORDER BY log_id DESC LIMIT %s OFFSET %s",
        params + [page_size, offset]
    )
    rows = cur.fetchall()
    cur.close()
    conn.close()

    for r in rows:
        if r.get("create_time") is not None:
            r["create_time"] = r["create_time"].strftime("%Y-%m-%d %H:%M:%S")

    return jsonify({
        "code": 200, "msg": "success",
        "data": {
            "list": rows, "total": total, "page": page,
            "page_size": page_size, "total_pages": (total + page_size - 1) // page_size
        }
    })


# ========== 参数配置：经营规则归管理者、技术参数归管理员 ==========
# 五元组依次为：参数键 / 显示名 / 单位类型 / 说明 / 归属分组（business 经营规则，system 系统参数）
_PARAM_META = [
    ("QUOTE_TARGET_MARGIN", "建议指导价毛利率", "percent",
     "报价建议指导价的毛利率口径：指导价 = 单位成本 ÷(1 - 该毛利率)，用于业务员报价参考", "business"),
    ("QUOTE_REDLINE_MARGIN", "红线毛利率", "percent",
     "报价低于该毛利率即触发红线提示，业务员不可直接保存，需管理者审批", "business"),
    ("ORDER_CANCEL_DAYS", "订单可取消天数", "day",
     "下单日起 N 天内允许业务员自行取消；超过视为已投产，只能由管理者按作废流程处理", "business"),
    ("EXPORT_MAX_ROWS", "单次导出上限（行）", "count",
     "单次导出表格的最大行数，超过请先筛选再分批导出", "system"),
]

# 分组 → 谁有权修改（业务规则只给管理者，技术参数只给管理员）
_PARAM_OWNER = {"business": "MANAGER", "system": "ADMIN"}


def _param_role_ok(group, role_code):
    return _PARAM_OWNER.get(group) == role_code


@app.route("/api/config/list", methods=["GET"])
@require_role("ADMIN", "MANAGER")
def config_list():
    role = request.current_user["role_code"]
    conn = get_db_conn()
    cur = conn.cursor(pymysql.cursors.DictCursor)
    cur.execute("SELECT cfg_key, cfg_value, remark, update_time FROM sys_config")
    saved = {r["cfg_key"]: r for r in cur.fetchall()}
    cur.close()
    conn.close()

    data = []
    for key, name, unit, desc, group in _PARAM_META:
        # 各角色只看自己负责的那一组，对方的参数不下发、不可见
        if not _param_role_ok(group, role):
            continue
        row = saved.get(key) or {}
        data.append({
            "key": key,
            "name": name,
            "unit": unit,
            "desc": desc,
            "group": group,
            "editable": True,
            "value": row.get("cfg_value") if row.get("cfg_value") not in (None, "") else _DEFAULT_PARAMS.get(key),
            "default": _DEFAULT_PARAMS.get(key),
            "update_time": row["update_time"].strftime("%Y-%m-%d %H:%M:%S") if row.get("update_time") else None
        })
    return jsonify({"code": 200, "msg": "success", "data": data})


@app.route("/api/config/update", methods=["POST"])
@require_role("ADMIN", "MANAGER")
def config_update():
    body = request.get_json(silent=True) or {}
    key = (body.get("key") or "").strip()
    value = body.get("value")
    meta = {m[0]: m for m in _PARAM_META}
    if key not in meta:
        return jsonify({"code": 400, "msg": "参数不存在：%s" % key, "data": None})
    # 经营规则只由管理者改，技术参数只由管理员改，谁都改不了对方那一栏
    group = meta[key][4]
    role = request.current_user["role_code"]
    if not _param_role_ok(group, role):
        owner = "管理者" if _PARAM_OWNER.get(group) == "MANAGER" else "系统管理员"
        return jsonify({"code": 403, "msg": "该参数由%s维护，当前角色只能查看" % owner, "data": None})
    try:
        value = float(value)
    except (TypeError, ValueError):
        return jsonify({"code": 400, "msg": "参数值必须是数字", "data": None})

    unit = meta[key][2]
    if unit == "percent":
        if value <= 0 or value >= 1:
            return jsonify({"code": 400, "msg": "毛利率请填小数（如 0.30 表示 30%），需在 0~1 之间", "data": None})
    if unit == "day":
        if value < 0 or value > 365 or value != int(value):
            return jsonify({"code": 400, "msg": "天数需为 0~365 的整数", "data": None})
        value = int(value)
    if unit == "count":
        if value < 100 or value > 100000 or value != int(value):
            return jsonify({"code": 400, "msg": "行数需为 100~100000 的整数", "data": None})
        value = int(value)

    # 业务约束：红线毛利率不能高于建议毛利率，先校验再落库
    conn = get_db_conn()
    cur = conn.cursor(pymysql.cursors.DictCursor)
    cur.execute("SELECT cfg_key, cfg_value FROM sys_config")
    merged = dict(_DEFAULT_PARAMS)
    for r in cur.fetchall():
        try:
            merged[r["cfg_key"]] = float(r["cfg_value"])
        except (TypeError, ValueError):
            pass
    merged[key] = float(value)
    if merged["QUOTE_REDLINE_MARGIN"] > merged["QUOTE_TARGET_MARGIN"]:
        cur.close()
        conn.close()
        return jsonify({
            "code": 400,
            "msg": "红线毛利率（%.0f%%）不能高于建议毛利率（%.0f%%），请先调整建议毛利率"
                   % (merged["QUOTE_REDLINE_MARGIN"] * 100, merged["QUOTE_TARGET_MARGIN"] * 100),
            "data": None
        })

    cur.execute(
        "INSERT INTO sys_config (cfg_key, cfg_value, remark, update_time, updated_by) "
        "VALUES (%s,%s,%s,NOW(),%s) "
        "ON DUPLICATE KEY UPDATE cfg_value=VALUES(cfg_value), update_time=NOW(), updated_by=VALUES(updated_by)",
        (key, str(value), meta[key][1], request.current_user["user_id"])
    )
    conn.commit()
    cur.close()
    conn.close()

    return jsonify({"code": 200, "msg": "参数已保存，立即生效", "data": {"key": key, "value": value}})


# ========== 通用表格导出（前端已算好的数据 → 规范 Excel，解决 CSV 里日期显示成 #### 的问题） ==========
_MONEY_KEYS = ("金额", "额", "价", "成本", "毛利", "收入", "回款", "余额", "应收", "应付", "合计")


def _xlsx_write_sheet(ws, headers, rows, widths=None):
    """把表头 + 数据写进一个工作表：表头着色冻结、列宽自适应、金额列两位小数、首行筛选。"""
    widths = widths or []
    ws.append([str(h)[:60] for h in headers])

    for r in rows:
        if not isinstance(r, list):
            continue
        line = []
        for v in r:
            if v is None:
                line.append("")
            elif isinstance(v, Decimal):
                line.append(float(v))
            elif isinstance(v, (int, float)) and not isinstance(v, bool):
                line.append(v)
            else:
                # 日期写成文本，避免 Excel 自动转日期后因列宽不足显示 ####
                line.append(str(v)[:500])
        ws.append(line)

    last_col = get_column_letter(max(1, len(headers)))
    last_row = max(1, ws.max_row)

    head_fill = PatternFill("solid", fgColor="14657A")
    head_font = Font(name="微软雅黑", size=10.5, bold=True, color="FFFFFF")
    body_font = Font(name="微软雅黑", size=10.5)
    thin = Side(style="thin", color="DDE5E9")
    for c in ws[1]:
        c.fill = head_fill
        c.font = head_font
        c.alignment = Alignment(horizontal="center", vertical="center")
        c.border = Border(bottom=thin)
    ws.row_dimensions[1].height = 24

    for row in ws.iter_rows(min_row=2, max_row=last_row):
        for c in row:
            c.font = body_font
            c.alignment = Alignment(vertical="center")

    # 金额列统一千分位两位小数
    for i, h in enumerate(headers, start=1):
        if not any(k in str(h) for k in _MONEY_KEYS):
            continue
        col = get_column_letter(i)
        for r in range(2, last_row + 1):
            cell = ws["%s%d" % (col, r)]
            if isinstance(cell.value, (int, float)) and not isinstance(cell.value, bool):
                cell.number_format = "#,##0.00"
        for r in range(2, last_row + 1):
            ws["%s%d" % (col, r)].alignment = Alignment(horizontal="right", vertical="center")

    for i, h in enumerate(headers, start=1):
        w = 14
        if i <= len(widths):
            try:
                w = float(widths[i - 1])
            except (TypeError, ValueError):
                w = 14
        else:
            hl = len(str(h))
            w = max(12, min(28, hl * 2 + 6))
            if any(k in str(h) for k in ("日期", "时间", "创建")):
                w = 14
            if any(k in str(h) for k in _MONEY_KEYS):
                w = max(w, 16)
        ws.column_dimensions[get_column_letter(i)].width = max(8, min(60, w))

    ws.freeze_panes = "A2"
    if len(headers) > 1 and last_row > 1:
        ws.auto_filter.ref = "A1:%s%d" % (last_col, last_row)


@app.route("/api/export/xlsx", methods=["POST"])
@require_role("SALES", "FINANCE", "MANAGER")
def export_xlsx():
    """导出规范 Excel。两种入参：
       1) headers/rows/widths —— 单表；
       2) sheets=[{name, headers, rows, widths}] —— 多工作表（看板、报表用）。
       仅业务/财务/管理者可用：系统管理员不接触业务数据，与权限矩阵保持一致。"""
    body = request.get_json(silent=True) or {}
    filename = (body.get("filename") or "导出数据").strip()[:60] or "导出数据"
    max_rows = int(sys_param("EXPORT_MAX_ROWS", 20000) or 20000)

    sheets_in = body.get("sheets")
    if sheets_in is not None:
        if not isinstance(sheets_in, list) or not sheets_in:
            return jsonify({"code": 400, "msg": "工作表列表不能为空", "data": None})
        jobs = []
        for s in sheets_in:
            if not isinstance(s, dict):
                continue
            hs = s.get("headers") or []
            rs = s.get("rows") or []
            if not isinstance(hs, list) or not hs:
                continue
            if not isinstance(rs, list):
                return jsonify({"code": 400, "msg": "行数据格式错误", "data": None})
            if len(rs) > max_rows:
                return jsonify({"code": 400, "msg": "单表最多导出 %d 行，请先筛选或分批导出" % max_rows,
                                "data": None})
            jobs.append((str(s.get("name") or "数据")[:28], hs, rs, s.get("widths") or []))
        if not jobs:
            return jsonify({"code": 400, "msg": "缺少表头", "data": None})
    else:
        headers = body.get("headers") or []
        rows = body.get("rows") or []
        if not isinstance(headers, list) or not headers:
            return jsonify({"code": 400, "msg": "缺少表头", "data": None})
        if not isinstance(rows, list):
            return jsonify({"code": 400, "msg": "行数据格式错误", "data": None})
        if len(rows) > max_rows:
            return jsonify({"code": 400, "msg": "单次最多导出 %d 行，请先筛选或分批导出" % max_rows,
                            "data": None})
        jobs = [(str(body.get("sheet_name") or "数据")[:28], headers, rows, body.get("widths") or [])]

    wb = Workbook()
    wb.remove(wb.active)
    used = set()
    for name, headers, rows, widths in jobs:
        title = re.sub(r'[\\/:*?\[\]]', "_", name) or "数据"
        base, n = title, 2
        while title in used:
            title = "%s%d" % (base[:26], n)
            n += 1
        used.add(title)
        ws = wb.create_sheet(title=title)
        _xlsx_write_sheet(ws, headers, rows, widths)

    buf = BytesIO()
    wb.save(buf)
    buf.seek(0)
    safe_name = re.sub(r'[\\/:*?"<>|]', "_", filename)
    return send_file(
        buf,
        as_attachment=True,
        download_name=f"{safe_name}.xlsx",
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )


# ========== 前端静态页面托管（Flask 同源提供页面 + 接口） ==========
# 效果：本机或局域网其他电脑浏览器打开 http://<本机IP>:5000 即可进入系统，
#       前端页面与 /api 接口同源，无需再单独双击 index.html 或传前端文件。
# 目录优先顺序：环境变量 > 程序同级 frontend > 上级 frontend/前端 > 本机开发路径
_BASE_DIR = os.path.dirname(os.path.abspath(__file__))
_FRONT_CANDS = [
    os.environ.get("BAG_FRONTEND_DIR"),
    os.path.join(_BASE_DIR, "frontend"),
    os.path.join(_BASE_DIR, "..", "frontend"),
    os.path.join(_BASE_DIR, "..", "前端"),
    r"C:\Users\Administrator\Desktop\bag-cost-web",
]
FRONTEND_DIR = next((p for p in _FRONT_CANDS if p and os.path.isdir(p)),
                    r"C:\Users\Administrator\Desktop\bag-cost-web")


@app.route("/")
def frontend_index():
    return send_from_directory(FRONTEND_DIR, "index.html")


@app.route("/<path:path>")
def frontend_static(path):
    # 未匹配到的 /api/* 仍返回 JSON，避免接口 404 变成 HTML 页面
    if path == "api" or path.startswith("api/"):
        return jsonify({"code": 404, "msg": "接口不存在：/%s" % path, "data": None}), 404
    return send_from_directory(FRONTEND_DIR, path)


if __name__ == "__main__":
    # host="0.0.0.0" 表示监听所有网卡，局域网内其他电脑可通过本机 IP 访问：
    #   http://<本机局域网IP>:5000
    # 如果只想自己电脑访问，改回 "127.0.0.1"
    # 公网穿透（cpolar）期间关闭 debug，避免 Werkzeug 调试器被公网利用导致远程代码执行；
    # 本地开发需要自动重载时可临时改回 debug=True，用完务必改回 False。
    app.run(host="0.0.0.0", port=5000, debug=False)

