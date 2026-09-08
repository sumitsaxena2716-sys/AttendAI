import os
from dotenv import load_dotenv

load_dotenv()


class Config:
    SECRET_KEY = "attendai-development-key"

    MYSQL_HOST = "127.0.0.1"
    MYSQL_PORT = 3306
    MYSQL_USER = "root"
    MYSQL_PASSWORD = os.getenv("MYSQL_PASSWORD")
    MYSQL_DATABASE = "attendai_db"