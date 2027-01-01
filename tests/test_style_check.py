import json
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

HUB = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HUB / "tools"))

import style_check  # noqa: E402

HAS_SHELLCHECK = shutil.which("shellcheck") is not None
NO_SHELLCHECK = "shellcheck is not installed: pipx install shellcheck-py, then run the tests again"
UNQUOTED = "#!/usr/bin/env bash\nset -euo pipefail\nrm $1\n"


def names(found):
    return sorted(message.split("`")[1] for _, message in found if "`" in message)


def python(source, allowed=frozenset()):
    return style_check.python_findings(textwrap.dedent(source), set(allowed))


def javascript(source, allowed=frozenset()):
    return style_check.braced_findings(textwrap.dedent(source), set(allowed), kotlin=False)


def kotlin(source, allowed=frozenset()):
    return style_check.braced_findings(textwrap.dedent(source), set(allowed), kotlin=True)


class PythonTest(unittest.TestCase):
    def test_one_letter_names_are_refused(self):
        found = python("""
            def total(a, rows):
                n = 0
                with open(rows) as f:
                    pass
                try:
                    pass
                except OSError as e:
                    pass
        """)
        self.assertEqual(names(found), ["a", "e", "f", "n"])

    def test_an_attribute_set_on_self_or_cls_is_a_name_but_another_objects_is_not(self):
        found = python("""
            def reset(self, cls, axes):
                self.g, self.graph = 1, 2
                cls.fx = self.did_reset = 3
                axes.q = self.q.total = self.r
        """)
        self.assertEqual(names(found), ["did_reset", "fx", "g"])

    def test_comprehensions_lambdas_counters_and_coordinates_are_allowed(self):
        found = python("""
            ids = [r.id for r in rows]
            key = lambda r: r.id
            for i in range(3):
                x, y, _ = point
        """)
        self.assertEqual(found, [])

    def test_a_walrus_inside_a_one_line_comprehension_is_allowed(self):
        self.assertEqual(python("found = [c for v in rows if (c := pick(v))]\n"), [])

    def test_a_counter_name_outside_a_loop_is_refused(self):
        self.assertEqual(names(python("k = 3\n")), ["k"])

    def test_a_name_the_repo_allows_is_not_refused(self):
        self.assertEqual(python("c = context()\n", allowed={"c"}), [])

    def test_a_comment_naming_a_person_and_a_date_is_refused(self):
        found = python("""
            limit = 3  # raised by Barry on 2026-11-03
            other = 4  # asked @baz8080 2026-11-03
            fine = 5  # measured on 2026-11-03
        """)
        self.assertEqual([line for line, _ in found], [2, 3])

    def test_two_letter_codes_are_refused_but_words_and_pairs_are_not(self):
        found = python("""
            def ok(db, fx):
                _ev = 1
                lo, hi, x0, y1 = bounds
        """)
        self.assertEqual(names(found), ["_ev", "fx"])

    def test_a_coordinate_pair_is_allowed_only_when_both_are_there(self):
        source = "cx, cy = centre\ntx = 3\n"
        self.assertEqual(names(style_check.findings_for("plot.py", source, set())), ["tx"])

    def test_a_two_letter_code_the_repo_allows_is_not_refused(self):
        self.assertEqual(python("ax = axes()\n", allowed={"ax"}), [])

    def test_a_short_function_name_is_refused(self):
        self.assertEqual(names(python("def f():\n    pass\n")), ["f"])

    def test_a_comment_citing_an_issue_or_pr_is_refused(self):
        found = python("""
            one = 1  # see issue 12
            two = 2  # settled in PR #34
            three = 3  # (#5)
            four = 4  # since #67
            five = 5  # baz8080/uisce#8
            fine = 6  # a PKCS #8 key, colour #fff, and https://example.com/page#90
            fine = 7  # the API issues 3 tokens per call
        """)
        self.assertEqual([line for line, _ in found], [2, 3, 4, 5, 6])

    def test_an_em_dash_is_refused_in_a_comment_but_not_in_a_string(self):
        found = python("""
            placeholder = "\u2014"
            limit = 3  # high \u2014 for now
        """)
        self.assertEqual(found, [(3, style_check.DASH_MESSAGE)])

    def test_names_the_names_section_rules_out_are_refused(self):
        found = python("""
            def did_not_go(save_trouble, is_bad):
                not_yet = 1
        """)
        self.assertEqual(names(found), ["did_not_go", "is_bad", "not_yet", "save_trouble"])

    def test_words_that_only_look_ruled_out_are_allowed(self):
        found = python("""
            def troubleshoot(notes, didactic, is_badge, is_bad_request):
                not_found = notice = nothing = 1
                not_for_sale = did = 2
        """)
        self.assertEqual(found, [])

    def test_a_ruled_out_name_the_repo_allows_is_not_refused(self):
        self.assertEqual(python("not_before = _not_before = 1\n", allowed={"not_before"}), [])


class PageTest(unittest.TestCase):
    def test_a_page_inline_script_is_read_on_its_own_lines(self):
        page = """<p>const a = 1;</p>
<script type="application/ld+json">
{"note": "const b = 2"}
</script>
<script>
const q = 1; // high \u2014 for now
</script>
<!-- see
issue 12 -->
<style>
/* by Barry, 2026-11-03 */
</style>
"""
        found = style_check.findings_for("page.html", page, set())
        self.assertEqual([line for line, _ in sorted(found)], [6, 6, 9, 11])

    def test_only_comments_are_read_in_css(self):
        sheet = '.tile::before { content: "\u2014"; }\n/* one\n   two \u2014 three */\n/* #333 on #000000 */\n'
        self.assertEqual(style_check.findings_for("site.css", sheet, set()), [(3, style_check.DASH_MESSAGE)])


class JavaScriptTest(unittest.TestCase):
    def test_declarations_catch_and_long_callbacks_are_refused(self):
        found = javascript("""
            const a = 1;
            let b, count = 0;
            try { run(); } catch (e) { report(); }
            rows.forEach((r) => {
              total += r.price;
            });
            function sum(p, q) {
              return p + q;
            }
        """)
        self.assertEqual(names(found), ["a", "b", "e", "p", "q", "r"])

    def test_one_line_callbacks_counters_and_destructuring_are_allowed(self):
        found = javascript("""
            const ids = rows.map((r) => r.id);
            const sorted = rows.sort((a, b) => { return a.n - b.n; });
            for (let i = 0; i < 3; i++) {}
            for (const k of keys) {}
            const { a, b } = pair;
            const wrapped = rows.map((r) =>
              r.id,
            );
        """)
        self.assertEqual(found, [])

    def test_names_a_destructuring_picks_are_refused(self):
        found = javascript("""
            for (const [i, item] of items.entries()) {}
            for (const [m, { price: p, unit }] of rows) {}
            const [first, q] = pair;
        """)
        self.assertEqual(names(found), ["m", "p", "q"])

    def test_a_classic_for_counter_may_be_any_letter_but_only_there(self):
        found = javascript("""
            for (let n = 2; clash(key, n); n++) {}
            for (const n of rows) {}
            let m = 2;
        """)
        self.assertEqual(names(found), ["m", "n"])

    def test_a_one_line_callback_before_a_block_and_an_empty_arrow_are_allowed(self):
        found = javascript("""
            for (const rel of dirs.sort((a, b) => b.length - a.length)) {
              run(rel);
            }
            button.addEventListener("click", () => {
              go();
            });
            let i = 0;
        """)
        self.assertEqual(found, [])

    def test_strings_regexes_and_comments_hide_nothing_and_add_nothing(self):
        found = javascript("""
            const label = "const q = 1";
            const pattern = /const r = 2/g;
            const half = total / 2; // const s = 3
            const template = `
              let t = ${value}
            `;
        """)
        self.assertEqual(found, [])

    def test_typescript_parameters_and_framework_names(self):
        source = """
            app.get("/", async (c: Context) => {
              return c.text("ok");
            });
        """
        self.assertEqual(names(javascript(source)), ["c"])
        self.assertEqual(javascript(source, allowed={"c"}), [])

    def test_a_comment_naming_a_person_and_a_date_is_refused(self):
        found = javascript("""
            // keep the old name, asked by Barry on 2026-10-28
            /* measured on 2026-10-28 */
            const total = 1;
        """)
        self.assertEqual([line for line, _ in found], [2])

    def test_names_the_names_section_rules_out_are_refused(self):
        found = javascript("""
            const notYet = 1;
            function didSend(saveTrouble) {}
            const isBad = (mailTrouble) => mailTrouble;
            const { status: NOT_TOLD } = record;
            const kind = {
              didNotGo: (maker) => skip(maker),
              recordTrouble: async function (why) {},
            };
        """)
        ruled_out = [
            "NOT_TOLD",
            "didNotGo",
            "didSend",
            "isBad",
            "mailTrouble",
            "notYet",
            "recordTrouble",
            "saveTrouble",
        ]
        self.assertEqual(names(found), ruled_out)

    def test_a_function_key_after_a_ternary_is_still_read(self):
        found = javascript("const kind = { isOn: count ? 1 : 2, didNotGo: (maker) => skip(maker) };")
        self.assertEqual(names(found), ["didNotGo"])

    def test_a_use_of_a_ruled_out_name_is_left_alone(self):
        found = javascript("""
            const problem = login.trouble || saveTrouble(notYet);
            const notFound = (request) => page(request, notForSale);
            const send = isReady ? post(notYet) : (value) => value;
            const skip = isReady ? notYet : (value) => value;
            const kind = { isReady: count ? 1 : 2, didNotGo: skip };
        """)
        self.assertEqual(found, [])

    def test_a_long_line_of_html_in_a_template_is_refused(self):
        link = '<a class="button" href="${safeUrl(address)}">${escape(label)}</a>'
        source = f"const row = html`<li>{link * 3}</li>`;\nconst text = `{'word ' * 40}`;\n"
        found = style_check.findings_for("admin/page.js", source, set())
        self.assertEqual(found, [(1, style_check.HTML_LINE_MESSAGE.format(len(source.split("\n")[0])))])

    def test_long_html_is_left_alone_in_a_test_and_in_code(self):
        expected = f"assert.equal(html, '<li>{'<b>word</b>' * 20}</li>');\n"
        typed = f"const rows: Map<string, Array<number>> = {' + '.join(['count'] * 40)};\n"
        self.assertEqual(style_check.findings_for("tests/page.test.js", expected, set()), [])
        self.assertEqual(style_check.findings_for("admin/page.ts", typed, set()), [])

    def test_a_long_line_with_one_tag_or_one_long_value_is_left_alone(self):
        usage = f"const usage = 'usage: tool <file> {'word ' * 40}';\n"
        icon = f"""const icon = '<svg viewBox="0 0 24 24"><path d="{"M12 2 " * 30}"/></svg>';\n"""
        commented = f"const count = 1; // was <b>{'word ' * 40}</b> in the old page\n"
        self.assertEqual(style_check.findings_for("tools/run.js", usage, set()), [])
        self.assertEqual(style_check.findings_for("site/icon.js", icon, set()), [])
        self.assertEqual(style_check.findings_for("site/count.js", commented, set()), [])

    def test_a_regex_or_comment_inside_a_template_does_not_end_it_early(self):
        found = javascript("""
            const quoted = `<q>${text.replace(/"/g, "&quot;").replace(/'/g, "&#39;")}</q>`;
            const a = 1;
            const half = `${total / 2 /* not "}" yet */}`;
            const b = 2;
        """)
        self.assertEqual(names(found), ["a", "b"])

    def test_html_in_a_template_inside_a_template_is_still_read(self):
        row = '<li class="row"><a href="${row.address}">${escape(row.label)}</a> ${row.count} left</li>'
        source = f'const list = `<p>${{rows.map((row) => `{row * 2}`).join("")}}</p>`;\nconst q = 1;\n'
        found = style_check.findings_for("admin/page.js", source, set())
        self.assertEqual(sorted(line for line, _ in found), [1, 2])


class KotlinTest(unittest.TestCase):
    def test_declarations_catch_parameters_and_long_lambdas_are_refused(self):
        found = kotlin("""
            fun total(a: Int, rows: List<Row>): Int {
                val n = 0
                val (p, q) = pair
                try { run() } catch (e: IOException) { report() }
                rows.forEach { r ->
                    println(r)
                }
                return n
            }
        """)
        self.assertEqual(names(found), ["a", "e", "n", "p", "q", "r"])

    def test_one_line_lambdas_loops_and_strings_are_allowed(self):
        found = kotlin('''
            val ids = rows.map { r -> r.id }
            for (i in 0 until 3) {}
            for ((k, value) in map) {}
            val text = """
                val q = 1
            """
            val name = "val r = 2"
            var i = 0
        ''')
        self.assertEqual(found, [])

    def test_names_the_names_section_rules_out_are_refused(self):
        found = kotlin("""
            val notYet = 1
            val (notTold, other) = pair
            fun didSend(saveTrouble: String): Boolean {
                try { run() } catch (mailTrouble: IOException) { report() }
                return true
            }
        """)
        self.assertEqual(names(found), ["didSend", "mailTrouble", "notTold", "notYet", "saveTrouble"])


class ChangedLinesTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.repo = Path(self.temp.name)
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.email", "test@example.com")
        self.git("config", "user.name", "test")
        (self.repo / "old.py").write_text("x0 = 1\nn = 2\n")
        self.git("add", ".")
        self.git("commit", "-q", "-m", "base")
        self.git("switch", "-q", "-c", "branch")

    def tearDown(self):
        self.temp.cleanup()

    def git(self, *args):
        subprocess.run(["git", "-C", str(self.repo), *args], check=True, capture_output=True)

    def run_check(self, *args, script=HUB / "tools" / "style_check.py", cwd=None, path=None):
        env = os.environ | {"GIT_CONFIG_NOSYSTEM": "1"}
        if path is not None:
            env["PATH"] = path
        return subprocess.run(
            [sys.executable, str(script), *args],
            cwd=cwd or self.repo,
            capture_output=True,
            text=True,
            env=env,
        )

    def test_only_changed_lines_are_judged(self):
        (self.repo / "old.py").write_text("x0 = 1\nn = 2\nm = 3\n")
        result = self.run_check()
        self.assertEqual(result.returncode, 1)
        self.assertIn("old.py:3: one-letter name `m`", result.stderr)
        self.assertNotIn("old.py:2", result.stderr)

    def test_an_untracked_file_counts_whole_and_vendor_and_images_are_skipped(self):
        (self.repo / "new.js").write_text("const q = 1;\n")
        (self.repo / "vendor").mkdir()
        (self.repo / "vendor" / "lib.js").write_text("var a=1;\n")
        (self.repo / "app.min.js").write_text("var b=1;\n")
        (self.repo / "app.min.css").write_text("/* (#12) */\n")
        (self.repo / "photo.png").write_bytes(b"\x89PNG\xff\xfe")
        result = self.run_check()
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("new.js:1", result.stderr)
        self.assertNotIn("vendor", result.stderr)
        self.assertNotIn("app.min", result.stderr)

    def test_a_recorded_fixture_is_left_alone(self):
        (self.repo / "fixtures").mkdir()
        (self.repo / "fixtures" / "shop.html").write_text("<script>var a = 1;</script>\n")
        self.assertEqual(self.run_check().returncode, 0)

    def test_a_repo_that_refuses_dashes_everywhere_reads_strings_and_markdown_too(self):
        (self.repo / "notes.md").write_text("Fine \u2014 or not\n")
        (self.repo / "page.py").write_text('title = "Outages \u2014 today"\n')
        self.assertEqual(self.check_with_style({}).returncode, 0)
        result = self.check_with_style({"refuse_dashes": True})
        self.assertEqual(result.returncode, 1)
        self.assertIn("notes.md:1", result.stderr)
        self.assertIn("page.py:1", result.stderr)

    def check_with_style(self, style):
        script = self.repo / ".house" / "style_check.py"
        script.parent.mkdir(exist_ok=True)
        shutil.copy(HUB / "tools" / "style_check.py", script)
        (script.parent / "lock.json").write_text(json.dumps({"style": style}))
        return self.run_check(script=script)

    def test_refusing_dashes_reads_every_text_file_but_no_binary_or_recorded_one(self):
        dash = "\u2014".encode()
        (self.repo / "ci.yml").write_bytes(b"name: one " + dash + b" two\n")
        (self.repo / "LICENSE").write_bytes(b"\xff latin\none " + dash + b" two\n")
        (self.repo / "photo.png").write_bytes(b"\x89PNG\0" + dash)
        (self.repo / "fixtures").mkdir()
        (self.repo / "fixtures" / "feed.json").write_bytes(dash)
        result = self.check_with_style({"refuse_dashes": True})
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("ci.yml:1: em dash", result.stderr)
        self.assertIn("LICENSE:2: em dash", result.stderr)
        self.assertNotIn("photo.png", result.stderr)
        self.assertNotIn("feed.json", result.stderr)

    def test_a_committed_text_file_that_is_not_utf8_is_read(self):
        (self.repo / "LICENSE").write_bytes(b"\xff latin\n")
        self.git("add", "LICENSE")
        self.git("commit", "-q", "-m", "licence")
        self.git("branch", "-f", "main")
        (self.repo / "LICENSE").write_bytes(b"\xfe latin\none " + "\u2014".encode() + b" two\n")
        result = self.check_with_style({"refuse_dashes": True})
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("LICENSE:2: em dash", result.stderr)

    def test_en_dashes_have_their_own_setting_and_old_lines_are_left_alone(self):
        (self.repo / "notes.md").write_text("Old 2019\u20132024\n")
        self.git("add", "notes.md")
        self.git("commit", "-q", "-m", "notes")
        self.git("branch", "-f", "main")
        (self.repo / "notes.md").write_text("Old 2019\u20132024\nNew 2025\u20132026\n")
        self.assertEqual(self.check_with_style({"refuse_dashes": True}).returncode, 0)
        result = self.check_with_style({"refuse_en_dashes": True})
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("notes.md:2: en dash", result.stderr)
        self.assertNotIn("notes.md:1", result.stderr)

    def test_a_clean_branch_passes(self):
        (self.repo / "old.py").write_text("x0 = 1\nn = 2\ntotal = 3\n")
        self.assertEqual(self.run_check().returncode, 0)

    def test_a_comment_past_three_lines_is_a_note_that_only_counts_for_a_named_file(self):
        (self.repo / "new.py").write_text(
            "count = 0\n\n# one\n# two\n# three\n# four\ntotal = 1\n# one\n# two\n# three\n"
        )
        (self.repo / "new.js").write_text(
            "const count = 0;\n\n/* one\n two\n three\n four\n five */\nconst total = 1; // fine\n"
        )
        whole_branch = self.run_check()
        self.assertEqual(whole_branch.returncode, 0, whole_branch.stderr)
        self.assertIn("new.py:3: comment of 4 lines", whole_branch.stderr)
        self.assertIn("new.js:3: comment of 5 lines", whole_branch.stderr)
        self.assertNotIn("new.py:8", whole_branch.stderr)
        self.assertEqual(self.run_check("new.py").returncode, 1)

    def test_a_file_header_and_a_doc_block_are_not_noted(self):
        header = "#!/usr/bin/env python3\n# one\n# two\n# three\n# four\ntotal = 1\n"
        doc_block = "/**\n * Sends it.\n * @param {string} name\n * @returns {string}\n */\n"
        documented = f"const count = 0;\n\n{doc_block}function send(name) {{}}\n"
        (self.repo / "tool.py").write_text(header)
        (self.repo / "send.js").write_text(documented)
        result = self.run_check("tool.py", "send.js")
        self.assertEqual((result.returncode, result.stderr), (0, ""))

    def test_a_doc_block_or_docstring_past_eight_lines_is_noted(self):
        prose = " * line\n" * 9
        (self.repo / "Send.kt").write_text(f"val count = 0\n\n/**\n{prose} */\nfun send() = 1\n")
        (self.repo / "send.js").write_text(f"const count = 0;\n\n/**\n{prose} */\nfunction send() {{}}\n")
        (self.repo / "send.py").write_text('count = 0\n\n\ndef send():\n    """one\n' + "    line\n" * 8 + '    """\n')
        result = self.run_check()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Send.kt:3: doc comment of 9 lines", result.stderr)
        self.assertIn("send.js:3: doc comment of 9 lines", result.stderr)
        self.assertIn("send.py:5: doc comment of 9 lines", result.stderr)
        self.assertEqual(self.run_check("Send.kt").returncode, 1)

    def test_eight_lines_and_a_module_docstring_are_not_noted(self):
        prose = " * line\n" * 8
        (self.repo / "send.js").write_text(f"const count = 0;\n\n/**\n{prose} */\nfunction send() {{}}\n")
        (self.repo / "tool.py").write_text('"""one\n' + "line\n" * 20 + '"""\n')
        result = self.run_check("send.js", "tool.py")
        self.assertEqual((result.returncode, result.stderr), (0, ""))

    def test_a_doc_block_is_measured_apart_from_the_comments_that_touch_it(self):
        doc_block = "/**\n" + " * line\n" * 5 + " */\n"
        for touching in ("// eslint-disable-next-line\n" + doc_block, doc_block * 2, doc_block + "// one\n"):
            self.assertEqual(style_check.long_comments("send.js", "const count = 0;\n" + touching), [], touching)
        plain = "const count = 0;\n" + doc_block + "// line\n" * 4
        self.assertEqual([note.first_line for note in style_check.long_comments("send.js", plain)], [9])

    def test_lines_about_arguments_do_not_count_but_text_after_them_does(self):
        text = ["line"] * 8
        for arguments in (["@param name", "  more"], ["@receiver it"], [":rtype: str"], ["Yields:", "    name: it"]):
            self.assertEqual(style_check.count_text_lines([*text, *arguments * 5]), 8, arguments)
            self.assertEqual(style_check.count_text_lines([*arguments, "", *text]), 8, arguments)
        self.assertEqual(style_check.count_text_lines(["@param name", "@example", *text]), 9)
        unstarred = "const count = 0;\n/**\nline\n" + "  @param name\n" * 9 + "*/\n"
        self.assertEqual(style_check.long_comments("send.js", unstarred), [])

    def test_two_hyphens_used_as_a_dash_in_a_comment_are_noted(self):
        (self.repo / "new.py").write_text("total = 1  # fine -- or not\n")
        (self.repo / "New.kt").write_text("val total = 1\n/** Fine --\n * or not. */\nval count = 2\n")
        (self.repo / "page.html").write_text("<p>Hi</p>\n<!-- fine -- or not -->\n<script>\n// so -- so\n</script>\n")
        (self.repo / "page.css").write_text("/* fine -- or not */\n")
        result = self.run_check()
        self.assertEqual(result.returncode, 0, result.stderr)
        for place in ("new.py:1", "New.kt:2", "page.html:2", "page.html:4", "page.css:1"):
            self.assertIn(f"{place}: two hyphens", result.stderr)
        self.assertEqual(self.run_check("new.py").returncode, 1)

    def test_two_hyphens_in_code_a_command_or_a_ruler_are_not_noted(self):
        (self.repo / "new.py").write_text(
            'command = "git diff -- old.py"\n# Run `git diff -- old.py` first.\n'
            "# npm test -- --watch\n# ---- rows ----\n# -- Rows\n"
        )
        (self.repo / "page.html").write_text("<p>One -- two</p>\n<!-- fine -->\n<!-- -- Rows -->\n")
        result = self.run_check("new.py", "page.html")
        self.assertEqual((result.returncode, result.stderr), (0, ""))

    def test_a_long_comment_the_branch_did_not_touch_is_not_noted(self):
        (self.repo / "old.py").write_text("x0 = 1\n\n# one\n# two\n# three\n# four\nn = 2\n")
        self.git("commit", "-q", "-am", "a long comment")
        (self.repo / "old.py").write_text("x0 = 1\n\n# one\n# two\n# three\n# four\nn = 2\ntotal = 3\n")
        result = self.run_check("--base", "HEAD", "old.py")
        self.assertEqual((result.returncode, result.stderr), (0, ""))

    def test_a_missing_base_cannot_be_checked(self):
        result = self.run_check("--base", "no-such-ref")
        self.assertEqual(result.returncode, 2)
        self.assertIn("could not look", result.stderr)

    def test_it_reads_the_same_files_from_a_subdirectory(self):
        (self.repo / "site").mkdir()
        (self.repo / "site" / "app.js").write_text("const q = 1;\n")
        (self.repo / "old.py").write_text("x0 = 1\nn = 2\nm = 3\n")
        result = self.run_check(cwd=self.repo / "site")
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("site/app.js:1", result.stderr)
        self.assertIn("old.py:3", result.stderr)

    def test_a_file_named_through_a_symlink_to_the_repo_is_found(self):
        (self.repo / "new.js").write_text("const q = 1;\n")
        elsewhere = tempfile.TemporaryDirectory()
        self.addCleanup(elsewhere.cleanup)
        link = Path(elsewhere.name) / "link"
        link.symlink_to(self.repo)
        result = self.run_check(str(link / "new.js"), cwd=link)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("new.js:1", result.stderr)

    def test_a_broken_lock_cannot_be_checked_rather_than_failing_as_findings(self):
        house = self.repo / ".house"
        house.mkdir()
        (house / "style_check.py").write_text((HUB / "tools" / "style_check.py").read_text())
        (house / "lock.json").write_text("<<<<<<< ours\n")
        result = self.run_check(script=house / "style_check.py")
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("could not look", result.stderr)

    def test_a_file_that_does_not_parse_cannot_be_checked(self):
        (self.repo / "old.py").write_text("x0 = (\n")
        self.assertEqual(self.run_check().returncode, 2)

    @unittest.skipUnless(HAS_SHELLCHECK, NO_SHELLCHECK)
    def test_a_changed_script_must_pass_shellcheck(self):
        (self.repo / "run.sh").write_text(UNQUOTED)
        result = self.run_check()
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("run.sh:3:", result.stderr)
        self.assertIn("SC2086", result.stderr)

    @unittest.skipUnless(HAS_SHELLCHECK, NO_SHELLCHECK)
    def test_a_script_is_known_by_its_shebang_and_gradlew_is_skipped(self):
        (self.repo / "transcribe").write_text(UNQUOTED.replace("/usr/bin/env bash", "/bin/sh"))
        (self.repo / "gradlew").write_text(UNQUOTED)
        (self.repo / "notes").write_text("rm $1\n")
        result = self.run_check()
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("transcribe:3:", result.stderr)
        self.assertNotIn("gradlew", result.stderr)
        self.assertNotIn("notes", result.stderr)

    @unittest.skipUnless(HAS_SHELLCHECK, NO_SHELLCHECK)
    def test_an_unchanged_script_and_a_trap_before_an_exit_pass(self):
        (self.repo / "old.sh").write_text(UNQUOTED)
        self.git("add", "old.sh")
        self.git("commit", "-q", "-m", "an old script")
        trap = "#!/usr/bin/env bash\nset -euo pipefail\ncleanup() {\n  echo bye\n}\ntrap cleanup EXIT\nexit 0\n"
        (self.repo / "trap.sh").write_text(trap)
        result = self.run_check("--base", "HEAD")
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_a_changed_script_without_shellcheck_cannot_be_checked(self):
        tools = tempfile.TemporaryDirectory()
        self.addCleanup(tools.cleanup)
        (Path(tools.name) / "git").symlink_to(shutil.which("git"))
        (self.repo / "run.sh").write_text(UNQUOTED)
        result = self.run_check(path=tools.name)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("shellcheck is not installed", result.stderr)

    def test_a_branch_that_changes_no_script_needs_no_shellcheck(self):
        tools = tempfile.TemporaryDirectory()
        self.addCleanup(tools.cleanup)
        (Path(tools.name) / "git").symlink_to(shutil.which("git"))
        self.assertEqual(self.run_check(path=tools.name).returncode, 0)


if __name__ == "__main__":
    unittest.main()
