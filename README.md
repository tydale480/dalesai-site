# dalesai.com

The source for [dalesai.com](https://dalesai.com).

- **Live site:** every merge into `main` builds the site with `tools/build.py` and deploys it to Cloudflare Pages.
- **Checks:** every pull request runs `tools/check_site.py`. Main is protected, so nothing merges until the checks pass and the change is approved.
- **What gets published:** only the files `tools/build.py` allows. Tools, workflows and notes in this repository never reach the live site.
- **Playbooks:** each file in `playbooks/entries/` becomes a page at [dalesai.com/playbooks/](https://dalesai.com/playbooks/). The build also adds it to `sitemap.xml` and `llms.txt`.

Contact: hello@dalesai.com
