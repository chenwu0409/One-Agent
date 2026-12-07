import os
os.environ["AP_HOME"] = r"C:\Users\<user>\Documents\Codex\oneagent-eval\planning1-9c4d0da5797648e5988e9f89917e4210\runtime"
from apcore.settings import get_settings
get_settings.cache_clear()
s = get_settings()
print("ap_home", s.ap_home)
print("db", s.task_db_path)
