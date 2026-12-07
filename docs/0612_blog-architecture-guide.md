# Blog（Markdown 博客）实现总结与前后端连接原理

这份文档总结了今天在 `feat/design-system-week3` 分支上完成的 **Blog 功能**，重点解释**数据库怎么存、API 怎么写、前端怎么连、Markdown 怎么安全渲染**。

---

## 一、今天做了什么（文件清单）

### 后端（`packages/server/`）
- **数据库模型**：[app/models.py](../packages/server/app/models.py) 新增了 `Article` 模型（对应 `articles` 表）。
- **数据库迁移**：[migrations/versions/563c6a09b43f_add_articles_table.py](../packages/server/migrations/versions/563c6a09b43f_add_articles_table.py) 在 PostgreSQL 中实际创建了 `articles` 表和索引。
- **Blog 接口路由**：[app/articles.py](../packages/server/app/articles.py) 实现了文章的增删改查和发布接口，并在 [app/main.py](../packages/server/app/main.py) 注册到 FastAPI。
- **封面图权限与生命周期**：
  - [app/media.py](../packages/server/app/media.py)：`GET /api/media/{media_id}` 增加校验——已发布文章的封面图，登录用户都能查看；草稿的封面图只有作者本人能看。
  - [app/media_lifecycle.py](../packages/server/app/media_lifecycle.py)：`referenced()` 增加检查 `Article.cover_media_id`，防止清理任务把正在被文章使用的封面图删掉。
- **后端测试**：[tests/test_articles.py](../packages/server/tests/test_articles.py)。

### 前端（`packages/web/`）
- **安全 Markdown 渲染组件**：[src/components/blog/MarkdownPreview.tsx](../packages/web/src/components/blog/MarkdownPreview.tsx)。
- **Blog 列表与编辑器页面**：[src/pages/BlogPage.tsx](../packages/web/src/pages/BlogPage.tsx)（路由 `/blog`）。
- **单篇文章详情页**：[src/pages/ArticlePage.tsx](../packages/web/src/pages/ArticlePage.tsx)（路由 `/blog/:slug`）。
- **路由配置**：[src/appRoutes.tsx](../packages/web/src/appRoutes.tsx) 把 `/blog` 和 `/blog/:slug` 从占位页换成真实页面（需要登录后访问）。
- **前端测试**：[src/pages/BlogPage.test.tsx](../packages/web/src/pages/BlogPage.test.tsx)。

---

## 二、核心原理

### 1. 怎么区分“草稿”和“已发布”？
在 `articles` 表里并没有单独的 `status` 字符串，而是只用一个时间字段 `published_at`（可为空）：
- **`published_at` 是 `NULL`（空）**：代表**草稿（`is_draft = true`）**，只有作者自己能在 `My articles & drafts` 里看到；其他人请求这篇文章会收到 `404`。
- **`published_at` 有具体时间**：代表**已发布（`is_draft = false`）**，所有登录用户都能在 `Published` 列表里看到。
- **发布操作（Publish）** 本质上就是把 `published_at` 从 `NULL` 改成当前时间。

### 2. 图片（封面图）是怎么和文章绑定的？
和 Feed 发帖一样，采用**“先传图片拿 ID，再提交文章绑定 ID”**的两步方式：
1. 前端先调用现有的 `uploadImage(file)`（`POST /api/media`）把图片上传到后端，拿到一个数字 `id`（例如 `9`）。
2. 创建或修改文章时，把这个 `cover_media_id: 9` 发给 `/api/articles`。
3. 后端在事务里调用 `bind_media()` 清除该图片的待清理标记；如果之后你替换了封面图或删除了文章，后端会调用 `release_media()` 标记它为“未引用”，留给后台清理任务在保留期过后从磁盘删除。

### 3. 为什么自己写 `MarkdownPreview`，而不用 `dangerouslySetInnerHTML`？
如果直接把用户输入转成 HTML 字符串塞进页面（`dangerouslySetInnerHTML`），攻击者在文章里写 `<script>` 或 `<img onerror=...>` 就会触发 **XSS 跨站脚本攻击**。

[MarkdownPreview.tsx](../packages/web/src/components/blog/MarkdownPreview.tsx) 的做法是：
1. 把 Markdown 文本按行拆开（例如 `# `、`## `、`### `、`> `、`- `、`1. `、```` ``` ````）。
2. 直接生成**安全的 React 元素**（`<h1>`、`<h2>`、`<ul>`、`<blockquote>`、`<code>` 等），React 会自动把文本内容做转义，任何 HTML 标签都只会当纯文字显示，不会执行脚本。
3. 遇到链接 `[文字](地址)` 时，用 `isSafeHref()` 检查协议，只允许 `http://`、`https://` 或站内 `/` 路径，拦截 `javascript:` 危险链接。

---

## 三、后端 API 接口汇总（`/api/articles`）

所有写操作（`POST` / `PATCH` / `DELETE`）都带了 `require_trusted_origin` 校验（防跨站请求伪造 CSRF），且全部需要登录 Cookie（`session`）。

| 方法 | 路径 | 作用 | 权限 |
|---|---|---|---|
| `GET` | `/api/articles?scope=published\|mine` | 获取文章列表（`published` 返回所有已发布文章；`mine` 返回当前用户的草稿和已发布文章） | 登录用户 |
| `GET` | `/api/articles/{slug_or_id}` | 读取单篇文章（优先精确匹配 `slug`，未命中时若为合法 32 位正整数则回退按 `id` 查询） | 已发布（且作者账号激活）：登录用户；草稿：仅作者本人 |
| `POST` | `/api/articles` | 创建文章（传 `publish: false` 存草稿，`publish: true` 直接发布） | 登录用户 |
| `PATCH` | `/api/articles/{article_id}` | 修改文章标题、摘要、标签、Markdown 正文或封面图（传 `cover_media_id: null` 可移除封面） | 仅作者本人（`403` 否则） |
| `POST` | `/api/articles/{article_id}/publish` | 将草稿发布（设置 `published_at`） | 仅作者本人 |
| `DELETE` | `/api/articles/{article_id}` | 删除文章并释放封面图引用 | 作者本人、`MODERATOR` 或 `ADMIN` |

---

## 四、前后端是怎么连接起来的？

在本地开发模式（`make dev-all`）下：
- 前端运行在 `http://localhost:5173`（Vite）。
- 后端运行在 `http://127.0.0.1:8000`（FastAPI）。
- 前端代码里所有请求都通过 [src/lib/api.ts](../packages/web/src/lib/api.ts) 发往 `/api/...`，**Vite 开发代理**会自动把 `/api/*` 转发给 `http://127.0.0.1:8000/api/*`（并自动带上浏览器里的登录 `session` Cookie）。

### 完整数据流（以“写一篇带封面图的文章并发布”为例）

```mermaid
sequenceDiagram
    actor 用户
    participant BlogPage as 前端 BlogPage.tsx
    participant Vite as Vite 代理 (/api)
    participant FastAPI as 后端 articles.py / media.py
    participant DB as PostgreSQL (articles / media_files)

    用户->>BlogPage: 1. 输入标题、Markdown，选择封面图
    Note over BlogPage: 右侧 Live preview 实时把 bodyMarkdown<br/>渲染成 React 元素（不发请求）
    用户->>BlogPage: 2. 点击 "Publish"
    BlogPage->>Vite: POST /api/media (上传封面图)
    Vite->>FastAPI: 转发到 8000 端口
    FastAPI->>DB: 写入 media_files 表，返回 { id: 9 }
    BlogPage->>Vite: POST /api/articles { title, body_markdown, cover_media_id: 9, publish: true }
    Vite->>FastAPI: 转发到 8000 端口
    FastAPI->>DB: 校验登录用户 + 绑定封面图 + 写入 articles 表
    FastAPI-->>BlogPage: 201 Created (返回新文章 JSON)
    BlogPage->>Vite: GET /api/articles?scope=published
    FastAPI->>DB: 查询 published_at IS NOT NULL 的文章
    FastAPI-->>BlogPage: 返回文章数组
    BlogPage-->>用户: 渲染文章卡片与 Markdown 正文
```

### 前端状态是怎么刷新的？
1. 页面打开时，`useEffect` 自动调用 `loadArticles(scope)` 请求 `GET /api/articles?scope=published`。
2. 新建文章或编辑草稿时，点 **Save draft** 会保存草稿（`publish: false`）并切到 `mine`（`My articles & drafts`）；点 **Publish** 会直接发布并切回 `published`。
3. 编辑已发布文章时，界面只显示 **Save changes**（发送 `PATCH /api/articles/{id}` 更新线上内容，不显示容易误导的 **Save draft** 按钮），保存后刷新 `published` 列表。
