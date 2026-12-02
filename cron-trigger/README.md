# digest-cron-trigger

Cloudflare Worker，每天 **UTC 18:17（北京 2:17）** 准点调 GitHub `workflow_dispatch`，触发 `.github/workflows/digest.yml`。

为什么需要它：GitHub Actions 自带的 `schedule` 实际启动常晚 5–14 小时，偶尔直接丢掉；Cloudflare Cron 是准点的。
`digest.yml` 里的两条 GitHub cron 保留作兜底——Worker 成功触发后，它们迟到时会被 `gate` job 看到 20 小时内已跑过而跳过，不会重复花钱。

不开 `*.workers.dev` 地址，HTTP 请求一律 404：没有任何公开 URL 能触发跑批。

## 一次性部署

### 1. 建 GitHub token

GitHub → Settings → Developer settings → Fine-grained personal access tokens → Generate new token：

- Repository access：**Only select repositories** → `YYeees/dailyDigest`
- Permissions → Repository → **Actions: Read and write**（其余都不用给）
- Expiration：选最长的，**记下到期日**。过期后 Worker 会失败，这时 GitHub 自带 schedule 兜底，只是又会迟到。

### 2. 部署（在本机这个目录里）

```bash
cd cron-trigger
npx wrangler login                     # 浏览器里授权 Cloudflare 账号
npx wrangler deploy
npx wrangler secret put GITHUB_TOKEN   # 粘贴上一步的 token
```

### 3. 验证

Cloudflare 后台 → Workers & Pages → `digest-cron-trigger` → Settings → Trigger events 能看到 `17 18 * * *`。
第二天看 GitHub Actions：应有一条 18:17 左右的 `workflow_dispatch` run，之后 GitHub 自己的 schedule run 是 `digest` job skipped。

想立刻测一次：

```bash
npx wrangler dev --test-scheduled      # 另一个终端：curl "http://localhost:8787/__scheduled?cron=17+18+*+*+*"
```

注意本地 dev 读的是 `.dev.vars` 里的 `GITHUB_TOKEN=...`（已在 .gitignore），而且**会真的触发一次 digest**。

## 改时间 / 换仓库

改 `wrangler.toml` 的 `crons` 或 `[vars]`，再 `npx wrangler deploy`。Cron 是 UTC。

## 测试

```bash
node test.mjs   # 假 fetch，不联网：请求格式、5xx 重试、4xx 不重试
```
