"""Week 1, Day 3, Task 1 - Capture a live cricket score with Playwright (sync API).

Run:  python cricbuzz_score.py
Run 1 is visible (headless=False), run 2 is hidden (headless=True).
"""

import re
import subprocess
import sys
from pathlib import Path

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import TimeoutError as PlaywrightTimeout
from playwright.sync_api import sync_playwright

FOLDER = Path(__file__).resolve().parent
GOOGLE = "https://www.google.com/"
HOME = "https://www.cricbuzz.com/"
LIVE = "https://www.cricbuzz.com/cricket-match/live-scores"
RECENT = "https://www.cricbuzz.com/cricket-match/live-scores/recent-matches"
PREVIOUS_NOTE = ("No live match right now. This score is from a previous match, "
                 "copied for the purpose of this assignment.")

PAGE_TIMEOUT = 45_000      # most we wait for a page (milliseconds)
SCORE_TIMEOUT = 30_000     # most we wait for a score to appear
HUMAN_TIMEOUT = 120_000    # most we wait for you to tick a check box

# True when the site is asking for a real person.
CHECK_JS = """() => {
  const body = document.body ? document.body.innerText.slice(0, 1500).toLowerCase() : '';
  const text = document.title.toLowerCase() + ' ' + body;
  const answered = [...document.querySelectorAll('textarea[name="g-recaptcha-response"]')]
      .some(t => t.value);
  const box = [...document.querySelectorAll(
      'iframe[src*="recaptcha"][src*="anchor"], iframe[src*="challenges.cloudflare"]')]
      .some(f => !f.src.includes('size=invisible') && f.offsetWidth > 100 && f.offsetHeight > 50);
  return location.pathname.startsWith('/sorry')
      || /verify you are human|verifying you are human|just a moment|unusual traffic/.test(text)
      || (box && !answered);
}"""

# Finds ONE match score box on the page and marks it, so Playwright can read it.
# It starts from each match link and moves outwards until it sees a score,
# but never so far that two different matches get mixed together.
FIND_JS = r"""(wantLive) => {
  const score = new RegExp([
    '\\b\\d{1,3}[-/](10|\\d)\\s*\\(\\d{1,3}(\\.\\d)?[^)]*\\)',
    '\\b\\d{2,3}[-/](10|\\d)(?![\\d])',
    '\\b\\d{2,3}\\s*\\(\\d{1,3}(\\.\\d)?\\s*(ov|ovs|overs)?\\)'
  ].join('|'), 'i');
  const over = /\bwon by\b|\bwon\b(?! the toss)|match tied|match drawn|abandoned|no result/i;
  const selector = 'a[href*="/live-cricket-scores/"], a[href*="/cricket-scores/"]';
  const matchId = a => ((a.getAttribute('href') || '').match(/\/(\d+)(\/|$)/) || [])[1];
  document.querySelectorAll('[data-score-pick]').forEach(e => e.removeAttribute('data-score-pick'));
  for (const link of document.querySelectorAll(selector)) {
    let box = link;
    for (let level = 0; box && box !== document.body && level < 6; level++, box = box.parentElement) {
      const ids = new Set([...box.querySelectorAll(selector)].map(matchId).filter(Boolean));
      if (matchId(link)) ids.add(matchId(link));
      if (ids.size > 1) break;
      const text = box.innerText || '';
      if (text.length > 600) break;
      if (!score.test(text)) continue;
      if (over.test(text) === wantLive) break;
      if (!box.getClientRects().length) break;
      box.setAttribute('data-score-pick', '1');
      return true;
    }
  }
  return false;
}"""


def say(message):
    print(message, flush=True)


def setup_context(context):
    """Common settings for each browser window."""
    context.set_default_timeout(15_000)
    context.set_default_navigation_timeout(PAGE_TIMEOUT)


def wait_for_full_load(page):
    try:
        page.wait_for_load_state("load", timeout=20_000)
    except PlaywrightTimeout:
        say("Some adverts are still loading. Carrying on.")


def open_page(page, url):
    """Open a page. Try twice at the most, then give up."""
    for attempt in (1, 2):
        try:
            page.goto(url, wait_until="domcontentloaded")
            wait_for_full_load(page)
            return
        except PlaywrightError as error:
            if attempt == 2:
                raise RuntimeError(f"Could not open {url}. Check your internet.") from error
            say(f"Page did not load. Trying once more: {url}")


def close_popups(page):
    """Click cookie 'Accept' and notice 'Close' buttons, if any are showing."""
    names = re.compile(r"^\s*(accept all|accept all cookies|accept cookies|accept|i agree|"
                       r"agree|got it|no thanks|not now|close)\s*$", re.I)
    for frame in page.frames:
        try:
            button = frame.get_by_role("button", name=names).locator("visible=true").first
            if button.count():
                button.click(timeout=3_000)
                say("Closed a pop-up.")
        except PlaywrightError:
            pass  # the pop-up went away by itself


def human_check(page, headless):
    """If the site asks for a real person, pause so that YOU can do it."""
    try:
        if not page.evaluate(CHECK_JS):
            return True
        if headless:
            say("The site is asking for a human check. It cannot be done in the hidden run.")
            return False
        say("\n>>> Please tick the 'I'm not a robot' box in the browser.")
        say(">>> I am waiting up to 2 minutes...\n")
        page.wait_for_function(f"() => !({CHECK_JS})()", timeout=HUMAN_TIMEOUT)
        wait_for_full_load(page)
        say("Check completed. Continuing.")
        return True
    except PlaywrightError:
        say("The human check was not completed.")
        return False


def reach_cricbuzz(page, headless):
    """Google -> type 'cricbuzz' like a person -> Enter -> click the result."""
    try:
        open_page(page, GOOGLE)
        close_popups(page)
        if human_check(page, headless):
            box = page.locator('textarea[name="q"], input[name="q"]').first
            box.click()
            box.press_sequentially("cricbuzz", delay=180)   # one letter at a time
            box.press("Enter")
            page.wait_for_load_state("domcontentloaded")
            if human_check(page, headless):
                result = page.locator('a[href^="https://www.cricbuzz.com"]:visible').first
                result.wait_for(timeout=15_000)
                result.click()
                page.wait_for_url(re.compile(r"cricbuzz\.com"))
                wait_for_full_load(page)
    except (PlaywrightError, RuntimeError):
        say("Google search did not work this time.")

    if not re.match(r"https://(www\.|m\.)?cricbuzz\.com", page.url):
        say("Opening Cricbuzz directly.")
        open_page(page, HOME)

    close_popups(page)
    if not human_check(page, headless):
        raise RuntimeError("Cricbuzz asked for a human check that was not completed.")


def go_to_live_scores(page, headless):
    """Click 'Live Scores' in the menu. If that is not possible, open its address."""
    try:
        page.get_by_role("link", name=re.compile(r"^\s*live scores?\s*$", re.I)).first.click(timeout=8_000)
        page.wait_for_url(re.compile(r"live-scores"), timeout=15_000)
        wait_for_full_load(page)
    except PlaywrightError:
        open_page(page, LIVE)
    close_popups(page)
    if not human_check(page, headless):
        raise RuntimeError("Cricbuzz asked for a human check that was not completed.")


def find_score(page, want_live):
    """Wait until a score box really appears. No fixed sleep."""
    try:
        page.wait_for_function(FIND_JS, arg=want_live, timeout=SCORE_TIMEOUT)
    except PlaywrightTimeout:
        return None
    box = page.locator("[data-score-pick]").first
    box.wait_for(state="visible")
    return box


def capture(page, headless):
    reach_cricbuzz(page, headless)
    go_to_live_scores(page, headless)

    box = find_score(page, want_live=True)
    live = box is not None
    if not live:
        say("No live score found. Looking at finished matches.")
        open_page(page, RECENT)
        close_popups(page)
        box = find_score(page, want_live=False)
    if box is None:
        raise RuntimeError("No live match and no previous score could be found on the page.")

    box.scroll_into_view_if_needed()
    text = "\n".join(line.strip() for line in box.inner_text().splitlines() if line.strip())
    say("\n" + ("LIVE SCORE" if live else PREVIOUS_NOTE))
    say("-" * 40)
    say(text)
    say("-" * 40)

    suffix = "_headless" if headless else ""
    box.screenshot(path=FOLDER / f"score_only{suffix}.png")
    say(f"saved score_only{suffix}.png")
    page.screenshot(path=FOLDER / f"score{suffix}.png", full_page=True, timeout=60_000)
    say(f"saved score{suffix}.png")


def make_mp4(webm):
    try:
        import imageio_ffmpeg
        mp4 = webm.with_suffix(".mp4")
        subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error",
                        "-i", str(webm), "-vf", "pad=ceil(iw/2)*2:ceil(ih/2)*2",
                        "-c:v", "libx264", "-pix_fmt", "yuv420p", str(mp4)],
                       check=True, timeout=300)
        webm.unlink()
        say(f"saved {mp4.name}")
    except Exception as error:   # the .webm video is still kept
        say(f"MP4 not made ({type(error).__name__}). Your video is {webm.name}")


def launch(playwright, headless):
    try:
        return playwright.chromium.launch(channel="chrome", headless=headless)
    except PlaywrightError:
        say("Google Chrome not found. Using Playwright's Chromium.")
        return playwright.chromium.launch(headless=headless)


def run(playwright, headless):
    name = "headless" if headless else "visible"
    say(f"\n===== {name.upper()} RUN =====")
    browser = launch(playwright, headless)
    context = browser.new_context(
        viewport={"width": 1280, "height": 720},
        record_video_dir=str(FOLDER),
        record_video_size={"width": 1280, "height": 720},
    )
    setup_context(context)
    page = context.new_page()
    context.on("page", lambda extra: extra.close())   # close advert tabs
    success = False
    try:
        capture(page, headless)
        success = True
    except (PlaywrightError, RuntimeError, OSError) as error:
        say(f"STOPPED: {str(error).splitlines()[0]}")
        try:
            page.screenshot(path=FOLDER / f"error_{name}.png")
            say(f"saved error_{name}.png (shows what was on screen)")
        except PlaywrightError:
            pass
    finally:
        video = page.video
        try:
            context.close()                     # this finishes the recording
            webm = FOLDER / f"video_{name}.webm"
            video.save_as(webm)
            video.delete()
            make_mp4(webm)
        except (PlaywrightError, OSError) as error:
            say(f"Video could not be saved: {str(error).splitlines()[0]}")
        browser.close()
    return success


def main():
    with sync_playwright() as playwright:
        results = {}
        for headless in (False, True):
            try:
                results["headless" if headless else "visible"] = run(playwright, headless)
            except PlaywrightError as error:
                say(f"Browser could not start: {str(error).splitlines()[0]}")
                results["headless" if headless else "visible"] = False
    say("\n===== RESULT =====")
    for name, ok in results.items():
        say(f"{name} run: {'SUCCESS' if ok else 'NOT COMPLETED'}")
    return 0 if all(results.values()) else 1


if __name__ == "__main__":
    sys.exit(main())