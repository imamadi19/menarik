# ChatGPT 自动化 UPI 升级流程 - 开发者指南

本项目是一个定制化的集成方案，旨在通过程序自动化完成 ChatGPT Plus/Team 升级流程，并使用印度的 **UPI** 支付方式（具体为直接生成 UPI 二维码）。它支持利用各地区的优惠活动（如日本/巴西的免费试用），并无需通过浏览器自动化脚本即可在自定义代码中完成支付确认。

---

## 1. 项目目录结构

在 `UPI/` 目录下，该项目主要由以下 4 个文件组成：

*   **`index.html`**：前端仪表盘界面。提供输入 ChatGPT Access Token、浏览器 Session Cookies、账单信息、优惠活动 ID 以及双代理（Dual Proxy）配置的表单，并向本地 Python 服务器发起 API 请求。
*   **`server.py`**：使用 Python 标准库 `ThreadingHTTPServer` 构建的轻量级后端服务器。它负责托管前端网页，并作为代理桥梁提供两个核心 API 接口：
    *   `POST /api/checkout`（初始化生成 Stripe 结账会话）
    *   `POST /api/upi-qr`（配置税务国家、绑定支付方式、提交 ChatGPT 后端审批并获取 UPI 二维码）
*   **`chatgpt_checkout.py`**：核心支付引擎。包含底层的 HTTP 请求逻辑、代理格式规范化，并负责协调和执行向 ChatGPT 与 Stripe 后端发起的一系列 API 请求。
*   **`debug_trace.jsonl`**：结构化的 JSON Lines 格式日志文件。自动记录所有外发请求与响应的精确时间戳、步骤名称、请求 URL、Headers 以及原始 JSON Payload，用于深度调试。

---

## 2. 核心结账与支付流程

由于 ChatGPT 的结账会话在 Stripe 执行扣款前需要 OpenAI 后端的“人工审批”（Manual Approval），整个工作流被设计为以下两个步骤，以绕过地区限制与安全风控检测：

```mermaid
sequenceDiagram
    participant UI as 仪表盘前端 (UI)
    participant Backend as Python 后端
    participant GPT as ChatGPT Backend
    participant Stripe as Stripe 接口

    Note over UI,GPT: 阶段 1：创建结账会话 (优惠代理: 日本/巴西等 IP)
    UI->>Backend: 请求 /api/checkout (Payload + 优惠代理)
    Backend->>GPT: POST /backend-api/payments/checkout (使用日本/巴西代理)
    GPT-->>Backend: 返回 Stripe session_id (cs_live_...) 与公钥 (public_key)
    Backend-->>UI: 返回结账会话元数据

    Note over UI,Stripe: 阶段 2：支付确认与审批 (支付代理: 印度 IP)
    UI->>Backend: 请求 /api/upi-qr (Session ID + Cookies + 印度代理)
    Backend->>Stripe: POST /v1/payment_pages/{id} (更新税务地区为印度)
    Backend->>Stripe: POST /v1/payment_pages/{id}/confirm (绑定 'upi' 支付方式)
    Backend->>GPT: POST /backend-api/payments/checkout/approve (携带 oai-sc 凭证通过 Sentinel 审批)
    Note over Backend,GPT: 转发 Cookie 以验证浏览器会话并绕过 CF Turnstile 人机验证
    Backend->>Stripe: GET /v1/payment_pages/{id} (轮询会话状态)
    Stripe-->>Backend: 返回实时生成的 UPI 二维码数据 (SVG/PNG 地址)
    Backend-->>UI: 渲染并展示二维码
```

### 阶段 1：初始化结账会话
1. 前端发起 `POST /api/checkout`，传送用户的 `accessToken` 及订阅方案参数。
2. 后端服务器使用 **优惠代理（如日本或巴西 IP）** 将请求转发至 ChatGPT 的 `/checkout` 接口。这是必须的，因为 ChatGPT 会根据请求的 IP 归属地来校验该账户是否有资格参与特定地区的优惠活动（如 1 个月免费试用）。
3. 请求成功后，ChatGPT 将返回 Stripe 结账会话 ID (`cs_live_...`)、客户端密钥（client secret）以及 Stripe 公钥 (`pk_live_...`)。

### 阶段 2：UPI 支付确认与 Sentinel 审批
1. 前端调用 `POST /api/upi-qr`，传送结账会话详情、账单信息、用户的浏览器 Cookies 以及 **支付代理（印度 IP）**。
2. 此阶段的所有后续步骤均通过 **印度代理 IP** 发送，以支持绑定印度本地 of the UPI 支付方式。
3. **步骤 2.1（Stripe 税务更新）**：向 Stripe 的 payment pages 接口发送 POST 请求，将账单地址和客户税务国家更新为印度 (`IN`)。
4. **步骤 2.2（Stripe 绑定支付方式）**：向 Stripe 的 `/confirm` 接口发送 POST 请求，指定绑定 `upi` 支付类型。此时，由于 OpenAI 的自定义结账机制强制要求人工审批，Stripe 会将结账尝试状态变更为 `requires_approval`（等待审批）。
5. **步骤 2.3（ChatGPT Sentinel 审批）**：向 ChatGPT 的 `/payments/checkout/approve` 接口发送 POST 请求。**关键在于：该请求必须携带浏览器抓取到的 Cookie 头部字段**（其中包含 Turnstile 动态生成的 `oai-sc` 安全凭证）。ChatGPT 后端 Sentinel 验证通过后，将结账会话标记为已批准。
6. **步骤 2.4（轮询 Stripe 获取二维码）**：后端轮询 Stripe 的会话状态。一旦检测到 OpenAI 后端已批准该会话，Stripe 将立即继续下一步操作，并返回实时生成的 UPI 二维码图片链接 (`next_action.upi_handle_redirect_or_display_qr_code.qr_code.image_url_png`)。
7. 后端将提取到的二维码数据返回给前端展示，用户扫码即可完成升级支付。
