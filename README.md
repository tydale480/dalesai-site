# dalesai.com

The source for [dalesai.com](https://dalesai.com).

- **Live site:** every merge into `main` builds the site with `tools/build.py` and deploys it to Cloudflare Pages.
- **Checks:** every pull request runs `tools/check_site.py`. Main is protected, so nothing merges until the checks pass and the change is approved.
- **What gets published:** only the files `tools/build.py` allows. Tools, workflows and notes in this repository never reach the live site.
- **Home page:** `index.html` is one continuous 3D trip in a single file. The details live on three plain pages: `creators.html`, `lab.html` and `services.html`. Visitors without 3D, with reduced motion or with data saver on get the same story with still pictures.
- **Free guides:** `guides.html` shows all playbooks, skills and news together at [dalesai.com/guides](https://dalesai.com/guides). The newest titles also appear on the home page and on the creators, lab and services pages. `tools/guides.py` refreshes those lists on every build, between the `<!-- guides:NAME -->` marks, so a new guide shows up everywhere by itself. Never edit the text between the marks by hand. `tools/test_guides.py` checks it.
- **Playbooks:** each file in `playbooks/entries/` becomes a page at [dalesai.com/playbooks/](https://dalesai.com/playbooks/). The build also adds it to `sitemap.xml` and `llms.txt`.
- **Skills and AI news:** each file in `skills/entries/` becomes a page at [dalesai.com/skills/](https://dalesai.com/skills/), and each file in `news/issues/` becomes a page at [dalesai.com/news/](https://dalesai.com/news/). Each file in `news/mac-tests/` becomes a hands-on test page, listed on the same news page.
- **Skills as files, and as a link:** on every build `tools/skill_files.py` turns the skills into files people can add to Claude, ChatGPT or another AI app, at `/skills/files/`. `functions/mcp.js` hands out the same skills as a link for AI apps (`https://dalesai.com/mcp`). It is the only code that runs on the live site; it saves nothing and can only hand out the skills. `tools/test_skill_files.py` and `tools/test_mcp.mjs` check both.
- **Sign-up box:** `tools/signup.py` puts it on the skills pages and the home page. Addresses go straight to Kit, the email service, and never pass through this site. The box shows once `KIT_FORM_ID` has the number of the form in Kit.

Contact: hello@dalesai.com
