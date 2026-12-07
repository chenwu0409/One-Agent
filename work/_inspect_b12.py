import sqlite3
con = sqlite3.connect("work/_b12_copy.sqlite")
cur = con.cursor()
print("TABLES:", [r[0] for r in cur.execute("select name from sqlite_master where type='table' order by name")])
for t in ("intake_sessions","intake_attempts","intake_drafts","proposal_attempts","tasks","task_budgets"):
    try:
        rows = cur.execute(f"select * from {t}").fetchall()
        cols = [d[0] for d in cur.description]
        print("\n==", t, len(rows), cols)
        for r in rows[:6]:
            print("   ", str(r)[:600])
    except Exception as e:
        print("\n==", t, "ERR", e)
