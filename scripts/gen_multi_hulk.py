"""One-off: 3-scene multi-character Hulk reel."""
import os, sys, shutil, subprocess
os.environ.setdefault("REELFORGE_PROFILE", "local")

# Load .env
for line in open(".env"):
    line = line.strip()
    if line and not line.startswith("#") and "=" in line:
        k, v = line.split("=", 1)
        os.environ.setdefault(k, v)

from reelforge.core.ids import new_id
from reelforge.control.orchestrator import CreateGenerateJobRequest, Orchestrator
from reelforge.tenant.bootstrap import bootstrap_self_account
from reelforge.tenant.store import get_tenant_store
from reelforge.data.store import get_asset_store

bootstrap_self_account(get_tenant_store())
orch = Orchestrator()
req = CreateGenerateJobRequest(
    niche="comedy", language="hi", character_name="hulk",
    duration_ms=30000, tone="funny",
    cost_ceiling_usd=10.0, idempotency_key="5s30-"+new_id("k"))
job_pre = orch.create_generate_job(req)
job_pre.generate_prefs.avatar_mode = "animated_character"
job = orch.process(job_pre)
print("RESULT state:", job.state.value)
if job.error:
    print("ERROR:", job.error.message[:400])
    sys.exit(1)
if job.reels:
    r = job.reels[0]
    p = get_asset_store().get_local(r.asset_id, "self")
    shutil.copy2(p, "your_multi_hulk.mp4")
    out = subprocess.check_output(
        ["ffprobe","-v","error","-show_entries","stream=codec_type,codec_name,width,height",
         "-show_entries","format=duration","-of","default=noprint_wrappers=1", str(p)], text=True)
    print("PROBE:", out.strip())
    print("SIZE:", round(os.path.getsize("your_multi_hulk.mp4")/1e6, 2), "MB")
    print("CLIPS:", len(job.broll_refs))
    qr = r.manifest.get("quality_report", {})
    print("QUALITY:", qr.get("score", "N/A"))
    issues = qr.get("issues", [])
    if issues:
        for i in issues[:3]:
            print(f"  [{i['severity']}] {i['category']}: {i['detail']}")
    else:
        print("  NO ISSUES")
