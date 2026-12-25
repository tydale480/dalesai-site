#!/usr/bin/env python3
"""Let Cloudflare's visitor counter load after the page, so that nothing waits for it.

Cloudflare adds its counter to the end of every page on its way to the visitor:
    <script type="module" src="https://static.cloudflareinsights.com/..." data-cf-beacon=...>
The browser calls a page ready only when such a script has come or has failed. Some ad blockers
answer "0.0.0.0" for the counter's address, and Safari then keeps trying for about 30 seconds.
Until then a link to a part of a page stays at the top (seen on 2026-12-25).

build.py puts SCRIPT at the very end of every page, right before the place where Cloudflare adds
the counter. It takes the counter out while the browser is still reading the page and puts it
back once the page has loaded. The counter sends its report only then anyway.

Standard library only.
"""
from __future__ import annotations

from pathlib import Path

SCRIPT = """<script>
/* Cloudflare adds its visitor counter right below. It waits until the page has loaded, so the page never waits for the counter (tools/counter.py). */
(function(){
  if(!window.MutationObserver)return;
  var watch=new MutationObserver(function(list){list.forEach(function(m){[].forEach.call(m.addedNodes,hold)})});
  function hold(s){
    if(s.nodeName!=='SCRIPT'||!s.hasAttribute('data-cf-beacon'))return;
    watch.disconnect();
    var type=s.getAttribute('type');
    s.type='text/plain';
    addEventListener('load',function(){setTimeout(function(){
      if(type===null)s.removeAttribute('type');else s.type=type;
      document.body.appendChild(s);
    })});
  }
  watch.observe(document.documentElement,{childList:true,subtree:true});
  document.addEventListener('DOMContentLoaded',function(){watch.disconnect()});
})();
</script>
"""
END = b"</body>"


def fill_pages(out: Path) -> int:
    """Put SCRIPT at the end of every finished page. A file without </body> isn't a page (the one that proves to Google whose site this is) and stays as it is."""
    n = 0
    for page in sorted(out.rglob("*.html")):
        data = page.read_bytes()
        i = data.rfind(END)
        if i >= 0:
            page.write_bytes(data[:i] + SCRIPT.encode() + data[i:])
            n += 1
    return n
