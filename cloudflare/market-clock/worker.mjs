const exchangeTime = new Intl.DateTimeFormat("en-US", {
  timeZone: "America/New_York",
  hourCycle: "h23",
  hour: "numeric",
  minute: "numeric",
  weekday: "short",
});

const dispatchUrl =
  "https://api.github.com/repos/pbraza07/Stock_ETF-Tracker/actions/workflows/rankfolio_monitor.yml/dispatches";

function isScanTime(scheduledTime) {
  const parts = Object.fromEntries(
    exchangeTime.formatToParts(scheduledTime).map(({ type, value }) => [type, value]),
  );
  const minutes = Number(parts.hour) * 60 + Number(parts.minute);
  // The scanner checks the NYSE holiday and early-close calendar. The final
  // trigger gives the provider time to publish the closing bar.
  return parts.weekday !== "Sat" && parts.weekday !== "Sun" &&
    minutes >= 9 * 60 + 37 && minutes <= 16 * 60 + 7;
}

export default {
  async scheduled(controller, env) {
    if (!isScanTime(controller.scheduledTime)) {
      return;
    }
    if (!env.GITHUB_ACTIONS_TOKEN) {
      throw new Error("Set the GITHUB_ACTIONS_TOKEN Worker secret.");
    }
    const response = await fetch(dispatchUrl, {
      method: "POST",
      headers: {
        Accept: "application/vnd.github+json",
        Authorization: `Bearer ${env.GITHUB_ACTIONS_TOKEN}`,
        "Content-Type": "application/json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "rankfolio-market-clock",
      },
      body: JSON.stringify({ ref: "main", inputs: { automatic: "true" } }),
    });
    if (!response.ok) {
      throw new Error(`GitHub rejected the scan request (HTTP ${response.status}).`);
    }
    console.log("GitHub accepted the RankFolio scan request.");
  },
};
