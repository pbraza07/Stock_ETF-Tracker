"""One-time, private Render Workflow; no credentials in task args/results/logs."""
import os
from render import Retry, TaskContext, Workflows
from psycopg.conninfo import conninfo_to_dict
from provision_members import provision, check_dsn, repair_connect

app = Workflows()

@app.task(name="provision-members-once", retry=Retry(max_retries=0, wait_duration_ms=1000),
          timeout_seconds=60, plan="2c-4g")
def provision_members_once(ctx: TaskContext) -> dict:
    if os.environ.get("RF_MIGRATION_APPROVAL") != "RANKFOLIO_BACKUP_VERIFIED":
        return {"status":"locked","reason":"backup and setup confirmation missing"}
    dsn = os.environ.get("RF_MIGRATION_ADMIN_DSN","")
    member = os.environ.get("RF_MIGRATION_MEMBER_PASSWORD","")
    admin = os.environ.get("RF_MIGRATION_PBRAZA_PASSWORD","")
    try:
        cfg=conninfo_to_dict(check_dsn(dsn))
        host=cfg["host"]
        if host!="dpg-db3f1hegekts73egtus0-a":
            return {"status":"locked","reason":"unexpected database host; use Render internal URL"}
        if not (24<=len(member)<=128 and 6<=len(admin)<=128) or admin==member:
            return {"status":"locked","reason":"invalid or reused passwords"}
        provision(dsn,member,admin,share=True)
    except Exception:
        # Never propagate raw connection errors, SQL statements, or secrets.
        return {"status":"stopped","reason":"migration failed or was already applied; review read-only before retry"}
    return {"status":"provisioned","schema":"rankfolio_members","admin":"pbraza","sharing":"enabled"}

@app.task(name="repair-member-connect-once", retry=Retry(max_retries=0, wait_duration_ms=1000),
          timeout_seconds=60, plan="2c-4g")
def repair_member_connect_once(ctx: TaskContext) -> dict:
    if os.environ.get("RF_MIGRATION_APPROVAL") != "RANKFOLIO_CONNECT_ONLY":
        return {"status":"locked"}
    dsn=os.environ.get("RF_MIGRATION_ADMIN_DSN","")
    try:
        if conninfo_to_dict(check_dsn(dsn))["host"]!="dpg-db3f1hegekts73egtus0-a":
            return {"status":"locked","reason":"unexpected host"}
        repair_connect(dsn)
    except Exception:
        return {"status":"stopped","reason":"CONNECT repair failed; review read-only"}
    return {"status":"connect-granted","role":"rankfolio_members_login"}

if __name__ == "__main__":
    app.start()
