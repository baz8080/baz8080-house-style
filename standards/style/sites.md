# Sites: what a public site promises its readers

For repos that publish a public site. Admin and LAN tools are not covered: they may set login
cookies and load what they need.

## Visitor privacy

1. **No cookies for readers.** Browser storage only keeps a reader's own setting or draft.
2. **Visits are counted only by Cloudflare Web Analytics' cookieless beacon**, added by the site
   itself on the live build, with Cloudflare's automatic injection off. Any other count is a
   first-party total with no IP, cookie or browser detail.
3. **Nothing loads from another host until the reader asks**: no outside fonts, CDNs, maps or
   tiles. Video and spam-check frames load when pressed. The beacon is the one exception.
4. **A reader's position is used in the browser.** A file fetched because of it shows a coarse
   area at most, never the point, and the code says how coarse.
5. **A site that counts visits or takes input has a privacy page** saying what goes where, with a
   "Last updated" date.
6. **On Cloudflare Pages, `_headers` sends a CSP** naming only the outside hosts the site uses, with
   `frame-ancestors 'none'`, `X-Content-Type-Options: nosniff`,
   `Referrer-Policy: strict-origin-when-cross-origin` and a Permissions-Policy.

## Page weight

7. **What a reader downloads before doing anything has a budget of 500 KB** (500 × 1024 bytes,
   uncompressed: the first page's HTML and the data and scripts it loads at start), unless the site
   sets a lower one. PR checks build with current data and **fail** over the budget. A build that
   only refreshes data warns and still deploys, so growth never leaves stale data up.
8. **Photos have a budget per kind.** Over it fails, unless a person has marked that photo as
   looked at, recorded in the data.

## Words and links

9. **One name per thing.** The site's CLAUDE.md lists the names readers see and the words never
   used for them, with the reason, and a test over the built pages fails on a never-used word.
   Copy says what the data shows, not what it cannot know.
10. **Never link the domains in `.house/never-link.txt`**: they lapsed and now serve gambling pages.
    A site that links addresses from its data checks each one, subdomains included, at build, and
    a test scans every built file for them. A new domain goes in the repo and the hub the same day.

## Indexing and edges

11. **Before launch every response sends noindex, and `*.pages.dev` always does.** robots.txt and
    the sitemap are at the host's root. A site under a path on a shared host (GitHub Pages) can't
    put files there, so its sitemap is submitted in Search Console instead.
12. **Every site has a 404 page.**
13. **A site about another body's service says "not affiliated with" that body on every page**,
    held by a test.
