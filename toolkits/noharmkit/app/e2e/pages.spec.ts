// Each entry page renders in a real browser without errors.
import { expect, test } from "@playwright/test";

const pages = [
  { path: "/kits", heading: "NOHARMKit" },
  { path: "/noharm/welcome", heading: "Welcome to NOHARMKit" },
  { path: "/noharm/tutorial", heading: "Welcome to the NOHARMKit interface" },
  { path: "/noharm/rubric-tutorial", heading: "Criteria" },
  { path: "/noharm/projects", heading: "Projects" },
  { path: "/noharm/dashboard", heading: "Dashboard" },
];

for (const { path, heading } of pages) {
  test(`${path} renders without browser errors`, async ({ page }) => {
    const errors: string[] = [];
    page.on("pageerror", (error) => errors.push(error.message));
    page.on("console", (message) => {
      if (message.type() === "error") errors.push(message.text());
    });

    await page.goto(path, { waitUntil: "networkidle" });

    await expect(page.getByRole("heading", { name: heading, exact: true }).first()).toBeVisible();
    expect(errors).toEqual([]);
  });
}
