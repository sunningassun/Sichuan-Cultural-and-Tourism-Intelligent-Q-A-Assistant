# main.py
import re
import os
import json
import asyncio
from typing import List
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request, Depends, Header, UploadFile, File
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles

from .auth import register_user, login_user, decode_token
from .memory_manager import retrieve_memories, extract_memories_from_conversation
from .session_manager import compress_session_history
from .database import (
    create_session, get_session, get_all_sessions, delete_session,
    get_messages, add_message, update_session_title,
    get_session_route_context, update_session_route_context,
    create_session_with_user, get_sessions_by_user, get_anonymous_sessions,
    get_connection, close_pool
)
from .models import (
    ChatRequest, ChatResponse, SessionOut, MessageOut,
    RegisterRequest, LoginRequest, TokenResponse
)
from .local_llm import generate_response, load_model
from .rag import retrieve_by_mode, hybrid_search
from .amap_api import geocode, get_weather, reset_amap_flag, was_amap_called, extract_city
from .node_bridge import driving_route, search_poi, travel_planner
from .config import AMAP_API_KEY, TOP_K
from .place_config import (
    get_standard_place, CITY_KEYWORDS, DEFAULT_CITY, PLACE_MAPPING,
    extract_places_from_query, STANDARD_PLACES, canonicalize_address
)
from .utils import extract_text_from_file, run_sync   # 新增 run_sync

# 技能模块导入
from .skills import register_all_skills, SkillRouter
from .skills.base import SkillResult
from .siliconflow_client import analyze_image, chat_completion as siliconflow_chat_completion, generate_image


os.makedirs("static/img", exist_ok=True)
_thread_pool = None

PLACE_HTML_FILES = [
    "都江堰.html", "都青线.html", "杜甫草堂.html", "峨眉山.html",
    "伏龙观.html", "佛教.html", "黄龙.html", "金沙遗址.html",
    "九皇山.html", "九寨沟.html", "宽窄巷子.html", "乐山大佛.html",
    "青城山.html", "三星堆.html", "蜀王.html", "望江楼.html",
    "武侯祠.html", "熊猫基地.html",
]

@asynccontextmanager
async def lifespan(app: FastAPI):
    global _thread_pool
    _thread_pool = ThreadPoolExecutor(max_workers=20)
    loop = asyncio.get_event_loop()
    await loop.run_in_executor(None, load_model)
    # 注册所有技能
    register_all_skills()
    if not AMAP_API_KEY:
        print("⚠️ 高德API密钥未配置，天气和地理编码将不可用")
    yield
    _thread_pool.shutdown(wait=True)
    close_pool()

app = FastAPI(lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"]
)
app.mount("/static", StaticFiles(directory="static"), name="static")

def add_place_routes():
    frontend_dir = Path(__file__).parent.parent / "frontend"
    for html_file in PLACE_HTML_FILES:
        file_path = frontend_dir / html_file
        if not file_path.exists():
            continue
        route_path = f"/{html_file.replace('.html', '')}"
        route_path_with_ext = f"/{html_file}"

        @app.get(route_path, response_class=HTMLResponse)
        async def place_page(fp=file_path):
            return FileResponse(fp)

        @app.get(route_path_with_ext, response_class=HTMLResponse)
        async def place_page_with_ext(fp=file_path):
            return FileResponse(fp)

add_place_routes()

@app.get("/")
async def root():
    backend_dir = Path(__file__).parent.resolve()
    frontend_path = backend_dir.parent / "frontend" / "index.html"
    if frontend_path.exists():
        return FileResponse(frontend_path)
    return {"error": f"找不到 {frontend_path}"}

async def get_current_user_id(authorization: str = Header(None)):
    if authorization and authorization.startswith("Bearer "):
        token = authorization.split(" ")[1]
        payload = decode_token(token)
        if payload:
            return payload.get("user_id")
    return None

@app.get("/sessions", response_model=List[SessionOut])
async def list_sessions(user_id: int = Depends(get_current_user_id)):
    if user_id:
        sessions = await run_sync(get_sessions_by_user, user_id)
    else:
        sessions = await run_sync(get_anonymous_sessions)
    return sessions

@app.post("/sessions/{session_id}")
async def create_session_api(session_id: str, title: str = "新对话", user_id: int = Depends(get_current_user_id)):
    existing = await run_sync(get_session, session_id)
    if existing:
        return existing
    if user_id:
        return await run_sync(create_session_with_user, session_id, user_id, title)
    else:
        return await run_sync(create_session, session_id, title)

@app.delete("/sessions/{session_id}")
async def delete_session_api(session_id: str):
    await run_sync(delete_session, session_id)
    return {"status": "success"}

@app.get("/sessions/{session_id}/messages", response_model=List[MessageOut])
async def get_session_messages(session_id: str):
    return await run_sync(get_messages, session_id)

@app.get("/api/places")
async def get_places():
    places = sorted(set(PLACE_MAPPING.values()))
    return {"places": places}

@app.get("/api/place/{place_name}")
async def get_place_detail(place_name: str):
    chunks = await run_sync(hybrid_search, place_name, 8)
    if not chunks:
        return {"name": place_name, "content": "<p>暂无详细介绍，请稍后再试。</p>", "chunks": []}
    content_html = "".join([f"<p>{chunk}</p>" for chunk in chunks])
    return {"name": place_name, "content": content_html, "chunks": chunks}

@app.get("/welcome", response_class=HTMLResponse)
async def welcome_page():
    frontend_path = Path(__file__).parent.parent / "frontend" / "welcome.html"
    if frontend_path.exists():
        return FileResponse(frontend_path)
    return HTMLResponse(content="欢迎页面未找到", status_code=404)

@app.post("/register")
async def register(req: RegisterRequest):
    result = await register_user(req.username, req.password, req.email)
    if not result["success"]:
        raise HTTPException(status_code=400, detail=result["error"])
    return {"message": "注册成功", "user_id": result["user_id"]}

@app.post("/login", response_model=TokenResponse)
async def login(req: LoginRequest):
    result = await login_user(req.username, req.password)
    if not result["success"]:
        raise HTTPException(status_code=401, detail=result["error"])
    return TokenResponse(token=result["token"], user_id=result["user_id"], username=result["username"])

frontend_dir = Path(__file__).parent.parent / "frontend"

@app.get("/login", response_class=HTMLResponse)
async def login_page():
    login_html = frontend_dir / "login.html"
    if login_html.exists():
        return login_html.read_text(encoding="utf-8")
    return HTMLResponse(content="登录页面未找到", status_code=404)

@app.get("/register", response_class=HTMLResponse)
async def register_page():
    register_html = frontend_dir / "register.html"
    if register_html.exists():
        return register_html.read_text(encoding="utf-8")
    return HTMLResponse(content="注册页面未找到", status_code=404)

MAX_FILE_SIZE = 5 * 1024 * 1024

@app.post("/upload-doc")
async def upload_document(file: UploadFile = File(...)):
    allowed = ['.pdf', '.docx', '.txt']
    if not any(file.filename.lower().endswith(ext) for ext in allowed):
        raise HTTPException(status_code=400, detail="只支持 .pdf, .docx, .txt 文件")
    content = await file.read()
    if len(content) > MAX_FILE_SIZE:
        raise HTTPException(status_code=400, detail=f"文件不能超过 {MAX_FILE_SIZE // (1024 * 1024)}MB")
    try:
        text = await extract_text_from_file(content, file.filename)
        if not text.strip():
            raise HTTPException(status_code=422, detail="文件内容为空或无法提取文本")
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return {
        "filename": file.filename,
        "content": text[:4000]
    }

def clean_query(query: str) -> str:
    """清理查询中的路线关键词（仅用于辅助，不再作为主逻辑）"""
    patterns = [r"规划一条路线", r"帮我规划", r"路线", r"怎么去", r"如何前往", r"求路线"]
    for pat in patterns:
        query = re.sub(pat, "", query)
    query = re.sub(r'[，,。？?！!；;]', ' ', query)
    return query.strip()

def extract_interests(query: str) -> List[str]:
    interests = []
    if "景点" in query:
        interests.append("景点")
    if "美食" in query:
        interests.append("美食")
    if "酒店" in query:
        interests.append("酒店")
    if not interests:
        interests = ["景点", "美食"]
    return interests

# ========== 快速关键词提取（规则优先，减少LLM调用） ==========
def fast_keyword_extract(query: str, max_keywords: int = 4) -> List[str]:
    """基于词性标注 + 标准地名库快速提取关键词。"""
    import jieba.posseg as pseg
    words = [word for word, flag in pseg.cut(query) if flag.startswith('n') and len(word) >= 2]
    canonical_words = []
    for w in words:
        c = canonicalize_address(w)
        if c and c not in canonical_words:
            canonical_words.append(c)
    if len(canonical_words) < 2:
        for w in words:
            if w not in canonical_words:
                canonical_words.append(w)
    keywords = canonical_words[:max_keywords]
    if len(keywords) >= 2:
        print(f"⚡ 快速提取关键词（规则）：{keywords}")
        return keywords
    return []

async def analyze_query_for_retrieval(query: str) -> List[str]:
    """使用 LLM 提取检索关键词，作为快速提取的备用方案。"""
    analysis_prompt = f"""你是一个检索助手。用户的问题是："{query}"

请分析这个问题，提取出需要从知识库中检索的核心实体或子主题。
要求：
- 输出一个 JSON 数组，包含至少 2 个，最多 4 个关键词。
- 如果问题涉及某个景点、人物、事件或概念，请拆解出它的主要组成部分、相关子实体或重要属性。
- 不要输出与问题无关的词。

只输出 JSON 数组，不要有其他文字。
"""
    messages = [
        {"role": "system", "content": "你是一个严谨的检索分析专家，只输出JSON数组。"},
        {"role": "user", "content": analysis_prompt}
    ]
    try:
        analysis_result, _, _ = await generate_response(
            messages,
            temperature=0.1,
            max_new_tokens=150
        )
        json_match = re.search(r'\[.*\]', analysis_result, re.DOTALL)
        if json_match:
            keywords = json.loads(json_match.group())
            if isinstance(keywords, list) and len(keywords) > 0:
                keywords = list(dict.fromkeys(keywords))[:3]
                print(f"🔍 LLM 提取关键词：{keywords}")
                return keywords
    except Exception as e:
        print(f"LLM 关键词提取失败：{e}")
    print("⚠️ 使用原始查询作为关键词")
    return [query[:50]]

# ========== 一日游行程生成（保留，因为可能被技能以外的逻辑调用） ==========
async def generate_travel_itinerary(session_id: str, destination: str) -> tuple[str, str]:
    start = "成都"
    start_canon = canonicalize_address(start)
    dest_canon = canonicalize_address(destination)
    start_loc = geocode(start_canon)
    dest_loc = geocode(dest_canon)
    if not start_loc or not dest_loc:
        return f"⚠️ 无法规划从 {start} 到 {destination} 的路线，请确认地名。", None

    result = driving_route(start_loc, dest_loc)
    if not result or not result.get("success") or not result.get("route"):
        return f"⚠️ 未能获取从 {start} 到 {destination} 的驾车路线。", None

    route = result["route"]
    dist_km = round(float(route.get("distance", 0)) / 1000, 2)
    dur_min = round(float(route.get("duration", 0)) / 60)
    steps = route.get("steps", [])
    step_summary = " → ".join(steps[:3]) + ("..." if len(steps) > 3 else "")
    map_link = result.get("mapLink")

    await run_sync(update_session_route_context, session_id, [start_canon, dest_canon])

    itinerary = f"""根据高德地图实时数据，为您规划从 {start} 到 {destination} 的一日游建议：

🚗 **交通方式**：驾车  
📏 总距离：约 {dist_km} 公里  
⏱ 预计行驶时间：约 {dur_min} 分钟  
🛣️ 主要路段：{step_summary}

📅 **一日游参考**：
- 建议早上 8:00 从 {start} 出发，约 {dur_min} 分钟后到达 {destination}。
- 到达后可游览 {destination} 景区核心景点。
- 下午 16:00 左右返程，约 {dur_min} 分钟返回 {start}。

⚠️ 注意：以上时间仅为驾车行驶时间，不含景区游览、休息和可能的拥堵。请根据实际情况安排。
"""
    return itinerary, map_link

async def generate_detailed_itinerary(session_id: str) -> tuple[str, str]:
    route_context = await run_sync(get_session_route_context, session_id)
    if len(route_context) < 2:
        return "❌ 尚未规划过行程，请先说“去都江堰一日游”。", None
    destination = route_context[-1]
    base_text, map_link = await generate_travel_itinerary(session_id, destination)

    chunks = await run_sync(hybrid_search, destination, 5)
    if chunks:
        detail_parts = ["\n📌 **景区详情（根据资料库）**："]
        for i, chunk in enumerate(chunks, 1):
            detail_parts.append(f"{i}. {chunk[:200]}...")
        detail_text = "\n".join(detail_parts)
    else:
        detail_text = "\n⚠️ 暂无更详细的景区资料，建议通过官方渠道查询。"

    full_answer = base_text + detail_text
    return full_answer, map_link

# ========== 主聊天接口 ==========
@app.post("/chat", response_model=ChatResponse)
async def chat_api(req: ChatRequest):
    try:
        reset_amap_flag()
        user_id = None
        if req.user_token:
            payload = decode_token(req.user_token)
            if payload:
                user_id = payload.get("user_id")
        session = await run_sync(get_session, req.session_id)
        if not session:
            if user_id:
                await run_sync(create_session_with_user, req.session_id, user_id)
            else:
                await run_sync(create_session, req.session_id)
        elif user_id and session.get("user_id") is None:
            conn = get_connection()
            with conn.cursor() as cur:
                cur.execute("UPDATE sessions SET user_id = %s WHERE id = %s", (user_id, req.session_id))
                conn.commit()

        messages = [msg.dict() for msg in req.messages]
        last_user_msg = next((m["content"] for m in reversed(messages) if m["role"] == "user"), "")
        if not last_user_msg and not req.image_base64:
            raise HTTPException(status_code=400, detail="未找到用户消息或图片")

        # ========== 1. 文生图意图判断（优先于一切） ==========
        is_image_gen = False
        if last_user_msg:
            # 灵活匹配：包含“生成”和“图片”或匹配关键词列表
            keywords = ["生成图片", "画一张", "创建图片", "文生图", "生成类似", "画个", "帮我画", "生成一张", "画图", "制图"]
            if ("生成" in last_user_msg and "图片" in last_user_msg) or any(kw in last_user_msg for kw in keywords):
                is_image_gen = True

        if is_image_gen:
            prompt = last_user_msg
            if req.image_base64:
                try:
                    ref_description = await analyze_image(
                        req.image_base64,
                        prompt="请描述这张图片的风格、内容、色彩、构图等，以便生成类似的图片。"
                    )
                    prompt = f"参考图片描述：{ref_description}\n用户要求：{last_user_msg}"
                except Exception as e:
                    print(f"分析参考图片失败: {e}")
            # 调用文生图
            data_url, img_url = await generate_image(prompt)
            if data_url:
                answer = f'已根据您的要求生成图片：<br><img src="{data_url}" style="max-width:100%; max-height:300px; border-radius:8px;">'
            else:
                answer = "抱歉，生成图片失败，请稍后重试。"
            # 保存消息
            await run_sync(add_message, req.session_id, "user", last_user_msg)
            await run_sync(add_message, req.session_id, "assistant", answer)
            # 更新会话标题
            sess = await run_sync(get_session, req.session_id)
            if sess and sess["title"] == "新对话":
                title = last_user_msg[:18] + ("..." if len(last_user_msg) > 18 else "")
                await run_sync(update_session_title, req.session_id, title)
            return ChatResponse(
                answer=answer,
                response_time=0.0,
                retrieved_chunks=None,
                amap_called=False,
                map_link=None
            )

        # ========== 2. 非文生图请求：继续原有流程 ==========
        # 压缩历史
        messages = await compress_session_history(req.session_id, messages, generate_response)

        # 图片处理（图生文）
        image_description = None
        if req.image_base64:
            try:
                image_description = await analyze_image(
                    req.image_base64,
                    prompt="请用简洁的中文描述这张图片的内容，50字以内"
                )
                if last_user_msg:
                    last_user_msg = f"【图片描述】{image_description}\n用户问题：{last_user_msg}"
                else:
                    last_user_msg = f"请根据图片描述回答：{image_description}"
            except Exception as e:
                print(f"图片分析失败: {e}")
                last_user_msg = f"（图片分析失败，请稍后重试）\n用户问题：{last_user_msg if last_user_msg else '无文本'}"

        # 记忆上下文
        memory_context = ""
        if user_id:
            memories = await retrieve_memories(user_id, last_user_msg)
            if memories:
                memory_lines = ["【根据你的历史偏好】"]
                for m in memories:
                    memory_lines.append(f"- {m['key']}: {m['value']}")
                memory_context = "\n".join(memory_lines)

        doc_content = getattr(req, 'doc_content', None)

        # 技能路由
        context = {
            "session_id": req.session_id,
            "user_id": user_id,
            "doc_content": doc_content,
            "messages": messages,
        }
        matched_skills = await SkillRouter.select_skills(last_user_msg, context)

        async def run_skill(skill):
            try:
                return skill.name, await skill.execute(last_user_msg, context)
            except Exception as e:
                print(f"技能 {skill.name} 执行失败: {e}")
                return skill.name, SkillResult(success=False, data=f"执行失败: {e}")

        tasks = [run_skill(s) for s in matched_skills]
        results = await asyncio.gather(*tasks)

        # 检查路线技能失败
        for name, res in results:
            if name == "route" and not res.success:
                if "请问您想去哪里" in res.data or "告知您的出发地点" in res.data:
                    await run_sync(add_message, req.session_id, "user", last_user_msg)
                    await run_sync(add_message, req.session_id, "assistant", res.data)
                    return ChatResponse(
                        answer=res.data,
                        response_time=0.0,
                        retrieved_chunks=None,
                        amap_called=was_amap_called(),
                        map_link=None
                    )
                await run_sync(add_message, req.session_id, "user", last_user_msg)
                await run_sync(add_message, req.session_id, "assistant", res.data)
                return ChatResponse(
                    answer=res.data,
                    response_time=0.0,
                    retrieved_chunks=None,
                    amap_called=was_amap_called(),
                    map_link=None
                )

        skill_outputs = []
        map_link = None
        for name, res in results:
            if res.success and res.data:
                skill_outputs.append(f"[{name}]\n{res.data}")
                if res.metadata and res.metadata.get("map_link"):
                    map_link = res.metadata["map_link"]

        has_route = any(name == "route" for name, _ in results)
        if has_route:
            skill_outputs = [out for out in skill_outputs if out.startswith("[route]")]

        # RAG 检索
        PER_KEYWORD_TOP_K = 2
        retrieved = []
        rag_context = ""
        if req.retrieval_mode != "none" and not has_route:
            query_for_keywords = doc_content if doc_content else last_user_msg
            keywords = fast_keyword_extract(query_for_keywords, max_keywords=4)
            if not keywords:
                keywords = await analyze_query_for_retrieval(query_for_keywords)
            keywords = keywords[:3]

            async def retrieve_for_kw(kw):
                try:
                    return await run_sync(retrieve_by_mode, kw, req.retrieval_mode, PER_KEYWORD_TOP_K)
                except Exception as e:
                    print(f"关键词 '{kw}' 检索异常：{e}")
                    return []
            tasks_rag = [retrieve_for_kw(kw) for kw in keywords]
            results_per_kw = await asyncio.gather(*tasks_rag)

            seen_texts = set()
            all_flat = []
            grouped_results = {}
            for kw, kw_results in zip(keywords, results_per_kw):
                filtered = []
                for chunk in kw_results:
                    fingerprint = chunk[:60].strip()
                    if fingerprint in seen_texts:
                        continue
                    seen_texts.add(fingerprint)
                    filtered.append(chunk)
                if filtered:
                    grouped_results[kw] = filtered
                    all_flat.extend(filtered)
                    print(f"  🔎 关键词 '{kw}' 检索到 {len(filtered)} 个有效片段")
                else:
                    print(f"  ⚠️ 关键词 '{kw}' 未检索到有效片段")

            if grouped_results:
                rag_context_parts = []
                for kw, chunks in grouped_results.items():
                    rag_context_parts.append(f"【关于“{kw}”的检索结果】")
                    for idx, chunk in enumerate(chunks, 1):
                        truncated = chunk[:200] + ("..." if len(chunk) > 200 else "")
                        rag_context_parts.append(f"({idx}) {truncated}")
                    rag_context_parts.append("")
                rag_context = "\n".join(rag_context_parts)
            retrieved = all_flat
            print(f"📚 分组检索完成，共 {len(grouped_results)} 个关键词，去重后总片段数 {len(all_flat)}")

        # 构建 system prompt
        system_parts = []
        if memory_context:
            system_parts.append(memory_context)
        if doc_content:
            system_parts.append(f"【用户上传的文档内容】\n{doc_content}")
        if rag_context:
            system_parts.append(rag_context)
        if skill_outputs:
            system_parts.append(f"【工具/实时数据结果】\n{chr(10).join(skill_outputs)}")

        if system_parts:
            system_prompt = (
                "\n\n".join(system_parts) +
                f"\n\n用户问题：{last_user_msg}\n"
                "请基于上面提供的资料（尤其是高德数据和检索结果）回答。不要编造信息。"
            )
        else:
            system_prompt = f"你是旅行助手。用户问：{last_user_msg}，不知道就说不知道。"

        final_messages = [{"role": "system", "content": system_prompt}] + messages

        print(f"=== SYSTEM PROMPT (前500字符) ===\n{system_prompt[:500]}\n...\n=== END ===")

        # 模型选择
        provider = getattr(req, 'model_provider', 'local')
        if provider == "siliconflow":
            answer = await siliconflow_chat_completion(
                final_messages,
                temperature=req.temperature,
                max_tokens=req.max_tokens
            )
            elapsed = 0.0
            output_tokens = 0
            if image_description:
                answer = f"（基于图片描述生成）\n\n{answer}"
        else:
            answer, elapsed, output_tokens = await generate_response(
                final_messages,
                temperature=req.temperature,
                max_new_tokens=req.max_tokens
            )
            if image_description:
                answer = f"（注：本地模型无法直接识别图片，以下回答基于图片的文字描述生成）\n\n{answer}"

        print(f"✅ 生成回复完成，耗时 {elapsed:.2f}s，输出 tokens: {output_tokens}")

        # 后处理替换编造交通方式
        route_output = next((out for out in skill_outputs if out.startswith("[route]")), None)
        if route_output and ("地铁" in answer or "公交" in answer or "高铁" in answer or "动车" in answer):
            answer = route_output.replace("[route]\n", "")
        if map_link and "查看地图" not in answer:
            answer += f"\n\n🗺️ 查看地图：{map_link}"

        if user_id:
            asyncio.create_task(extract_memories_from_conversation(user_id, last_user_msg, answer))

        await run_sync(add_message, req.session_id, "user", last_user_msg)
        await run_sync(add_message, req.session_id, "assistant", answer)

        session = await run_sync(get_session, req.session_id)
        if session and session["title"] == "新对话":
            title = last_user_msg[:18] + ("..." if len(last_user_msg) > 18 else "")
            await run_sync(update_session_title, req.session_id, title)

        return ChatResponse(
            answer=answer,
            response_time=elapsed,
            retrieved_chunks=retrieved if retrieved else None,
            amap_called=was_amap_called(),
            map_link=map_link
        )
    except Exception as e:
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=f"服务异常：{str(e)}")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)