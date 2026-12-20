import { expect, test } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { applyVisualPreferences, installApiFixtures, responseFor } from "./fixtures";
import type { components } from "../src/api/schema";

type Submission = components["schemas"]["SubmissionResponse"];

test.beforeEach(async ({ page }, testInfo) => {
  await applyVisualPreferences(page, testInfo.project.name.endsWith("dark"));
  await installApiFixtures(page);
});

test("open Guess Who rounds hide group counts and keep the viewer’s own picks", async ({
  page,
}, testInfo) => {
  await page.route("**/api/v1/rounds/round-open", (route) =>
    route.fulfill({
      json: {
        ...responseFor("/api/v1/rounds/round-open"),
        submissionCountsVisible: false,
      },
    }),
  );
  const countRequests: string[] = [];
  page.on("request", (request) => {
    if (request.url().endsWith("/submission-counts")) countRequests.push(request.url());
  });
  await page.goto("/rounds/round-open");
  await expect(
    page.getByText(
      "The group’s submission counts stay hidden for Guess Who. Your own picks are below.",
    ),
  ).toBeVisible();
  await expect(
    page.locator("#round-submission-list").getByText("Night Drive", { exact: true }),
  ).toBeVisible();
  await expect(page.locator(".submission-count")).toHaveCount(0);
  await expect(page.getByText("Riley Ortega", { exact: true })).toHaveCount(0);
  await expect(page.getByText("1 of 3", { exact: true })).toBeVisible();
  expect(countRequests).toEqual([]);
  if (testInfo.project.name.startsWith("visual-")) {
    await expect(page).toHaveScreenshot("open-counts-hidden.png", {
      fullPage: true,
      animations: "disabled",
    });
  }
  if (
    testInfo.project.name === "accessibility" ||
    testInfo.project.name === "visual-desktop-dark"
  ) {
    expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
  }
});

test("unlimited guessing offers an irreversible skip, with counts revealed after confirmation and reload", async ({
  page,
}, testInfo) => {
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  const path = "/api/v1/rounds/round-published-demo";
  const tracks = responseFor(`${path}/submissions`) as Submission[];
  const people = [
    ...new Map(tracks.map((track) => [track.contributor!.id, track.contributor!])).values(),
  ];
  let skipped = false;
  const status = () => ({
    enabled: true,
    published: true,
    revealed: skipped,
    skipped,
    revealAt: null,
    roster: people.map((contributor) => ({ contributor, maxGuesses: 3 })),
    game: null,
    leaderboard: [],
  });
  await page.route(`**${path}`, (route) =>
    route.fulfill({
      json: {
        ...responseFor(path),
        submissionCountsVisible: skipped,
      },
    }),
  );
  await page.route(`**${path}/submissions`, (route) =>
    route.fulfill({
      json: tracks.map((track) =>
        skipped || track.isMine ? track : { ...track, contributor: null, note: null },
      ),
    }),
  );
  await page.route(`**${path}/attribution`, (route) => route.fulfill({ json: status() }));
  await page.route(`**${path}/attribution/skip`, (route) => {
    expect(route.request().method()).toBe("POST");
    skipped = true;
    return route.fulfill({ json: status() });
  });
  await page.goto("/rounds/round-published-demo");
  const game = page.getByRole("region", { name: "Guess who submitted what" });
  await expect(game).toBeVisible();
  await expect(game.getByText(/There’s no time limit/)).toBeVisible();
  await expect(page.locator("#round-playlist")).not.toContainText("7 tracks");
  await expect(page.locator(".submission-count")).toHaveCount(0);
  const skip = page.getByRole("button", { name: "Skip and reveal submissions", exact: true });
  if (testInfo.project.name.startsWith("visual-")) {
    await expect(page).toHaveScreenshot("unlimited-game.png", {
      fullPage: true,
      animations: "disabled",
    });
  }
  if (
    testInfo.project.name === "accessibility" ||
    testInfo.project.name === "visual-desktop-dark"
  ) {
    expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
  }
  await skip.click();
  const dialog = page.getByRole("alertdialog");
  await expect(dialog).toContainText(
    "You won’t be able to play Guess Who for this round afterward",
  );
  const bounds = await dialog.boundingBox();
  const viewport = page.viewportSize()!;
  expect(bounds).not.toBeNull();
  expect(bounds!.x).toBeGreaterThanOrEqual(0);
  expect(bounds!.y).toBeGreaterThanOrEqual(0);
  expect(bounds!.x + bounds!.width).toBeLessThanOrEqual(viewport.width);
  expect(bounds!.y + bounds!.height).toBeLessThanOrEqual(viewport.height);
  if (testInfo.project.name.startsWith("visual-")) {
    await expect(dialog).toHaveScreenshot("skip-confirmation.png", { animations: "disabled" });
  }
  if (
    testInfo.project.name === "accessibility" ||
    testInfo.project.name === "visual-desktop-dark"
  ) {
    expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
  }
  await dialog.getByRole("button", { name: "Cancel", exact: true }).click();
  expect(skipped).toBe(false);
  await expect(game).toBeVisible();
  await skip.click();
  await dialog.getByRole("button", { name: "Skip and reveal submissions", exact: true }).click();
  await expect(page.locator("#round-playlist")).toContainText("4 contributors shared 7 tracks");
  await expect(page.locator(".submission-count")).toHaveText("7 tracks");
  await expect(skip).toHaveCount(0);
  await page.reload();
  await expect(page.locator(".submission-count")).toHaveText("7 tracks");
  await expect(page.getByRole("heading", { name: "Guess who submitted what" })).toHaveCount(0);
  expect(errors).toEqual([]);
});
