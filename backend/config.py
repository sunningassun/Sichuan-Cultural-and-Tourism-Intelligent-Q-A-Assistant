import os
from dotenv import load_dotenv

load_dotenv()

AMAP_API_KEY = os.getenv("AMAP_API_KEY", "*******************")
LOCAL_MODEL_PATH = os.getenv("LOCAL_MODEL_PATH", "*********************")
# LOCAL_MODEL_PATH = os.getenv("LOCAL_MODEL_PATH", "************")
LOCAL_EMBEDDING_MODEL = os.getenv("LOCAL_EMBEDDING_MODEL", "./my_model")

# LoRA 微调参数路径（LlamaFactory 导出目录）
LORA_ADAPTER_PATH = os.getenv("LORA_ADAPTER_PATH", "****************")
# LORA_ADAPTER_PATH = os.getenv("LORA_ADAPTER_PATH", r"*****************")
USE_LORA = os.getenv("USE_LORA", "true").lower() == "true"   # 是否启用 LoRA

# ========== 硅基流动 API 配置 ==========
SILICONFLOW_API_KEY = os.getenv("SILICONFLOW_API_KEY", "*************************")
if not SILICONFLOW_API_KEY:
    print("⚠️ 警告: SILICONFLOW_API_KEY 未设置，多模态功能将不可用")

# RAG 相关（已移除 faiss 索引路径）
SEMANTIC_WEIGHT = 0.5
KEYWORD_WEIGHT = 0.3         # 长度加分上限（超过此值不再增加）
TOP_K = 8
# MySQL 向量库配置
MYSQL_CONFIG = {
    "host": "localhost",
    "user": "root",
    "password": "*************",
    "database": "*****************",
    "charset": "utf8mb4"
}

# 生成
DEFAULT_TEMPERATURE = 0.7
DEFAULT_MAX_TOKENS = 2048

# JWT 配置
JWT_SECRET_KEY = os.getenv("JWT_SECRET_KEY","*************************")
JWT_ALGORITHM = "***********"
JWT_EXPIRE_HOURS = 24

# 记忆与摘要配置
MEMORY_RETRIEVAL_LIMIT = 5
MAX_SESSION_TOKENS = 4096
SUMMARY_TRIGGER_TOKENS = 3000