---
title: Get found by Google and AI apps
slug: get-found-by-google-and-ai-apps
number: 5
audience: business
summary: An AI checks whether Google and AI apps can read your website, then drafts the missing files and clearer page titles. You approve every change.
service: automation
published: 2026-12-24
last_checked: 2026-12-24
---

## The problem

A website can look fine to you and still be hard to find. Google and AI apps send out crawlers, small programs that read web pages. If a crawler is shut out, never learns that a page exists, or can't tell what it's about, people looking for what you do may never see you.

You won't notice by looking at your own site. On this one, dalesai.com, every mistyped address used to show the home page, as if that page existed. Nobody saw it until an AI went through the site.

## What the AI does

An AI agent, an assistant that can open pages and edit files, reads your site the way a crawler does and drafts the fixes:

- **Reads every page.** It lists broken links, missing titles, and wrong addresses that should say "page not found" but don't.
- **Rewrites page titles.** Each page gets a clear, short title of its own.[^1] The home page title here went from 67 characters to 56.
- **Makes a sitemap**, a list of your pages for search engines. Google says it isn't required,[^1] but it's quick to add. Ours updates itself whenever the site changes.
- **Checks robots.txt**, a small file that tells crawlers where they may go. OpenAI says a site that shuts out its search crawler, OAI-SearchBot, won't be shown in ChatGPT's search answers, except as a plain link.[^2]
- **Names one official address per page**, so search engines know which copy counts.

The next part is yours. In Search Console, Google's free page with your search numbers, you prove the site belongs to you, for example with a small file from Google.[^3] Then you hand in the sitemap. Google read ours within a day, and a simple script, no AI needed, now reports our numbers every Monday.

You may hear that you need a special file for AI, often called llms.txt. Google says its Search ignores files like that, its AI answers included.[^4] Other services may read one, so treat it as optional. What does matter is a switch in Search Console that decides whether your site can appear in Google's AI answers. It's set to include you unless someone changed it, so look once.[^5]

## What you need

- **Access to your website**, or the person who has it. Someone must be able to add files and change titles. Some website builders already make a sitemap for you,[^1] so look there first.
- **A Google account for Search Console.** Use one the business will keep. Leave Google's small file in place: if it's gone, so is your proof.[^3]
- **A copy of the site as it is today**, so every change can be undone.
- **Matching facts.** Your name, hours and services should read the same everywhere. The skill [Claim your business profile in ChatGPT](/skills/claim-your-business-profile-in-chatgpt/) helps you collect them.
- **A person who says yes.** The AI proposes. You read each change before it goes live.

## Limits

- **Nobody can promise you a spot.** Google says a page can follow every rule and still not be shown.[^4] Be careful with anyone who sells you a top position.
- **It takes time.** Google says some changes show up in hours and others take months.[^1]
- **Readable isn't the same as useful.** These steps only open the door. In the long run, Google says, original and helpful content will likely do more.[^4]
- **A check is only as good as its last look.** Ask the AI how many pages it read, and when. An old check knows nothing about last week's new page.
- **Letting AI apps in is your choice.** OpenAI uses one crawler for search and another for training its models, and you can allow one without the other.[^2]

## How DalesAI can help

I design and build websites by hand, and dalesai.com is where I test this routine: an AI agent checks the pages and drafts the fixes, and nothing goes live without my OK. If you'd like it set up for your site, see [Automation and integration](https://dalesai.com/services) or email [hello@dalesai.com](mailto:hello@dalesai.com) with your web address and what you want to be found for.

## Sources

- [SEO Starter Guide (Google Search Central)](https://developers.google.com/search/docs/fundamentals/seo-starter-guide)
- [Overview of OpenAI Crawlers (OpenAI)](https://developers.openai.com/api/docs/bots)
- [Verify your site ownership (Google Search Console Help)](https://support.google.com/webmasters/answer/9008080)
- [Optimizing your website for generative AI features on Google Search (Google Search Central)](https://developers.google.com/search/docs/fundamentals/ai-optimization-guide)
- [Search generative AI control (Google Search Console Help)](https://support.google.com/webmasters/answer/16908024)
