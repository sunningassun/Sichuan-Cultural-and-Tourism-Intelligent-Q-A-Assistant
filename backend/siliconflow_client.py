# siliconflow_client.py
import os
import base64
import httpx
from openai import OpenAI
from typing import Optional, List, Dict, Any
from .config import SILICONFLOW_API_KEY
import time
from pathlib import Path

# 硅基流动配置
SILICONFLOW_BASE_URL = "https://api.siliconflow.cn/v1"

# 模型配置
VISION_MODEL = "Qwen/Qwen-VL-Cha"  # 图生文模型
TEXT_TO_IMAGE_MODEL = "Qwen/Qwen-Image"  # 文生图模型

# 初始化 OpenAI 兼容客户端
_client = None


def get_client():
    global _client
    if _client is None:
        if not SILICONFLOW_API_KEY:
            raise ValueError("SILICONFLOW_API_KEY 未配置，请在 .env 文件中设置")
        _client = OpenAI(
            api_key=SILICONFLOW_API_KEY,
            base_url=SILICONFLOW_BASE_URL
        )
    return _client


# siliconflow_client.py 修改部分
import httpx
import base64

async def generate_image(prompt: str, size: str = "1024x1024") -> tuple[Optional[str], Optional[str]]:
    client = get_client()
    try:
        response = client.images.generate(
            model=TEXT_TO_IMAGE_MODEL,
            prompt=prompt,
            size=size,
            n=1
        )
        image_url = response.data[0].url
        print(f"🎨 图片生成成功: {prompt[:50]}... -> {image_url}")

        async with httpx.AsyncClient(timeout=30.0) as http_client:
            img_resp = await http_client.get(image_url)
            if img_resp.status_code == 200:
                # 保存到本地
                os.makedirs("static/generated", exist_ok=True)
                timestamp = int(time.time())
                filename = f"generated_{timestamp}.png"
                filepath = os.path.join("static/generated", filename)
                with open(filepath, "wb") as f:
                    f.write(img_resp.content)
                local_url = f"/static/generated/{filename}"
                return local_url, image_url
            else:
                print(f"⚠️ 下载图片失败，状态码 {img_resp.status_code}")
                return None, image_url
    except Exception as e:
        print(f"❌ 文生图失败: {e}")
        return None, None


async def generate_image_base64(prompt: str, size: str = "1024x1024") -> Optional[str]:
    """
    文生图（返回 base64 编码）
    部分模型可能直接返回 base64，此函数作为备选
    """
    # 如果官方API支持 base64 返回，可以在这里实现
    # 目前先调用上面的URL版本
    return await generate_image(prompt, size)


async def analyze_image(image_data: str, prompt: str = "请详细描述这张图片的内容") -> str:
    """
    图生文：分析图片内容，返回文本描述

    Args:
        image_data: 图片的 base64 编码（不含 data:image/xxx;base64, 前缀）
        prompt: 用户对图片的提问

    Returns:
        模型对图片的分析结果
    """
    client = get_client()

    # 构建图片 URL（base64 格式）
    # 假设传入的是纯 base64，需要补充前缀
    if not image_data.startswith("data:image"):
        # 尝试检测图片格式（简单判断）
        if image_data.startswith("/9j/"):
            mime_type = "image/jpeg"
        elif image_data.startswith("iVBOR"):
            mime_type = "image/png"
        else:
            mime_type = "image/jpeg"
        image_url = f"data:{mime_type};base64,{image_data}"
    else:
        image_url = image_data

    try:
        response = client.chat.completions.create(
            model=VISION_MODEL,
            messages=[
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "image_url",
                            "image_url": {
                                "url": image_url
                            }
                        },
                        {
                            "type": "text",
                            "text": prompt
                        }
                    ]
                }
            ],
            temperature=0.7,
            max_tokens=1024
        )

        result = response.choices[0].message.content
        print(f"🖼️ 图片分析完成: {result[:100]}...")
        return result

    except Exception as e:
        print(f"❌ 图片分析失败: {e}")
        return f"抱歉，分析图片时出错了：{str(e)}"


async def analyze_image_from_url(image_url: str, prompt: str = "请详细描述这张图片的内容") -> str:
    """
    图生文：通过图片URL分析图片内容

    Args:
        image_url: 图片的公网可访问URL
        prompt: 用户对图片的提问

    Returns:
        模型对图片的分析结果
    """
    client = get_client()

    try:
        response = client.chat.completions.create(
            model=VISION_MODEL,
            messages=[
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "image_url",
                            "image_url": {
                                "url": image_url
                            }
                        },
                        {
                            "type": "text",
                            "text": prompt
                        }
                    ]
                }
            ],
            temperature=0.7,
            max_tokens=1024
        )

        return response.choices[0].message.content

    except Exception as e:
        print(f"❌ 图片URL分析失败: {e}")
        return f"抱歉，分析图片时出错了：{str(e)}"


async def chat_with_image(
        image_data: str,
        user_question: str,
        conversation_history: List[Dict] = None
) -> str:
    """
    多模态对话：结合图片和对话历史进行问答

    Args:
        image_data: 图片的 base64 编码
        user_question: 用户当前问题
        conversation_history: 对话历史列表

    Returns:
        模型的回答
    """
    client = get_client()

    # 构建图片URL
    if not image_data.startswith("data:image"):
        if image_data.startswith("/9j/"):
            mime_type = "image/jpeg"
        elif image_data.startswith("iVBOR"):
            mime_type = "image/png"
        else:
            mime_type = "image/jpeg"
        image_url = f"data:{mime_type};base64,{image_data}"
    else:
        image_url = image_data

    # 构建消息列表
    messages = []

    if conversation_history:
        messages.extend(conversation_history)

    # 添加当前用户消息（包含图片和文本）
    messages.append({
        "role": "user",
        "content": [
            {"type": "image_url", "image_url": {"url": image_url}},
            {"type": "text", "text": user_question}
        ]
    })

    try:
        response = client.chat.completions.create(
            model=VISION_MODEL,
            messages=messages,
            temperature=0.7,
            max_tokens=2048
        )

        return response.choices[0].message.content

    except Exception as e:
        print(f"❌ 多模态对话失败: {e}")
        return f"抱歉，处理请求时出错了：{str(e)}"

# 文本对话模型（根据需要修改）
TEXT_MODEL = "deepseek-ai/DeepSeek-V4-Flash"   # 硅基流动支持的模型

async def chat_completion(
    messages: List[Dict[str, str]],
    temperature: float = 0.7,
    max_tokens: int = 2048,
    top_p: float = 0.9
) -> str:
    """
    纯文本对话，调用硅基流动 API
    messages: 标准 OpenAI 消息格式 [{"role": "user", "content": "..."}]
    """
    client = get_client()
    try:
        response = client.chat.completions.create(
            model=TEXT_MODEL,
            messages=messages,
            temperature=temperature,
            max_tokens=max_tokens,
            top_p=top_p
        )
        return response.choices[0].message.content
    except Exception as e:
        print(f"❌ 硅基流动文本对话失败: {e}")
        return f"抱歉，模型调用失败：{str(e)}"