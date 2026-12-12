// Tutor replies may write math as $..$, $$..$$, \(..\) or \[..\]. All four must
// become KaTeX spans; none may leave raw delimiters on the page.
const fs = require("fs");
const path = require("path");
const vm = require("vm");
const src = fs.readFileSync(path.join(__dirname, "..", "..", "app", "static", "js", "chat.js"), "latin1");
const a = src.indexOf("function escapeHtml");
const b = src.indexOf("/* Run KaTeX");
if (a < 0 || b < 0) { console.error("cannot locate renderMarkdown"); process.exit(1); }
const ctx = {};
vm.createContext(ctx);
vm.runInContext(src.slice(a, b) + "\nthis.rm = renderMarkdown;", ctx);
let bad = 0;
function check(name, ok) { if (!ok) { bad++; console.error("FAIL " + name); } }
const d = ctx.rm("Force:\n\\[ F = G \\frac{m_1 m_2}{r^2} \\]\nwhere \\(F\\) is force and $m$ is mass.");
check("display bracket becomes kx-display", d.includes('class="kx-display"'));
check("inline paren becomes kx-inline", (d.match(/class="kx-inline"/g) || []).length === 2);
check("no raw \\[ left", !d.includes("\\["));
check("no raw \\( left", !d.includes("\\("));
check("dollar form still works", d.includes("$m$"));
const x = ctx.rm("\\[ </span><script>alert(1)</script> \\]");
check("script in bracket math is escaped", !x.includes("<script>"));
check("plain text untouched", ctx.rm("Price (about 5) is [fine]").includes("Price (about 5) is [fine]"));
if (bad) process.exit(1);
console.log("all checks passed");
