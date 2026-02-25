
import base64
from fastapi import FastAPI, Request
import requests
import os
import uvicorn
from fastapi.middleware.cors import CORSMiddleware

# =============================
# 配置
# =============================
QWEN_API_KEY = "*********************************"  # 在命令行 export/set QWEN_API_KEY=xxx
QWEN_API_URL = "********************************************************************"

GEMINI_API_KEY= "*****************************************************"


AZURE_DEVOPS_ORG_URL = "*************************************"  #
AZURE_DEVOPS_PROJECT = "****************"  # 例如 MyProject
AZURE_DEVOPS_PAT = "************************************************"  # Azure DevOps Personal Access Token



app = FastAPI()
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # 允许所有前端域名（开发时可以这么写）
    allow_credentials=True,
    allow_methods=["*"],  # 允许所有方法 (POST, GET, OPTIONS...)
    allow_headers=["*"],  # 允许所有头
)
# 通义千问调用
def call_qwen(messages):
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {QWEN_API_KEY}"
    }
    payload = {
        "model": "qwen-plus",
        "messages": messages,
        "temperature": 0.7
    }
    resp = requests.post(QWEN_API_URL, headers=headers, json=payload)
    if resp.status_code != 200:  
        raise Exception(f"Qwen API error: {resp.status_code} {resp.text}")
    # print("RAW RESPONSE:", resp.json())
    return resp.json()["choices"][0]["message"]["content"]


# Gemini 调用
def call_gemini(messages):
    headers = {
        "Content-Type": "application/json",
        "X-goog-api-key": GEMINI_API_KEY
    }

    # 把 OpenAI 风格的 messages 转换成 Gemini 的 contents
    contents = []
    for msg in messages:
        contents.append({
            "role": "user" if msg["role"] == "user" else "model",
            "parts": [{"text": msg["content"]}]
        })

    payload = {
        "contents": contents
    }

    resp = requests.post(
        "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent",
        headers=headers,
        json=payload
    )

    if resp.status_code != 200:
        raise Exception(f"Gemini API error: {resp.status_code} {resp.text}")

    # Gemini 返回的结构和 Qwen 不同，这里取出 text
    return resp.json()["candidates"][0]["content"]["parts"][0]["text"]







def summarize_builds(builds):
    """只保留关键信息，减少传给 LLM 的长度"""
    simplified = []
    for b in builds:
        simplified.append({
            "name": (b.get("definition")).get("name"),
            "id": b.get("id"),
            "buildNumber": b.get("buildNumber"),
            "result": b.get("result"),
            "finishTime": b.get("finishTime")
        })
    return simplified


# Azure DevOps API 调用
def query_pipelines_from_azure(devops_query: str):
    # 构造 Basic Auth 头
    auth_str = f":{AZURE_DEVOPS_PAT}"
    auth_bytes = base64.b64encode(auth_str.encode("ascii")).decode("ascii")
    headers = {
        "Authorization": f"Basic {auth_bytes}"
    }

    url = f"{AZURE_DEVOPS_ORG_URL}/{AZURE_DEVOPS_PROJECT}/_apis/build/builds?api-version=7.0"

    if "fail" in devops_query.lower():
        url += "&resultFilter=failed"
    elif "success" in devops_query.lower():
        url += "&resultFilter=succeeded"

    response = requests.get(url, headers=headers, timeout=30)
    if response.status_code != 200:
        return f"Azure DevOps API Error: {response.status_code} {response.text}"

    builds = response.json().get("value", [])
    return builds

@app.post("/query")
async def query(request: Request):
    data = await request.json()
    user_question = data.get("q", "")

    # Step 1: 生成查询指令
    prompt = f"""
    You are an assistant for Azure DevOps. The user question is: "{user_question}".
    Decide which Azure DevOps query should be executed.
    Your response should be a short English command for the query, for example:
    - "list failed pipelines today"
    - "list succeeded pipelines in last 3 days"
    - "list all pipelines for main branch"

    Just return the command.
    """
    # devops_query = call_qwen([
    devops_query = call_gemini([
        {"role": "system", "content": "You are an Azure DevOps assistant."},
        {"role": "user", "content": prompt}
    ]).strip()

    # Step 2: 调 Azure API
    builds = query_pipelines_from_azure(devops_query)
    print(builds)
    simplied_builds = summarize_builds(builds)
    print(simplied_builds)

    # Step 3: 总结结果
    prompt2 = f"""
    The user asked: "{user_question}".
    The query result is: {simplied_builds}.
    Answer the user in clear, natural English with a summary and key details.
    """
    # final_answer = call_qwen([
    final_answer = call_gemini([
        {"role": "system", "content": "You are an Azure DevOps assistant."},
        {"role": "user", "content": prompt2}
    ]).strip()

    return {"answer": final_answer}


@app.post("/test")
async def test(request: Request):
    data = await request.json()
    user_question = data.get("q", "")

    prompt = f"""
    The user asked: "{user_question}".
    Please output the full result without summarizing or using '...'.
    Do not shorten the output.
    """

    # final_answer = call_qwen([
    final_answer = call_gemini([
        {"role": "system", "content": "You are a helpful assistant."},
        {"role": "user", "content": prompt}
    ])

    return {"answer": final_answer}



if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8000)





