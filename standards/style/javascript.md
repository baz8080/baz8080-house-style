# JavaScript, TypeScript and Node

Adds to `general.md`. Everything there applies. It covers browser scripts, Node tools, Workers and
TypeScript alike.

## Tools

These apply where the repo has a Node toolchain (`package.json`). Script inside a repo with no Node
toolchain, such as a page's inline `<script>`, follows the rules below without the tooling.
`html-css.md` says when a page's script gets its own file.

- **Prettier** owns layout. The repo's `.prettierrc.json` is written by the house-style repo
  (print width and shared options); a repo that needs an extra option has it recorded, with the
  reason, in the house style's list of repos. Don't edit `.prettierrc.json` in the repo.
- `.node-version` pins Node. The repo's `npm test` (or `npm run verify`) runs the format check,
  the style check, the type check where there is TypeScript, and the tests.
- A Claude Code edit hook formats each JS, TS or CSS file Claude writes and runs the style check
  on it.

## Default tools

One tool per job, the same in every Node repo. A repo that picks another says why in an owner's
rule; the differences listed here already have their reason.

- **Node:** one current major in `.node-version`, the same in every repo. CI reads it
  (`node-version-file: .node-version`) rather than naming a version.
- **Packages:** npm, with `package-lock.json` committed; workspaces where one repo holds several
  packages. A tool run with `npx` is pinned in a `package.json` that Dependabot watches.
- **Language:** TypeScript (`strict`), as ES modules. Use JavaScript only for a simple, good reason:
  the browser loads the script as it is, say, or the file runs somewhere without the repo's Node.
  The repo's `docs/code-style.md` lists what stays JavaScript and why.
- **Tests:** `node:test`, faking with `mock.fn` or by swapping `fetch`. vitest only for Worker code
  that must run in workerd.
- **Browser and accessibility tests:** Playwright with `@axe-core/playwright`.
- **Site build:** Eleventy with Nunjucks; esbuild where output is minified.
- **Hosting:** Cloudflare Pages, with Workers for server code. Hono only for a Worker that routes
  an API.
- **Lint:** Prettier and the repo's style check. No ESLint.
- **HTTP:** `fetch`.

## Rules particular to JavaScript

- A one-letter name is fine only in a one-line callback: `.map((x) => x.slug)`. A callback whose
  body opens a block over several lines names its parameters.
- `catch (err)` or `catch (error)`, never `catch (e)`.
- `const` by default, `let` when the value changes, never `var`.
- Strict equality (`===`, `!==`), except `x == null`, which tests for null or undefined in one go.
- A ternary goes one level deep. Past that, use `if`/`else`, or a small lookup table when it picks
  words by a key.
- No `&&` in either result of a ternary (general 5). It looks short, but the reader has to stop and
  work it out:

  ```js
  const canSkip = ({ later, approved, queue, result }) =>
    approved ? (Boolean(queue) && !result) || result?.state === "sent" : Boolean(later);
  ```

  Return early and name each part:

  ```js
  function canSkip({ later, approved, queue, result }) {
    if (!approved) return Boolean(later);
    const isQueued = Boolean(queue) && !result;
    const isSent = result?.state === "sent";
    return isQueued || isSent;
  }
  ```

  `isOpen && hasRoom ? "Book" : ""` and `name ? name.first || "Someone" : ""` are fine.
- Use a short regex to check for several values at once (general 5):
  `/^(yes|no|on|off)$/.test(answer)`. For one value, use a plain check: `name.endsWith(".svg")`,
  not `/\.svg$/.test(name)`.
- Don't leave a hard-to-read regex in a condition. This one only checks for the home page:

  ```js
  if (!/^\/(?:[?#]|$)/.test(address)) return address;
  ```

  Use plain checks, and give them a name:

  ```js
  const isHome = (address) =>
    address === "/" || address.startsWith("/?") || address.startsWith("/#");

  if (!isHome(address)) return address;
  ```
- Common idioms and names stay as they are, such as a lookup table with `??`, or Node's `req` and
  `res`. If one is hard to follow, keep it and give its result a name.
- Await every promise you start, or say in a line why it runs on its own.
- Every value put into HTML goes through the repo's one escaping helper. Never build HTML from
  unescaped strings.
- HTML in code keeps to the line length. Prettier can't wrap a template, so break it yourself: name
  each part first, then put one element on a line. A condition that's longer than a line doesn't go
  inside a template. Give it a name above.
- Past three arguments, pass one object with named keys. Never pass a bare `true` or `false` beside
  other arguments: `fillField(fields, name, value, true)` doesn't say what it turns on
  (general 2 and 9).

## TypeScript

- New code is TypeScript. Convert an older JavaScript file when you're changing a lot of it anyway,
  in its own PR. Don't convert them all in one sweep.
- Node runs `.ts` files as they are, so a Node tool has no build step. Imports include the `.ts`.
  Turn on two settings that refuse what Node can't run. `erasableSyntaxOnly` refuses enums,
  namespaces and parameter properties. `verbatimModuleSyntax` makes you write `type` when you
  import a type.
- `strict` is on. No `any` without a comment giving the reason.
- Give text from a fixed list its own type, so the type check catches typos:
  `type Status = "open" | "done"`.
- A shape is written once, as a type. What a caller must pass, or what a record holds, is a type
  that others import. It isn't a comment that lists the fields, or a second type written out where
  it's used.
- Types shared between two workspaces (a Worker and a site) live in one shared module, and a
  change to it changes both sides in the same PR.
