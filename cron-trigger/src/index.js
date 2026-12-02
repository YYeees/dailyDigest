// 到点调一次 GitHub workflow_dispatch，让 Daily Digest 准时开跑。
// dispatch 不受 digest.yml 里 gate 的限制；之后 GitHub 自己的 schedule 迟到时会被 gate 跳过。
// 失败就抛错：Cloudflare 后台的 Cron 事件会显示失败，GitHub 自带的 schedule 仍然兜底。

export async function dispatch(env, fetchImpl = fetch) {
  const url = `https://api.github.com/repos/${env.REPO}/actions/workflows/${env.WORKFLOW}/dispatches`;
  let last;
  for (let attempt = 1; attempt <= 3; attempt++) {
    const res = await fetchImpl(url, {
      method: 'POST',
      headers: {
        Authorization: `Bearer ${env.GITHUB_TOKEN}`,
        Accept: 'application/vnd.github+json',
        'X-GitHub-Api-Version': '2022-11-28',
        'User-Agent': 'digest-cron-trigger', // GitHub API 不带 UA 会直接 403
        'Content-Type': 'application/json',
      },
      body: JSON.stringify({ ref: env.REF }),
    });
    if (res.status === 204) {
      console.log(`dispatched ${env.WORKFLOW}@${env.REF} (attempt ${attempt})`);
      return;
    }
    last = `${res.status} ${await res.text()}`;
    console.warn(`attempt ${attempt} failed: ${last}`);
    // 401/403/404/422 是 token 或配置问题，重试没用
    if (res.status < 500 && res.status !== 429) break;
    await new Promise(r => setTimeout(r, 2000 * attempt));
  }
  throw new Error(`workflow_dispatch failed: ${last}`);
}

export default {
  async scheduled(event, env, ctx) {
    await dispatch(env);
  },
  // workers_dev=false 时本来就没有 URL；万一以后绑了路由，也不让 HTTP 请求触发跑批
  async fetch() {
    return new Response('Not found', { status: 404 });
  },
};
