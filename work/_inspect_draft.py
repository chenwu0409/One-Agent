import json,sqlite3
con=sqlite3.connect("work/_b12_copy.sqlite");cur=con.cursor()
row=cur.execute("select data from intake_drafts").fetchone()[0]
d=json.loads(row)
print("draft keys:",list(d.keys()))
print("status:",d["result"].get("status"),"detail:",d["result"].get("detail"))
print("proposal keys:",list(d["result"]["proposal"].keys()))
print("criteria count:",len(d["result"]["proposal"].get("criteria") or []))
print("gaps:",d["result"]["proposal"].get("gaps"))
