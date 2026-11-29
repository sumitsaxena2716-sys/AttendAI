import mysql.connector
from mysql.connector import Error
from config import Config


def get_db_connection():
    if not Config.MYSQL_PASSWORD:
        return None
    try:
        return mysql.connector.connect(
            host=Config.MYSQL_HOST,
            port=Config.MYSQL_PORT,
            user=Config.MYSQL_USER,
            password=Config.MYSQL_PASSWORD,
            database=Config.MYSQL_DATABASE,
            connection_timeout=5,
            autocommit=False,
        )
    except Error:
        # Never expose connection details or credentials to the browser/log output.
        return None
