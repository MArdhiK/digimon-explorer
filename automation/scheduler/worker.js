// This Worker only starts GitHub Actions; scraping runs on GitHub's machines.
export default {
  async scheduled(controller, env, ctx) {
    const { GITHUB_OWNER: owner, GITHUB_REPO: repo, GITHUB_TOKEN: token } = env;
    if (!owner || !repo || !token) throw new Error("Missing GitHub configuration");
    const response = await fetch(
      `https://api.github.com/repos/${encodeURIComponent(owner)}/${encodeURIComponent(repo)}/actions/workflows/refresh-dataset.yml/dispatches`,
      {
        method: "POST",
        headers: {
          Authorization: `Bearer ${token}`,
          Accept: "application/vnd.github+json",
          "Content-Type": "application/json",
          "User-Agent": "Digimon-Dataset-Scheduler",
          "X-GitHub-Api-Version": "2022-11-28",
        },
        body: JSON.stringify({ ref: env.GITHUB_BRANCH || "main" }),
      },
    );
    if (!response.ok) throw new Error(`GitHub dispatch failed: HTTP ${response.status}`);
    console.log("Dataset refresh dispatched successfully");
  },
};
