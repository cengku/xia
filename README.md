# 多平台素材提取

粘贴一条分享链接，拿回**无水印**的视频与图文原图，支持多选打包下载。

当前支持抖音（视频 / 图集 / 实况 / BGM）、小红书（图文 / 视频）。视频号因技术限制未启用，见文末。

---

## 快速开始

### 本地运行

```bash
cd src
pip install -r requirements.txt
pip install --no-deps "git+https://github.com/Cloxl/xhshow.git"   # 小红书签名，可选
python -m playwright install chromium                              # cookie 铸造，可选

cp .env.example .env          # 填入 SECRET_KEY，cookie 可留空
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

打开 http://127.0.0.1:8000 即可使用。

### Docker

```bash
cp src/.env.example .env   # 改一下 SECRET_KEY
docker compose up -d --build
```

### 自检

```bash
cd src
python selftest.py                          # 检查依赖、签名、cookie
python selftest.py "你的分享链接"            # 跑完整解析链路
```

---

## 配置

| 变量 | 说明 |
|---|---|
| `SECRET_KEY` | 下载代理令牌的 HMAC 密钥，**必须改** |
| `DOUYIN_COOKIE` | 可选。默认走分享页通道，**不需要 cookie**；填了会额外尝试 web 接口（需完整登录态） |
| `XHS_COOKIE` | 小红书 `a1` + `web_session`，留空则自动用浏览器铸造 |
| `CACHE_TTL` | 解析结果缓存秒数，默认 24h |
| `TOKEN_TTL` | 下载链接有效期，默认 10 分钟 |
| `XHS_MIN_INTERVAL` | 小红书请求最小间隔，默认 1s，别调小 |

Cookie 获取：浏览器登录后 F12 → Application → Cookies，把整串复制过来。

---

## 关键设计

**无水印不是图像处理。** 抖音的 `play_addr` 里 `/playwm/` 是水印流，换成 `/play/` 就是原始文件；小红书图片 URL 的 `!nd_dft_wlteh_webp_3` 是 CDN 转码指令，截断即原图。代码不做任何视频转码。

**所有下载走后端代理。** 前端拿到的 `medias[].url` 是 `/api/dl/<token>`，token 由 HMAC 签名并带过期时间。上游 CDN 校验 Referer，浏览器直连必然 403，所以必须由后端带正确 Referer 转发，同时透传 `Range` 以支持断点续传。这也避免了服务被人当免费代理刷。

**解析通道有降级。** 抖音依次尝试分享页 `_ROUTER_DATA` → web detail（a_bogus）→ 老版 iteminfo；小红书先解析笔记页 `__INITIAL_STATE__`，再尝试签名接口。任何一条挂了不影响其他。实测抖音走第一条即可，1 秒出结果，且不需要 cookie。

**签名层独立。** `core/signer/` 下每个平台一个文件，算法失效时只改这里。

---

## 目录结构

```
cengku-xia/
├── docs/                    # 文档：技术方案等
├── design/                  # 视觉：界面截图、设计稿
├── src/                     # 代码
│   ├── app/
│   │   ├── main.py          # 入口，路由 + 静态页 + 全局异常
│   │   ├── services.py      # 解析编排、令牌化输出、文件名生成
│   │   ├── adapters/        # 平台适配器（douyin / xhs / channels）
│   │   ├── api/             # parse / download / package / health
│   │   ├── core/
│   │   │   ├── linker.py    # 分享文案 → 平台 + 内容 ID
│   │   │   ├── signer/      # a_bogus、x-s
│   │   │   ├── cookie_pool.py   # 游客态铸造与轮换
│   │   │   ├── tokens.py    # 下载令牌签发与校验
│   │   │   └── http.py      # 共享连接池 + 平台节流
│   │   ├── models/          # 统一资源模型 + SQLite
│   │   ├── utils/           # 文件名、内嵌 JS 对象解析
│   │   └── static/index.html    # 单页前端（无构建）
│   ├── selftest.py
│   ├── requirements.txt
│   ├── Dockerfile
│   └── .env.example
├── old/                     # 历史归档（旧版本、运行时数据），不参与构建
├── docker-compose.yml
└── README.md
```

---

## 已知限制

- **视频号不可用**：视频地址只在微信客户端内通过 `WeixinJSBridge` 传递，文件还有私有加密，服务端拿不到。需要本机 MITM 代理客户端，见技术方案 §11.2。路由与数据结构已预留。
- **小红书需要有效分享链接**：必须带 `xsec_token`（App 内「复制链接」生成的才有），手动拼 `/explore/{id}` 大概率失败。
- **小红书首次请求慢**：触发浏览器铸造 cookie，约 5–10 秒，之后 12 小时内复用。
- **小红书风控严格**：单 IP 并发高会 461。代码已做 1s 串行节流，别调小。
- **签名会失效**：平台随时改算法。`1006` 错误码意味着需要更新 `core/signer/`。

## 常见问题

| 现象 | 原因 |
|---|---|
| 1003 抖音未返回数据 | 作品删除/私密，或 cookie 失效 |
| 1005 触发风控 | 请求过快，或 IP 被标记，换 cookie 后重试 |
| 1003 小红书 | `xsec_token` 过期（约 24h），重新复制分享链接 |
| 下载 403 | 令牌过期，重新解析 |

---

本工具仅用于个人素材存档与学习。下载内容版权归原作者，请勿二次分发或商用。
