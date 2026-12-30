# db.py
import pymysql
from config import DB_CONFIG

def get_db_conn():
    conn = pymysql.connect(**DB_CONFIG)
    return conn
