---
name: varianten
description: Before building new or reworked UI, make 2-3 working variants to choose from, and record the choice. Also after a variant was picked
---

# Varianten (design variants)

The person decides on something they can click, and Polier remembers the choice for every later session, subagent and worktree.

If a variant was already picked, for example with another prototype skill, go straight to step 4.

1. **Know the taste.** Read `.polier/entscheidungen.md` in the main checkout and `DESIGN.md` if they exist. Rules apply to every variant. Do not offer a rejected direction again unless you say why it fits this time.

2. **Build 2-3 variants.** Name the axis on which they differ (layout, density, where it opens), not just colour. Each one really works, with the project's own components and real states: empty, loading, error, long text. All on one demo page with a switch, outside the product code, for example `dev/`. If the project or the person has their own prototype skill, follow that one.

3. **Let the person choose, then stop.** One table: number and name, what it does, drawback. Recommend one and say which earlier decision speaks for it. Add how to open the demo. Do not build anything into the product before the choice.

4. **Record the choice** before building it in. Run from this skill folder (`python` on Windows):
   ```
   python3 entscheidung.py <project folder> --thema "Watch history" --wahl "Day strips" --gegen "Table, Grid" --grund "their words"
   ```
   Leave out `--grund` if the person gave no reason, never invent one. If they corrected the chosen variant, record where it landed as a decision of its own.

5. **Learn.** The script reports when enough decisions have come together. Then look for a pattern across at least two of them, propose it as one rule for a whole class of components, and only after a yes record it with `--regel "…"`. At most one proposal per choice.

6. **Build in** the chosen variant and remove the demo page with the others, unless the person wants to keep it.

Answer and write in the person's language.
