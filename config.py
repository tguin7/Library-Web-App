import os
from dotenv import load_dotenv
load_dotenv()
DB_CONFIG = dict(host=os.getenv('DB_HOST', '127.0.0.1'),
                 port=int(os.getenv('DB_PORT', '3306')),
                 user=os.getenv('DB_USER', 'root'),
                 password=os.getenv('DB_PASSWORD', ''),
                 database=os.getenv('DB_NAME', 'pinecrest_library'),
                 charset='utf8mb4', autocommit=False)
SECRET_KEY = os.getenv('SECRET_KEY')
