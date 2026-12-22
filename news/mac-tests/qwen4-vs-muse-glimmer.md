---
title: Qwen4 or Muse Glimmer? I tested two free AI models on my Mac
slug: qwen4-vs-muse-glimmer
summary: Two free AI models, one M5 Max Mac. Muse Glimmer got every hard question right. Qwen4 slipped on a few, but wrote about five times faster.
published: 2026-12-21
tested_on: an M5 Max with 128 GB
---

## The short version

You can download an AI model and run it on your own Mac, so what you type stays on your computer. On December 20 I tested two of them on mine: Qwen4 35B from Alibaba[^1] and Muse Glimmer 1.5 30B from Meta.[^2]

- **Qwen4 is the fast one.** In a plain speed test it wrote 600 tokens, about 450 words, in 4 seconds. Glimmer took 21.
- **Glimmer is the careful one.** It got every question right on all four hard tests. Qwen4 missed at least one on each.
- **On everyday jobs they tied.** Both finished all 48 of my agent tasks, such as editing files, running commands and reading web pages.

One thing to know first: I tested copies that other people had modified so the models don't refuse requests. They aren't the official releases, which may score differently.

## The results

| Test | Qwen4 35B | Muse Glimmer 1.5 |
|---|---|---|
| Hard logic, dates and math (80 answers) | 73 right | **80 right** |
| Writing working code (32) | 31 | **32** |
| Reasoning puzzles (48) | 46 | **48** |
| Finding facts in a long chat (20) | 19 | **20** |
| Everyday agent tasks (48) | 48 | 48 |
| Picking the right saved skill for a request (12) | **12** | 11 |
| Time to write 600 tokens | **4 seconds** | 21 seconds |
| Size of the copy I tested | 35 GB | **21 GB** |

Dates were Qwen4's weak spot: it got 6 of 10 right. I asked each of those hard questions twice, and every one it missed, it got right on the other try. So these look like slips, not things it can't do.

One puzzle turned out to have two fair answers, so I accepted both after the test. Scored the strict way, Qwen4 gets 71 instead of 73.

A gap of one or two answers can be luck. The speed gap and the date mistakes are the results I'd trust. In real use the wait for Glimmer is longer than the table shows, because it also wrote about 65% more while thinking through a typical hard question.

## What it means for your Mac

### Check your memory first

Open the Apple menu and choose About This Mac. The whole model has to fit in your Mac's memory, with room left for the chat and everything else you have open.

LM Studio, an app for running AI models on Macs with Apple chips, has ready-made copies of both official versions. The Qwen4 copy is 32 GB[^3] and the Glimmer copy is 17 GB.[^4] So a 32 GB Mac is too small for that Qwen4 copy, and a 16 GB Mac is too small for that Glimmer one. I haven't run those two copies, and I only tested on a 128 GB Mac.

### Pick by the job

- **Drafts, summaries and quick questions:** Qwen4. The speed is what you'll notice every day.
- **Problems worth waiting for, like schedules or tricky math:** Glimmer.

I kept both. Qwen4 does the daily work, and Glimmer is the backup for hard problems.

### Get the official version

Both official models are free to download under the Apache 2.0 license, which allows business use.[^1][^2] Start there, not with a modified copy like mine. Meta warns that changes like these can weaken or remove a model's safeguards, and that its own test results don't carry over to modified copies.[^2] I wouldn't put one in front of customers.

Whichever you pick, check dates, totals and anything a customer will read. A perfect score on my tests isn't a promise about your work.

## How I tested

- **Setup:** both models ran on the same Mac in oMLX, an app that runs AI models on Apple chips.[^5]
- **Grading:** a script checked every answer against a known result. No AI graded another AI.
- **Speed:** each model ran alone, twice, on the same story request, and was stopped at 600 tokens. A token is about three quarters of a word.
- **Extra time for Glimmer:** on the agent tasks it got three times the usual time limit, so being slow didn't count as failing.
- **Not tested:** pictures, smaller Macs and the official versions.

Why the speed gap? Qwen4 has 35 billion parameters, the numbers a model learns in training, but uses only about 3 billion of them at a time.[^1] Glimmer has about 30 billion and uses nearly all of them for every word.[^2]

## Sources

- [Qwen4-35B-A3B, the official page from Qwen](https://huggingface.co/Qwen/Qwen4-35B-A3B)
- [Muse Glimmer 1.5 30B, the official page from Meta](https://huggingface.co/meta-models/Muse-Glimmer-1.5-30B)
- [Qwen4-35B-A3B for Mac, 4-bit copy from LM Studio](https://huggingface.co/lmstudio-community/Qwen4-35B-A3B-MLX-4bit)
- [Muse Glimmer 1.5 30B for Mac, 4-bit copy from LM Studio](https://huggingface.co/lmstudio-community/Muse-Glimmer-1.5-30B-MLX-4bit)
- [oMLX project page](https://github.com/jundot/omlx)
