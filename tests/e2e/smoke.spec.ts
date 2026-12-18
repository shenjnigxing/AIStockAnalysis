import { test, expect } from "@playwright/test";

test("home page renders", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { name: /让每一个投资判断/ })).toBeVisible();
  await expect(page.getByText("研究工作台")).toBeVisible();
  await expect(page.getByText("系统运行状态")).toBeVisible();
});

test("required routes render", async ({ page }) => {
  const routeHeadings: Array<{ path: string; heading: string | RegExp }> = [
    { path: "/login", heading: "登录入口" },
    { path: "/dashboard", heading: "总览看板" },
    { path: "/data-center", heading: "数据中心" },
    { path: "/scanner", heading: "市场扫描器" },
    { path: "/strategies", heading: "战法中心" },
    { path: "/recommendations", heading: "推荐榜单" },
    { path: "/backtests", heading: "回测中心" },
    { path: "/paper-trading", heading: "仿真交易" },
    { path: "/live-trading", heading: "实盘交易" },
    { path: "/risk-center", heading: "风控中心" },
    { path: "/portfolio", heading: "资产持仓" },
    { path: "/notifications", heading: "通知中心" },
    { path: "/settings", heading: "设置中心" },
    { path: "/replay", heading: "复盘中心" },
    { path: "/init", heading: "初始化向导" },
    { path: "/stock/000001", heading: /个股详情：/ }
  ];

  for (const item of routeHeadings) {
    await page.goto(item.path);
    await expect(page.getByRole("heading", { name: item.heading })).toBeVisible();
  }
});

test("dashboard shows runtime state and refresh hint", async ({ page }) => {
  await page.goto("/dashboard");
  await expect(page.getByText(/页面状态：/)).toBeVisible();
  await expect(page.getByText(/自动刷新倒计时：/)).toBeVisible();
});

test("interactive action panels render", async ({ page }) => {
  await page.goto("/recommendations");
  await expect(page.getByRole("button", { name: "运行推荐" })).toBeVisible();
  await expect(page.getByText("市场状态")).toBeVisible();
  await expect(page.getByText("LLM提供方")).toBeVisible();

  await page.goto("/backtests");
  await expect(page.getByRole("button", { name: "执行回测" })).toBeVisible();
  await expect(page.getByText("初始资金")).toBeVisible();

  await page.goto("/paper-trading");
  await expect(page.getByRole("button", { name: "提交下单" })).toBeVisible();
  await expect(page.getByText("股票代码").first()).toBeVisible();
  await expect(page.getByRole("heading", { name: "最近订单" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "当前持仓" })).toBeVisible();

  await page.goto("/live-trading");
  await expect(page.getByRole("button", { name: "立即同步" })).toBeVisible();
  await expect(page.getByText("股票代码").first()).toBeVisible();
  await expect(page.getByRole("button", { name: "保存灰度配置" })).toBeVisible();
  await expect(page.getByRole("button", { name: "探测能力" })).toBeVisible();

  await page.goto("/settings");
  await expect(page.getByRole("button", { name: "立即备份" })).toBeVisible();
  await expect(page.getByRole("button", { name: "恢复默认" })).toBeVisible();

  await page.goto("/replay");
  await expect(page.getByRole("link", { name: "导出CSV" })).toBeVisible();
  await expect(page.getByRole("link", { name: "清空筛选" })).toBeVisible();
});

test("stock detail page shows the recommendation breakdown", async ({ page }) => {
  await page.goto("/stock/000001");
  await expect(page.getByRole("heading", { name: /个股详情：000001/ })).toBeVisible();
  await expect(page.getByRole("heading", { name: "推荐结论" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "命中战法" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "风险标签" })).toBeVisible();
});

test("top navigation opens on hover without a click", async ({ page }) => {
  await page.goto("/dashboard");
  const dropdown = page.locator(".menuDropdown").first();
  const trigger = dropdown.getByRole("button");
  const panel = dropdown.locator(".menuPanel");

  await expect(trigger).toBeVisible();
  await expect(trigger).toHaveAttribute("aria-expanded", "false");
  // The panel stays hidden until the pointer arrives.
  await expect(panel).toBeHidden();

  await trigger.hover();
  await expect(panel).toBeVisible();
  await expect(trigger).toHaveAttribute("aria-expanded", "true");
  await expect(panel.getByRole("menuitem").first()).toBeVisible();

  // Moving the pointer away closes it again.
  await page.getByRole("heading", { name: "总览看板" }).hover();
  await expect(panel).toBeHidden();
});

test("top navigation also toggles on click and closes on Escape", async ({ page }) => {
  await page.goto("/dashboard");
  const dropdown = page.locator(".menuDropdown").first();
  const trigger = dropdown.getByRole("button");
  const panel = dropdown.locator(".menuPanel");

  await trigger.click();
  await expect(panel).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(panel).toBeHidden();
});

test("research pipeline panel is available on the dashboard and the data centre", async ({ page }) => {
  await page.goto("/dashboard");
  await expect(page.getByRole("heading", { name: "一键研究流水线" })).toBeVisible();
  await expect(page.getByRole("button", { name: "运行研究流水线" })).toBeVisible();
  await expect(page.getByText("研究域（留空按成交额自动选取）")).toBeVisible();

  await page.goto("/data-center");
  await expect(page.getByRole("heading", { name: "一键研究流水线" })).toBeVisible();
  await expect(page.getByRole("button", { name: "运行研究流水线" })).toBeVisible();
});
