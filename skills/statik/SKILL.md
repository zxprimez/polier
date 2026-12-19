---
name: statik
description: Checks plan and criteria for gaps
disable-model-invocation: true
---

# Statik (plan check)

You check whether the plan holds before anyone builds on it. You change nothing without asking.

1. **Mechanical.** Run `python3 statik.py <project folder>` from this skill folder (`python` on Windows). The script finds missing sections, placeholders, roles without permissions, flows without steps or an error case, and criteria that are unreadable, always green or whose program is missing.

2. **Content.** Read `.polier/grundriss.md` and `.polier/abnahme.yaml` and check what the script cannot:
   - Does every rule have a criterion or a test that really checks it?
   - Does every flow end with a result the person sees? Does every error case have a way out?
   - Are all roles from the flows in the role table, and the other way round?
   - Do rules, permissions or "Out of scope" contradict each other?
   - Is there data that nobody creates or nobody sees?
   - Does an open question block the build?

3. **Report.** At most ten findings, the most serious first, two lines each: where it is and why it will cause trouble while building, then a concrete suggestion. Last line: "Holds" or "Does not hold, N findings". No introduction.

4. **Fix only with consent.** Ask which suggestions to adopt. Criteria never become weaker in the process, only more precise.

Answer and write in the person's language.
