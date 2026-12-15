# JavaScript, TypeScript and Node

Adds to `general.md`. Everything there applies. It covers browser scripts, Node tools, Workers and
TypeScript alike.

## Tools

These apply where the repo has a Node toolchain (`package.json`). Script inside a repo with no Node
toolchain, such as a page's inline `<script>`, follows the rules below without the tooling.

- **Prettier** owns layout. The repo's `.prettierrc.json` is written by the house-style repo
  (print width and shared options); a repo that needs an extra option has it recorded, with the
  reason, in the house style's list of repos. Don't edit `.prettierrc.json` in the repo.
- `.node-version` pins Node. The repo's `npm test` (or `npm run verify`) runs the format check,
  the style check, the type check where there is TypeScript, and the tests.
- A Claude Code edit hook formats each JS, TS or CSS file Claude writes and runs the style check
  on it.

## Rules particular to JavaScript

- A one-letter name is fine only in a one-line callback: `.map((x) => x.slug)`. A callback whose
  body opens a block over several lines names its parameters.
- `catch (err)` or `catch (error)`, never `catch (e)`.
- `const` by default, `let` when the value changes, never `var`.
- Strict equality (`===`, `!==`).
- A ternary goes one level deep. Past that, use `if`/`else`, or a small lookup table when it picks
  words by a key.
- Await every promise you start, or say in a line why it runs on its own.
- Every value put into HTML goes through the repo's one escaping helper. Never build HTML from
  unescaped strings.
- A framework's own short names are fine where the framework uses them everywhere (for example
  `c` for Hono's request context); the repo's `docs/code-style.md` lists them.

## TypeScript

- `strict` is on. No `any` without a comment giving the reason.
- Types shared between two workspaces (a Worker and a site) live in one shared module, and a
  change to it changes both sides in the same PR.
