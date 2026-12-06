"""reelforge CLI — entrypoint for all pipelines.

Pipelines: job (repurpose), generate (AI avatar), mashup (music+movie), agent (autonomous).
"""

from __future__ import annotations

import json
from pathlib import Path

import typer
from rich.console import Console
from rich.table import Table

from reelforge.core.config import load_config
from reelforge.core.logging import configure_logging, get_logger
from reelforge.tenant.bootstrap import SELF_TENANT_ID, bootstrap_self_account
from reelforge.tenant.store import get_tenant_store

app = typer.Typer(no_args_is_help=True, add_completion=False, help="ReelForge CLI")
job_app = typer.Typer(no_args_is_help=True, help="Manage pipeline jobs")
app.add_typer(job_app, name="job")
console = Console()
log = get_logger("reelforge.cli")


@app.callback()
def _main() -> None:
    configure_logging(json_logs=False, level="INFO")


# --------------------------------------------------------------------------- #
@app.command("bootstrap")
def bootstrap(
    self_account: bool = typer.Option(True, "--self", help="Seed the self/testing account."),
    email: str = typer.Option("", "--email", help="Owner email."),
) -> None:
    """Seed your own account (tenant=self) with YouTube + Instagram channels."""
    store = get_tenant_store()
    t = bootstrap_self_account(store, owner_email=email)
    console.print(f"[green]✓[/green] Bootstrapped tenant [bold]{t.tenant_id}[/bold]")
    for ch in store.list_channels(SELF_TENANT_ID):
        console.print(f"  • {ch.platform:<10} {ch.name}  (channel_id={ch.channel_id})")
    console.print("\nChannels are PENDING (no real OAuth yet). Publishing runs DRY-RUN.")


# --------------------------------------------------------------------------- #
@job_app.command("create")
def job_create(
    source: Path = typer.Option(..., "--source", "-s", help="Path to source video."),
    dry_run: bool | None = typer.Option(None, "--dry-run/--no-dry-run", help="Override dry-run."),
    platforms: str = typer.Option("youtube,instagram", "--platforms", "-p"),
    max_per_source: int = typer.Option(3, "--max", help="Max reels per source."),
    auto_publish: bool = typer.Option(False, "--auto-publish"),
    language: str | None = typer.Option(None, "--language", "-l"),
    channel: str = typer.Option("", "--channel", help="Channel id (defaults to first YT channel)."),
    tenant: str = typer.Option("self", "--tenant"),
) -> None:
    """Create + run a pipeline job end-to-end."""
    from reelforge.control.orchestrator import CreateJobRequest, Orchestrator

    if not source.exists():
        console.print(f"[red]Source not found:[/red] {source}")
        raise typer.Exit(1)

    orch = Orchestrator()
    if not channel:
        chs = [c for c in orch.tenant_store.list_channels(tenant) if c.platform == "youtube"]
        channel = chs[0].channel_id if chs else ""

    req = CreateJobRequest(
        source_path=str(source), tenant_id=tenant, channel_id=channel,
        target_platforms=[p.strip() for p in platforms.split(",") if p.strip()],
        max_per_source=max_per_source, language=language,
        dry_run=dry_run, auto_publish=auto_publish,
    )
    job = orch.create_job(req)
    job = orch.process(job)
    _print_job(job)


@job_app.command("list")
def job_list(tenant: str = typer.Option("self", "--tenant")) -> None:
    from reelforge.control.store import get_job_store

    table = Table(title="Jobs")
    for c in ("job_id", "state", "reels", "dry_run", "updated_at"):
        table.add_column(c)
    for j in get_job_store().list(tenant):
        table.add_row(j.job_id, j.state.value, str(len(j.reels)),
                      str(j.prefs.dry_run), j.updated_at.isoformat(timespec="seconds"))
    console.print(table)


@job_app.command("show")
def job_show(job_id: str) -> None:
    from reelforge.control.store import get_job_store

    job = get_job_store().get(job_id)
    if not job:
        console.print(f"[red]No such job:[/red] {job_id}")
        raise typer.Exit(1)
    _print_job(job)
    console.print("\n[dim]Full payload:[/dim]")
    console.print_json(job.model_dump_json())


# --------------------------------------------------------------------------- #
gen_app = typer.Typer(no_args_is_help=True, help="Generate reels from scratch (trend -> avatar -> reel)")
app.add_typer(gen_app, name="generate")


@gen_app.command("run")
def generate_run(
    niche: str = typer.Option(..., "--niche", "-n", help="Content niche, e.g. 'personal finance'."),
    duration_ms: int = typer.Option(45_000, "--duration-ms"),
    language: str = typer.Option("hi", "--language", "-l"),
    tone: str = typer.Option("engaging", "--tone", "-t",
                             help="engaging|funny|motivational|educational|shocking"),
    voice_id: str = typer.Option("", "--voice-id", help="ElevenLabs voice id (G1)."),
    character: str = typer.Option("", "--character", "-c",
                                  help="Character name: 'hulk'/'doraemon'/'samosa'/'plant' or custom."),
    character_mode: str = typer.Option("ken_burns", "--character-mode",
                                       help="ken_burns (sharp image + zoom, cheapest/best quality) | "
                                            "animated_character (video-gen animation) | "
                                            "talking_head (OmniHuman lip-sync)"),
    dry_run: bool | None = typer.Option(None, "--dry-run/--no-dry-run"),
    auto_publish: bool = typer.Option(False, "--auto-publish"),
    cost_ceiling: float = typer.Option(3.0, "--cost-ceiling", help="Max USD to spend on hosted APIs."),
    platforms: str = typer.Option("youtube,instagram", "--platforms", "-p"),
    channel: str = typer.Option("", "--channel"),
    tenant: str = typer.Option("self", "--tenant"),
) -> None:
    """Generate a reel from scratch: trend -> script -> voice -> avatar -> reel.

    Use --character hulk for animated character reels (Hulk/Doraemon/talking samosa etc.)
    with story + movement instead of talking-head lip-sync.
    """
    from reelforge.control.orchestrator import CreateGenerateJobRequest, Orchestrator

    orch = Orchestrator()
    if not channel:
        chs = [c for c in orch.tenant_store.list_channels(tenant) if c.platform == "youtube"]
        channel = chs[0].channel_id if chs else ""
    req = CreateGenerateJobRequest(
        niche=niche, tenant_id=tenant, channel_id=channel, language=language,
        tone=tone, voice_id=voice_id, duration_ms=duration_ms,
        character_name=character,
        target_platforms=[p.strip() for p in platforms.split(",") if p.strip()],
        dry_run=dry_run, auto_publish=auto_publish, cost_ceiling_usd=cost_ceiling,
    )
    # Override avatar mode based on CLI flags
    job_pre = orch.create_generate_job(req)
    if character:
        job_pre.generate_prefs.avatar_mode = character_mode
    else:
        job_pre.generate_prefs.avatar_mode = "talking_head"
    job = orch.process(job_pre)
    _print_job(job)


# --------------------------------------------------------------------------- #
# --------------------------------------------------------------------------- #
mashup_app = typer.Typer(no_args_is_help=True, help="Mood mashup: trending music + movie scenes → beat-synced reel")
app.add_typer(mashup_app, name="mashup")


@mashup_app.command("run")
def mashup_run(
    mood: str = typer.Option("sad", "--mood", "-m",
                             help="sad | motivational | romantic | energetic"),
    duration_ms: int = typer.Option(30_000, "--duration-ms"),
    movie: str = typer.Option("", "--movie",
                              help="LOCAL movie file for 'movie recap' mode (full movie → 30s story)"),
    dry_run: bool | None = typer.Option(None, "--dry-run/--no-dry-run"),
    auto_publish: bool = typer.Option(False, "--auto-publish"),
    cost_ceiling: float = typer.Option(3.0, "--cost-ceiling"),
    platforms: str = typer.Option("youtube,instagram", "--platforms", "-p"),
    channel: str = typer.Option("", "--channel"),
    tenant: str = typer.Option("self", "--tenant"),
) -> None:
    """Create a mood mashup reel: trending music + emotional movie scene + beat sync.

    With --movie: takes a FULL movie file, AI finds the most emotional moments,
    writes a Hinglish narration, cuts them into a 30-second story recap.
    Without --movie: uses TMDB trailers + Last.fm music discovery.
    """
    from reelforge.control.orchestrator import CreateMoodMashupRequest, Orchestrator

    orch = Orchestrator()
    if not channel:
        chs = [c for c in orch.tenant_store.list_channels(tenant) if c.platform == "youtube"]
        channel = chs[0].channel_id if chs else ""
    req = CreateMoodMashupRequest(
        mood=mood, tenant_id=tenant, channel_id=channel, duration_ms=duration_ms,
        movie_path=movie,
        target_platforms=[p.strip() for p in platforms.split(",") if p.strip()],
        dry_run=dry_run, auto_publish=auto_publish, cost_ceiling_usd=cost_ceiling,
    )
    job = orch.create_mood_mashup_job(req)
    job = orch.process(job)
    _print_job(job)


@mashup_app.command("recap")
def mashup_recap(
    movie: str = typer.Option(..., "--movie", "-m",
                              help="Path to a LOCAL movie file (full movie → 30s story)"),
    mood: str = typer.Option("sad", "--mood"),
    duration_ms: int = typer.Option(30_000, "--duration-ms"),
    auto_publish: bool = typer.Option(False, "--auto-publish"),
    platforms: str = typer.Option("youtube,instagram", "--platforms", "-p"),
    channel: str = typer.Option("", "--channel"),
    tenant: str = typer.Option("self", "--tenant"),
) -> None:
    """Movie in 30 seconds: AI watches a full movie → cuts the most emotional moments → narrates."""
    from reelforge.control.orchestrator import CreateMoodMashupRequest, Orchestrator
    from pathlib import Path

    if not Path(movie).exists():
        console.print(f"[red]Movie not found:[/red] {movie}")
        raise typer.Exit(1)
    console.print(f"[bold]Analyzing movie:[/bold] {Path(movie).name} (mood: {mood})")
    console.print("[dim]1. Transcribing (faster-whisper)...[/dim]")
    console.print("[dim]2. AI finding emotional peaks...[/dim]")
    console.print("[dim]3. Writing Hinglish narration...[/dim]")
    console.print("[dim]4. Cutting moments + voiceover + music...[/dim]")

    orch = Orchestrator()
    if not channel:
        chs = [c for c in orch.tenant_store.list_channels(tenant) if c.platform == "youtube"]
        channel = chs[0].channel_id if chs else ""
    req = CreateMoodMashupRequest(
        mood=mood, tenant_id=tenant, channel_id=channel, duration_ms=duration_ms,
        movie_path=movie, auto_publish=auto_publish,
        target_platforms=[p.strip() for p in platforms.split(",") if p.strip()],
    )
    job = orch.create_mood_mashup_job(req)
    job = orch.process(job)
    _print_job(job)


@mashup_app.command("moods")
def mashup_moods() -> None:
    """List available moods."""
    from reelforge.generate.mood_loader import list_moods
    for m in list_moods():
        console.print(f"  • {m}")


# --------------------------------------------------------------------------- #
# --------------------------------------------------------------------------- #
agent_app = typer.Typer(no_args_is_help=True, help="Autonomous content agent (discover + create + publish + learn)")
app.add_typer(agent_app, name="agent")


@agent_app.command("run")
def agent_run(
    force: bool = typer.Option(False, "--force", help="Ignore kill-switch/pause/cadence for one cycle."),
) -> None:
    """Run ONE autonomous cycle: pick a fresh trend → generate/mashup reel → publish to YT + IG.

    Respects the [automation] safety knobs (kill-switch, cadence cap, min-gap, pause-on-failure).
    The launchd schedule calls this several times/day; each call posts at most one reel.
    """
    from reelforge.control.automation import AutomationLoop

    result = AutomationLoop().run_cycle(force=force)
    color = {"published": "green", "skipped": "yellow", "failed": "red"}.get(result["action"], "white")
    console.print(f"[{color}]{result['action'].upper()}[/{color}]", end="")
    if result.get("reason"):
        console.print(f" — {result['reason']}")
    else:
        console.print()
    if result.get("job_id"):
        console.print(f"  job: {result['job_id']}  platforms: {', '.join(result.get('platforms', []))}")


@agent_app.command("status")
def agent_status() -> None:
    """Show automation state: cadence, ramp progress, pause status, today's posts."""
    from reelforge.core.config import load_config
    from reelforge.tenant.store import get_tenant_store

    s = load_config(); cfg = s.automation
    ts = get_tenant_store(s)
    st = ts.get_automation_state("self")
    cur = int(st.get("current_cadence") or cfg.start_cadence_per_day)
    console.print("[bold]ReelForge automation[/bold]")
    console.print(f"  enabled      : {cfg.enabled}")
    console.print(f"  paused       : {bool(st.get('paused'))}  ({st.get('paused_reason') or '—'})")
    console.print(f"  cadence      : {cur}/day  (start {cfg.start_cadence_per_day} → target {cfg.target_cadence_per_day})")
    console.print(f"  clean_days   : {st.get('clean_days', 0)}/{cfg.ramp_clean_days_required} to ramp")
    console.print(f"  consec fails : {st.get('consecutive_failures', 0)} (pause at {cfg.pause_after_failures})")
    console.print(f"  next pipeline: {st.get('next_pipeline', 'mashup')}")
    for plat in ("youtube", "instagram"):
        console.print(f"  posts today  : {plat}={ts.count_posts_today('self', plat)}")


@agent_app.command("pause")
def agent_pause(reason: str = typer.Option("manual", "--reason")) -> None:
    """Pause the automation loop (the schedule will skip until resumed)."""
    from reelforge.core.config import load_config
    from reelforge.tenant.store import get_tenant_store

    get_tenant_store(load_config()).upsert_automation_state("self", paused=1, paused_reason=reason)
    console.print("[yellow]⏸  automation paused[/yellow]")


@agent_app.command("resume")
def agent_resume() -> None:
    """Resume the automation loop and clear the failure counter."""
    from reelforge.core.config import load_config
    from reelforge.tenant.store import get_tenant_store

    get_tenant_store(load_config()).upsert_automation_state(
        "self", paused=0, paused_reason=None, consecutive_failures=0)
    console.print("[green]▶  automation resumed[/green]")


@agent_app.command("retention-sweep")
def agent_retention_sweep(
    min_age_hours: int = typer.Option(24, "--min-age-hours"),
) -> None:
    """Feedback loop: learn retention from jobs published >min-age-hours ago, updating the channel profile."""
    from reelforge.control.store import get_job_store
    from reelforge.core.config import load_config
    from reelforge.core.types import JobKind, JobState
    from datetime import datetime, timedelta, timezone
    from reelforge.control.orchestrator import Orchestrator

    s = load_config()
    orch = Orchestrator(s)
    cutoff = datetime.now(timezone.utc) - timedelta(hours=min_age_hours)
    learned = 0
    for j in get_job_store(s.paths.db_path).list("self"):
        if j.state != JobState.COMPLETED or not j.publish_state:
            continue
        if j.feedback_report:  # already learned
            continue
        if j.updated_at.replace(tzinfo=timezone.utc) < cutoff:
            try:
                orch.run_retention_learning(j.job_id)
                console.print(f"[green]learned[/green] {j.job_id} ({j.kind.value})")
                learned += 1
            except Exception as e:  # noqa: BLE001
                console.print(f"[red]skip[/red] {j.job_id}: {e}")
    console.print(f"\nRetention sweep done: {learned} job(s) learned.")


@agent_app.command("feedback")
def agent_feedback(
    text: str = typer.Option("", "--text", "-t", help="Feedback text to record."),
    reel: str = typer.Option("", "--reel", help="Related reel or job id."),
    severity: str = typer.Option("medium", "--severity", help="medium | high"),
    list_fb: bool = typer.Option(False, "--list", help="List all feedback."),
    do_process: bool = typer.Option(False, "--process", help="Process open feedback into actions."),
) -> None:
    """Record, list, or process operator quality feedback (welcome + act on it)."""
    from reelforge.control.feedback import FeedbackIntake

    fi = FeedbackIntake()
    if do_process:
        r = fi.process()
        console.print(f"[green]Processed[/green] {r['processed']} item(s); "
                      f"{r['needs_review']} need human review.")
        return
    if list_fb:
        items = fi.ts.list_feedback("self")
        if not items:
            console.print("[yellow]No feedback recorded yet.[/yellow]"); return
        for it in items:
            console.print(f"  [{it['status']:9}] {it['severity']:6} {it['category']:22} {it['text'][:60]}")
        return
    if not text:
        console.print("[red]Provide --text \"your feedback\" (or --list / --process)[/red]")
        raise typer.Exit(1)
    r = fi.add(text, reel_id=reel, severity=severity)
    console.print(f"[green]Recorded[/green] feedback {r['feedback_id']} → categories: {r['categories']}")


@agent_app.command("dashboard")
def agent_dashboard() -> None:
    """Show performance dashboard: views, revenue, best format/mood/source."""
    from reelforge.control.cron import CronScheduler
    scheduler = CronScheduler()
    data = scheduler.dashboard()
    if data.get("total_videos", 0) == 0:
        console.print("[yellow]No videos tracked yet. Publish some videos first.[/yellow]")
        return
    console.print(f"[bold]Performance Dashboard[/bold]")
    console.print(f"  Total videos: {data.get('total_videos', 0)}")
    console.print(f"  Avg score: {data.get('avg_score', 0)}/100")
    console.print(f"  Best mood: {data.get('best_mood', '?')}")
    console.print(f"  Best source: {data.get('best_source', '?')}")
    console.print(f"  Best format: {data.get('best_format', '?')}")
    for k, v in data.get("mood_scores", {}).items():
        console.print(f"    {k}: {v}")


@agent_app.command("install-cron")
def agent_install_cron(
    times: str = typer.Option("9,13,18,21", "--times",
                              help="Comma-separated hours (local) to trigger a cycle each day."),
    uninstall: bool = typer.Option(False, "--uninstall"),
) -> None:
    """Install/uninstall the macOS launchd schedule that triggers `agent run` at spread times."""
    from reelforge.control.cron import CronScheduler

    scheduler = CronScheduler()
    hours = [int(h) for h in times.split(",") if str(h).strip().isdigit()]
    msg = scheduler.install_cron(hours=hours, uninstall=uninstall)
    console.print(msg)


# --------------------------------------------------------------------------- #
webhook_app = typer.Typer(no_args_is_help=True, help="Generate-pipeline webhook receiver + sweeper (G5)")
app.add_typer(webhook_app, name="webhooks")


@webhook_app.command("serve")
def webhooks_serve(
    port: int = typer.Option(7097, "--port"),
    host: str = typer.Option("127.0.0.1", "--host"),
) -> None:
    """Run the stdlib webhook receiver: POST /webhooks/{provider} -> verify -> resume."""
    from reelforge.control.orchestrator import Orchestrator
    from reelforge.control.webhook_server import serve_webhooks
    from reelforge.control.webhooks import WebhookFacilitator
    from reelforge.providers.hosted.fal import FalAdapter
    from reelforge.providers.hosted.replicate import ReplicateAdapter

    orch = Orchestrator()
    # Real adapters verify with their token-keyed __init__; webhook-only path uses __new__
    # to bypass the token check, so unsigned callbacks reject until real HTTP lands (G2/G3).
    register = {"fal": FalAdapter.__new__(FalAdapter).verify_webhook,
                "replicate": ReplicateAdapter.__new__(ReplicateAdapter).verify_webhook}
    serve_webhooks(WebhookFacilitator(orch), register=register, host=host, port=port)


@webhook_app.command("sweep")
def webhooks_sweep() -> None:
    """Re-arm parked generate jobs whose webhook is overdue (re-poll, never re-submit)."""
    from reelforge.control.orchestrator import Orchestrator
    from reelforge.control.webhooks import WebhookFacilitator, sweep

    armed = sweep(WebhookFacilitator(Orchestrator()))
    console.print(f"[green]✓[/green] Re-armed {len(armed)} overdue parked job(s)")
    for rid in armed:
        console.print(f"  • {rid}")


# --------------------------------------------------------------------------- #
@app.command("serve")
def serve(
    agent: str = typer.Argument(..., help="Agent name, e.g. orchestrator, transcription."),
    port: int = typer.Option(7000, "--port"),
    host: str = typer.Option("127.0.0.1", "--host"),
) -> None:
    """Serve an agent as a real A2A process (needs `uv sync --extra serve`)."""
    try:
        from reelforge.a2a.server import serve_agent
    except ImportError as e:
        console.print(f"[red]A2A serving requires extras:[/red] uv sync --extra serve\n  ({e})")
        raise typer.Exit(1)
    serve_agent(agent, host=host, port=port)


@app.command("config")
def config_show() -> None:
    """Print the resolved configuration."""
    s = load_config()
    console.print_json(s.model_dump_json())


@app.command("auth")
def auth(
    platform: str = typer.Argument(..., help="youtube | instagram"),
    client_secrets: Path = typer.Option(None, "--client-secrets", "-c",
                                        help="YouTube: path to Google client_secret.json"),
    port: int = typer.Option(8080, "--port"),
    token: str = typer.Option(None, "--token", help="Instagram: long-lived Page access token"),
    ig_user_id: str = typer.Option(None, "--ig-user-id", help="Instagram: IG Business user id"),
    approved: bool = typer.Option(False, "--approved", help="Instagram: assert Meta App Review is complete"),
) -> None:
    """Store credentials and activate a platform connection (encrypted at rest)."""
    from datetime import datetime, timezone

    from reelforge.tenant.crypto import encrypt
    from reelforge.tenant.models import ConnStatus
    from reelforge.tenant.store import get_tenant_store

    settings = load_config()
    store = get_tenant_store(settings)

    if platform == "youtube":
        _auth_youtube(client_secrets, port, settings, store)
    elif platform == "instagram":
        _auth_instagram(token, ig_user_id, approved, settings, store)
    else:
        console.print(f"[red]Unknown platform:[/red] {platform}")
        raise typer.Exit(1)


def _auth_youtube(client_secrets: Path, port: int, settings, store) -> None:
    from datetime import datetime, timezone

    from reelforge.tenant.crypto import encrypt
    from reelforge.tenant.models import ConnStatus

    if not client_secrets or not client_secrets.exists():
        console.print("[red]Provide --client-secrets <client_secret.json>[/red] "
                      "(Google Cloud Console > OAuth client).")
        raise typer.Exit(1)
    from reelforge.publish.oauth import _YT_SCOPES, run_youtube_consent

    console.print("[bold]Starting YouTube OAuth…[/bold] (a browser will open)")
    creds = run_youtube_consent(str(client_secrets), port=port)

    conns = [c for c in store.list_connections("self") if c.platform == "youtube"]
    if not conns:
        console.print("[red]No YouTube channel. Run `reelforge bootstrap --self` first.[/red]")
        raise typer.Exit(1)
    # Prefer the ACTIVE connection; historical re-auths left hundreds of stale pending rows.
    active = [c for c in conns if getattr(c.status, "value", str(c.status)) == "active"]
    conn = (active or conns)[0]
    token = store.get_token(conn.oauth_token_id)
    if token is None:
        from reelforge.core.ids import token_id
        from reelforge.tenant.models import OAuthToken

        token = OAuthToken(token_id=token_id(), tenant_id="self",
                           channel_id=conn.channel_id, provider="youtube")
    token.access_token_enc = encrypt(creds.token or "", master_key=settings.tenant.master_key, tenant_id="self")
    if creds.refresh_token:
        token.refresh_token_enc = encrypt(creds.refresh_token, master_key=settings.tenant.master_key, tenant_id="self")
    token.expires_at = creds.expiry
    token.scopes = list(creds.scopes or _YT_SCOPES)
    token.refreshed_at = datetime.now(timezone.utc)
    token.provider = "youtube"
    store.upsert_token(token)

    conn.oauth_token_id = token.token_id
    conn.status = ConnStatus.ACTIVE
    store.upsert_connection(conn)
    console.print(f"[green]✓[/green] YouTube connected. Connection is now ACTIVE (tenant=self).")


def _auth_instagram(token: str | None, ig_user_id: str | None, approved: bool,
                    settings, store) -> None:
    from reelforge.tenant.crypto import encrypt
    from reelforge.tenant.models import ConnStatus

    if not token or not ig_user_id:
        console.print("[red]Instagram needs --token <page_access_token> and --ig-user-id <id>.[/red]\n"
                      "Get them from the Meta Graph API Explorer (docs/runbooks/app-review.md).")
        raise typer.Exit(1)
    conns = [c for c in store.list_connections("self") if c.platform == "instagram"]
    if not conns:
        console.print("[red]No Instagram channel. Run `reelforge bootstrap --self` first.[/red]")
        raise typer.Exit(1)
    # Prefer the ACTIVE connection; historical re-auths left hundreds of stale pending rows.
    active = [c for c in conns if getattr(c.status, "value", str(c.status)) == "active"]
    conn = (active or conns)[0]
    channels = [c for c in store.list_channels("self") if c.channel_id == conn.channel_id]
    if channels:
        channels[0].external_id = ig_user_id
        store.upsert_channel(channels[0])
    tok = store.get_token(conn.oauth_token_id)
    if tok is None:
        from reelforge.core.ids import token_id
        from reelforge.tenant.models import OAuthToken

        tok = OAuthToken(token_id=token_id(), tenant_id="self", channel_id=conn.channel_id, provider="instagram")
    tok.access_token_enc = encrypt(token, master_key=settings.tenant.master_key, tenant_id="self")
    tok.provider = "instagram"
    store.upsert_token(tok)

    conn.oauth_token_id = tok.token_id
    conn.status = ConnStatus.ACTIVE
    conn.app_review_state = "approved" if approved else "pending"
    store.upsert_connection(conn)
    if approved:
        console.print("[green]✓[/green] Instagram connected + marked App-Review approved (tenant=self).")
    else:
        console.print("[yellow]✓ Token stored, but app_review_state=pending.[/yellow] Without --approved "
                      "the selector keeps IG on DryRun until Meta App Review is complete.")


@app.command("retention-learn")
def retention_learn(
    job_id: str = typer.Option(..., "--job", help="A completed job id to learn retention from."),
) -> None:
    """Run the retention feedback loop: fetch retention -> update + persist the channel profile."""
    from reelforge.control.orchestrator import Orchestrator

    profile = Orchestrator().run_retention_learning(job_id)
    console.print(f"[green]✓[/green] Learned profile v{profile.version} for channel "
                  f"{profile.channel_id}: target_durations={profile.target_durations_ms}, "
                  f"hook={profile.avg_hook_len_ms}ms")


@app.command("resume")
def resume() -> None:
    """Show build status and the next component to work on (see reelforge:resume skill)."""
    board = Path("BUILD_BOARD.md")
    if board.exists():
        console.print("[bold]BUILD_BOARD.md[/bold] found. Next steps:")
        console.print(board.read_text()[:2000])
    else:
        console.print("No BUILD_BOARD.md. Run from the reelforge repo root.")


# --------------------------------------------------------------------------- #
def _print_job(job) -> None:
    console.rule(f"[bold]Job {job.job_id}[/bold] — state: [magenta]{job.state.value}[/magenta]")
    console.print(f"source : {job.source_path}")
    console.print(f"dry_run: {job.prefs.dry_run}   platforms: {','.join(job.prefs.target_platforms)}")
    if job.reels:
        t = Table(title="Reels")
        for c in ("reel_id", "clip_id", "score", "duration_s", "asset_id"):
            t.add_column(c)
        for r in job.reels:
            t.add_row(r.reel_id, r.clip_id, f"{r.score:.1f}",
                      str(round(r.manifest.get("duration_ms", 0) / 1000, 1)), r.asset_id[:16] + "…")
        console.print(t)
    if job.publish_state:
        t = Table(title="Publish state")
        for c in ("reel_id", "platform", "status", "detail"):
            t.add_column(c)
        for p in job.publish_state:
            t.add_row(p.reel_id[:12], p.platform, p.status, p.detail[:48])
        console.print(t)
    if job.error:
        console.print(f"[red]error @ {job.error.step}:[/red] {job.error.message}")


if __name__ == "__main__":  # pragma: no cover
    app()
