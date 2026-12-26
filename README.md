# dalesai.com

The source for [dalesai.com](https://dalesai.com).

- **Live site:** every merge into `main` builds the site with `tools/build.py` and deploys it to Cloudflare Pages.
- **Checks:** every pull request runs `tools/check_site.py`. Main is protected, so nothing merges until the checks pass and the change is approved.
- **What gets published:** only the files `tools/build.py` allows. Tools, workflows and notes in this repository never reach the live site.
- **Home page:** `index.html` is one continuous 3D trip in a single file. The details live on three plain pages: `creators.html`, `lab.html` and `services.html`. Visitors without 3D, with reduced motion or with data saver on get the same story with still pictures.
- **Free guides:** `guides.html` shows all playbooks, skills and news together at [dalesai.com/guides](https://dalesai.com/guides). The newest titles also appear on the home page and on the creators, lab and services pages. `tools/guides.py` refreshes those lists on every build, between the `<!-- guides:NAME -->` marks, so a new guide shows up everywhere by itself. Never edit the text between the marks by hand. `tools/test_guides.py` checks it.
- **Playbooks:** each file in `playbooks/entries/` becomes a page at [dalesai.com/playbooks/](https://dalesai.com/playbooks/). The build also adds it to `sitemap.xml` and `llms.txt`.
- **Skills and AI news:** each file in `skills/entries/` becomes a page at [dalesai.com/skills/](https://dalesai.com/skills/), and each file in `news/issues/` becomes a page at [dalesai.com/news/](https://dalesai.com/news/). Each file in `news/mac-tests/` becomes a hands-on test page, listed on the same news page.
- **The free pack:** every build makes the page `/skills/files/`, where people land after signing up. `tools/skill_files.py` turns the skills into files for Claude, ChatGPT and other AI apps. `tools/booklet.py` puts all playbooks into one PDF, to print or to keep on a phone; `tools/pdf.py` writes it, with the fonts in `tools/fonts/`. New playbooks and skills get in by themselves. A character those fonts don't have, such as an emoji, stops the check and is named.
- **The link for AI apps:** `functions/mcp.js` hands out the same skills at `https://dalesai.com/mcp`. It is the only code that runs on the live site; it saves nothing and can only hand out the skills. `tools/test_skill_files.py` and `tools/test_mcp.mjs` check the pack and the link.
- **Telling search engines:** after every publish, `tools/indexnow.py` tells Bing and the other search engines that use [IndexNow](https://www.indexnow.org) which pages are new, changed or gone. It's free and needs no account. It compares the new pages with the live ones, so a change in looks alone sends nothing. If it has a problem, the publish goes on without it, and the run says what was wrong. `tools/test_indexnow.py` checks it.
- **Sign-up box:** `tools/signup.py` puts it on the home page, on `/guides`, on the lists of playbooks, skills and AI news, and under every one of them. Addresses go straight to Kit, the email service, and never pass through this site. The box shows while `KIT_FORM_ID` has the number of the form in Kit.

Contact: hello@dalesai.com
