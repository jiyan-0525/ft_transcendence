# Week 4 — A 的补救计划（2026-12-14 执行）

**Owner:** A (Jiyan) — 前端负责人 + 内容模块（帖子/评论/点赞/博客）后端负责人
**决策（2026-12-13 与团队分工确认）:** OAuth #12 由 A 全包（后端 + 前端，GitHub 一个 provider）。
触发条件已成立：B 在所有分支上均未交付 OAuth 后端。原定分工不变的部分：Admin 后端归 B（已合入 PR #33），A 做 Admin UI 完善与测试。
**范围外（不算 Week 4 缺口）:** 内容模块后端——`posts.py`/`comments.py`/`articles.py` 已合入 master，是 Week 2–3 的成果。

> 明天（12-14）只攻 OAuth 一条线。Admin 完善与带 D/E 前端集成排在 §8，按天推进。
> 每做完一项勾一个框；滑点时按 §7 的砍单顺序执行，不要硬撑。

---

## 0. 开工前先做（约 20 分钟，别跳过）

- [x] 与 B 同步 3 个问题（2026-12-14 B 已点头，结论见 §9）：
  1. OAuth 后端改由 A 全包，B 只做 reviewer——确认。
  2. `password_hash` 方案：OAuth 用户存"随机秘密的哈希"（不可用）+ 新增 `password_login_enabled` 标志位，**不**把列改 nullable（理由见 §1）。B 作为技术负责人确认或推翻。
  3. 账号绑定规则 D09：邮箱相同**不**自动合并（见 §1 绑定规则表）。
- [ ] 在自己的 GitHub 账号下创建 OAuth App（dev 用与 prod 用各一个，GitHub 一个 App 只能注册一个 callback URL）：
  - Homepage URL: `http://localhost:5173`
  - Authorization callback URL: `http://localhost:8000/api/auth/oauth/github/callback`
    - ⚠️ 必须是 `localhost`，**不能**用 `127.0.0.1`：cookie 不区分端口但区分 host，callback 在 `localhost:8000` 种的 session cookie 才能被 `localhost:5173` 的前端带上；用 127.0.0.1 必然"登录成功又被踢回登录页"。
  - 记录 Client ID；Client Secret 只写进本地 `.env`，不进聊天、不进 git。
- [x] 分支：`feat/oauth-github`（自 `origin/master`@`ab8484a` 创建，2026-12-14；不要继续用 `A-feat/oauth-admin-week4`，那条分支名下没有 OAuth 工作）。
- [ ] 确认迁移头：`cd packages/server && .venv/bin/python -m alembic heads`，预期单头 `563c6a09b43f`（articles）。若 events 分支先合并导致双头，先停下对齐 head 再写迁移。

---

## 1. 锁定设计（先读完再写代码）

### 端点（合同已在 `docs/protocol.md` §4，今天按合同落地并补全）

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/auth/oauth/github/start?mode=login\|link` | 302 跳 GitHub 授权页；未配置 client 时 302 回登录页带错误码 |
| GET | `/api/auth/oauth/github/callback?code&state` | 验 state（一次性）→ 换 token → 拉 GitHub 用户 → 建号/登录/绑定 → 302 |
| DELETE | `/api/auth/oauth/github` | 解绑；删最后一种登录方式时 409 |
| GET | `/api/auth/oauth/github/status` | 登录态查询：`{provider, linked, login}`（新增，Settings 页要用） |

成功跳转：登录模式 → `PUBLIC_APP_URL + "/"`（并种 session cookie）；绑定模式 → `PUBLIC_APP_URL + "/settings?oauth=linked"`。
失败跳转：一律 302 到 `/login?oauth_error=<code>`（绑定失败 → `/settings?oauth_error=<code>`），不给浏览器导航返回 JSON 错误页。错误码固定枚举，前端映射文案：

`not_configured`、`cancelled`、`invalid_state`、`provider_error`、`no_verified_email`、`email_taken_link_required`、`already_linked`、`account_inactive`

### 绑定规则（D09 的落地写法，写死在代码注释里）

| 场景 | 行为 |
|---|---|
| GitHub subject 已绑定到用户 X，未登录点 GitHub 登录 | 直接登录 X（不比对邮箱） |
| GitHub subject 未绑定、邮箱无对应用户 | 建新 User（`email_verified=True`、`password_login_enabled=False`）+ OAuthAccount |
| GitHub subject 未绑定、邮箱已有密码账号，未登录 | **不合并**，302 `email_taken_link_required`；提示先密码登录再去 Settings 绑定 |
| 已登录（密码账号 X）在 Settings 点绑定 | callback 按 state 里记录的 X 建 OAuthAccount（邮箱不一致也绑，绑的是身份不是邮箱） |
| GitHub subject 已绑给别人，X 点绑定 | 302 `already_linked`，不动数据 |
| 用户在 GitHub 授权页取消（`error=access_denied`） | 302 `cancelled`，无 500、无 session |

### 关键实现决定

- **State 存 DB，不用 cookie 猜模式**：新表 `oauth_states`（照 `account_tokens` 的模式：只存 `sha256(state)`、过期时间、`used_at` 一次性消费）。state 行还记 `mode`（login/link）和 `user_id`（仅 link 模式，非空），这是绑定流程可信的来源，比 httpOnly cookie 里塞 user_id 可审计得多。
- **密码哈希**：`users.password_hash` 是 NOT NULL 且登录/改密/Admin 步进校验都假设它存在 → 改 nullable 要动三处路径，明天不做。OAuth 建号时填 `hash_password(token_urlsafe(32))`（没人知道原值，等于不可用）+ `password_login_enabled=False`；密码登录时该标志为 False 直接走通用 401。
- **用户名生成**：GitHub login 含 `-`（不合法字符集 `^[A-Za-z0-9_]+$`）→ 非法字符换 `_`、转小写、截断到 40；撞名时追加 `_<github_id 后缀>` 等重试方式照 `register` 的 IntegrityError 循环（最多 3 次）。
- **邮箱选择**：`GET /user/emails` 里取 `primary && verified`，没有则取任意 verified；全无 → `no_verified_email` 不建号。GitHub `/user` 的 public email 可为 null，不能只依赖它。
- **GitHub 调用**：直接用已在依赖里的 `httpx`（照 `mailer.py` 的 Brevo 调用：timeout=10、异常转自定义错误、不打日志原文）。scope 只申请 `read:user user:email`，不申请 repo 权限。
- **redirect_uri 配置**：新增 `GITHUB_REDIRECT_URI` 环境变量；缺省值 = `PUBLIC_APP_URL + /api/auth/oauth/github/callback`（单服务部署时正确，本地分离端口时必须在 `.env` 里显式写 `http://localhost:8000/api/auth/oauth/github/callback`）。
- **Session 发放复用**：把 `auth.py login` 里种 cookie 的一段抽成 `issue_session(db, response, user)`，login 与 OAuth callback 共用；抽完先跑现有 auth 测试确认登录没坏再往下写。
- **解绑底线**：`password_login_enabled=False` 且只有这一个 OAuthAccount 时拒绝解绑（409 "Cannot unlink your only sign-in method."），防止自锁。

---

## 2. 后端任务（`packages/server/`）

- [ ] **2.1 模型** `app/models.py`：
  - `OAuthAccount`：`id`、`user_id` FK→users CASCADE+index、`provider String(32)`、`provider_subject String(128)`、`provider_login String(100) nullable`、`created_at`；`UniqueConstraint(provider, provider_subject)`。
  - `OAuthState`：`id`、`state_hash String(64) unique`、`user_id` FK→users CASCADE nullable+index、`mode String(16)` + check `mode IN ('login','link')`、`expires_at`、`used_at nullable`、`created_at`。
  - `User` 新增 `password_login_enabled: bool = mapped_column(Boolean, server_default=text("true"))`（照 `email_verified` 的现有写法）。
- [x] **2.2 迁移** `migrations/versions/e3e04c35769e_add_oauth_accounts.py`，`down_revision = '563c6a09b43f'`：✅ 已验证（2026-12-14）：一次性临时 Postgres 上 `alembic upgrade head` 成功、两张表 + `users.password_login_enabled` 建成（存量默认 true）、`alembic check` 输出 "No new upgrade operations detected"、downgrade→upgrade 往返成功，临时容器已删除。
  ⚠️ 本地 dev DB 未跑此迁移：① 端口问题已修（2026-12-14）：`compose.db.yml` 改为 `"127.0.0.1:${POSTGRES_PORT:-5432}:5432"`，db 容器已按 `-p transcendence-db` 重建并发布 15432，宿主机按 `.env` 连接实测 OK（原数据卷完好，users=2）。② 仍未解决：dev 库版本是 `b8c4d2e6f901`（不在任何已获取分支的迁移链上），`alembic current` 报 "Can't locate revision"，故对 dev 库直接 `make migrate` 仍会失败——需另外处理（查清该版本来源 / 重建 dev 库），与 OAuth 无关。`make test` 走隔离新 schema，不受 ② 影响。
  create 两表 → `users` 加列（带 server_default 给存量行填 true）→ downgrade 反序删除。
- [x] **2.3 配置** `app/config.py` 加：`github_client_id: str | None = None`、`github_client_secret: SecretStr | None = None`、`github_redirect_uri: str | None = None`。✅ 2026-12-14 已验证：本地 `.env` 的 dev 三个值能被 settings 读到（secret 只验非空不打印）。`.env.example` 已补空值示例。
  `.env.example` 加三行（空值 + 注释本地示例），真实值只进本地 `.env`。
- [x] **2.4** 新文件 `app/oauth.py`（router 前缀 `/api/auth/oauth`，`app/main.py` 里 include），按可测性拆小函数：✅ 全部完成（2026-12-14，含 2.4a 骨架 / 2.4b start / 2.4c GitHub 函数 / 2.4d callback / status+unlink）。status/unlink 实测：已绑查得 login、解绑 204 且可重复解绑（幂等）、OAuth-only 唯一登录方式解绑 409、未登录 401、错 provider 404。
  ✅ 2.4b `start` 已完成（2026-12-14）：`_authorize_url` + `GET /{provider}/start` + `main.py` 挂载；临时库 TestClient 实测：login 模式 302 到 GitHub 授权页且 state 行落库（mode=login、未用）、link 未登录 302 回 `/login`、未知 provider 404。
  ✅ 2.4c GitHub HTTP 函数已完成（2026-12-14）：`ProviderError`、`_exchange_code`（含 GitHub 200+error 陷阱）、`_github_json/_fetch_github_user/_fetch_github_emails`、`_pick_verified_email`（primary+verified 优先）；假数据实测正常兑换/坏 code 抛 ProviderError/选邮箱规则均对，测试可 monkeypatch 这三个函数。
  - `_configured() -> bool`、`_authorize_url(state) -> str`、`_issue_state(db, mode, user_id) -> str`、`_consume_state(db, state) -> OAuthState`（验 hash/过期/已用，**验完立即标记 used**，兑换失败也不让重试同一 state）
  - `_exchange_code(code) -> str`（httpx.post `github.com/login/oauth/access_token`，注意 GitHub 失败时 HTTP 200 也带 `error` 字段，要判 `access_token` 缺失）
  - `_fetch_github_user(token) -> dict`、`_fetch_github_emails(token) -> list`（tests 靠 monkeypatch 这三个函数，不打真网络）
  - `start`：`mode=link` 时必须已登录（`get_current_user`），未登录用户走 link 应 302 登录页；`allow_request` 限流照注册接口的用法套在 start 上。
  - `callback`：分支逻辑严格按 §1 绑定规则表；建号/建绑定/发 session 在一个事务内 commit；并发双 callback 触发 IntegrityError 时 rollback 后走"已绑定"分支重试一次。✅ 2.4d 已完成（2026-12-14，含 §2.5 `issue_session` 抽取 + `password_login_enabled` 登录判断）：临时库端到端实测 9 场景全过——新用户建号（`octo-cat`→`octo_cat`、flags True/False）并拿到 session、state 重放被拒、回访同账号、撞邮箱不合并、无绑定、密码登录后 link 成功且之后 GitHub 登录落回密码账号、取消授权、伪造 state、无已验证邮箱。
  - `status`：`get_current_user` 后查 OAuthAccount，返回 `{provider: "github", linked: bool, login: provider_login}`，**不返回 subject**。
  - `unlink`：`require_trusted_origin` 依赖照 `accounts.py` 的 router 级写法；守 §1 解绑底线。
- [x] **2.5** `app/auth.py`：抽 `issue_session`，`login` 改调用它，补一行 `password_login_enabled` 判断（False 时用 `DUMMY_PASSWORD_HASH` 走完校验再 401，保持时序一致）。✅ 2026-12-14 已完成并在 callback 实测中验证密码登录仍正常（200）。
- [x] **2.6** 跑现有后端测试确认登录/注册/改密没被抽函数弄坏：✅ 2026-12-14 `make test` 全量 **158 passed**（新增 OAuth 16 条 + 原有 142 条回归），迁移链在 test 库上升级到 `e3e04c35769e` 无误。

## 3. 后端测试 `packages/server/tests/test_oauth.py`

✅ **全部完成（2026-12-14，16 tests passed）**，下方清单逐条对应：start 跳转参数+state 落库、未配置、link 需登录、新用户建号+session+密码登录 401、回访同账号、撞邮箱不合并、link 流程、绑定冲突、state 重放/伪造/过期、取消授权并烧票、无已验证邮箱不建号、用户名撞名后缀、短名补齐、status/unlink 全规则（含 409 与未登录 401）。

夹具模式照 `tests/conftest.py`（隔离 schema 已自动建表，迁移 head 对齐即可跑）。GitHub 三个函数全部 monkeypatch 成假数据（假 subject `12345`、login `octo-cat`、假邮箱），测试里不出现真 token。

- [ ] `start` 302 到 `github.com/login/oauth/authorize`，URL 带 client_id、scope、state；DB 里有 state 行
- [ ] 未配置（清空三个配置）时 start → 302 `/login?oauth_error=not_configured`
- [ ] **新用户 callback**：建 User（`email_verified=True`、`password_login_enabled=False`、username 由 `octo-cat` 生成为合法值）+ OAuthAccount；响应的 session cookie 能调通 `GET /api/auth/me`；该邮箱密码登录 401
- [ ] **回访用户 callback**：同 subject 第二次登录是同一 user，users 表行数不变
- [ ] **邮箱撞车**：先建密码账号（同邮箱、未验证都无所谓），未登录 callback → `email_taken_link_required`，无新用户、OAuthAccount 未建、无 session
- [ ] **绑定流程**：密码账号登录 → start?mode=link → callback 成功跳 `/settings?oauth=linked`；登出后 GitHub 登录落到同一账号
- [ ] **绑定冲突**：subject 已绑给别人时再发起 link → `already_linked`，原绑定不变
- [ ] **state 一次性**：过期/伪造/同一 state 第二次 callback 均为 `invalid_state`
- [ ] **取消授权**：callback 带 `error=access_denied` → `cancelled`，无 500、无建号
- [ ] **无已验证邮箱**：emails 全 unverified → `no_verified_email`，不建号
- [ ] **解绑**：密码账号已绑定 → DELETE 204，再次 status 为未绑；OAuth-only 单账号用户解绑 → 409；未登录 DELETE → 401
- [ ] 用户名撞名用例：本地已有同名用户时 GitHub 建号仍成功且 username 唯一（覆盖 §1 生成规则的后缀分支）

## 4. 前端任务（`packages/web/`）

- [x] **4.1 Login** `pages/LoginPage.tsx`：✅ 2026-12-14 完成。真实模式按钮整页跳 `/api/auth/oauth/github/start`，mock 模式显示 mock 说明；`?oauth_error=` 八个错误码全部映射（含撞邮箱的 Settings 指引），未知码走通用文案。LoginPage 测试 9/9 过（旧"未连接"用例已替换），typecheck/lint 干净。
- [x] **4.2 Settings** `pages/SettingsPage.tsx` 新增 "Linked accounts" 区块：✅ 2026-12-14 完成（实现上状态查询/解绑走扩充后的 `authClient.oauthStatus/unlinkGitHub`，mock 模式天然返回未绑，与 `lib/auth.ts` 既有抽象一致）。
  - 进页拉 `GET /auth/oauth/github/status`（真实模式）；已绑显示 `@<login>` + Unlink 按钮（点后用现有 `Modal` 二次确认）；未绑显示 Link GitHub 按钮跳 start?mode=link。
  - 解析 `?oauth=linked` / `?oauth_error=` 显示成功或失败 Alert。
  - 解绑用 `api.delete`（`lib/api.ts:273` 已有）；409 时把后端 message 显示出来，不要吞掉。
  - mock 模式分支：status 返回未绑、Link/Unlink 按钮点了给 Alert 说明 mock 不支持，不要发真请求。
- [x] **4.3（Stretch）** Register 页复用同一个 GitHub 按钮组件：✅ 2026-12-14 完成（抽出 `components/auth/GitHubButton.tsx`，Login/Register 共用；Register 加 divider+mock 提示）。Register+Login 两文件 18 tests passed，typecheck/lint 干净。提前完成是因为后端进度超前于 §7 时间表。
- [x] **4.4 测试**：✅ 2026-12-14 LoginPage（mock 提示 + 撞邮箱/取消/未知码三条参数渲染）与 AccountSecurity（已绑显示、解绑确认流、409 文案、未绑显示、回调成功参数、查询失败）共 25 tests passed，typecheck/lint 干净；全量测试+build 在 §4.5/§5 收尾时统一跑。
  - `LoginPage.test.tsx`：删除已写死的 "OAuth is not connected yet" 用例，改成：mock 模式点 GitHub 显示 mock 提示；带 `?oauth_error=cancelled` 进页面显示对应 Alert。
  - Settings 新增用例（并入 `AccountSecurity.test.tsx` 或新文件）：已绑渲染 `@login`；点 Unlink 调 `api.delete('/auth/oauth/github')`；409 显示后端文案；status 拉取失败显示错误且页面不崩。
- [x] **4.5** 跑门：`npm run typecheck && npm run lint && npm run test && npm run build`（`packages/web` 下）。✅ 2026-12-14：build + typecheck + lint 通过；全量测试 175 passed / 3 failed——3 条失败全在 `AppShell.test.tsx`，已在干净 `origin/master` worktree 同样复现，属既有问题、与本次改动无关（待单独修）。

## 5. 手工浏览器验证（DoD 第 2/4 项，PR 描述里附结果）

✅ 2026-12-14 真实浏览器已跑通（一次性临时库 + dev 后端/前端，真实 GitHub 账号）：场景 a（直接 GitHub 登录建号 `jiyan_0525` 并落 Feed、密码登录被拒、回访同账号）、场景 d 的等价触发（callback `error=access_denied` → 登录页 cancelled 红条；真实 Cancel 按钮那次因已授权被 GitHub 自动放行而未出现）均通过，过程见 PR 描述。场景 b/c（密码账号绑定与撞邮箱）未在本轮手动重跑（当时库里邮箱已被 OAuth 账号占用），由 16 条自动化测试覆盖；重置临时库按"先注册密码号"顺序即可手动补一轮。

- [ ] 场景 a：从未在本系统注册的 GitHub 账号 → 登录成功落 Feed，用户名符合生成规则；登出后用同邮箱密码登录失败（401），再用 GitHub 登录回到同一账号；期间 console 无 error/warning（用生产 build 看，别看 dev 噪音）
- [ ] 场景 b：已有密码账号 → Settings 绑定 GitHub → 登出 → GitHub 登录直接进该密码账号（friend/帖子数据都在）
- [ ] 场景 c：撞邮箱演示：密码账号邮箱 = GitHub 主邮箱、未登录状态走 GitHub → 看到 `email_taken_link_required` 指引，未被合并
- [ ] 场景 d：授权页点取消 → 回登录页看到 cancelled 提示，console 干净
- [ ] 真实模式验证，不要用 mock（`VITE_USE_MOCKS=false` + `make dev-all`）

## 6. 文档与 PR（同一 PR 内完成，别留尾巴）

✅ 2026-12-14 全部完成并推送（提交 `95cc27a`），下方逐项对应；仅剩开 PR + B review + 合并（见 §7 收尾）。

- [ ] `docs/protocol.md` §4：补 status 端点、错误码枚举、绑定规则（同步 §1 的表）、解绑的 409 语义
- [ ] `docs/data-model.md`：`oauth_accounts`、`oauth_states` 两表真实列；`users.password_login_enabled` 一行
- [ ] 新增 ADR `docs/decisions/0007-oauth-github.md`：选 GitHub 的理由、D09 不按邮箱合并、两个 OAuth App（dev/prod 分开）的原因、password_hash 不改 nullable 的取舍
- [ ] `README.md`：加一小节 GitHub 登录本地配置（建 OAuth App 5 步 + `.env` 三个变量）
- [ ] `docs/module-claims.md` #12：状态改为可验证，证据路径填 `app/oauth.py`、`tests/test_oauth.py`、Settings/Login 组件路径，demo 脚本按 §5 的 a–d 改
- [ ] `PLAN.md` §11 开放决策 2 标记已决定（GitHub），§6.1 表 #12 Lead 改为 A+B（A 实现、B review）
- [ ] PR：标题 `feat(auth): add GitHub OAuth sign-in with explicit account linking`；写明推进模块 #12、DoD 清单、§5 验证结果；reviewer 选 B（非作者且是后端负责人，正好满足"第二人测试"）。请求 B 重点审：state 一次性、建号事务、session cookie 属性。

## 7. 明天时间表（12-14，按此走；每段结束自查一次）

| 时间 | 做什么 | 完成标志 |
|---|---|---|
| 08:30–09:00 | §0：与 B 同步、建 GitHub OAuth App、开分支、确认迁移头 | B 确认三问；`.env` 里有 dev 的 client 配置 |
| 09:00–10:30 | §2.1–2.3 模型+迁移+配置 | `make migrate` + `alembic check` 通过 |
| 10:30–12:30 | §2.4–2.5 oauth.py 主线（start/callback/建号登录）+ 抽 `issue_session` | 本地手测 callback 能建号并发 cookie |
| 13:00–14:30 | §2.4 剩余（status/unlink/link 分支） | 四个端点齐；`make test` 现有 auth 相关全绿 |
| 14:30–16:00 | §3 后端测试 | `test_oauth.py` 全绿 |
| 16:00–17:00 | §4.1–4.2 前端 Login+Settings | 真实模式点 GitHub 能跳真授权页 |
| 17:00–17:45 | §4.4–4.5 前端测试 + 全量门 | 前端四件套绿、`make test` 全绿 |
| 17:45–18:30 | §5 浏览器四场景 | a/b 通过（c/d 看时间，至少 c） |
| 18:30–19:00 | §6 文档 + 开 PR，指派 B review | PR 已开，DoD 清单填完 |

**滑点砍单顺序（别砍测试和安全项）：**
1. 先砍 §4.3 Register 页 GitHub 按钮（Login+Settings 才是 demo 必需）
2. 再砍用户名生成的花活（只保留"换字符+撞名加后缀"最简实现，不做多段重试）
3. 再砍 status 里的 `login` 展示（Settings 只显示"GitHub 已绑定"）
4. 若 16:00 后端还没绿：前端当天只做 4.1，Settings 挪到 12-15 上午，PR 先以 draft 开出
**绝不砍：** state 一次性消费、邮箱撞车不合并、§3 的核心用例（新用户/回访/撞车/绑定/解绑底线）、callback 的 cookie 属性。

**回滚手段：** 清空 `.env` 的 GitHub 配置 → start 自动走 `not_configured`，功能即等于下线，不用回滚部署；迁移 downgrade 已在 §2.2 要求实现可逆。

## 8. 本周其余（OAuth 之外，A 的 Week 4 验收单）

- [ ] **Admin UI 完善与测试（12-15）**：`AdminPage.tsx` 接后端已有的 `GET /admin/audit`（`admin.py:102`）加审计列表区块；补"操作自己账号"的边界用例；做一次真实环境浏览器验证并记录到 PR（DoD 第 4 项）。小项：audit 的 `changes` JSON 渲染成可读文案。
- [ ] **带 E：Marketplace 前端（12-16/17）**：后端已就绪，照 `docs/handoff/week3-handoff-de.md` 的 E 工单验收：列表筛选/排序/分页、创建编辑（`uploadImage()`）、详情、标记售出。A 的角色是定合同样板 + review E 的页面接入，不代写整页。
- [ ] **带 D：Communities（卡在后端合同）**：先开 15 分钟合同会拍板 D03（可见性规则）、D07（直接加入 vs 审核、所有权转让）；合同落到 `lib/communities.ts` 的路径后，D 才开工的前后端。会上没拍板之前不写页面。
- [ ] **12-18 缓冲日**：处理 OAuth PR 的 review 意见、前端 console 巡检、把 `/marketplace`、`/communities` 占位页状态如实同步到 `PLAN.md` 状态行和 `module-claims.md`。

## 9. 确认区（明天与 B 同步时填写）

- Q1 OAuth 后端归属：**A 全包（后端+前端），B 只做 reviewer**（B 已点头，2026-12-14）。
- Q2 password_hash 方案：**方案 A — 随机哈希 + `password_login_enabled` 标志位，不改 nullable**（B 已点头，2026-12-14；已实测：假哈希时 `verify_password` 任意输入返回 False 不崩；存 None 时在 `security.py:15` 抛 AttributeError 变 500）。
- Q3 账号绑定规则 D09：**不按邮箱静默合并，显式绑定才算数**（B 已点头，2026-12-14；撞邮箱未绑定的 GitHub 登录 → 提示先密码登录、再去 Settings 绑定，绑定认 GitHub subject）。
- B 对三问的答复：**三问全部同意（2026-12-14，A 转达）。**
- OAuth 去留：**不砍，继续做 GitHub OAuth**（2026-12-14 A 决定；原计划 §6.3 砍单顺序第一位是 #12，但 A 选择保留并全包实现）。
- GitHub dev OAuth App 是否建好、redirect_uri 是否已按 `localhost:8000` 注册：________
- Prod 部署地址：`https://ft-transcendence-mhd0.onrender.com`（2026-12-14 实测 `/api/health` 返回 ok；单服务同源，`render.yaml:1`）。Prod 需另建一个 OAuth App：Homepage = 该地址，callback = `该地址/api/auth/oauth/github/callback`，secret 只进 Render 环境变量。dev App 的 Homepage 保持 `http://localhost:5173` 不用改（Homepage 只是授权页展示链接，不影响流程；真正不能错的是 callback，且一个 App 只能注册一个 callback）。
- 迁移头确认值（`alembic heads` 输出）：`563c6a09b43f (head)`，单头无分叉（2026-12-14 实测）。
