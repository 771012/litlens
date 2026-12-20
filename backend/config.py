"""后端配置"""
from typing import List


class Settings:
    # CORS 允许的前端地址
    cors_origins: List[str] = [
        "http://localhost:5173",  # Vite 开发服务器
        "http://localhost:3000",  # 备用端口
        "http://127.0.0.1:5173",
        "http://127.0.0.1:3000",
    ]


settings = Settings()
